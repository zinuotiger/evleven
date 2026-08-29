"""
evleven - 数据库核心模块
MemoryForgeDB: SQLite CRUD + 向量索引 + 状态迁移 + 审计日志
"""

import os
import sqlite3
import uuid
import json
import time
import logging
import hashlib
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any, Tuple, Union

logger = logging.getLogger("evleven.db")

# 错误码常量
ERR_DB_001 = "ERR-DB-001"  # Database path not writable
ERR_DB_002 = "ERR-DB-002"  # Database connection lost
ERR_DB_003 = "ERR-DB-003"  # Insufficient disk space
ERR_DB_004 = "ERR-DB-004"  # Database file corrupted
ERR_DB_005 = "ERR-DB-005"  # sqlite-vec extension not loaded
ERR_DB_006 = "ERR-DB-006"  # SQLite version too old
ERR_DB_007 = "ERR-DB-007"  # Write conflict, retry suggested
ERR_DB_008 = "ERR-DB-008"  # FTS5 index out of sync
ERR_DB_009 = "ERR-DB-009"  # WAL checkpoint failed

ERR_VAL_001 = "ERR-VAL-001"  # Required parameter is empty
ERR_VAL_002 = "ERR-VAL-002"  # Confidence must be in range [0.0, 1.0]
ERR_VAL_003 = "ERR-VAL-003"  # Limit must be in range [1, 50]
ERR_VAL_004 = "ERR-VAL-004"  # Invalid UUID format
ERR_VAL_005 = "ERR-VAL-005"  # Entity name exceeds maximum length
ERR_VAL_006 = "ERR-VAL-006"  # Entity type is not in predefined taxonomy
ERR_VAL_009 = "ERR-VAL-009"  # Duplicate entity name
ERR_VAL_010 = "ERR-VAL-010"  # Tags must be a list of strings
ERR_VAL_011 = "ERR-VAL-011"  # Content exceeds max length 2000

ERR_NF_001 = "ERR-NF-001"  # Memory not found
ERR_NF_002 = "ERR-NF-002"  # Entity not found

# 记忆状态枚举
STATE_HOT = "HOT"
STATE_WARM = "WARM"
STATE_COLD = "COLD"
STATE_EXPIRED = "EXPIRED"
STATE_MERGED = "MERGED"

# 记忆类型枚举
TYPE_SEMANTIC = "semantic"
TYPE_EPISODIC = "episodic"
TYPE_PROCEDURAL = "procedural"
TYPE_VISUAL = "visual"
TYPE_AUDIO = "audio"
TYPE_CODE = "code"

# 默认 TTL（天）
DEFAULT_TTL = {
    TYPE_SEMANTIC: 90,
    TYPE_EPISODIC: 30,
    TYPE_PROCEDURAL: 365,
    TYPE_VISUAL: 180,
    TYPE_AUDIO: 90,
    TYPE_CODE: 365,
}

# 实体类型枚举
ENTITY_TYPES = {
    "person", "organization", "project", "concept",
    "document", "location", "event", "custom"
}


def _generate_uuid7() -> str:
    """生成 UUIDv7 格式的 ID（时间有序）"""
    return str(uuid.uuid7())


def _now_iso() -> str:
    """当前时间 ISO 格式"""
    return datetime.now(timezone.utc).isoformat()


class MemoryForgeError(Exception):
    """evleven 基础异常类"""
    def __init__(self, code: str, message: str, http_status: int = 400):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"{code}: {message}")


