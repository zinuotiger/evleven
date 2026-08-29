"""
evleven - 遗忘调度器模块
L1-L5 五级扫描调度。
L1: TTL 过期扫描
L2: 访问衰减扫描
L3: 记忆整合（相似记忆合并）
L4: 概念抽取（聚类命名）
L5: 过程蒸馏（情景记忆提炼模式）
"""

import time
import json
import logging
import threading
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone

import numpy as np

logger = logging.getLogger("evleven.scheduler")

# 错误码
ERR_FGT_001 = "ERR-FGT-001"  # LLM unavailable for learning pipeline
ERR_FGT_002 = "ERR-FGT-002"  # Not enough memories for consolidation
ERR_FGT_003 = "ERR-FGT-003"  # Scan already in progress


class SchedulerError(Exception):
    """调度器异常"""
    def __init__(self, code: str, message: str, http_status: int = 400):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"{code}: {message}")


class ForgetScheduler:
    """
    遗忘调度器。

    五级扫描管道：
    - L1: TTL 过期扫描（简单，纯 SQL）
    - L2: 访问衰减扫描（简单，纯 SQL）
    - L3: 记忆整合（LLM 辅助，相似记忆合并）
    - L4: 概念抽取（LLM 辅助，聚类命名）
    - L5: 过程蒸馏（LLM 辅助，情景提炼模式）
    """

    def __init__(self, db, llm_client=None, l3_threshold: int = 5,
                 l4_threshold: int = 20, l5_threshold: int = 50):
        """
        初始化遗忘调度器。

        Args:
            db: MemoryForgeDB 实例
            llm_client: LLMClient 实例（可选，用于 L3-L5）
            l3_threshold: L3 整合触发的最小相似记忆数
            l4_threshold: L4 概念抽取的聚类最小大小
            l5_threshold: L5 蒸馏的最小情景记忆数
        """
        self.db = db
        self.llm = llm_client
        self.l3_threshold = l3_threshold
        self.l4_threshold = l4_threshold
        self.l5_threshold = l5_threshold

        self._state = "READY"
        self._scan_lock = threading.Lock()
        self._scan_in_progress = False

        # 统计
        self._l1_count = 0
        self._l2_count = 0
        self._l3_count = 0
        self._l4_count = 0
        self._l5_count = 0

        logger.info(f"ForgetScheduler initialized, "
                    f"l3_threshold={l3_threshold}, l4_threshold={l4_threshold}, "
                    f"l5_threshold={l5_threshold}")

    def _ensure_not_scanning(self):
        """确保没有扫描正在进行"""
        if self._scan_in_progress:
            raise SchedulerError(ERR_FGT_003, "Scan already in progress", 409)

    def l1_ttl_scan(self, entity_id: str) -> int:
        """
        L1 TTL 过期扫描。
        将超过 TTL 的记忆标记为 EXPIRED。

        Args:
            entity_id: 实体 ID

        Returns:
            过期记忆数量
        """
        logger.info(f"L1 TTL scan started for entity: {entity_id}")

        try:
            cur = self.db.db.cursor()
            now = datetime.now(timezone.utc).isoformat()

            cur.execute("""
                UPDATE memories
                SET state = 'EXPIRED', updated_at = ?
                WHERE entity_id = ?
                  AND state IN ('HOT', 'WARM', 'COLD')
                  AND julianday('now') - julianday(created_at) > ttl_days
            """, (now, entity_id))

            expired_count = cur.rowcount
            self.db.db.commit()

            # 更新扫描时间
            cur.execute("""
                INSERT INTO scan_counter (entity_id, write_count, last_l1_scan)
                VALUES (?, 0, ?)
                ON CONFLICT(entity_id) DO UPDATE SET last_l1_scan = excluded.last_l1_scan
            """, (entity_id, now))
            self.db.db.commit()

            self._l1_count += 1
            logger.info(f"L1 TTL scan complete: expired {expired_count} memories")
            return expired_count

        except Exception as e:
            logger.error(f"L1 scan failed: {e}")
            raise

    def l2_access_decay_scan(self, entity_id: str) -> int:
        """
        L2 访问衰减扫描。
        长时间未访问且访问次数少的 HOT 记忆降级为 WARM。

        access_score = exp(-0.05 × days_since_last_access)
        access_score < 0.1 且 > 7 天 → WARM

        Args:
            entity_id: 实体 ID

        Returns:
            降级记忆数量
        """
        logger.info(f"L2 access decay scan started for entity: {entity_id}")

        try:
            cur = self.db.db.cursor()
            now = datetime.now(timezone.utc).isoformat()

            # 长时间未访问且访问次数少的 HOT → WARM
            cur.execute("""
                UPDATE memories
                SET state = 'WARM', updated_at = ?
                WHERE entity_id = ?
                  AND state = 'HOT'
                  AND last_recalled_at IS NOT NULL
                  AND julianday('now') - julianday(last_recalled_at) > 7
                  AND times_recalled < 3
            """, (now, entity_id))

            warm_count = cur.rowcount

            # 更久未访问的 WARM → COLD
            cur.execute("""
                UPDATE memories
                SET state = 'COLD', updated_at = ?
                WHERE entity_id = ?
                  AND state = 'WARM'
                  AND last_recalled_at IS NOT NULL
                  AND julianday('now') - julianday(last_recalled_at) > 30
                  AND times_recalled < 2
            """, (now, entity_id))

            cold_count = cur.rowcount
            total = warm_count + cold_count

            self.db.db.commit()

            # 更新扫描时间
            cur.execute("""
                INSERT INTO scan_counter (entity_id, write_count, last_l2_scan)
                VALUES (?, 0, ?)
                ON CONFLICT(entity_id) DO UPDATE SET last_l2_scan = excluded.last_l2_scan
            """, (entity_id, now))
            self.db.db.commit()

            self._l2_count += 1
            logger.info(f"L2 access decay scan complete: "
                        f"to WARM={warm_count}, to COLD={cold_count}, total={total}")
            return total

        except Exception as e:
            logger.error(f"L2 scan failed: {e}")
            raise

    def _get_semantic_memories(self, entity_id: str) -> List[Dict[str, Any]]:
        """获取实体的所有活跃语义记忆"""
        cur = self.db.db.cursor()
        cur.execute("""
            SELECT id, content, confidence, created_at
            FROM memories
            WHERE entity_id = ? AND state = 'HOT' AND type = 'semantic'
            ORDER BY created_at DESC
        """, (entity_id,))
        return [dict(row) for row in cur.fetchall()]

    def _compute_similarity_matrix(self, memories: List[Dict[str, Any]]) -> np.ndarray:
        """计算记忆间的相似度矩阵"""
        n = len(memories)
        if n == 0:
            return np.zeros((0, 0))

        # 尝试用向量计算相似度
        if self.db.vec_loaded and self.db.embedding_model:
            embeddings = []
            for mem in memories:
                vec = self.db._get_embedding(mem["content"])
                if vec is not None:
                    embeddings.append(np.frombuffer(vec, dtype=np.float32))
                else:
                    embeddings.append(np.zeros(self.db.embedding_dim))

            embeddings = np.array(embeddings)
            # 余弦相似度
            norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
            norms[norms == 0] = 1
            normalized = embeddings / norms
            similarity = normalized @ normalized.T
            return similarity

        # fallback：简单的字符重叠度
        similarity = np.zeros((n, n))
        for i in range(n):
            for j in range(n):
                if i == j:
                    similarity[i][j] = 1.0
                else:
                    # Jaccard 相似度（基于词）
                    words_i = set(memories[i]["content"].split())
                    words_j = set(memories[j]["content"].split())
                    if words_i or words_j:
                        similarity[i][j] = len(words_i & words_j) / len(words_i | words_j)
        return similarity

    def _find_clusters(self, similarity: np.ndarray, threshold: float = 0.7) -> List[List[int]]:
        """简单的贪心聚类"""
        n = len(similarity)
        visited = set()
        clusters = []

        for i in range(n):
            if i in visited:
                continue
            cluster = [i]
            visited.add(i)
            for j in range(i + 1, n):
                if j not in visited and similarity[i][j] >= threshold:
                    cluster.append(j)
                    visited.add(j)
            if len(cluster) >= 2:
                clusters.append(cluster)

        return clusters

    def l3_consolidation_scan(self, entity_id: str) -> int:
        """
        L3 记忆整合。
        相似的语义记忆通过 LLM 合并为一条摘要记忆。

        Args:
            entity_id: 实体 ID

        Returns:
            合并的记忆组数
        """
        logger.info(f"L3 consolidation scan started for entity: {entity_id}")

        memories = self._get_semantic_memories(entity_id)
        if len(memories) < self.l3_threshold:
            logger.info(f"L3: not enough memories ({len(memories)} < {self.l3_threshold})")
            return 0

        if self.llm is None or self.llm.state != "READY":
            logger.warning("L3: LLM not available, skipping consolidation")
            return 0

        try:
            # 计算相似度
            similarity = self._compute_similarity_matrix(memories)
            clusters = self._find_clusters(similarity, threshold=0.7)

            merged_count = 0
            cur = self.db.db.cursor()
            now = datetime.now(timezone.utc).isoformat()

            for cluster in clusters:
                if len(cluster) < self.l3_threshold:
                    continue

                cluster_mems = [memories[i] for i in cluster]

                # 构建 LLM prompt
                contents = "\n".join(
                    f"- [{i+1}] {m['content']}" for i, m in enumerate(cluster_mems)
                )
                prompt = f"""请将以下 {len(cluster_mems)} 条相似的记忆合并为一条精炼的摘要记忆。
要求：
1. 保留所有重要信息，不丢失关键事实
2. 语言简洁，不超过 500 字
3. 合并重复内容，消除冗余
4. 输出格式：直接输出合并后的文本，不要其他解释

记忆列表：
{contents}

合并后的摘要："""

                messages = [
                    {"role": "system", "content": "你是一个记忆整合专家，擅长将多条相似信息合并为精炼的摘要。"},
                    {"role": "user", "content": prompt},
                ]

                result = self.llm.chat(messages, temperature=0.3, max_tokens=800)
                if not result:
                    logger.warning("L3: LLM returned empty result, skipping cluster")
                    continue

                # 创建合并后的记忆
                merged_id = f"merged_{int(time.time())}_{merged_count}"
                avg_confidence = np.mean([m["confidence"] for m in cluster_mems])

                cur.execute("""
                    INSERT INTO memories (
                        id, entity_id, type, content, confidence, source,
                        tags_json, state, ttl_days, created_at, updated_at, metadata
                    ) VALUES (?, ?, 'semantic', ?, ?, 'consolidation',
                              '["merged"]', 'HOT', 90, ?, ?, ?)
                """, (
                    merged_id, entity_id, result.strip(),
                    min(1.0, avg_confidence + 0.1),  # 合并后置信度略升
                    now, now,
                    json.dumps({
                        "merged_from": [m["id"] for m in cluster_mems],
                        "merge_count": len(cluster_mems),
                        "l3_generated": True,
                    }),
                ))

                # 标记原始记忆为 MERGED
                for mem in cluster_mems:
                    cur.execute("""
                        UPDATE memories SET state = 'MERGED', merged_from = ?, updated_at = ?
                        WHERE id = ?
                    """, (merged_id, now, mem["id"]))

                merged_count += 1

            self.db.db.commit()

            # 更新扫描时间和统计
            cur.execute("""
                INSERT INTO scan_counter (entity_id, write_count, last_l3_scan, total_merged)
                VALUES (?, 0, ?, ?)
                ON CONFLICT(entity_id) DO UPDATE SET
                    last_l3_scan = excluded.last_l3_scan,
                    total_merged = total_merged + excluded.total_merged
            """, (entity_id, now, merged_count))
            self.db.db.commit()

            self._l3_count += 1
            logger.info(f"L3 consolidation scan complete: merged {merged_count} clusters")
            return merged_count

        except Exception as e:
            logger.error(f"L3 scan failed: {e}")
            raise

    def l4_concept_extraction_scan(self, entity_id: str) -> int:
        """
        L4 概念抽取。
        对记忆进行聚类，LLM 为每个聚类命名和描述，创建概念节点。

        Args:
            entity_id: 实体 ID

        Returns:
            抽取的概念数
        """
        logger.info(f"L4 concept extraction scan started for entity: {entity_id}")

        memories = self._get_semantic_memories(entity_id)
        if len(memories) < self.l4_threshold:
            logger.info(f"L4: not enough memories ({len(memories)} < {self.l4_threshold})")
            return 0

        if self.llm is None or self.llm.state != "READY":
            logger.warning("L4: LLM not available, skipping concept extraction")
            return 0

        try:
            # 计算相似度并聚类
            similarity = self._compute_similarity_matrix(memories)
            clusters = self._find_clusters(similarity, threshold=0.6)

            concept_count = 0
            cur = self.db.db.cursor()
            now = datetime.now(timezone.utc).isoformat()

            for cluster in clusters:
                if len(cluster) < self.l4_threshold:
                    continue

                cluster_mems = [memories[i] for i in cluster]

                # 构建 LLM prompt
                contents = "\n".join(
                    f"- {m['content']}" for m in cluster_mems[:20]  # 最多 20 条
                )
                prompt = f"""以下是 {len(cluster_mems)} 条相关的记忆，请为它们提炼一个核心概念。
要求：
1. 概念名称：简洁的短语，不超过 20 字
2. 概念描述：1-2 句话概括这个概念的内涵
3. 输出 JSON 格式：{{"name": "概念名称", "description": "概念描述"}}

记忆列表：
{contents}

输出："""

                messages = [
                    {"role": "system", "content": "你是一个知识图谱构建专家，擅长从大量信息中提炼核心概念。"},
                    {"role": "user", "content": prompt},
                ]

                result = self.llm.chat(messages, temperature=0.4, max_tokens=300)
                if not result:
                    continue

                # 解析 JSON
                try:
                    # 尝试提取 JSON
                    json_str = result.strip()
                    if json_str.startswith("```"):
                        json_str = json_str.strip("`")
                        if json_str.startswith("json"):
                            json_str = json_str[4:]
                    concept_data = json.loads(json_str.strip())
                except json.JSONDecodeError:
                    # fallback：用第一行作为名称
                    lines = result.strip().split("\n")
                    concept_data = {
                        "name": lines[0][:20] if lines else f"concept_{concept_count}",
                        "description": result[:200],
                    }

                # 创建概念节点
                concept_id = f"concept_{int(time.time())}_{concept_count}"
                cur.execute("""
                    INSERT INTO concept_nodes (
                        id, entity_id, name, description, cluster_size,
                        source_memory_ids, confidence, state, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 0.7, 'active', ?, ?)
                """, (
                    concept_id, entity_id,
                    concept_data.get("name", f"concept_{concept_count}"),
                    concept_data.get("description", ""),
                    len(cluster_mems),
                    json.dumps([m["id"] for m in cluster_mems]),
                    now, now,
                ))

                concept_count += 1

            self.db.db.commit()

            # 更新统计
            cur.execute("""
                INSERT INTO scan_counter (entity_id, write_count, last_l4_scan, total_concepts)
                VALUES (?, 0, ?, ?)
                ON CONFLICT(entity_id) DO UPDATE SET
                    last_l4_scan = excluded.last_l4_scan,
                    total_concepts = total_concepts + excluded.total_concepts
            """, (entity_id, now, concept_count))
            self.db.db.commit()

            self._l4_count += 1
            logger.info(f"L4 concept extraction complete: {concept_count} concepts extracted")
            return concept_count

        except Exception as e:
            logger.error(f"L4 scan failed: {e}")
            raise

    def l5_procedure_distillation_scan(self, entity_id: str) -> int:
        """
        L5 过程蒸馏。
        从大量情景记忆中提炼行为模式/程序记忆。

        Args:
            entity_id: 实体 ID

        Returns:
            蒸馏出的程序记忆数
        """
        logger.info(f"L5 procedure distillation scan started for entity: {entity_id}")

        # 获取情景记忆
        cur = self.db.db.cursor()
        cur.execute("""
            SELECT id, content, confidence, created_at
            FROM memories
            WHERE entity_id = ? AND state = 'HOT' AND type = 'episodic'
            ORDER BY created_at DESC
            LIMIT 200
        """, (entity_id,))
        episodic_mems = [dict(row) for row in cur.fetchall()]

        if len(episodic_mems) < self.l5_threshold:
            logger.info(f"L5: not enough episodic memories ({len(episodic_mems)} < {self.l5_threshold})")
            return 0

        if self.llm is None or self.llm.state != "READY":
            logger.warning("L5: LLM not available, skipping procedure distillation")
            return 0

        try:
            # 构建 LLM prompt
            contents = "\n".join(
                f"[{i+1}] {m['content']}" for i, m in enumerate(episodic_mems[:50])  # 最多 50 条
            )
            prompt = f"""分析以下 {len(episodic_mems)} 条情景记忆，提炼出其中的行为模式或规律。
要求：
1. 找出重复出现的行为模式、习惯或规律
2. 每个模式用一句话描述
3. 估计该模式的出现频率（高/中/低）
4. 输出 JSON 数组格式：[{{"name": "模式名称", "description": "模式描述", "confidence": 0.8}}]

情景记忆列表：
{contents}

输出："""

            messages = [
                {"role": "system", "content": "你是一个行为分析专家，擅长从大量事件中提炼行为模式和规律。"},
                {"role": "user", "content": prompt},
            ]

            result = self.llm.chat(messages, temperature=0.3, max_tokens=1000)
            if not result:
                return 0

            # 解析结果
            try:
                json_str = result.strip()
                if json_str.startswith("```"):
                    json_str = json_str.strip("`")
                    if json_str.startswith("json"):
                        json_str = json_str[4:]
                patterns = json.loads(json_str.strip())
            except json.JSONDecodeError:
                logger.warning("L5: failed to parse LLM result as JSON")
                return 0

            if not isinstance(patterns, list):
                patterns = [patterns]

            procedure_count = 0
            now = datetime.now(timezone.utc).isoformat()

            for pattern in patterns:
                if not isinstance(pattern, dict):
                    continue

                proc_id = f"proc_{int(time.time())}_{procedure_count}"
                name = pattern.get("name", f"pattern_{procedure_count}")
                desc = pattern.get("description", "")
                conf = pattern.get("confidence", 0.5)

                cur.execute("""
                    INSERT INTO procedural_memories (
                        id, entity_id, name, description, supporting_episodes,
                        source_memory_ids, confidence, state, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """, (
                    proc_id, entity_id, name, desc,
                    len(episodic_mems),
                    json.dumps([m["id"] for m in episodic_mems[:10]]),
                    conf, now, now,
                ))

                # 也创建一条 semantic 类型的记忆
                mem_id = f"proc_mem_{int(time.time())}_{procedure_count}"
                cur.execute("""
                    INSERT INTO memories (
                        id, entity_id, type, content, confidence, source,
                        tags_json, state, ttl_days, created_at, updated_at
                    ) VALUES (?, ?, 'procedural', ?, ?, 'distillation',
                              '["l5_generated","pattern"]', 'HOT', 365, ?, ?)
                """, (
                    mem_id, entity_id, f"{name}: {desc}", conf, now, now,
                ))

                procedure_count += 1

            self.db.db.commit()

            # 更新统计
            cur.execute("""
                INSERT INTO scan_counter (entity_id, write_count, last_l5_scan, total_procedures)
                VALUES (?, 0, ?, ?)
                ON CONFLICT(entity_id) DO UPDATE SET
                    last_l5_scan = excluded.last_l5_scan,
                    total_procedures = total_procedures + excluded.total_procedures
            """, (entity_id, now, procedure_count))
            self.db.db.commit()

            self._l5_count += 1
            logger.info(f"L5 procedure distillation complete: {procedure_count} patterns extracted")
            return procedure_count

        except Exception as e:
            logger.error(f"L5 scan failed: {e}")
            raise

    def trigger_learning_pipeline(self, entity_id: str) -> Dict[str, Any]:
        """
        触发完整 L3→L4→L5 学习管道。

        Args:
            entity_id: 实体 ID

        Returns:
            {l3_merged, l4_concepts, l5_procedures, duration_ms}
        """
        if not self._scan_lock.acquire(blocking=False):
            raise SchedulerError(ERR_FGT_003, "Scan already in progress", 409)

        try:
            self._scan_in_progress = True
            start_time = time.time()

            logger.info(f"Learning pipeline triggered for entity: {entity_id}")

            # L1 + L2（快速，总是执行）
            l1_expired = self.l1_ttl_scan(entity_id)
            l2_decayed = self.l2_access_decay_scan(entity_id)

            # L3 整合
            l3_merged = 0
            try:
                l3_merged = self.l3_consolidation_scan(entity_id)
            except Exception as e:
                logger.error(f"L3 scan failed: {e}")

            # L4 概念抽取
            l4_concepts = 0
            try:
                l4_concepts = self.l4_concept_extraction_scan(entity_id)
            except Exception as e:
                logger.error(f"L4 scan failed: {e}")

            # L5 过程蒸馏
            l5_procedures = 0
            try:
                l5_procedures = self.l5_procedure_distillation_scan(entity_id)
            except Exception as e:
                logger.error(f"L5 scan failed: {e}")

            duration_ms = int((time.time() - start_time) * 1000)

            result = {
                "entity_id": entity_id,
                "l1_expired": l1_expired,
                "l2_decayed": l2_decayed,
                "l3_merged": l3_merged,
                "l4_concepts": l4_concepts,
                "l5_procedures": l5_procedures,
                "duration_ms": duration_ms,
                "status": "completed",
            }

            logger.info(f"Learning pipeline complete: {json.dumps(result)}")
            return result

        finally:
            self._scan_in_progress = False
            self._scan_lock.release()

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "state": self._state,
            "scan_in_progress": self._scan_in_progress,
            "l1_scan_count": self._l1_count,
            "l2_scan_count": self._l2_count,
            "l3_scan_count": self._l3_count,
            "l4_scan_count": self._l4_count,
            "l5_scan_count": self._l5_count,
            "l3_threshold": self.l3_threshold,
            "l4_threshold": self.l4_threshold,
            "l5_threshold": self.l5_threshold,
            "llm_available": self.llm is not None and self.llm.state == "READY",
        }

    @property
    def state(self):
        return self._state