class MemoryForgeDB:
    """
    evleven 数据持久化核心
    所有记忆的 CRUD 操作、向量索引管理、全文搜索、审计日志、扫描计数器
    """

    def __init__(self, db_path: str, embedding_dim: int = 384):
        """
        初始化连接，创建 Schema。

        Args:
            db_path: 数据库文件路径（父目录需存在）
            embedding_dim: 向量维度，384 或 768

        Raises:
            MemoryForgeError: 路径不可写 / sqlite-vec 缺失 / SQLite 版本过低
        """
        self.db_path = db_path
        self.embedding_dim = embedding_dim
        self._state = "UNINITIALIZED"
        self._embedding_model = None
        self._vec_loaded = False

        # 确保父目录存在
        parent_dir = os.path.dirname(os.path.abspath(db_path))
        if parent_dir and not os.path.exists(parent_dir):
            try:
                os.makedirs(parent_dir, exist_ok=True)
            except OSError as e:
                raise MemoryForgeError(ERR_DB_001, f"Cannot create db directory: {e}")

        # 检查目录可写
        if parent_dir and not os.access(parent_dir, os.W_OK):
            raise MemoryForgeError(ERR_DB_001, f"Database path not writable: {parent_dir}")

        self._state = "INITIALIZING"

        # 建立连接
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row

        # 检查 SQLite 版本
        version = sqlite3.sqlite_version_info
        if version < (3, 40, 0):
            raise MemoryForgeError(
                ERR_DB_006,
                f"SQLite version too old: {sqlite3.sqlite_version}, need >= 3.40.0"
            )

        # WAL 模式 + busy timeout
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.execute("PRAGMA foreign_keys=ON")

        # 尝试加载 sqlite-vec 扩展
        try:
            self.db.enable_load_extension(True)
            self.db.load_extension("sqlite_vec")
            self._vec_loaded = True
            logger.info("sqlite-vec extension loaded successfully")
        except (sqlite3.OperationalError, AttributeError) as e:
            logger.warning(f"sqlite-vec not available: {e}, vector search will be limited")
            self._vec_loaded = False

        # 创建 Schema
        self._create_schema()

        # 尝试加载 embedding model（延迟加载，失败不阻塞）
        self._embedding_model = None
        try:
            self._load_embedding_model()
        except Exception as e:
            logger.warning(f"Embedding model not loaded: {e}, vector features disabled")

        self._state = "READY"
        logger.info(f"MemoryForgeDB initialized, db={db_path}, vec={self._vec_loaded}")

    def _load_embedding_model(self):
        """加载 sentence-transformers 嵌入模型"""
        try:
            from sentence_transformers import SentenceTransformer
            model_name = "all-MiniLM-L6-v2" if self.embedding_dim == 384 else "all-mpnet-base-v2"
            self._embedding_model = SentenceTransformer(model_name)
            logger.info(f"Embedding model loaded: {model_name} ({self.embedding_dim}d)")
        except ImportError:
            logger.warning("sentence-transformers not installed, vector embedding disabled")
            self._embedding_model = None

    def _create_schema(self):
        """创建所有表、索引、触发器"""
        cur = self.db.cursor()

        # 1. memories 核心表
        cur.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                entity_id TEXT NOT NULL,
                type TEXT NOT NULL CHECK(type IN ('semantic','episodic','procedural','visual','audio','code')),
                content TEXT NOT NULL,
                category TEXT,
                confidence REAL DEFAULT 0.5 CHECK(confidence >= 0 AND confidence <= 1),
                source TEXT DEFAULT 'user_input',
                tags_json TEXT DEFAULT '[]',
                state TEXT NOT NULL DEFAULT 'HOT' CHECK(state IN ('HOT','WARM','COLD','EXPIRED','MERGED')),
                ttl_days INTEGER DEFAULT 90 CHECK(ttl_days >= 1 AND ttl_days <= 730),
                times_recalled INTEGER DEFAULT 0,
                merged_from TEXT,
                metadata TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_recalled_at TEXT
            )
        """)

        # 2. visual_memory_fields 图像扩展字段
        cur.execute("""
            CREATE TABLE IF NOT EXISTS visual_memory_fields (
                memory_id TEXT PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
                image_path TEXT,
                image_sha256 TEXT,
                image_width INTEGER,
                image_height INTEGER,
                image_format TEXT,
                image_size_bytes INTEGER,
                dominant_colors TEXT DEFAULT '[]',
                ocr_text TEXT,
                clip_embedding BLOB,
                created_at TEXT NOT NULL
            )
        """)

        # 3. audio_memory_fields 音频扩展字段
        cur.execute("""
            CREATE TABLE IF NOT EXISTS audio_memory_fields (
                memory_id TEXT PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
                audio_path TEXT,
                audio_sha256 TEXT,
                audio_format TEXT,
                duration_seconds REAL,
                sample_rate INTEGER,
                language TEXT,
                transcript TEXT,
                transcript_segments TEXT DEFAULT '[]',
                confidence REAL DEFAULT 0.0,
                created_at TEXT NOT NULL
            )
        """)

        # 4. code_memory_fields 代码扩展字段
        cur.execute("""
            CREATE TABLE IF NOT EXISTS code_memory_fields (
                memory_id TEXT PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
                language TEXT NOT NULL,
                ast_json TEXT,
                structure_vector BLOB,
                function_count INTEGER DEFAULT 0,
                class_count INTEGER DEFAULT 0,
                import_count INTEGER DEFAULT 0,
                line_count INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)

        # 5. entities 实体表
        cur.execute("""
            CREATE TABLE IF NOT EXISTS entities (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                entity_type TEXT NOT NULL CHECK(entity_type IN ('person','organization','project','concept','document','location','event','custom')),
                description TEXT,
                parent_id TEXT,
                metadata TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # 6. entity_types 实体类型表（预定义）
        cur.execute("""
            CREATE TABLE IF NOT EXISTS entity_types (
                type_name TEXT PRIMARY KEY,
                description TEXT,
                icon TEXT,
                created_at TEXT NOT NULL
            )
        """)

        # 7. entity_hierarchy 实体层级关系
        cur.execute("""
            CREATE TABLE IF NOT EXISTS entity_hierarchy (
                id TEXT PRIMARY KEY,
                source_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                target_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                link_type TEXT NOT NULL,
                weight REAL DEFAULT 1.0 CHECK(weight >= 0 AND weight <= 1),
                metadata TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            )
        """)

        # 8. entity_memory_links 实体-记忆关联
        cur.execute("""
            CREATE TABLE IF NOT EXISTS entity_memory_links (
                id TEXT PRIMARY KEY,
                entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                link_type TEXT DEFAULT 'owns',
                created_at TEXT NOT NULL,
                UNIQUE(entity_id, memory_id, link_type)
            )
        """)

        # 9. audit_trail 审计日志
        cur.execute("""
            CREATE TABLE IF NOT EXISTS audit_trail (
                id TEXT PRIMARY KEY,
                operation_type TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT,
                entity_id TEXT,
                agent_id TEXT,
                old_value TEXT,
                new_value TEXT,
                ip_address TEXT,
                timestamp TEXT NOT NULL
            )
        """)

        # 10. review_queue 审查队列
        cur.execute("""
            CREATE TABLE IF NOT EXISTS review_queue (
                id TEXT PRIMARY KEY,
                memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                entity_id TEXT NOT NULL,
                priority TEXT DEFAULT 'normal' CHECK(priority IN ('urgent','high','normal','low')),
                reason TEXT,
                status TEXT DEFAULT 'pending' CHECK(status IN ('pending','reviewing','approved','rejected','deferred')),
                reviewer_id TEXT,
                review_notes TEXT,
                reschedule_date TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # 11. scan_counter 扫描计数器
        cur.execute("""
            CREATE TABLE IF NOT EXISTS scan_counter (
                entity_id TEXT PRIMARY KEY,
                write_count INTEGER DEFAULT 0,
                last_l1_scan TEXT,
                last_l2_scan TEXT,
                last_l3_scan TEXT,
                last_l4_scan TEXT,
                last_l5_scan TEXT,
                total_merged INTEGER DEFAULT 0,
                total_concepts INTEGER DEFAULT 0,
                total_procedures INTEGER DEFAULT 0
            )
        """)

        # 12. concept_nodes 概念节点
        cur.execute("""
            CREATE TABLE IF NOT EXISTS concept_nodes (
                id TEXT PRIMARY KEY,
                entity_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT,
                cluster_size INTEGER DEFAULT 0,
                centroid_embedding BLOB,
                source_memory_ids TEXT DEFAULT '[]',
                confidence REAL DEFAULT 0.5,
                state TEXT DEFAULT 'active' CHECK(state IN ('active','stale','merged')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # 13. procedural_memories 程序记忆
        cur.execute("""
            CREATE TABLE IF NOT EXISTS procedural_memories (
                id TEXT PRIMARY KEY,
                entity_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                pattern_steps TEXT DEFAULT '[]',
                supporting_episodes INTEGER DEFAULT 0,
                source_memory_ids TEXT DEFAULT '[]',
                confidence REAL DEFAULT 0.5,
                state TEXT DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # 14. audio_transcripts 音频转录
        cur.execute("""
            CREATE TABLE IF NOT EXISTS audio_transcripts (
                id TEXT PRIMARY KEY,
                memory_id TEXT REFERENCES memories(id) ON DELETE CASCADE,
                text TEXT NOT NULL,
                segments TEXT DEFAULT '[]',
                language TEXT,
                confidence REAL DEFAULT 0.0,
                created_at TEXT NOT NULL
            )
        """)

        # 15. code_asts 代码 AST
        cur.execute("""
            CREATE TABLE IF NOT EXISTS code_asts (
                id TEXT PRIMARY KEY,
                memory_id TEXT REFERENCES memories(id) ON DELETE CASCADE,
                language TEXT NOT NULL,
                ast_json TEXT,
                structure_vector BLOB,
                created_at TEXT NOT NULL
            )
        """)

        # 16. patterns 模式表
        cur.execute("""
            CREATE TABLE IF NOT EXISTS patterns (
                id TEXT PRIMARY KEY,
                entity_id TEXT NOT NULL,
                pattern_type TEXT NOT NULL,
                pattern_data TEXT NOT NULL,
                frequency INTEGER DEFAULT 1,
                last_seen TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        # 向量虚拟表（如果 sqlite-vec 可用）
        if self._vec_loaded:
            try:
                # 文本向量表
                cur.execute(f"""
                    CREATE VIRTUAL TABLE IF NOT EXISTS vec_memories USING vec0(
                        id TEXT PRIMARY KEY,
                        embedding float[{self.embedding_dim}]
                    )
                """)
                # 图像向量表（512 维 CLIP）
                cur.execute("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS vec_images USING vec0(
                        id TEXT PRIMARY KEY,
                        embedding float[512]
                    )
                """)
                logger.info("Vector virtual tables created")
            except sqlite3.OperationalError as e:
                logger.warning(f"Failed to create vector tables: {e}")
                self._vec_loaded = False

        # FTS5 全文搜索虚拟表
        try:
            cur.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS fts_memories USING fts5(
                    content,
                    content='memories',
                    content_rowid='rowid',
                    tokenize='unicode61'
                )
            """)
            logger.info("FTS5 virtual table created")
        except sqlite3.OperationalError as e:
            logger.warning(f"FTS5 not available: {e}")

        # FTS5 触发器
        try:
            cur.executescript("""
                CREATE TRIGGER IF NOT EXISTS fts_memories_after_insert AFTER INSERT ON memories BEGIN
                    INSERT INTO fts_memories(rowid, content) VALUES (new.rowid, new.content);
                END;
                CREATE TRIGGER IF NOT EXISTS fts_memories_after_update AFTER UPDATE ON memories BEGIN
                    INSERT INTO fts_memories(fts_memories, rowid, content) VALUES ('delete', old.rowid, old.content);
                    INSERT INTO fts_memories(rowid, content) VALUES (new.rowid, new.content);
                END;
                CREATE TRIGGER IF NOT EXISTS fts_memories_after_delete AFTER DELETE ON memories BEGIN
                    INSERT INTO fts_memories(fts_memories, rowid, content) VALUES ('delete', old.rowid, old.content);
                END;
            """)
            logger.info("FTS5 triggers created")
        except sqlite3.OperationalError as e:
            logger.warning(f"Failed to create FTS5 triggers: {e}")

        # 索引
        indexes = [
            "CREATE INDEX IF NOT EXISTS idx_memories_entity_state ON memories(entity_id, state)",
            "CREATE INDEX IF NOT EXISTS idx_memories_entity_type ON memories(entity_id, type)",
            "CREATE INDEX IF NOT EXISTS idx_memories_created ON memories(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_memories_updated ON memories(updated_at)",
            "CREATE INDEX IF NOT EXISTS idx_memories_dedup ON memories(entity_id, content) WHERE state != 'EXPIRED'",
            "CREATE INDEX IF NOT EXISTS idx_memories_confidence ON memories(confidence)",
            "CREATE INDEX IF NOT EXISTS idx_entities_name_type ON entities(name, entity_type)",
            "CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_trail(timestamp)",
            "CREATE INDEX IF NOT EXISTS idx_review_queue_entity ON review_queue(entity_id, status)",
            "CREATE INDEX IF NOT EXISTS idx_concept_nodes_entity ON concept_nodes(entity_id, state)",
            "CREATE INDEX IF NOT EXISTS idx_procedural_entity ON procedural_memories(entity_id, state)",
        ]
        for idx_sql in indexes:
            try:
                cur.execute(idx_sql)
            except sqlite3.OperationalError:
                pass

        self.db.commit()
        logger.info("Schema creation complete")

    def _get_embedding(self, text: str) -> Optional[bytes]:
        """获取文本的向量嵌入（bytes 格式）"""
        if not self._embedding_model:
            return None
        try:
            import numpy as np
            vec = self._embedding_model.encode(text, normalize_embeddings=True)
            return vec.astype(np.float32).tobytes()
        except Exception as e:
            logger.warning(f"Embedding failed: {e}")
            return None

    def _audit_log(self, operation_type: str, target_type: str, target_id: str = None,
                   entity_id: str = None, agent_id: str = None,
                   old_value: dict = None, new_value: dict = None):
        """写入审计日志"""
        try:
            cur = self.db.cursor()
            cur.execute("""
                INSERT INTO audit_trail (id, operation_type, target_type, target_id, entity_id, agent_id, old_value, new_value, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                _generate_uuid7(),
                operation_type,
                target_type,
                target_id,
                entity_id,
                agent_id,
                json.dumps(old_value, ensure_ascii=False) if old_value else None,
                json.dumps(new_value, ensure_ascii=False) if new_value else None,
                _now_iso(),
            ))
        except Exception as e:
            logger.warning(f"Audit log failed: {e}")

    # ==================== 公开方法 ====================

    def remember_fact(self, content: str, entity_id: str, confidence: float = 0.5,
                      tags: List[str] = None, source: str = "user_input") -> Dict[str, Any]:
        """
        创建或更新文本语义记忆。

        Args:
            content: 记忆内容（1-2000 字符）
            entity_id: 实体 ID
            confidence: 置信度 [0, 1]
            tags: 标签列表
            source: 来源

        Returns:
            {status, memory_id, content_preview, state, confidence, created_at}
        """
        # 参数验证
        if not content or not content.strip():
            raise MemoryForgeError(ERR_VAL_001, "Content is empty or whitespace")
        if len(content) > 2000:
            raise MemoryForgeError(ERR_VAL_011, f"Content exceeds max length 2000: {len(content)}")
        if not entity_id or not entity_id.strip():
            raise MemoryForgeError(ERR_VAL_001, "entity_id is required")
        if confidence < 0.0 or confidence > 1.0:
            raise MemoryForgeError(ERR_VAL_002, f"Confidence must be in [0.0, 1.0]: {confidence}")
        if tags is None:
            tags = []
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise MemoryForgeError(ERR_VAL_010, "Tags must be a list of strings")
        if any(len(t) > 50 for t in tags):
            raise MemoryForgeError(ERR_VAL_010, "Each tag must be <= 50 chars")

        content = content.strip()
        tags_json = json.dumps(tags, ensure_ascii=False)

        # 查重
        cur = self.db.cursor()
        cur.execute("""
            SELECT id, confidence FROM memories
            WHERE entity_id = ? AND content = ? AND state != 'EXPIRED'
            LIMIT 1
        """, (entity_id, content))
        row = cur.fetchone()

        if row:
            # 更新已有记忆的置信度（取较高值）
            new_conf = max(row["confidence"], confidence)
            cur.execute("""
                UPDATE memories SET confidence = ?, updated_at = ?
                WHERE id = ?
            """, (new_conf, _now_iso(), row["id"]))
            self.db.commit()
            self._audit_log("update", "memory", target_id=row["id"], entity_id=entity_id,
                          agent_id=source, new_value={"confidence": new_conf})
            return {
                "status": "updated",
                "memory_id": row["id"],
                "content_preview": content[:100],
                "state": STATE_HOT,
                "confidence": new_conf,
                "updated_at": _now_iso(),
            }

        # 生成新记忆
        memory_id = _generate_uuid7()
        now = _now_iso()

        # 根据置信度决定初始状态和 TTL
        ttl_days = DEFAULT_TTL[TYPE_SEMANTIC]
        if confidence < 0.3:
            ttl_days = ttl_days // 2  # 低置信度 TTL 折半

        if confidence < 0.1:
            initial_state = STATE_COLD
        elif confidence < 0.3:
            initial_state = STATE_WARM
        else:
            initial_state = STATE_HOT

        # 事务写入
        try:
            cur.execute("BEGIN IMMEDIATE")

            cur.execute("""
                INSERT INTO memories (
                    id, entity_id, type, content, category, confidence, source,
                    tags_json, state, ttl_days, times_recalled, metadata,
                    created_at, updated_at, last_recalled_at
                ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, 0, '{}', ?, ?, NULL)
            """, (
                memory_id, entity_id, TYPE_SEMANTIC, content, confidence,
                source, tags_json, initial_state, ttl_days, now, now,
            ))

            # 向量嵌入
            embedding_bytes = self._get_embedding(content)
            if embedding_bytes and self._vec_loaded:
                try:
                    cur.execute("""
                        INSERT INTO vec_memories (id, embedding) VALUES (?, ?)
                    """, (memory_id, embedding_bytes))
                except sqlite3.OperationalError as e:
                    logger.warning(f"Vector insert failed: {e}")

            # 审计日志
            cur.execute("""
                INSERT INTO audit_trail (id, operation_type, target_type, target_id, entity_id, agent_id, new_value, timestamp)
                VALUES (?, 'create', 'memory', ?, ?, ?, ?, ?)
            """, (
                _generate_uuid7(), memory_id, entity_id, source,
                json.dumps({"content_preview": content[:100], "confidence": confidence}, ensure_ascii=False),
                now,
            ))

            # 更新扫描计数器
            cur.execute("""
                INSERT INTO scan_counter (entity_id, write_count) VALUES (?, 1)
                ON CONFLICT(entity_id) DO UPDATE SET write_count = write_count + 1
            """, (entity_id,))

            cur.execute("SELECT write_count FROM scan_counter WHERE entity_id = ?", (entity_id,))
            write_count = cur.fetchone()["write_count"]

            self.db.commit()

            # 触发学习管道（达到阈值时）
            if write_count >= 100:
                try:
                    self.trigger_learning_pipeline(entity_id)
                    # 重置计数器
                    cur.execute("""
                        UPDATE scan_counter SET write_count = 0 WHERE entity_id = ?
                    """, (entity_id,))
                    self.db.commit()
                except Exception as e:
                    logger.warning(f"Learning pipeline trigger failed: {e}")

            logger.info(f"Memory created: id={memory_id[:8]}..., entity={entity_id[:20]}..., confidence={confidence}")

            return {
                "status": "created",
                "memory_id": memory_id,
                "content_preview": content[:100],
                "state": initial_state,
                "confidence": confidence,
                "created_at": now,
            }

        except sqlite3.OperationalError as e:
            self.db.rollback()
            if "database is locked" in str(e):
                raise MemoryForgeError(ERR_DB_007, "Write conflict, retry suggested", 409)
            if "disk full" in str(e):
                raise MemoryForgeError(ERR_DB_003, "Insufficient disk space", 507)
            raise

    def recall_semantic(self, entity_id: str, limit: int = 10,
                        min_confidence: float = 0.0) -> List[Dict[str, Any]]:
        """
        检索活跃语义记忆，执行 L1/L2 扫描。

        Args:
            entity_id: 实体 ID
            limit: 返回数量 [1, 50]
            min_confidence: 最小置信度

        Returns:
            记忆列表（不含 embedding）
        """
        if limit < 1 or limit > 50:
            raise MemoryForgeError(ERR_VAL_003, f"Limit must be in [1, 50]: {limit}")

        now = _now_iso()

        # L1 TTL 扫描：过期的标记为 EXPIRED
        try:
            cur = self.db.cursor()
            cur.execute("""
                UPDATE memories SET state = 'EXPIRED', updated_at = ?
                WHERE entity_id = ? AND state IN ('HOT', 'WARM', 'COLD')
                  AND julianday('now') - julianday(created_at) > ttl_days
            """, (now, entity_id))
            expired_count = cur.rowcount
            if expired_count > 0:
                logger.debug(f"L1 scan: expired {expired_count} memories for entity {entity_id}")
        except Exception as e:
            logger.warning(f"L1 scan failed: {e}")

        # L2 访问衰减扫描：长时间未访问的降级
        try:
            cur.execute("""
                UPDATE memories SET state = 'WARM', updated_at = ?
                WHERE entity_id = ? AND state = 'HOT'
                  AND last_recalled_at IS NOT NULL
                  AND julianday('now') - julianday(last_recalled_at) > 7
                  AND times_recalled < 3
            """, (now, entity_id))
            warm_count = cur.rowcount
            if warm_count > 0:
                logger.debug(f"L2 scan: moved {warm_count} to WARM for entity {entity_id}")
        except Exception as e:
            logger.warning(f"L2 scan failed: {e}")

        # 查询活跃语义记忆
        cur.execute("""
            SELECT id, content, type, state, confidence, tags_json,
                   created_at, updated_at, last_recalled_at, times_recalled
            FROM memories
            WHERE entity_id = ? AND state = 'HOT' AND type = 'semantic'
              AND confidence >= ?
            ORDER BY updated_at DESC
            LIMIT ?
        """, (entity_id, min_confidence, limit))

        rows = cur.fetchall()
        result = []
        for row in rows:
            # 更新访问计数
            cur.execute("""
                UPDATE memories SET times_recalled = times_recalled + 1,
                                    last_recalled_at = ?
                WHERE id = ?
            """, (now, row["id"]))
            result.append({
                "id": row["id"],
                "content": row["content"],
                "type": row["type"],
                "state": row["state"],
                "confidence": row["confidence"],
                "tags": json.loads(row["tags_json"]) if row["tags_json"] else [],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "last_recalled_at": row["last_recalled_at"],
                "times_recalled": row["times_recalled"] + 1,
            })

        self.db.commit()
        return result

    def forget(self, memory_id: str, permanent: bool = False,
               reason: str = "user_request") -> Dict[str, Any]:
        """
        删除记忆（软删除或硬删除）。

        Args:
            memory_id: 记忆 ID
            permanent: 是否永久删除
            reason: 删除原因

        Returns:
            {memory_id, old_state, new_state, reason}
        """
        if not memory_id:
            raise MemoryForgeError(ERR_VAL_004, "memory_id is required")

        cur = self.db.cursor()
        cur.execute("SELECT id, state FROM memories WHERE id = ?", (memory_id,))
        row = cur.fetchone()

        if not row:
            raise MemoryForgeError(ERR_NF_001, f"Memory not found: {memory_id}", 404)

        old_state = row["state"]

        if not permanent:
            # 软删除：标记为 EXPIRED，删除向量
            cur.execute("""
                UPDATE memories SET state = 'EXPIRED', updated_at = ?
                WHERE id = ?
            """, (_now_iso(), memory_id))
            new_state = STATE_EXPIRED

            if self._vec_loaded:
                try:
                    cur.execute("DELETE FROM vec_memories WHERE id = ?", (memory_id,))
                except sqlite3.OperationalError:
                    pass
        else:
            # 硬删除：从所有表中删除
            cur.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            cur.execute("DELETE FROM entity_memory_links WHERE memory_id = ?", (memory_id,))
            if self._vec_loaded:
                try:
                    cur.execute("DELETE FROM vec_memories WHERE id = ?", (memory_id,))
                except sqlite3.OperationalError:
                    pass
            new_state = "DELETED"

        self._audit_log("delete" if permanent else "expire", "memory",
                      target_id=memory_id, old_value={"state": old_state},
                      new_value={"state": new_state, "reason": reason})

        self.db.commit()
        logger.info(f"Memory forgotten: id={memory_id[:8]}..., permanent={permanent}")

        return {
            "memory_id": memory_id,
            "old_state": old_state,
            "new_state": new_state,
            "reason": reason,
        }

    def search_memory(self, query: str, entity_id: str = None, top_k: int = 10,
                      tag_filter: List[str] = None,
                      importance_range: Tuple[float, float] = None) -> List[Dict[str, Any]]:
        """
        混合检索（向量 + FTS5）。

        Args:
            query: 搜索查询
            entity_id: 可选实体过滤
            top_k: 返回数量
            tag_filter: 标签过滤（AND 逻辑）
            importance_range: (min, max) 置信度范围

        Returns:
            [{id, content, score, state, type}]
        """
        if not query or not query.strip():
            raise MemoryForgeError(ERR_VAL_001, "Query is empty")

        results = {}

        # 1. 向量搜索
        if self._vec_loaded and self._embedding_model:
            try:
                query_vec = self._get_embedding(query)
                if query_vec:
                    cur = self.db.cursor()
                    cur.execute(f"""
                        SELECT v.id, v.distance
                        FROM vec_memories v
                        JOIN memories m ON m.id = v.id
                        WHERE m.state != 'EXPIRED'
                        ORDER BY v.distance
                        LIMIT ?
                    """, (top_k * 2,))
                    for row in cur.fetchall():
                        mid = row["id"]
                        # distance 越小越相似，转换为 score 越大越好
                        cosine_sim = 1.0 - row["distance"]
                        if mid not in results:
                            results[mid] = {"cosine": cosine_sim, "bm25": 0.0}
                        else:
                            results[mid]["cosine"] = cosine_sim
            except Exception as e:
                logger.warning(f"Vector search failed: {e}")

        # 2. FTS5 全文搜索
        try:
            cur = self.db.cursor()
            cur.execute("""
                SELECT f.rowid, f.rank, m.id
                FROM fts_memories f
                JOIN memories m ON m.rowid = f.rowid
                WHERE fts_memories MATCH ?
                  AND m.state != 'EXPIRED'
                ORDER BY rank
                LIMIT ?
            """, (query, top_k * 2))
            for row in cur.fetchall():
                mid = row["id"]
                # bm25 rank 越小越好，归一化
                bm25_score = 1.0 / (1.0 + row["rank"]) if row["rank"] >= 0 else 0.0
                if mid not in results:
                    results[mid] = {"cosine": 0.0, "bm25": bm25_score}
                else:
                    results[mid]["bm25"] = bm25_score
        except Exception as e:
            logger.warning(f"FTS5 search failed: {e}")

        # 如果两种搜索都没结果，退化为 LIKE 搜索
        if not results:
            try:
                cur = self.db.cursor()
                like_query = f"%{query}%"
                sql = """
                    SELECT id, content, state, type, confidence, tags_json
                    FROM memories
                    WHERE content LIKE ? AND state != 'EXPIRED'
                """
                params = [like_query]
                if entity_id:
                    sql += " AND entity_id = ?"
                    params.append(entity_id)
                sql += " ORDER BY updated_at DESC LIMIT ?"
                params.append(top_k)
                cur.execute(sql, params)
                for row in cur.fetchall():
                    mid = row["id"]
                    results[mid] = {"cosine": 0.5, "bm25": 0.5}
            except Exception as e:
                logger.warning(f"Fallback search failed: {e}")

        # 3. 融合分数：0.6 * cosine + 0.4 * bm25
        scored = []
        for mid, scores in results.items():
            final_score = 0.6 * scores["cosine"] + 0.4 * scores["bm25"]
            scored.append((mid, final_score))

        # 排序
        scored.sort(key=lambda x: x[1], reverse=True)

        # 4. 过滤和获取详情
        final_results = []
        for mid, score in scored[:top_k]:
            try:
                cur = self.db.cursor()
                cur.execute("""
                    SELECT id, content, state, type, confidence, tags_json, entity_id
                    FROM memories WHERE id = ?
                """, (mid,))
                row = cur.fetchone()
                if not row:
                    continue

                # 实体过滤
                if entity_id and row["entity_id"] != entity_id:
                    continue

                # 标签过滤
                if tag_filter:
                    tags = json.loads(row["tags_json"]) if row["tags_json"] else []
                    if not all(t in tags for t in tag_filter):
                        continue

                # 置信度范围
                if importance_range:
                    min_c, max_c = importance_range
                    if row["confidence"] < min_c or row["confidence"] > max_c:
                        continue

                final_results.append({
                    "id": row["id"],
                    "content": row["content"],
                    "score": round(score, 4),
                    "state": row["state"],
                    "type": row["type"],
                    "confidence": row["confidence"],
                    "tags": json.loads(row["tags_json"]) if row["tags_json"] else [],
                })
            except Exception as e:
                logger.warning(f"Result detail fetch failed: {e}")

        return final_results

    def create_entity(self, name: str, entity_type: str,
                      description: str = None, parent_entity: str = None) -> Dict[str, Any]:
        """
        创建实体。

        Args:
            name: 实体名称（1-255 字符）
            entity_type: 实体类型
            description: 描述
            parent_entity: 父实体 ID

        Returns:
            {entity_id, name, type, created_at}
        """
        if not name or not name.strip():
            raise MemoryForgeError(ERR_VAL_001, "Entity name is required")
        if len(name) > 255:
            raise MemoryForgeError(ERR_VAL_005, f"Entity name exceeds 255 chars: {len(name)}")
        if entity_type not in ENTITY_TYPES:
            raise MemoryForgeError(
                ERR_VAL_006,
                f"Invalid entity type: {entity_type}. Must be one of {sorted(ENTITY_TYPES)}"
            )

        name = name.strip()
        entity_id = _generate_uuid7()
        now = _now_iso()

        cur = self.db.cursor()

        # 检查重名（同类型下）
        cur.execute("""
            SELECT id FROM entities WHERE name = ? AND entity_type = ? LIMIT 1
        """, (name, entity_type))
        if cur.fetchone():
            raise MemoryForgeError(ERR_VAL_009, f"Duplicate entity name: {name}", 409)

        cur.execute("""
            INSERT INTO entities (id, name, entity_type, description, parent_id, metadata, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, '{}', ?, ?)
        """, (entity_id, name, entity_type, description, parent_entity, now, now))

        # 初始化扫描计数器
        cur.execute("""
            INSERT OR IGNORE INTO scan_counter (entity_id, write_count) VALUES (?, 0)
        """, (entity_id,))

        self._audit_log("create", "entity", target_id=entity_id,
                      new_value={"name": name, "type": entity_type})

        self.db.commit()
        logger.info(f"Entity created: id={entity_id[:8]}..., name={name}, type={entity_type}")

        return {
            "entity_id": entity_id,
            "name": name,
            "type": entity_type,
            "description": description,
            "created_at": now,
        }

    def link_entity(self, source: str, target: str, link_type: str,
                    weight: float = 1.0) -> Dict[str, Any]:
        """
        创建实体间链接。

        Args:
            source: 源实体 ID
            target: 目标实体 ID
            link_type: 链接类型
            weight: 权重 [0, 1]

        Returns:
            {link_id, source, target, link_type, weight}
        """
        cur = self.db.cursor()

        # 检查实体存在
        cur.execute("SELECT id FROM entities WHERE id = ?", (source,))
        if not cur.fetchone():
            raise MemoryForgeError(ERR_NF_002, f"Source entity not found: {source}", 404)
        cur.execute("SELECT id FROM entities WHERE id = ?", (target,))
        if not cur.fetchone():
            raise MemoryForgeError(ERR_NF_002, f"Target entity not found: {target}", 404)

        link_id = _generate_uuid7()
        now = _now_iso()

        cur.execute("""
            INSERT INTO entity_hierarchy (id, source_id, target_id, link_type, weight, metadata, created_at)
            VALUES (?, ?, ?, ?, ?, '{}', ?)
        """, (link_id, source, target, link_type, weight, now))

        self.db.commit()
        return {
            "link_id": link_id,
            "source": source,
            "target": target,
            "link_type": link_type,
            "weight": weight,
            "created_at": now,
        }

    def get_memory(self, memory_id: str) -> Dict[str, Any]:
        """读取单条记忆"""
        if not memory_id:
            raise MemoryForgeError(ERR_VAL_004, "memory_id is required")

        cur = self.db.cursor()
        cur.execute("""
            SELECT id, entity_id, type, content, category, confidence, source,
                   tags_json, state, ttl_days, times_recalled, merged_from,
                   metadata, created_at, updated_at, last_recalled_at
            FROM memories WHERE id = ?
        """, (memory_id,))
        row = cur.fetchone()

        if not row:
            raise MemoryForgeError(ERR_NF_001, f"Memory not found: {memory_id}", 404)

        # 更新访问计数
        now = _now_iso()
        cur.execute("""
            UPDATE memories SET times_recalled = times_recalled + 1,
                                last_recalled_at = ?
            WHERE id = ?
        """, (now, memory_id))
        self.db.commit()

        return {
            "id": row["id"],
            "entity_id": row["entity_id"],
            "type": row["type"],
            "content": row["content"],
            "category": row["category"],
            "confidence": row["confidence"],
            "source": row["source"],
            "tags": json.loads(row["tags_json"]) if row["tags_json"] else [],
            "state": row["state"],
            "ttl_days": row["ttl_days"],
            "times_recalled": row["times_recalled"] + 1,
            "merged_from": row["merged_from"],
            "metadata": json.loads(row["metadata"]) if row["metadata"] else {},
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_recalled_at": now,
        }

    def update_memory(self, memory_id: str, content: str = None,
                      confidence: float = None, tags: List[str] = None) -> Dict[str, Any]:
        """更新记忆"""
        if not memory_id:
            raise MemoryForgeError(ERR_VAL_004, "memory_id is required")

        cur = self.db.cursor()
        cur.execute("SELECT * FROM memories WHERE id = ?", (memory_id,))
        row = cur.fetchone()

        if not row:
            raise MemoryForgeError(ERR_NF_001, f"Memory not found: {memory_id}", 404)

        updates = []
        params = []
        old_values = {}
        new_values = {}

        if content is not None:
            if not content.strip():
                raise MemoryForgeError(ERR_VAL_001, "Content cannot be empty")
            if len(content) > 2000:
                raise MemoryForgeError(ERR_VAL_011, f"Content exceeds 2000 chars: {len(content)}")
            updates.append("content = ?")
            params.append(content.strip())
            old_values["content"] = row["content"][:100]
            new_values["content"] = content.strip()[:100]

            # 更新向量
            if self._vec_loaded and self._embedding_model:
                new_vec = self._get_embedding(content.strip())
                if new_vec:
                    try:
                        cur.execute("""
                            INSERT INTO vec_memories (id, embedding) VALUES (?, ?)
                            ON CONFLICT(id) DO UPDATE SET embedding = excluded.embedding
                        """, (memory_id, new_vec))
                    except sqlite3.OperationalError:
                        pass

        if confidence is not None:
            if confidence < 0.0 or confidence > 1.0:
                raise MemoryForgeError(ERR_VAL_002, f"Confidence out of range: {confidence}")
            updates.append("confidence = ?")
            params.append(confidence)
            old_values["confidence"] = row["confidence"]
            new_values["confidence"] = confidence

        if tags is not None:
            if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
                raise MemoryForgeError(ERR_VAL_010, "Tags must be list of strings")
            tags_json = json.dumps(tags, ensure_ascii=False)
            updates.append("tags_json = ?")
            params.append(tags_json)
            old_values["tags"] = json.loads(row["tags_json"])
            new_values["tags"] = tags

        if not updates:
            return self.get_memory(memory_id)

        updates.append("updated_at = ?")
        params.append(_now_iso())
        params.append(memory_id)

        cur.execute(f"UPDATE memories SET {', '.join(updates)} WHERE id = ?", params)
        self._audit_log("update", "memory", target_id=memory_id,
                      old_value=old_values, new_value=new_values)
        self.db.commit()

        return self.get_memory(memory_id)

    def queue_add(self, memory_ids: List[str], priority: str = "normal") -> Dict[str, Any]:
        """添加记忆到审查队列"""
        if not memory_ids:
            raise MemoryForgeError(ERR_VAL_001, "memory_ids is required")
        if len(memory_ids) > 50:
            raise MemoryForgeError(ERR_VAL_003, f"Too many memory_ids: {len(memory_ids)}, max 50")
        if priority not in ("urgent", "high", "normal", "low"):
            raise MemoryForgeError(ERR_VAL_002, f"Invalid priority: {priority}")

        cur = self.db.cursor()
        now = _now_iso()
        queued = 0
        positions = []

        for mid in memory_ids:
            cur.execute("SELECT id, entity_id FROM memories WHERE id = ?", (mid,))
            row = cur.fetchone()
            if not row:
                raise MemoryForgeError(ERR_NF_001, f"Memory not found: {mid}", 404)

            # 检查是否已在队列中
            cur.execute("""
                SELECT id FROM review_queue WHERE memory_id = ? AND status = 'pending'
            """, (mid,))
            if cur.fetchone():
                continue

            qid = _generate_uuid7()
            cur.execute("""
                INSERT INTO review_queue (id, memory_id, entity_id, priority, reason, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'manual_add', 'pending', ?, ?)
            """, (qid, mid, row["entity_id"], priority, now, now))
            queued += 1
            positions.append(qid)

        self.db.commit()
        return {"queued_count": queued, "positions": positions}

    def queue_process(self, batch_size: int = 10, action: str = "review",
                      reschedule_date: str = None) -> Dict[str, Any]:
        """处理审查队列"""
        if batch_size < 1 or batch_size > 25:
            raise MemoryForgeError(ERR_VAL_003, f"batch_size must be 1-25: {batch_size}")
        if action not in ("review", "skip", "defer"):
            raise MemoryForgeError(ERR_VAL_002, f"Invalid action: {action}")
        if action == "defer" and not reschedule_date:
            raise MemoryForgeError(ERR_VAL_001, "reschedule_date is required for defer action")

        cur = self.db.cursor()
        now = _now_iso()

        cur.execute("""
            SELECT id, memory_id, entity_id, priority
            FROM review_queue
            WHERE status = 'pending'
            ORDER BY
                CASE priority
                    WHEN 'urgent' THEN 1
                    WHEN 'high' THEN 2
                    WHEN 'normal' THEN 3
                    WHEN 'low' THEN 4
                END, created_at
            LIMIT ?
        """, (batch_size,))
        items = cur.fetchall()

        processed = []
        for item in items:
            new_status = {
                "review": "approved",
                "skip": "rejected",
                "defer": "deferred",
            }[action]

            cur.execute("""
                UPDATE review_queue SET status = ?, updated_at = ?, reschedule_date = ?
                WHERE id = ?
            """, (new_status, now, reschedule_date if action == "defer" else None, item["id"]))

            # 如果批准，确保记忆状态为 HOT
            if action == "review":
                cur.execute("""
                    UPDATE memories SET state = 'HOT', updated_at = ? WHERE id = ?
                """, (now, item["memory_id"]))

            processed.append({
                "memory_id": item["memory_id"],
                "action": action,
                "review_quality": "auto",
            })

        self.db.commit()
        return {"processed": processed}

    def export_memories(self, entity_id: str = None,
                        format: str = "jsonl") -> str:
        """
        导出记忆。

        Args:
            entity_id: 可选实体过滤
            format: jsonl 或 sqlite

        Returns:
            导出内容（JSON Lines 字符串）
        """
        cur = self.db.cursor()

        sql = """
            SELECT id, entity_id, type, content, confidence, source,
                   tags_json, state, ttl_days, metadata, created_at, updated_at
            FROM memories WHERE state != 'EXPIRED'
        """
        params = []
        if entity_id:
            sql += " AND entity_id = ?"
            params.append(entity_id)
        sql += " ORDER BY created_at"

        cur.execute(sql, params)
        rows = cur.fetchall()

        if format == "jsonl":
            lines = []
            for row in rows:
                record = {
                    "id": row["id"],
                    "entity_id": row["entity_id"],
                    "type": row["type"],
                    "content": row["content"],
                    "confidence": row["confidence"],
                    "source": row["source"],
                    "tags": json.loads(row["tags_json"]) if row["tags_json"] else [],
                    "state": row["state"],
                    "ttl_days": row["ttl_days"],
                    "metadata": json.loads(row["metadata"]) if row["metadata"] else {},
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
                lines.append(json.dumps(record, ensure_ascii=False))
            return "\n".join(lines)

        raise ValueError(f"Unsupported format: {format}")

    def import_memories(self, data: str, format: str = "jsonl",
                        conflict: str = "skip", dry_run: bool = False) -> Dict[str, Any]:
        """
        导入记忆。

        Args:
            data: JSON Lines 数据
            format: 格式
            conflict: 冲突策略 skip/overwrite/merge
            dry_run: 试运行

        Returns:
            {total, imported, skipped, overwritten, merged, errors}
        """
        if not data or not data.strip():
            raise MemoryForgeError(ERR_VAL_001, "Import data is empty")

        result = {
            "total": 0,
            "imported": 0,
            "skipped": 0,
            "overwritten": 0,
            "merged": 0,
            "errors": [],
        }

        lines = data.strip().split("\n")
        result["total"] = len(lines)

        if dry_run:
            return result

        cur = self.db.cursor()
        now = _now_iso()

        for i, line in enumerate(lines):
            try:
                record = json.loads(line)
                content = record.get("content", "")
                entity_id = record.get("entity_id", "imported")
                confidence = record.get("confidence", 0.5)
                mem_type = record.get("type", "semantic")
                tags = record.get("tags", [])
                source = record.get("source", "import")

                if not content:
                    result["errors"].append(f"Line {i}: empty content")
                    continue

                # 检查是否已存在
                cur.execute("""
                    SELECT id, confidence FROM memories
                    WHERE entity_id = ? AND content = ? AND state != 'EXPIRED'
                    LIMIT 1
                """, (entity_id, content))
                existing = cur.fetchone()

                if existing:
                    if conflict == "skip":
                        result["skipped"] += 1
                        continue
                    elif conflict == "overwrite":
                        cur.execute("""
                            UPDATE memories SET confidence = ?, updated_at = ? WHERE id = ?
                        """, (confidence, now, existing["id"]))
                        result["overwritten"] += 1
                        continue
                    elif conflict == "merge":
                        new_conf = max(existing["confidence"], confidence)
                        cur.execute("""
                            UPDATE memories SET confidence = ?, updated_at = ? WHERE id = ?
                        """, (new_conf, now, existing["id"]))
                        result["merged"] += 1
                        continue

                # 新建
                memory_id = record.get("id") or _generate_uuid7()
                ttl_days = DEFAULT_TTL.get(mem_type, 90)
                tags_json = json.dumps(tags, ensure_ascii=False)

                cur.execute("""
                    INSERT INTO memories (
                        id, entity_id, type, content, confidence, source,
                        tags_json, state, ttl_days, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'HOT', ?, ?, ?)
                """, (
                    memory_id, entity_id, mem_type, content, confidence,
                    source, tags_json, ttl_days,
                    record.get("created_at", now), now,
                ))
                result["imported"] += 1

            except json.JSONDecodeError as e:
                result["errors"].append(f"Line {i}: JSON decode error: {e}")
            except Exception as e:
                result["errors"].append(f"Line {i}: {e}")

        self.db.commit()
        return result

    def get_stats(self, entity_id: str = None) -> Dict[str, Any]:
        """获取统计信息"""
        cur = self.db.cursor()

        sql = """
            SELECT
                COUNT(*) as total_count,
                SUM(CASE WHEN state = 'HOT' THEN 1 ELSE 0 END) as hot_count,
                SUM(CASE WHEN state = 'WARM' THEN 1 ELSE 0 END) as warm_count,
                SUM(CASE WHEN state = 'COLD' THEN 1 ELSE 0 END) as cold_count,
                SUM(CASE WHEN state = 'EXPIRED' THEN 1 ELSE 0 END) as expired_count,
                SUM(CASE WHEN state = 'MERGED' THEN 1 ELSE 0 END) as merged_count,
                AVG(confidence) as avg_confidence,
                SUM(CASE WHEN type = 'semantic' THEN 1 ELSE 0 END) as semantic_count,
                SUM(CASE WHEN type = 'episodic' THEN 1 ELSE 0 END) as episodic_count,
                SUM(CASE WHEN type = 'procedural' THEN 1 ELSE 0 END) as procedural_count,
                SUM(CASE WHEN type = 'visual' THEN 1 ELSE 0 END) as visual_count,
                SUM(CASE WHEN type = 'audio' THEN 1 ELSE 0 END) as audio_count,
                SUM(CASE WHEN type = 'code' THEN 1 ELSE 0 END) as code_count
            FROM memories
        """
        params = []
        if entity_id:
            sql += " WHERE entity_id = ?"
            params.append(entity_id)

        cur.execute(sql, params)
        row = cur.fetchone()

        # 队列深度
        q_sql = "SELECT COUNT(*) as queue_depth FROM review_queue WHERE status = 'pending'"
        q_params = []
        if entity_id:
            q_sql += " AND entity_id = ?"
            q_params.append(entity_id)
        cur.execute(q_sql, q_params)
        queue_depth = cur.fetchone()["queue_depth"]

        # 实体数
        cur.execute("SELECT COUNT(*) as entity_count FROM entities")
        entity_count = cur.fetchone()["entity_count"]

        # 记忆密度
        total = row["total_count"] or 0
        hot_warm = (row["hot_count"] or 0) + (row["warm_count"] or 0)
        memory_density = hot_warm / total if total > 0 else 0.0

        return {
            "total_count": row["total_count"] or 0,
            "hot_count": row["hot_count"] or 0,
            "warm_count": row["warm_count"] or 0,
            "cold_count": row["cold_count"] or 0,
            "expired_count": row["expired_count"] or 0,
            "merged_count": row["merged_count"] or 0,
            "avg_confidence": round(row["avg_confidence"] or 0, 3),
            "semantic_count": row["semantic_count"] or 0,
            "episodic_count": row["episodic_count"] or 0,
            "procedural_count": row["procedural_count"] or 0,
            "visual_count": row["visual_count"] or 0,
            "audio_count": row["audio_count"] or 0,
            "code_count": row["code_count"] or 0,
            "queue_depth": queue_depth,
            "entity_count": entity_count,
            "memory_density": round(memory_density, 3),
            "vector_search_enabled": self._vec_loaded,
            "embedding_model_loaded": self._embedding_model is not None,
        }

    def trigger_learning_pipeline(self, entity_id: str) -> Dict[str, Any]:
        """
        触发 L3→L4→L5 学习管道。
        实际调度逻辑在 scheduler.py，这里只做占位和日志记录。
        """
        logger.info(f"Learning pipeline triggered for entity: {entity_id}")
        return {
            "entity_id": entity_id,
            "status": "triggered",
            "message": "Learning pipeline triggered, scheduler will process",
        }

    def close(self):
        """关闭数据库连接"""
        if self.db:
            try:
                self.db.commit()
                self.db.close()
                logger.info("Database connection closed")
            except Exception:
                pass
        self._state = "CLOSED"

    @property
    def state(self):
        return self._state

    @property
    def embedding_model(self):
        return self._embedding_model

    @property
    def vec_loaded(self):
        return self._vec_loaded
