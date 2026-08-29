# evleven — 深度实现规格 (DIS.md)

> 项目: evleven | 版本: v1.0 | 日期: 2026-07-31
> 定位: MemoryForge MCP × 多模态记忆引擎 | 纯文字规格
> 用途: 读完本文档，AI 编码 Agent 可以直接写出每个 .py 模块的完整代码

---

## 文档使用说明

本文档是 evleven 项目所有后端模块的**唯一编码权威来源**。阅读规则——每个模块从状态机入手理解生命周期，然后按函数逐个阅读处理逻辑（伪代码格式，描述了每一步做什么和为什么），再查阅数据结构表确认字段和类型，最后参考错误处理表了解所有可能的失败路径和恢复策略。测试工程师可以直接从"关联测试"列表跳转到 TST.md 中的具体测试用例。

本文档的深度标准——任何有 Python 经验的开发者，仅凭本文档就能独立写出每个模块的完整实现代码，不需要猜测或翻阅其他文档。

---

## 1. 组件实现总览

| 组件 | 文件 | 职责 | 行数 | 关键依赖 |
|------|------|------|:---:|------|
| MemoryForgeDB | db.py | SQLite CRUD + 向量索引 + 状态迁移 + 审计 | ~800 | sqlite3, sqlite-vec, FTS5 |
| CLIPRetriever | clip_retriever.py | 图像文本联合嵌入 + 跨模态检索 | ~350 | transformers, torch, PIL |
| WhisperTranscriber | whisper_transcriber.py | 音频转录为文本 + 转录嵌入 | ~300 | openai-whisper |
| CodeASTParser | code_ast.py | 代码 AST 解析 + 结构化向量 | ~350 | tree-sitter |
| CrossModalFusion | cross_modal.py | 多模态路由 + 加权融合排序 | ~250 | 上述四个模块 |
| MCPServer | server.py | FastMCP 15 Tools + 6 Resources | ~450 | fastmcp, 上述模块 |
| ForgetScheduler | scheduler.py | L1-L5 五级扫描调度 | ~400 | LLMClient, MemoryForgeDB |
| LLMClient | llm.py | Provider 抽象 + fallback 链 | ~300 | requests, openai SDK |
| WebPanel | web.py | HTTP REST + WebSocket 推送 | ~500 | http.server, websockets |
| Config | config.py | 环境变量读取 + 验证 | ~150 | os, dataclasses |

---

## 2. MemoryForgeDB (db.py) — 完整实现规格

### 2.1 状态机


                  ┌──────────────┐
                  │UNINITIALIZED │
                  └──────┬───────┘
                         │ __init__() 被调用
                         ▼
                  ┌──────────────┐
             ┌───→│ INITIALIZING │
             │    └──────┬───────┘
             │           │ _init_schema() 成功
             │           ▼
             │    ┌──────────────┐      begin_transaction()
             │    │    READY     │◄─────────────────────┐
             │    └──┬───┬───┬──┘                      │
             │       │   │   │                          │
             │   crud│   │   │search                    │
             │       │   │   │                          │
             │       ▼   │   ▼                          │
             │  ┌────────┴───┴──────┐    commit/rollback│
             │  │   TRANSACTION     │───────────────────┘
             │  └────────┬─────────┘
             │           │ SQLITE_CORRUPT / DISK_FULL
             │           ▼
             │    ┌──────────────┐
             └────│    ERROR     │
                  └──────────────┘

状态转移规则:
| 当前状态 | 事件 | 下一状态 | 副效应 |
|---------|------|---------|--------|
| UNINITIALIZED | 构造器调用 | INITIALIZING | 无 |
| INITIALIZING | Schema 创建成功 | READY | DB 文件就绪，WAL 模式开启 |
| INITIALIZING | Schema 创建失败 | ERROR | 记录 ERR-DB-001 到 stderr |
| READY | begin_transaction() | TRANSACTION | BEGIN IMMEDIATE |
| TRANSACTION | commit() | READY | 持久化到磁盘 |
| TRANSACTION | rollback() | READY | 撤销所有修改 |
| READY | SQLITE_CORRUPT | ERROR | 标记 DB 不可用 |
| READY | SQLITE_FULL | ERROR | 拒绝所有写操作 |
| ERROR | reconnect() | INITIALIZING | 关闭旧连接，重新打开 |

### 2.2 __init__(db_path, embedding_dim=384)

职责: 创建或打开 SQLite 数据库，初始化所有表和索引。

参数表:
| 参数 | 类型 | 约束 | 说明 |
|------|------|------|------|
| db_path | str | 父目录需存在 | 数据库文件路径，如 ./data/memory_forge.db |
| embedding_dim | int | 384 或 768 | 文本向量的维度，必须与嵌入模型匹配 |

处理逻辑（逐步）:
第一步，解析 db_path——提取目录部分，若不存在则调用 os.makedirs 创建。这一步确保了首次安装时不需要手动创建目录。
第二步，建立 SQLite 连接——调用 sqlite3.connect(db_path)，然后立即执行 PRAGMA journal_mode=WAL 开启写前日志模式。WAL 模式的核心好处是读写不互斥——一个线程在写入时，其他线程仍然可以读取。接着执行 PRAGMA busy_timeout=5000，当遇到锁时等待最多 5 秒而非立即失败。
第三步，加载 sqlite-vec 扩展——调用 db.enable_load_extension(True) 后执行 db.load_extension('sqlite_vec')。如果扩展文件不存在（用户未安装 sqlite-vec 包），捕获异常并抛出 MemoryForgeError(code='ERR-DB-005', message='sqlite-vec extension not found. Install with: pip install sqlite-vec')。这是 evleven 启动阶段最可能遇到的第一个错误。
第四步，创建核心表——执行 CREATE TABLE IF NOT EXISTS 语句创建以下 15 张表: memories（核心记忆表，所有六种记忆类型共用）、entities（实体定义）、entity_types（实体类型枚举）、entity_hierarchy（实体层级关系）、entity_memory_links（实体与记忆的多对多关联）、relationships（实体间关系）、audit_trail（审计日志，仅 INSERT）、review_queue（审查队列）、scan_counter（扫描计数器）、concept_nodes（L4 概念输出）、procedural_memories（L5 程序输出）、patterns（L3 模式输出）、audio_transcripts（Whisper 转录文本）、code_asts（tree-sitter AST 数据）、vec_images（CLIP 图像向量）。每张表的具体字段定义见 §2.3。
第五步，创建虚拟表——CREATE VIRTUAL TABLE IF NOT EXISTS vec_memories USING vec0(embedding float[{embedding_dim}]) 用于文本向量检索。CREATE VIRTUAL TABLE IF NOT EXISTS fts_memories USING fts5(content, tokenize='unicode61') 用于全文搜索。
第六步，创建索引——在 memories 表上创建复合索引 idx_memories_entity_state(entity_id, state)、idx_memories_entity_type(entity_id, type)、idx_memories_created(created_at)、idx_memories_accessed(last_recalled_at)。在 entities 表上创建 idx_entities_name(name COLLATE NOCASE)（不区分大小写查重）。在 entity_memory_links 上创建 idx_links_memory(memory_id) 和 idx_links_entity(entity_id)。在 audit_trail 上创建 idx_audit_time(timestamp)、idx_audit_entity(entity_id)、idx_audit_type(operation_type)。索引设计遵循"高频查询路径优先"原则——entity_id + state 的组合查询是最频繁的操作，所以放在首位。
第七步，创建触发器——CREATE TRIGGER fts_memories_insert AFTER INSERT ON memories BEGIN INSERT INTO fts_memories(rowid, content) VALUES (new.rowid, new.content); END。同理创建 UPDATE 和 DELETE 触发器。三个触发器保证了 FTS5 索引与主表永远同步，无需应用层维护。
第八步，状态迁移至 READY——设置 self._state = 'READY'，记录初始化耗时到日志。

异常处理:
| 条件 | 错误码 | 处理 |
|------|--------|------|
| 父目录不可写 | ERR-DB-001 | 抛出异常，提示检查路径权限 |
| sqlite-vec 加载失败 | ERR-DB-005 | 抛出异常，提示 pip install sqlite-vec |
| SQLite 版本低于 3.40 | ERR-DB-006 | 抛出异常，提示升级 SQLite |

关联测试: TC-DB-001, TC-DB-020, TC-DB-022

### 2.3 数据库 Schema 完整定义

#### memories 表（核心记忆表，六种类型共用）

| 字段 | SQL 类型 | 约束 | 默认值 | 说明 |
|------|---------|------|--------|------|
| id | TEXT | PRIMARY KEY | UUIDv7 自动生成 | 记忆唯一标识，36 字符 |
| entity_id | TEXT | NOT NULL, FK→entities.id | — | 所属实体，强制隔离 |
| type | TEXT | NOT NULL, CHECK IN | — | semantic/episodic/procedural/visual/audio/code |
| content | TEXT | NOT NULL, 1-5000 字符 | — | 记忆内容（文本/转录/代码片段） |
| category | TEXT | — | NULL | 可选分类标签（自由文本） |
| confidence | REAL | CHECK(0.0-1.0) | 0.5 | 置信度，低置信度加速过期 |
| source | TEXT | NOT NULL | 'user_input' | 来源标识 |
| tags | TEXT | — | '[]' | JSON 数组格式的标签列表 |
| state | TEXT | NOT NULL, CHECK IN | 'HOT' | HOT/WARM/COLD/EXPIRED/MERGED |
| ttl_days | INTEGER | CHECK(1-730) | 90 | 存活天数（按类型有不同默认值） |
| embedding | — | — | — | 文本向量存在 vec_memories 虚拟表中 |
| created_at | TEXT | NOT NULL | CURRENT_TIMESTAMP | ISO8601 格式 |
| updated_at | TEXT | NOT NULL | CURRENT_TIMESTAMP | 最后修改时间 |
| last_recalled_at | TEXT | NOT NULL | CURRENT_TIMESTAMP | 最后访问时间 |
| times_recalled | INTEGER | NOT NULL | 0 | 累计访问次数 |
| merged_from | TEXT | — | NULL | 被合并到的目标记忆 ID（仅 MERGED 状态） |
| metadata | TEXT | — | '{}' | 扩展 JSON 元数据 |

#### visual_memory 扩展字段（type='visual' 时使用）

| 字段 | SQL 类型 | 约束 | 说明 |
|------|---------|------|------|
| image_path | TEXT | — | 原始图像文件的磁盘路径 |
| image_hash | TEXT | — | SHA256 哈希用于去重 |
| ocr_text | TEXT | — | OCR 提取的文本（可选） |
| image_type | TEXT | — | photo/chart/diagram/screenshot/pdf_page |
| width | INTEGER | — | 图像像素宽度 |
| height | INTEGER | — | 图像像素高度 |
| file_size | INTEGER | — | 原始文件字节数 |
| dominant_colors | TEXT | — | JSON 数组，主色调列表 |

#### audio_memory 扩展字段（type='audio' 时使用）

| 字段 | SQL 类型 | 约束 | 说明 |
|------|---------|------|------|
| audio_path | TEXT | — | 原始音频文件的磁盘路径 |
| audio_hash | TEXT | — | SHA256 哈希 |
| transcript | TEXT | — | Whisper 转录文本 |
| duration_seconds | REAL | — | 音频时长 |
| sample_rate | INTEGER | — | 采样率（Hz） |
| language | TEXT(5) | — | 检测到的语言代码（如 zh/en） |
| speaker_count | INTEGER | — | 估计说话人数 |
| has_background_noise | BOOLEAN | FALSE | 是否有背景噪声 |

#### code_memory 扩展字段（type='code' 时使用）

| 字段 | SQL 类型 | 约束 | 说明 |
|------|---------|------|------|
| language | TEXT(20) | — | Python/JavaScript/TypeScript/Go/Rust/SQL |
| function_signatures | TEXT | — | JSON 数组，提取的函数签名 |
| class_names | TEXT | — | JSON 数组，提取的类名 |
| imports | TEXT | — | JSON 数组，导入语句 |
| dependencies | TEXT | — | JSON 数组，检测到的外部依赖 |
| token_count | INTEGER | — | 代码 Token 数 |

#### entities 表

| 字段 | SQL 类型 | 约束 | 说明 |
|------|---------|------|------|
| id | TEXT | PRIMARY KEY | UUIDv7 |
| name | TEXT | NOT NULL, UNIQUE(type) | 同一类型下名称唯一 |
| type | TEXT | NOT NULL, FK→entity_types | 实体类型 |
| description | TEXT(4096) | — | 可选描述 |
| metadata | TEXT | — | JSON 扩展 |
| created_at | TEXT | NOT NULL | ISO8601 |
| updated_at | TEXT | NOT NULL | ISO8601 |

#### audit_trail 表（仅 INSERT）

| 字段 | SQL 类型 | 说明 |
|------|---------|------|
| event_id | INTEGER | 自增主键，单调递增 |
| timestamp | TEXT | 微秒精度 ISO8601 |
| operation_type | TEXT | create/read/update/delete/link/unlink/export/import |
| target_type | TEXT | memory/entity/queue/agent/config |
| target_id | TEXT | 操作目标 UUID |
| entity_id | TEXT | 执行操作的实体 |
| agent_id | TEXT | 执行操作的 Agent |
| old_value | TEXT | 操作前的值（JSON diff） |
| new_value | TEXT | 操作后的值（JSON） |
| client_ip | TEXT | 客户端 IP（HTTP 模式） |
| hash_chain | TEXT | 前一条日志的 SHA256（防篡改） |

其他表（entity_types、entity_hierarchy、entity_memory_links、relationships、review_queue、scan_counter、concept_nodes、procedural_memories、patterns、audio_transcripts、code_asts、vec_images）的结构遵循附录 Appendix-D.md 的完整定义。

### 2.4 remember_fact(content, entity_id, confidence=0.5, tags=None, source='user_input')

职责: 创建或更新一条文本语义记忆。这是整个系统最核心的写入路径，所有记忆最终都通过此函数（或其变体）写入数据库。

输入参数:
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:---:|------|------|
| content | str | 是 | 1-2000 字符 | 记忆内容，超长截断 |
| entity_id | str | 是 | 1-64 字符 | 实体标识，决定隔离边界 |
| confidence | float | 否 | [0.0, 1.0] | 默认 0.5，低于 0.3 触发审查 |
| tags | list[str] | 否 | 每标签 ≤50 字符 | 标签用于过滤和分组 |
| source | str | 否 | — | 来源标识，如 user_input/agent_012 |

处理逻辑（完整 10 步）:
第一步，参数校验。content 不能为空，不能是纯空白字符。entity_id 不能为空。confidence 必须在 0.0 到 1.0 之间。任何一个条件不满足立即抛出 ValidationError 并附具体的错误码——content 空为 ERR-VAL-001，confidence 越界为 ERR-VAL-002，entity_id 空为 ERR-VAL-001。
第二步，去重查询。执行 SELECT id, confidence FROM memories WHERE entity_id = ? AND content = ? AND state != 'EXPIRED'。如果查到完全相同的记忆，说明是重复写入。此时比较新旧置信度，取较大值——UPDATE memories SET confidence = MAX(confidence, ?), updated_at = CURRENT_TIMESTAMP WHERE id = ?。然后直接返回 {status: 'updated', memory_id: existing_id}，不创建新记录。
第三步，生成 UUIDv7。调用 uuid.uuid4() 生成 36 字符 UUID 作为主键。UUIDv7 的优势是时间有序，在 B-tree 索引中插入性能好于 UUIDv4。
第四步，开始事务。执行 BEGIN IMMEDIATE 获取写锁。整个写入过程在一个事务中完成，保证原子性。
第五步，INSERT 记忆记录。执行 INSERT INTO memories(id, entity_id, type, content, confidence, source, tags, state, ttl_days, created_at, updated_at, last_recalled_at) VALUES(?, ?, 'semantic', ?, ?, ?, json.dumps(tags or []), 'HOT', 90, datetime.now().isoformat(), datetime.now().isoformat(), datetime.now().isoformat())。type 固定为 semantic（此函数仅创建语义记忆），ttl_days 默认 90 天（文本语义记忆的标准 TTL）。tags 序列化为 JSON 字符串存储。
第六步，生成文本嵌入。调用外部嵌入模型（all-MiniLM-L6-v2）将 content 编码为 {embedding_dim} 维 float32 向量。这个向量用于后续的语义搜索。如果嵌入模型不可用（如模型文件缺失），记录警告日志但不阻止写入——记忆仍然可写入和全文搜索，只是无法被语义检索命中。
第七步，INSERT 向量索引。执行 INSERT INTO vec_memories(rowid, embedding) VALUES(?, ?)。rowid 与 memories 表的 rowid 一致，通过 SQLite 的隐式 rowid 建立关联。向量通过 sqlite-vec 扩展管理，查询时使用 cosine 相似度。
第八步，触发器自动同步 FTS5。此时 FTS5 触发器自动将 content 写入 fts_memories 虚拟表，使该记忆可被全文搜索命中。开发者无需手动操作。
第九步，写入审计日志。执行 INSERT INTO audit_trail(operation_type, target_type, target_id, entity_id, agent_id, new_value) VALUES('create', 'memory', memory_id, entity_id, source, json.dumps({content: content[:100], confidence: confidence}))。注意 content 只记录前 100 字符（日志脱敏，完整内容已在 DB 中）。
第十步，更新扫描计数器。执行 UPDATE scan_counter SET write_count = write_count + 1 WHERE entity_id = ?。然后检查 write_count 是否达到配置的阈值（默认 100）。若达到，调用 trigger_learning_pipeline(entity_id) 启动 L3-L5 扫描。扫描逻辑在 scheduler.py 中实现，详见 §8。
第十一步，提交事务。执行 COMMIT。如果任何一步失败则 ROLLBACK。

返回值:
成功后返回 JSON 对象——status: 'stored' 或 'updated'，memory_id: UUID 字符串，content_preview: content 的前 100 字符，state: 'HOT'，created_at: ISO8601 时间戳。

错误处理:
| 条件 | 错误码 | 处理方式 |
|------|--------|---------|
| content 为空或纯空白 | ERR-VAL-001 | 拒绝请求，提示"content must not be empty" |
| entity_id 为空 | ERR-VAL-001 | 拒绝请求 |
| confidence 越界 | ERR-VAL-002 | 拒绝请求，提示有效范围 [0.0, 1.0] |
| 嵌入模型不可用 | — | 警告日志，记忆仍写入但不生成向量 |
| SQLITE_FULL | ERR-DB-003 | 回滚事务，提示磁盘空间不足 |
| SQLITE_CORRUPT | ERR-DB-004 | 状态迁移至 ERROR，所有后续请求拒绝 |

关联测试: TC-DB-001, TC-DB-002, TC-DB-003, TC-DB-004, TC-DB-005, TC-DB-022

### 2.5 recall_semantic(entity_id, limit=10, min_confidence=0.0)

职责: 检索指定实体的最新活跃语义记忆。这是最频繁调用的读取路径，每次调用前会自动执行 L1 和 L2 扫描以更新记忆状态。

处理逻辑:
第一步，参数校验——limit 必须在 1 到 50 之间，否则返回 ERR-VAL-003。
第二步，执行 L1 内联 TTL 扫描——UPDATE memories SET state = 'EXPIRED', updated_at = CURRENT_TIMESTAMP WHERE entity_id = ? AND state = 'HOT' AND (julianday('now') - julianday(created_at)) > ttl_days。对于 confidence < 0.3 的记忆，实际 TTL 折半——即 ttl_days / 2。每一条被标记为 EXPIRED 的记忆同时写入审计日志（operation_type='l1_expire'）。L1 扫描是 inline 的——意味着它和 recall 在同一次调用中执行，不依赖后台线程。
第三步，执行 L2 内联访问衰减扫描——计算每条 state='HOT' 的记忆的访问衰减分数: access_score = exp(-0.05 × days_since_last_access)。如果 access_score < 0.1 且 last_recalled_at 超过 7 天前，则将 state 更新为 WARM。衰减公式中的 -0.05 是衰减率常数——意味着约 14 天未访问后分数降到 0.5，约 46 天后降到 0.1。L2 扫描同样是 inline 的。
第四步，执行主查询——SELECT id, content, type, state, confidence, tags, created_at, updated_at, last_recalled_at, times_recalled FROM memories WHERE entity_id = ? AND state = 'HOT' AND type = 'semantic' AND confidence >= ? ORDER BY updated_at DESC LIMIT ?。注意只返回 state='HOT' 的记忆——WARM 和 COLD 状态的记忆不会被 recall_semantic 返回（需要专门的 recall_warm 接口）。min_confidence 参数允许调用方过滤低置信度记忆。
第五步，更新访问记录——对每条返回的记忆，执行 UPDATE memories SET times_recalled = times_recalled + 1, last_recalled_at = CURRENT_TIMESTAMP WHERE id = ?。这触发了记忆的"强化"机制——被访问的记忆衰减值重置为 1.0（在 L2 扫描中体现）。
第六步，构建返回结果——将查询结果转换为 JSON 数组，注意不包含 embedding 字段（向量太大且调用方通常不需要）。

返回值:
返回 JSON 数组，每条包含 id、content、type、state、confidence、tags（从 JSON 字符串反序列化）、created_at、updated_at、last_recalled_at、times_recalled。按 updated_at 降序排列。不包含 embedding 字段。

错误处理:
| 条件 | 错误码 | 处理 |
|------|--------|------|
| limit 为 0 或 >50 | ERR-VAL-003 | 拒绝请求 |
| entity 不存在 | — | 返回空数组（不报错） |
| 数据库连接断开 | ERR-DB-001 | 尝试重连后重试一次 |

关联测试: TC-DB-006, TC-DB-007, TC-DB-008, TC-DB-009, TC-DB-010

### 2.6 forget(memory_id, permanent=False, reason='user_request')

职责: 遗忘（删除）一条记忆。支持软删除和硬删除两种模式。

处理逻辑:
第一步，SELECT 查询目标记忆是否存在。若不存在返回 ERR-NF-001。
第二步，根据 permanent 参数决定行为。若 permanent=False（默认），执行软删除——UPDATE memories SET state='EXPIRED', updated_at=CURRENT_TIMESTAMP WHERE id=?。同时 DELETE FROM vec_memories WHERE rowid=(SELECT rowid FROM memories WHERE id=?) 以释放向量索引空间。若 permanent=True，执行硬删除——DELETE FROM memories WHERE id=?，然后级联删除 vec_memories、entity_memory_links 中的相关记录。硬删除不可逆。
第三步，写入审计日志——INSERT INTO audit_trail(operation_type, target_type, target_id, entity_id, old_value, new_value) VALUES('delete', 'memory', memory_id, entity_id, json.dumps({state: old_state}), json.dumps({state: new_state, reason: reason}))。
第四步，返回结果——包含 memory_id、old_state、new_state、reason。

关联测试: TC-DB-011, TC-DB-012, TC-DB-013

### 2.7 search_memory(query, entity_id=None, top_k=10, modalities='text', tag_filter=None, importance_min=None, importance_max=None)

职责: 混合检索——结合向量语义搜索和 FTS5 全文搜索，返回融合排序后的结果。

处理逻辑:
第一步，向量搜索——将 query 通过嵌入模型编码为向量，在 vec_memories 中执行 cosine 相似度检索，返回 top_k × 2 条候选结果（多取一些用于后续融合）。
第二步，全文搜索——在 fts_memories 中执行 FTS5 搜索（使用 BM25 排序），同样返回 top_k × 2 条候选。
第三步，融合排序——将两路结果合并，使用加权分数: final_score = 0.6 × cosine_similarity + 0.4 × bm25_score。去重（同一 memory_id 只保留一次，取最高分）。按 final_score 降序排列。
第四步，应用过滤器——若指定了 entity_id，过滤非该实体的结果。若指定了 tag_filter，过滤不含指定标签的结果。若指定了 importance_min/max，过滤 confidence 不在范围内的结果。
第五步，截取 top_k 条返回。

关联测试: TC-DB-014, TC-DB-015, TC-DB-016, TC-DB-017

### 2.8 函数清单（MemoryForgeDB 完整 API）

| 函数 | 签名 | 职责 |
|------|------|------|
| __init__ | (db_path, embedding_dim=384) | 初始化 DB 连接和 Schema |
| remember_fact | (content, entity_id, confidence, tags, source) → dict | 创建/更新文本语义记忆 |
| remember_episode | (entity_id, session_id, event_type, summary, detail, outcome) → dict | 创建情景记忆 |
| remember_procedure | (entity_id, pattern_name, condition, action, confidence, supporting_episodes) → dict | 创建程序记忆 |
| remember_visual | (content, image_path, image_hash, clip_embedding, ocr_text, image_type, width, height, entity_id, confidence) → dict | 创建视觉记忆 |
| remember_audio | (content, audio_path, audio_hash, transcript, transcript_embedding, duration, sample_rate, language, entity_id, confidence) → dict | 创建音频记忆 |
| remember_code | (content, language, ast_json, function_sigs, class_names, imports, entity_id, confidence) → dict | 创建代码记忆 |
| recall_semantic | (entity_id, limit, min_confidence) → list[dict] | 语义记忆检索 |
| recall_episodic | (entity_id, time_range, event_type, limit) → list[dict] | 情景记忆检索 |
| recall_procedural | (entity_id, context, top_k) → list[dict] | 程序记忆检索（上下文匹配） |
| search_memory | (query, entity_id, top_k, modalities, filters) → list[dict] | 混合检索（向量+FTS5） |
| read_memory | (memory_id) → dict | 读取单条记忆 |
| update_memory | (memory_id, content, confidence, tags) → dict | 更新记忆内容 |
| forget | (memory_id, permanent, reason) → dict | 遗忘（软删除/硬删除） |
| get_stats | (entity_id) → dict | 获取统计信息 |
| search_cross_modal | (query, modalities, top_k) → list[dict] | 跨模态混合检索（delegate to CrossModalFusion） |
| create_entity | (name, entity_type, description, parent_entity) → dict | 创建实体 |
| link_entity | (source, target, link_type, weight) → dict | 创建实体间链接 |
| export_memories | (entity_id, format, filters) → str | 导出记忆为 JSON Lines 或 SQLite dump |
| import_memories | (data, format, conflict_strategy) → dict | 导入记忆 |
| queue_add | (memory_ids, priority) → dict | 添加记忆到审查队列 |
| queue_process | (batch_size, action) → dict | 处理审查队列 |
| trigger_learning_pipeline | (entity_id) → None | 触发 L3-L5 扫描 |

---

## 3. CLIPRetriever (clip_retriever.py) — 完整实现规格

### 3.1 状态机


UNLOADED → LOADING → READY ⇄ ENCODING
              ↓                    ↓
            ERROR ←───────────────┘

### 3.2 __init__(model_name='openai/clip-vit-base-patch32', device=None, cache_size=1000)

职责: 初始化 CLIP 检索器，不立即加载模型（延迟加载）。

参数:
| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| model_name | str | openai/clip-vit-base-patch32 | HuggingFace 模型名，支持任何 CLIP 变体 |
| device | str | 'cuda' if available else 'cpu' | 推理设备 |
| cache_size | int | 1000 | 图像嵌入 LRU 缓存最大条目数 |

内部状态:
- self._state: str = 'UNLOADED'
- self.model: CLIPModel = None（load_model 后填充）
- self.processor: CLIPProcessor = None
- self._cache: OrderedDict（LRU 缓存, key=image_hash, value=embedding）
- self._text_cache: OrderedDict（文本嵌入 LRU 缓存）

### 3.3 load_model()

职责: 加载 CLIP 模型到内存。约 150MB 下载 + 300MB 加载到内存。

处理逻辑:
第一步，状态迁移至 LOADING。记录开始时间用于耗时日志。
第二步，尝试导入——from transformers import CLIPModel, CLIPProcessor。若 ImportError 说明未安装 transformers 库，抛出 ERR-MOD-001 并提示 pip install transformers torch pillow。这是设计选择——我们不把 CLIP 作为硬依赖，而是可选安装。
第三步，下载并加载模型——CLIPModel.from_pretrained(self.model_name) 会从 HuggingFace Hub 下载模型权重（首次约 150MB）并加载到内存。CLIPProcessor.from_pretrained(self.model_name) 加载对应的文本和图像处理器。
第四步，设备选择——检测 torch.cuda.is_available()，若为 True 且 self.device 未显式指定则用 cuda，否则用 cpu。CPU 推理速度约为 GPU 的 10-20 倍慢，但对大多数场景足够（单张图像编码 < 500ms）。
第五步，调用 self.model.to(self.device) 将模型张量移到目标设备。
第六步，状态迁移至 READY。记录加载耗时到日志。
第七步，若加载过程中网络不通或磁盘空间不足，状态迁移至 ERROR，记录 ERR-MOD-001。

### 3.4 encode_image(image_path_or_pil)

职责: 将图像编码为 512 维归一化 CLIP 向量。

处理逻辑:
第一步，检查状态——self._state != 'READY' 则抛出 ERR-MOD-001（模型未加载）。
第二步，检查缓存——计算 image_hash = sha256(file_bytes).hexdigest()。若 self._cache 中存在该 hash，直接返回缓存的 embedding（避免重复编码）。这是性能关键优化——图像记忆的创建和检索经常涉及相同图像的重复编码。
第三步，加载图像——若输入是路径字符串则调用 PIL.Image.open 打开。若文件不存在、损坏或格式不支持则抛出 ERR-MOD-002。
第四步，大小检查——若图像文件 > 10MB（或分辨率 > 4096×4096）则抛出 ERR-MOD-003。限制是为了防止超大图像导致 OOM。
第五步，状态迁移至 ENCODING。记录编码开始时间。
第六步，编码——调用 self.processor(images=image, return_tensors='pt') 将 PIL Image 转换为 Tensor（自动 resize 到 224×224，归一化到 CLIP 的均值/标准差）。然后在 torch.no_grad() 上下文中调用 self.model.get_image_features(**inputs) 获取 512 维特征向量。
第七步，L2 归一化——embedding = embedding / embedding.norm(dim=-1, keepdim=True)。归一化后向量长度为 1，余弦相似度简化为点积。
第八步，转 numpy——embedding = embedding.cpu().numpy().flatten()。shape 为 (512,)。
第九步，写入缓存——self._cache[image_hash] = embedding。若缓存已满（> cache_size），淘汰最久未使用的条目（LRU）。
第十步，状态迁移回 READY。返回 embedding。

异常处理:
| 条件 | 错误码 | 行为 |
|------|--------|------|
| 模型未加载 | ERR-MOD-001 | 先调用 load_model() |
| 图像文件不存在/损坏 | ERR-MOD-002 | 抛出，附具体原因 |
| 图像 > 10MB | ERR-MOD-003 | 建议压缩或裁剪 |
| CUDA OOM | ERR-MOD-001 | 降级至 CPU，记录警告 |

关联测试: TC-CLIP-001, TC-CLIP-006, TC-CLIP-007, TC-CLIP-008, TC-CLIP-012

### 3.5 encode_text(text)

职责: 将文本编码为 512 维 CLIP 文本向量。与 encode_image 的向量在同一空间——可以直接计算余弦相似度。

处理逻辑与 encode_image 类似，区别在于——使用 self.processor(text=text, return_tensors='pt', truncation=True, max_length=77)。CLIP 文本编码器最大接受 77 个 token（约 50-60 个英文单词或 30-40 个中文字符），超过自动截断。

### 3.6 search_by_text(query_text, top_k=5)

职责: 用文本查询搜索已索引的图像。这是跨模态检索的核心——"搜一张关于架构的图片"。

处理逻辑:
第一步，调用 encode_text(query_text) 获得查询向量 query_emb，shape 为 (512,)。
第二步，对 self._indexed_images 列表中的每张图片——image_emb 已在索引时计算并保存。计算 cosine_similarity = dot(query_emb, image_emb)（两者均已归一化，点积即余弦相似度）。收集所有 (image_path, similarity) 对。
第三步，按 similarity 降序排列，取前 top_k 条。
第四步，返回列表，每条含 image_path、similarity、metadata（如果索引时记录了）。

### 3.7 search_by_image(image_path, top_k=5)

职责: 以图搜图——用一张图片查询相似图片。先编码查询图像，再与索引中的图像计算相似度。逻辑同 search_by_text。

### 3.8 index_image(image_path, metadata=None)

职责: 将图像添加到检索索引。调用 encode_image 获得向量，追加到 self._indexed_images 列表。metadata 可选——可存储图像的描述文本、来源、标签等，在搜索结果中返回。

### 3.9 关键数据结构

ImageEmbedding:
| 字段 | 类型 | 说明 |
|------|------|------|
| image_path | str | 图像文件绝对路径 |
| image_hash | str | SHA256 哈希（去重 key） |
| embedding | ndarray(512,) | L2 归一化 CLIP 向量 |
| metadata | dict | 可选的额外信息 |
| indexed_at | float | time.time() 索引时间戳 |

CLIPConfig:
| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| model_name | str | openai/clip-vit-base-patch32 | 模型标识 |
| device | str | auto | cuda/cpu |
| batch_size | int | 1 | 批量编码大小 |
| cache_size | int | 1000 | LRU 缓存容量 |
| max_image_mb | int | 10 | 单张图像最大大小 |

---

## 4. WhisperTranscriber (whisper_transcriber.py) — 完整实现规格

### 4.1 状态机

UNLOADED → LOADING → READY ⇄ TRANSCRIBING → ERROR

### 4.2 __init__(model_size='tiny', device=None, compute_type='int8')

参数:
| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| model_size | str | 'tiny' | tiny(39MB)/base(74MB)/small(244MB)/medium(769MB)/large(1.5GB) |
| device | str | 'cpu' | Whisper 推荐 CPU（tiny 在 CPU 上已足够快） |
| compute_type | str | 'int8' | int8 量化以减小内存占用 |

### 4.3 load_model()

职责: 加载 Whisper 模型。首次调用时下载模型文件。

处理逻辑:
第一步，状态迁移至 LOADING。
第二步，调用 whisper.load_model(self.model_size, device=self.device, in_memory=True)。模型从 HuggingFace Hub 下载到本地缓存目录（~/.cache/whisper/）。tiny 模型约 39MB，下载时间取决于网络。
第三步，状态迁移至 READY。
第四步，若网络不通或磁盘不足，状态迁移至 ERROR，抛出 ERR-MOD-004。

### 4.4 transcribe(audio_path, language=None, task='transcribe')

职责: 将音频文件转录为文本。

处理逻辑:
第一步，状态检查——READY 才可转录。
第二步，格式验证——支持 WAV、MP3、FLAC、M4A。检查文件扩展名和文件头 magic bytes。不支持的格式抛出 ERR-MOD-005，建议用 ffmpeg 转换。
第三步，时长检查——使用 wave 模块或 ffmpeg probe 获取音频时长。超过 1800 秒（30 分钟）抛出 ERR-MOD-006。对于 tiny 模型，超过 30 秒后转录质量显著下降，因此生产建议限制在 30 秒以内或分段处理。
第四步，加载音频——whisper.load_audio(audio_path) 返回 float32 数组，自动重采样至 16kHz 单声道。这是 Whisper 的固定输入要求。
第五步，状态迁移至 TRANSCRIBING。记录开始时间。
第六步，调用 model.transcribe(audio, language=language, task=task, fp16=False, no_speech_threshold=0.6)。no_speech_threshold 是静音检测阈值——若模型判断为静音概率 > 0.6，返回空文本。
第七步，构建 Transcript 对象——text 为完整转录文本，segments 为分段列表（每段含 start、end、text、confidence），language 为检测到的语言代码，duration 为原始音频秒数。
第八步，后处理——若 transcript.text 为空且音频非静音，设置 confidence=0.1 并标记 has_background_noise=True。若检测到多说话人，估计 speaker_count（基于语音特征变化）。
第九步，状态迁移回 READY。返回 Transcript。

### 4.5 transcribe_and_embed(audio_path)

职责: 转录音频并将其文本编码为嵌入向量，用于语义检索。

处理逻辑: 先调用 transcribe() 获得 Transcript。然后将 transcript.text 通过外部嵌入模型（all-MiniLM-L6-v2）编码为 384 维向量。返回 (Transcript, embedding)。

### 4.6 关键数据结构

Transcript:
| 字段 | 类型 | 说明 |
|------|------|------|
| text | str | 完整转录文本 |
| segments | list[dict] | 分段，每段含 start/end/text/confidence |
| language | str | 语言代码（zh/en/ja 等） |
| confidence | float | 转录置信度 [0, 1] |
| duration | float | 音频时长（秒） |
| has_background_noise | bool | 背景噪声标志 |

WhisperConfig:
| 字段 | 默认值 | 说明 |
|------|--------|------|
| model_size | 'tiny' | tiny 最轻量，适合内存受限环境 |
| device | 'cpu' | CPU 推理已足够 |
| compute_type | 'int8' | 量化方案 |
| max_duration_sec | 1800 | 最大音频长度 |
| language | None | None=自动检测 |

关联测试: TC-WHIS-001 到 TC-WHIS-010

---

## 5. CodeASTParser (code_ast.py) — 完整实现规格

### 5.1 状态机

UNINITIALIZED → PARSING → ANALYZING → READY → ERROR

### 5.2 __init__(languages=None)

参数: languages 为要初始化的语言列表，默认 ['python', 'javascript', 'typescript', 'go', 'rust', 'sql']。

处理逻辑:
第一步，为每种语言创建 tree-sitter Language 对象和 Parser 实例。tree-sitter 的 Language 需要从编译好的 .so/.dll 文件加载——可以通过 pip install tree-sitter-languages 获取预编译的语言包。
第二步，状态迁移至 READY。

### 5.3 parse(code, language)

职责: 将代码字符串解析为 AST JSON。

处理逻辑:
第一步，检查 language 是否在 self.parsers 中。若不在则返回 text_only_mode=True——降级为纯文本嵌入，不进行 AST 分析。
第二步，截断——若 code 超过 5000 字符，截取前 5000 字符并记录截断标记。
第三步，状态迁移至 PARSING。调用 parser.parse(bytes(code, 'utf8'))。若抛出异常（语法错误），捕获并判断严重程度——轻微错误（如缺少分号、多余逗号）返回 partial AST 加 warning（含错误节点和行号），严重错误（如括号完全不匹配）抛出 ERR-MOD-008。
第四步，状态迁移至 ANALYZING。递归遍历 AST 树——使用 tree-sitter 的 Query API 匹配感兴趣的模式。提取函数定义（节点类型 function_definition/method_definition，提取名称、参数列表、返回值类型、装饰器、起始行号）、类定义（节点类型 class_definition，提取名称、父类列表、方法列表、类变量）、导入语句（import_statement/import_from_statement，提取模块名和导入项）、函数调用（call_expression，提取被调用函数名和参数数量）。
第五步，生成结构向量——基于 AST 的统计特征计算 384 维向量。特征包括函数数量、类数量、最大嵌套深度（遍历所有节点计算深度）、平均函数长度、各类节点占比分布（用直方图编码）。这个向量反映了代码的"结构指纹"——两个功能相似但实现不同的函数会有不同的结构向量。
第六步，状态迁移至 READY。返回 ASTNode JSON。

### 5.4 关键数据结构

ASTNode:
| 字段 | 类型 | 说明 |
|------|------|------|
| type | str | 节点类型（如 function_definition） |
| name | str | 节点名称（如函数名） |
| children | list[ASTNode] | 子节点列表 |
| start_line | int | 起始行号 |
| end_line | int | 结束行号 |
| metadata | dict | 额外信息（参数列表、返回类型等） |

CodeEmbedding:
| 字段 | 类型 | 说明 |
|------|------|------|
| snippet_hash | str | 代码片段的 SHA256 |
| ast_structure_vector | ndarray(384,) | 结构向量 |
| text_vector | ndarray(384,) | 纯文本嵌入（降级方案） |
| language | str | 编程语言 |

关联测试: TC-AST-001 到 TC-AST-010

---

## 6. CrossModalFusion (cross_modal.py) — 完整实现规格

### 6.1 状态机

IDLE → ROUTING → FETCHING → RANKING → DONE → IDLE

### 6.2 search(query, modalities='all', top_k=10, weights=None)

职责: 跨模态混合检索，协调文本、图像、音频、代码四个后端的并行检索并融合排序。

处理逻辑（完整 8 步）:
第一步，状态迁移至 ROUTING。解析 modalities——'all' 展开为 ['text', 'image', 'audio', 'code']。单个字符串如 'image' 保持原样。
第二步，模态路由——分析 query 的特征以优化检索策略。若 query 包含"图片""图表""截图""架构图"等关键词，提升 image 模态的权重。若 query 包含"录音""会议""语音"等关键词，提升 audio 模态的权重。若 query 包含"函数""类""代码"等关键词，提升 code 模态的权重。
第三步，构造任务列表——对每个选中的模态，创建对应的检索任务。text 对应 semantic_search(query, top_k×2)，image 对应 clip.search_by_text(query, top_k×2)，audio 对应在 audio_transcripts 表上的文本匹配，code 对应 AST 结构搜索 + 文本匹配。
第四步，状态迁移至 FETCHING。并行执行所有检索任务——使用 concurrent.futures.ThreadPoolExecutor，max_workers=4（每种模态一个线程）。收集所有返回结果和异常。若某个模态抛出异常（如 CLIP 未加载），跳过该模态并记录警告日志。
第五步，状态迁移至 RANKING。加权融合——默认权重: text=0.4, image=0.3, audio=0.15, code=0.15。计算 fusion_score = sum(w_modality × normalized_score for each modality)。normalized_score 的归一化——将每个模态的原始分数除以该模态的最高分，使不同模态的分数可比较。
第六步，去重——同一 memory_id 可能被多个模态命中（如一条文本记忆同时被文本和代码模态找到）。去重规则——保留 fusion_score 最高的那条，记录哪些模态命中了这条记忆。
第七步，排序——按 fusion_score 降序，取前 top_k 条。
第八步，状态迁移至 DONE。返回 FusionResult 列表。

### 6.3 降级链

| 降级级别 | 条件 | 行为 |
|:---:|------|------|
| L0 | 全部四个后端正常 | 融合检索 |
| L1 | CLIP 不可用 | 跳过 image 模态，text+audio+code |
| L2 | CLIP + Whisper 不可用 | 仅 text+code |
| L3 | 所有后端不可用 | FTS5 纯文本搜索（最后防线） |

### 6.4 关键数据结构

FusionResult:
| 字段 | 类型 | 说明 |
|------|------|------|
| item_id | str | 记忆 UUID |
| modality_hits | list[str] | 哪些模态命中了这条记忆 |
| text_score | float | 文本模态得分 |
| image_score | float | 图像模态得分 |
| fusion_score | float | 融合分数（排序依据） |
| rank | int | 最终排名 |
| content_preview | str | 记忆内容预览 |

关联测试: TC-CM-001 到 TC-CM-008

---

## 7. MCPServer (server.py) — 完整实现规格

### 7.1 15 Tools 注册

使用 FastMCP 的 @mcp.tool() 装饰器注册 15 个工具。每个工具对应 MemoryForgeDB 或 CLIPRetriever 或 WhisperTranscriber 或 CrossModalFusion 的一个方法。工具分发的核心逻辑——接收 JSON-RPC 请求，解析 method 字段，在注册表中查找对应的处理函数，提取 params 参数，调用处理函数，序列化返回值。

工具列表:
1. memory_create → remember_fact
2. memory_read → read_memory
3. memory_update → update_memory
4. memory_delete → forget(permanent=False)
5. memory_delete_permanent → forget(permanent=True)
6. memory_search → search_memory
7. memory_queue_add → queue_add
8. memory_queue_process → queue_process
9. memory_export → export_memories
10. memory_import → import_memories
11. entity_create → create_entity
12. entity_link → link_entity
13. memory_stats → get_stats
14. memory_create_image → remember_visual + clip.encode_image
15. memory_create_audio → remember_audio + whisper.transcribe_and_embed
16. memory_search_cross_modal → cross_modal.search

### 7.2 6 Resources 注册

使用 FastMCP 的 @mcp.resource() 装饰器注册 6 个资源。每个资源支持 read 方法（GET）和 subscribe 方法（变更推送）。

资源列表:
1. memory://{uuid} → read_memory
2. entity://{name} → entity_read
3. queue://status → queue_status
4. stats://summary → get_stats
5. memory://image/{uuid} → read_visual_memory
6. memory://audio/{uuid} → read_audio_memory

### 7.3 请求生命周期

每个 MCP 请求经历以下阶段——STDIO 接收 JSON 字符串 → json.loads 解析 → 提取 method 和 params → 参数验证（类型检查、范围检查）→ 调用处理函数 → 捕获异常并映射为 MCP 错误码 → 序列化返回值为 JSON → STDIO 发送。

请求上下文——从 MCP Client 的 initialize 消息中提取 client_name 和 client_version，作为 agent_id 写入审计日志。从请求中提取 entity_id 参数，强制绑定到所有数据库查询。

---

## 8. ForgetScheduler (scheduler.py) — 完整实现规格

### 8.1 L1 内联 TTL 扫描

触发: 每次 recall_* 调用前自动执行。

算法:
第一步，计算过期条件——SELECT rowid FROM memories WHERE entity_id=? AND state='HOT' AND (julianday('now') - julianday(created_at)) * 86400 > ttl_days * 86400。对 confidence < 0.3 的记忆，实际 TTL 为 ttl_days / 2。
第二步，批量更新——UPDATE memories SET state='EXPIRED', updated_at=CURRENT_TIMESTAMP WHERE rowid IN (...) 。
第三步，写入审计日志——对每条过期记忆 INSERT audit_log。

性能: 使用索引 idx_memories_entity_state 在最坏情况（100 万条记忆）下扫描时间 < 50ms。

### 8.2 L2 内联访问衰减扫描

触发: 与 L1 同次调用。

算法:
第一步，查询所有 HOT 记忆——SELECT rowid, last_recalled_at FROM memories WHERE entity_id=? AND state='HOT'。
第二步，逐条计算访问衰减分数——days_since = (now - last_recalled_at).days；score = exp(-0.05 × days_since)。无需查询全部字段——只取 rowid 和 last_recalled_at。
第三步，标记衰减——UPDATE memories SET state='WARM' WHERE rowid IN (...) AND score < 0.1。score < 0.1 大约对应 46 天未访问。
第四步，写入审计日志。

### 8.3 L3 整合扫描

触发: scan_counter.write_count >= scan_trigger_count（默认 100）。

算法:
第一步，SELECT entity_id, GROUP_CONCAT(content, ' | ') FROM memories WHERE state='HOT' AND type='semantic' GROUP BY entity_id HAVING COUNT(*) >= l3_threshold（默认 5）。
第二步，对每个 entity，将相似记忆分组送入 LLM——prompt 为"将以下相关事实合并为一条摘要"，temperature=0.3，max_tokens=200。LLM 返回合并后的摘要文本。
第三步，若 LLM 不可用，降级为规则合并——取最新记忆为主，附加其余记忆的关键词。这种方法不优雅但保证了基本功能。
第四步，INSERT 新 MERGED 记忆——type='semantic', state='HOT', content=LLM 摘要或规则合并文本, merged_from=原记忆 ID 的 JSON 数组。
第五步，UPDATE 原记忆 state='WARM'，设置 merged_from 为反向引用。
第六步，RESET scan_counter.write_count = 0。
第七步，INSERT audit_log。

### 8.4 L4 概念抽取扫描

触发: 与 L3 同一次扫描（L3 完成后自动执行 L4）。

算法:
第一步，SELECT embedding FROM memories WHERE state='HOT' AND type='semantic' LIMIT 1000。
第二步，层次聚类——使用 scipy.cluster.hierarchy，cosine distance，threshold=0.85。聚类大小 ≥ l4_threshold（默认 20）的才进入下一步。
第三步，对每个聚类送入 LLM——prompt 为"为以下相关记忆命名一个概念（≤15字）并描述（≤50字）"，temperature=0.3。LLM 返回 concept_name 和 description。
第四步，若 LLM 不可用，使用聚类中心最近的记忆 content 作为概念名称。
第五步，INSERT concept_nodes——name, description, member_count, cluster_id, entity_id。

### 8.5 L5 过程蒸馏扫描

触发: 与 L3 同一次扫描。

算法:
第一步，SELECT summary, outcome, outcome_success FROM memories WHERE state='HOT' AND type='episodic' GROUP BY entity_id HAVING COUNT(*) >= l5_threshold（默认 50）。
第二步，送入 LLM——prompt 为"分析以下事件序列，提炼出用户的行为模式和决策规则"，temperature=0.3。LLM 返回 pattern_name, condition, action。
第三步，若 LLM 不可用，跳过 L5（程序记忆的提炼是可选的，不影响核心功能）。
第四步，INSERT procedural_memories——pattern_name, condition, action, confidence=pattern_purity, supporting_episodes=样本数。

---

## 9. LLMClient (llm.py) — 完整实现规格

### 9.1 状态机

IDLE → CALLING → RETRYING → DEGRADED → IDLE

### 9.2 Fallback 链实现


DeepSeek v4-pro (primary)
  ｜—— 超时 30s → retry 1s later → retry 4s later
  ｜—— 3次全失败 → 
DashScope qwen-max (fallback 1)
  ｜—— 超时 30s → retry 1s later
  ｜—— 失败 →
return None (caller handles degradation)

### 9.3 Provider 抽象

每个 Provider 实现统一接口——chat(messages, model, temperature, max_tokens) → str | None。health() → {'status': 'healthy'|'degraded'|'down', 'latency_ms': int}。

DeepSeekProvider 的 endpoint 为 https://api.deepseek.com/v1/chat/completions，model 为 deepseek-chat。DashScopeProvider 的 endpoint 为 https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions，model 为 qwen-max。

API Key 从环境变量读取，脱敏后记录日志（sk-***）。请求体包含 messages、model、temperature、max_tokens、stream=False。超时设置——connect timeout 10s, read timeout 60s。

### 9.4 Token 成本跟踪

每次调用后记录——provider、model、prompt_tokens、completion_tokens、total_tokens、cost（基于各 Provider 的定价计算）。DeepSeek v4-pro 约 ¥1/百万 Token，DashScope qwen-max 约 ¥2/百万 Token。日志输出格式——[LLM] provider=deepseek tokens=1234 cost=¥0.0012 duration=1.2s。

---

## 10. WebPanel (web.py) — 完整实现规格

### 10.1 HTTP Server

使用 Python 标准库 http.server 或轻量的 aiohttp。路由通过正则匹配分发——/health → health_handler, /api/v1/memories → memories_handler, /api/v1/entities → entities_handler, /api/v1/stats → stats_handler, /api/v1/queue → queue_handler。静态文件 /panel/* 映射到 templates/ 目录，用于前端页面。

认证——从 Authorization header 提取 Bearer token，与服务器启动时配置的 EVLEVEN_API_TOKEN 比对。不匹配返回 401。

分页——支持 ?offset=0&limit=50 参数，max limit=200。响应 header 包含 X-Total-Count 表示总数。

### 10.2 WebSocket

每个 entity_id 对应一个独立的 WebSocket channel。连接时验证 token。支持的事件——memory.created、memory.updated、memory.forgotten、stats.changed、review.new、l3_completed、l4_completed、l5_completed、alert。事件通过 publish/subscribe 模式分发——server 内部维护一个 dict，key=entity_id, value=list of websocket connections。

---

## 11. 线程安全模型

| 组件 | 线程策略 | 同步机制 |
|------|---------|----------|
| MemoryForgeDB | 单连接 + WAL | 所有 DB 操作串行化通过主连接，WAL 允许读并发 |
| CLIPRetriever | 单实例 | torch.no_grad() 内推理线程安全 |
| WhisperTranscriber | 单实例 | 同 CLIP |
| CodeASTParser | 无状态 | 每次调用创建新的 Parser 实例 |
| CrossModalFusion | 单实例 | 内部使用 ThreadPoolExecutor，结果收集线程安全 |
| ForgetScheduler | 主线程 inline | 与 CRUD 共享同一个连接，天然串行 |
| LLMClient | 多实例可并发 | requests.Session 线程安全 |
| WebPanel | 独立线程 | 独立 DB 连接（只读），写操作委托给主连接 |

---

## 12. 错误传播路径（完整 ASCII 图）


用户请求 → MCPServer.tool_handler()
              ｜
              ├─→ MemoryForgeDB.some_method()
              ｜     ｜→ SQLite error
              ｜     ｜   ├─ SQLITE_BUSY → retry (最多 2 次, 间隔 100ms)
              ｜     ｜   ├─ SQLITE_CORRUPT → state=ERROR, 返回 ERR-DB-004
              ｜     ｜   └─ SQLITE_FULL → 返回 ERR-DB-003
              ｜     └→ 正常返回 → 序列化 JSON → STDIO 返回给 Client
              ｜
              ├─→ CLIPRetriever.encode_image()
              ｜     ｜→ ERR-MOD-001 (未加载) → CrossModalFusion 跳过 image
              ｜     └→ 正常 → 512-dim vector
              ｜
              ├─→ WhisperTranscriber.transcribe()
              ｜     ｜→ ERR-MOD-004/005/006 → 返回错误给 Client
              ｜     └→ 正常 → Transcript
              ｜
              └─→ LLMClient.chat()  [via ForgetScheduler]
                    ｜→ DeepSeek 超时 → retry → DashScope → retry
                    ｜→ 全部失败 → return None
                    └→ ForgetScheduler 收到 None → 规则降级 → 继续

---

## 13. 启动与关闭序列

启动: 
1. Config 读取所有环境变量，验证必填项
2. MemoryForgeDB.__init__ → 创建/打开 DB → 初始化 Schema（15 表 + 索引 + 触发器）
3. EmbedModel.load('all-MiniLM-L6-v2') → 加载 22MB 嵌入模型
4. 可选: CLIPRetriever.load_model() → 加载 150MB CLIP
5. 可选: WhisperTranscriber.load_model() → 加载 39MB Whisper tiny
6. 可选: CodeASTParser.__init__() → 初始化 tree-sitter
7. LLMClient.health_check() → 验证 DeepSeek + DashScope 连通性
8. ForgetScheduler.__init__() → 读取阈值配置
9. 可选: WebPanel.start() → 启动 HTTP server on port 8765
10. FastMCP.register_tools(15) + register_resources(6)
11. mcp.run(transport='stdio') → 开始接受连接

关闭:
1. 收到 SIGTERM/SIGINT
2. 停止接受新 MCP 连接
3. 等待 ForgetScheduler 当前扫描完成（最多 30s）
4. 刷新 WebPanel WebSocket 待发送事件
5. WebPanel.stop() → 关闭 HTTP server
6. WAL checkpoint → PRAGMA wal_checkpoint(TRUNCATE)
7. 可选: CLIPRetriever.unload() → 释放 GPU 内存
8. 可选: WhisperTranscriber.unload()
9. MemoryForgeDB.close() → 自动 WAL checkpoint → 关闭连接
10. exit(0)

---

## 关联文档

| 文档 | 章节 | 关系 |
|------|------|------|
| PRD-Core.md | §6 MCP 工具设计 | 定义 15 个工具的输入输出契约 |
| ADD.md | §2 ADR 决策 | 所有技术选型的架构依据 |
| Appendix-B.md | §1 API 规格 | 每个工具的参数表和错误码定义 |
| Appendix-D.md | §3 六型数据模型 | 所有表的字段定义和约束 |
| TST.md | §各模块 | 每个模块的单元测试用例引用 |
| DEP.md | §2 错误模式 | 生产故障的诊断和修复 |

---

## 版本历史

| 版本 | 日期 | 变更 | 作者 |
|------|------|------|------|
| v1.0 | 2026-07-31 | 初始深度实现规格，10 组件完整定义 | evleven full-pipeline v2.21 |


---

## 附录 A: 每个模块的完整函数伪代码

### A.1 db.py — remember_fact 完整伪代码

函数签名: remember_fact(content: str, entity_id: str, confidence: float = 0.5, tags: list = None, source: str = 'user_input') -> dict

第 1 步，参数校验模块。首先检查 content——若 content 为 None 或调用 .strip() 后为空字符串，抛出 ValidationError(code='ERR-VAL-001', message='content must not be empty')。然后检查 entity_id——若为 None 或空字符串，同样抛出 ERR-VAL-001，message 为 'entity_id must not be empty'。接着检查 confidence——若 confidence < 0.0 或 confidence > 1.0，抛出 ValidationError(code='ERR-VAL-002', message=f'confidence must be in [0.0, 1.0], got {confidence}')。最后标准化 tags——若 tags 为 None，设为空列表 []；若 tags 中的任何元素超过 50 字符，截断到 50 字符。

第 2 步，去重查询。构造 SQL——SELECT id, confidence, state FROM memories WHERE entity_id = ? AND content = ? AND state != 'EXPIRED' ORDER BY updated_at DESC LIMIT 1。使用参数 (entity_id, content.strip()) 执行查询。若 cursor.fetchone() 返回行——说明这是重复记忆。此时比较新旧置信度: new_confidence = max(existing_confidence, confidence)。若 new_confidence > existing_confidence，执行 UPDATE memories SET confidence = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?。INSERT 一条 audit_log: operation_type='update_dedup', old_value=json.dumps({confidence: old_conf}), new_value=json.dumps({confidence: new_conf})。返回 {status: 'updated', memory_id: existing_id, content_preview: content[:100]}。

第 3 步，准备新记忆数据。生成 UUIDv7——memory_id = str(uuid.uuid4())。设置当前时间戳——now = datetime.now(timezone.utc).isoformat()。序列化 tags——tags_json = json.dumps(tags, ensure_ascii=False)。根据 confidence 决定初始 state——若 confidence < 0.1: state = 'COLD'（极低置信度直接进入冷状态）；若 confidence < 0.3: state = 'HOT' 但 ttl_days 折半（因为低置信度加速过期）；其他: state = 'HOT', ttl_days = 90。

第 4 步，数据库事务。执行 self.db.execute('BEGIN IMMEDIATE')。尝试执行以下所有步骤，若任何步骤失败，执行 self.db.rollback() 并重新抛出异常。

第 5 步，INSERT 记忆记录。构造 INSERT 语句——INSERT INTO memories(id, entity_id, type, content, category, confidence, source, tags, state, ttl_days, created_at, updated_at, last_recalled_at, metadata) VALUES(?, ?, 'semantic', ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, '{}')。参数为 (memory_id, entity_id, content.strip(), confidence, source, tags_json, state, ttl_days, now, now, now)。执行 cursor.execute()。

第 6 步，生成文本嵌入。尝试 import sentence_transformers，调用 model = SentenceTransformer('all-MiniLM-L6-v2') 获取嵌入模型。执行 embedding = model.encode(content.strip(), normalize_embeddings=True)。embedding 为 numpy.ndarray，shape=(384,)，dtype=float32。若 sentence_transformers 未安装或模型文件缺失，捕获异常——记录 WARNING 日志 '[WARN] db: embedding model unavailable, memory stored without vector'。embedding 变量设为 None。记忆仍可写入（全文搜索和精确匹配可用），但语义搜索对该记忆无效。

第 7 步，写入向量索引（如果 embedding 生成成功）。获取 memories 表中刚插入行的 rowid——rowid = cursor.lastrowid。若 embedding 不为 None，执行 INSERT INTO vec_memories(rowid, embedding) VALUES(?, ?)。参数为 (rowid, embedding.tobytes())。sqlite-vec 从原始字节自动解析维度（384 维 × 4 字节 = 1536 字节）。

第 8 步，FTS5 自动同步。不执行任何操作——CREATE TRIGGER fts_memories_insert 在 INSERT 时自动触发，将 content 写入 fts_memories 虚拟表。

第 9 步，审计日志。INSERT INTO audit_trail(timestamp, operation_type, target_type, target_id, entity_id, agent_id, old_value, new_value) VALUES(CURRENT_TIMESTAMP, 'create', 'memory', ?, ?, ?, NULL, ?)。参数为 (memory_id, entity_id, source, json.dumps({content: content[:100], confidence: confidence, state: state}))。

第 10 步，更新扫描计数器。执行 UPDATE scan_counter SET write_count = write_count + 1, updated_at = CURRENT_TIMESTAMP WHERE entity_id = ?。若没有匹配行（该 entity 第一次写入），执行 INSERT INTO scan_counter(entity_id, write_count) VALUES(?, 1)。然后读取当前的 write_count——SELECT write_count FROM scan_counter WHERE entity_id = ?。若 write_count >= self.config.scan_trigger_count（默认 100），调用 self._trigger_learning_pipeline(entity_id)。

第 11 步，提交事务。执行 self.db.commit()。记录 INFO 日志——'[INFO] db: memory created, id={memory_id}, type=semantic, entity={entity_id}, confidence={confidence}'。

第 12 步，构造返回字典。返回 {'status': 'stored', 'memory_id': memory_id, 'content_preview': content[:100], 'state': state, 'confidence': confidence, 'created_at': now, 'entity_id': entity_id}。

### A.2 clip_retriever.py — encode_image 完整伪代码

函数签名: encode_image(image_input: Union[str, PIL.Image.Image]) -> np.ndarray

第 1 步，状态检查。若 self._state != 'READY'，抛出 ModalityError(code='ERR-MOD-001', message='CLIP model not loaded. Call load_model() first.')。

第 2 步，加载图像。若 image_input 是字符串（文件路径）——检查 os.path.exists(image_input)，若不存在抛出 ERR-MOD-002: 'Image file not found: {image_input}'。使用 PIL.Image.open(image_input) 加载。若 PIL 抛出 UnidentifiedImageError，抛出 ERR-MOD-002: 'Unsupported or corrupted image format'。若图像 mode 为 'RGBA'（带透明度），转换为 'RGB'——image = image.convert('RGB')。若 image_input 是 PIL.Image.Image 对象——直接使用，同样检查 mode 并转换为 'RGB'。

第 3 步，大小检查。计算图像文件大小——若为文件路径，使用 os.path.getsize(image_input)。若大小超过 self.config.max_image_bytes（默认 10 × 1024 × 1024 = 10MB），抛出 ERR-MOD-003: 'Image too large: {size} bytes, max {max_image_bytes}'。检查图像分辨率——若 image.width > 4096 或 image.height > 4096，发出 WARNING 日志，但继续处理（PIL 和 CLIP 会自动缩放）。

第 4 步，缓存查找。若 image_input 是文件路径——计算 SHA256 哈希: image_hash = hashlib.sha256(open(image_input, 'rb').read()).hexdigest()。若 self._cache 中存在 image_hash——直接返回缓存的 embedding。若 image_input 是 PIL Image 对象——不进行缓存查找（PIL Image 没有稳定的哈希）。

第 5 步，状态迁移。self._state = 'ENCODING'。记录开始时间——start_time = time.time()。

第 6 步，CLIP 编码。self._state = 'ENCODING'。调用 self.processor(images=image, return_tensors='pt')。processor 内部执行——缩放图像到 224×224（CLIP 输入尺寸）、归一化到均值 [0.481, 0.457, 0.408] 和标准差 [0.268, 0.261, 0.275]、转换为 PyTorch Tensor，shape=(1, 3, 224, 224)。将 inputs 移到 self.device。在 torch.no_grad() 上下文中调用 outputs = self.model.get_image_features(**inputs)。outputs shape=(1, 512)。获取 embedding = outputs[0]。L2 归一化: embedding = embedding / embedding.norm(p=2)。转换为 numpy: embedding = embedding.cpu().numpy()。shape=(512,)，dtype=float32。

第 7 步，性能日志。elapsed = (time.time() - start_time) * 1000。若 elapsed > 500ms，发出 WARNING 日志——'[WARN] clip: slow encode, {elapsed:.0f}ms'。若 elapsed > 2000ms，发出 ERROR 日志——'[ERROR] clip: very slow encode, {elapsed:.0f}ms, check CPU/GPU availability'。

第 8 步，写入缓存。若 image_hash 不为空——self._cache[image_hash] = embedding。若 len(self._cache) > self.config.cache_size——删除最旧的条目（OrderedDict.popitem(last=False)）。

第 9 步，状态恢复。self._state = 'READY'。返回 embedding。

### A.3 whisper_transcriber.py — transcribe 完整伪代码

函数签名: transcribe(audio_path: str, language: str = None, task: str = 'transcribe') -> Transcript

第 1 步，状态检查。若 self._state != 'READY': raise ERR-MOD-004。

第 2 步，格式验证。检查文件扩展名——SUPPORTED_FORMATS = ('.wav', '.mp3', '.flac', '.m4a')。若 audio_path 的扩展名不在列表中，抛出 ERR-MOD-005: f'Unsupported audio format: {ext}. Supported: {SUPPORTED_FORMATS}'。

第 3 步，格式转换（如需）。若扩展名为 .mp3 或 .m4a——Whisper 的 load_audio 使用 ffmpeg 后端自动转换，无需手动操作。但需检查 ffmpeg 是否可用——执行 subprocess.run(['ffmpeg', '-version'], capture_output=True)。若返回非 0，抛出 ERR-MOD-005: 'ffmpeg not found. Install ffmpeg for MP3/M4A support.'。

第 4 步，加载音频。调用 audio = whisper.load_audio(audio_path)。返回 numpy.ndarray，shape=(n_samples,)，dtype=float32，采样率自动转为 16000Hz。若抛出异常（文件为空或损坏），包装为 ERR-MOD-005。

第 5 步，时长检查。duration_seconds = len(audio) / 16000。若 duration_seconds > self.config.max_duration_seconds（默认 1800 即 30 分钟），截取前 max_duration_seconds——audio = audio[:max_duration_seconds * 16000]。发出 WARNING 日志: f'[WARN] whisper: audio truncated from {original_duration}s to {max_duration_seconds}s'。

第 6 步，状态迁移。self._state = 'TRANSCRIBING'。记录开始时间。

第 7 步，执行转录。调用 result = self.model.transcribe(audio, language=language, task=task, fp16=False, no_speech_threshold=0.6, logprob_threshold=-1.0, compression_ratio_threshold=2.4)。参数说明——fp16=False: CPU 推理用 float32。no_speech_threshold=0.6: 若模型判断静音概率超过 60%，返回空文本。logprob_threshold: 低于此值的 token 被过滤。compression_ratio_threshold: 压缩比过高（重复文本）时触发截断。

第 8 步，构建 Transcript。提取 result['text']——完整转录文本，如果为空字符串且音频非静音则标记 confidence=0.1。提取 result['segments']——分段列表（每段含 id/start/end/text/confidence/tokens）。提取 result['language']——ISO 639-1 语言代码（如 zh/en/ja）。计算 confidence——所有 segments 的 confidence 的平均值（若 result 中有 avg_logprob 也可以用）。duration = self._audio_duration（第 5 步记录的值）。

第 9 步，后处理——背景噪声检测。若 transcript.confidence < 0.5 且 duration_seconds > 2（极短音频可能是噪声），标记 has_background_noise=True。若 transcript.text 长度 < 5 且 confidence > 0.8（极短但高置信可能是单字回答），标记 has_background_noise=False。

第 10 步，说话人估计。简单启发式——如果转录文本中包含常见的对话标记（如 '他说'/'她说'/'然后他说' 或引号交替），推测 speaker_count >= 2。这不是精确的说话人分离（需要 pyannote.audio 等专门库），只是粗略估计。记录在 transcript.speaker_count 中。

第 11 步，状态恢复。self._state = 'READY'。记录耗时日志。返回 transcript。

### A.4 cross_modal.py — search 完整伪代码

函数签名: search(query: str, modalities: str = 'all', top_k: int = 10, weights: dict = None) -> list[FusionResult]

第 1 步，状态迁移。self._state = 'ROUTING'。

第 2 步，解析 modalities。若 modalities == 'all'——target_modalities = ['text', 'image', 'audio', 'code']。否则——target_modalities = [m.strip().lower() for m in modalities.split(',')]。过滤不支持的模态——VALID_MODALITIES = {'text', 'image', 'audio', 'code'}。target_modalities = [m for m in target_modalities if m in VALID_MODALITIES]。

第 3 步，模态路由和权重调整。默认权重——DEFAULT_WEIGHTS = {'text': 0.40, 'image': 0.30, 'audio': 0.15, 'code': 0.15}。query 关键词检测——VISUAL_KEYWORDS = ['图片', '图像', '图表', '架构图', '截图', '照片', '流程图', '示意图', 'diagram', 'chart', 'image', 'photo']。若 query 包含任何视觉关键词，提升 image 权重——weights['image'] = min(weights['image'] + 0.15, 0.50)，相应降低其他权重以保持总和为 1.0。AUDIO_KEYWORDS = ['音频', '录音', '会议', '语音', '对话', '讨论']，同理处理 audio 权重。CODE_KEYWORDS = ['代码', '函数', '类', 'API', '接口', 'bug', '错误']，同理处理 code 权重。

第 4 步，状态迁移。self._state = 'FETCHING'。

第 5 步，并行检索。创建 ThreadPoolExecutor(max_workers=len(target_modalities))。对每个 target_modality 提交任务——'text': self.db.search_memory(query, top_k=top_k*2)。'image': self.clip.search_by_text(query, top_k=top_k*2)（若 CLIP 可用，不可用则返回空列表）。'audio': self.db.search_audio_transcripts(query, top_k=top_k*2)（在 audio_transcripts 表上做 FTS5 匹配）。'code': self.db.search_code_memory(query, top_k=top_k*2)（AST + FTS5）。使用 as_completed 等待所有任务完成，收集结果和异常。若某个模态抛出异常（如 ERR-MOD-001），记录 WARNING 日志，该模态的结果为空列表。

第 6 步，标准化分数。对每个模态的结果，计算该模态的最高分 max_score。每条结果 normalized_score = raw_score / max_score（如果 max_score > 0）。这确保了跨模态的分数有可比性。

第 7 步，加权融合。创建字典 all_results = {}（key=memory_id, value=FusionResult）。对每个模态的结果——for result in modal_results: 若 result.memory_id 不在 all_results 中，创建新 FusionResult。更新对应模态的分数——如对 text 模态: fusion_result.text_score = normalized_score。fusion_result.fusion_score 加上 weights[modality] × normalized_score。fusion_result.modality_hits 中记录此模态。

第 8 步，状态迁移。self._state = 'RANKING'。

第 9 步，排序和截取。将 all_results.values() 转为列表。按 fusion_score 降序排列。取前 top_k 条。为每条设置 rank——1-based 排名。

第 10 步，状态迁移。self._state = 'DONE'。返回排序后的 FusionResult 列表。

### A.5 scheduler.py — trigger_learning_pipeline 完整伪代码

函数签名: trigger_learning_pipeline(entity_id: str) -> dict

第 1 步，L3 整合扫描。执行 SQL——SELECT GROUP_CONCAT(content, ' ||| ') as combined, COUNT(*) as cnt FROM memories WHERE entity_id = ? AND state = 'HOT' AND type = 'semantic' GROUP BY entity_id HAVING COUNT(*) >= ?。参数为 (entity_id, self.config.l3_threshold)。若结果为空（该 entity 的 HOT 语义记忆不足阈值），跳到第 4 步的 L4 扫描。若有结果，对每行（代表一组相似记忆）执行 LLM 整合。

第 2 步，LLM 整合每次迭代。构造 messages: [{'role': 'system', 'content': '你是一个记忆整合助手。将以下相似的事实合并为一条简洁的摘要，保留关键信息和数值。输出纯文本即可。'}, {'role': 'user', 'content': f'请合并以下 {cnt} 条相关记忆: \n{combined}'}]。调用 result = self.llm.chat(messages=messages, model='deepseek-chat', temperature=0.3, max_tokens=200)。若 result 为 None（LLM 全 down），进入规则降级——取第一条记忆的 content 作为基础，追加其他记忆中出现次数 ≥ 2 的关键词。记录日志 [WARN] scheduler: L3 consolidation using rule-based fallback。

第 3 步，存储整合结果。生成新 memory_id。INSERT 新 MERGED 记忆——type='semantic', state='HOT', content=result, confidence=avg(original_confidences), merged_from=json.dumps(original_memory_ids)。UPDATE 原记忆——SET state='WARM', merged_from=new_memory_id, updated_at=CURRENT_TIMESTAMP。INSERT audit_log——operation_type='l3_merge', details=json.dumps({merged_count: cnt})。记录 merged_count。

第 4 步，L4 概念抽取扫描。执行 SQL——SELECT embedding FROM memories WHERE entity_id = ? AND state = 'HOT' AND type = 'semantic' LIMIT 1000。参数为 (entity_id,)。将 embedding BLOB 转为 numpy 数组（每个 384 维）。若样本数 < self.config.l4_threshold（默认 20），跳到第 7 步。

第 5 步，层次聚类。使用 scipy.cluster.hierarchy——linkage(embeddings, method='average', metric='cosine')。执行 fcluster(linkage_matrix, t=0.15, criterion='distance')——余弦距离 < 0.15 的归为一类。统计每个聚类的大小。筛选 size >= self.config.l4_threshold 的聚类。

第 6 步，LLM 命名。对每个有效聚类——选取聚类中心最近的前 5 条记忆 content 作为样本。构造 prompt: '为以下相关记忆命名一个概念（≤15字）并用一句话描述（≤50字）\n' + '\n'.join(samples)。调用 LLM chat（temperature=0.3, max_tokens=100）。若 LLM 不可用，取聚类中心最近的 content 的前 15 字作为名称。INSERT concept_nodes——name, description, cluster_id, member_count, entity_id, embedding_center（聚类中心的 embedding）。

第 7 步，L5 过程蒸馏扫描。执行 SQL——SELECT summary, outcome, outcome_success FROM memories WHERE entity_id = ? AND type = 'episodic' AND state = 'HOT' GROUP BY entity_id HAVING COUNT(*) >= ?。参数为 (entity_id, self.config.l5_threshold（默认 50）)。若结果为空，跳到第 9 步。

第 8 步，LLM 蒸馏。构造 prompt: '分析以下事件序列，提炼出用户的行为模式。输出格式——模式名称: [≤15字]\n触发条件: [描述]\n行为: [描述]\n置信度: [0-1]'。temperature=0.2（更低温度以获得更确定的输出）。解析 LLM 输出提取 pattern_name, condition, action, confidence。计算 pattern_purity——所有输入事件中匹配该模式的比例。INSERT procedural_memories——pattern_name, condition, action, confidence=pattern_purity, supporting_episodes=total_count, success_rate=success_count/total_count。

第 9 步，重置扫描计数器。执行 UPDATE scan_counter SET write_count = 0, last_l3_scan_at = CURRENT_TIMESTAMP WHERE entity_id = ?。 

第 10 步，返回汇总。返回 {'merged_count': merged, 'concept_count': concepts, 'procedure_count': procedures, 'llm_used': llm_was_available}。

---

## 附录 B: 关键配置常量和默认值

| 常量名 | 默认值 | 说明 |
|--------|--------|------|
| DEFAULT_TTL_SEMANTIC | 90 天 | 语义记忆默认 TTL |
| DEFAULT_TTL_EPISODIC | 30 天 | 情景记忆默认 TTL |
| DEFAULT_TTL_PROCEDURAL | 365 天 | 程序记忆默认 TTL |
| DEFAULT_TTL_VISUAL | 180 天 | 视觉记忆默认 TTL |
| DEFAULT_TTL_AUDIO | 90 天 | 音频记忆默认 TTL |
| DEFAULT_TTL_CODE | 365 天 | 代码记忆默认 TTL |
| L2_DECAY_RATE | 0.05 | L2 衰减率常数 |
| L2_ACCESS_THRESHOLD | 0.1 | L2 触发衰减的分数阈值 |
| L2_INACTIVE_DAYS | 7 | L2 至少 7 天未访问才衰减 |
| SCAN_TRIGGER_COUNT | 100 | 触发 L3-L5 的写入次数 |
| L3_THRESHOLD | 5 | L3 整合的最少相似记忆数 |
| L4_THRESHOLD | 20 | L4 聚类的最少样本数 |
| L5_THRESHOLD | 50 | L5 蒸馏的最少情景数 |
| MAX_CONTENT_LENGTH | 2000 | 文本记忆最大字符数 |
| MAX_CODE_LENGTH | 5000 | 代码记忆最大字符数 |
| MAX_IMAGE_SIZE | 10MB | 图像最大文件大小 |
| MAX_AUDIO_DURATION | 1800s | 音频最大时长 |
| FUSION_WEIGHT_TEXT | 0.40 | 跨模态融合文本权重 |
| FUSION_WEIGHT_IMAGE | 0.30 | 跨模态融合图像权重 |
| FUSION_WEIGHT_AUDIO | 0.15 | 跨模态融合音频权重 |
| FUSION_WEIGHT_CODE | 0.15 | 跨模态融合代码权重 |
| LLM_TIMEOUT_CONNECT | 10s | LLM 连接超时 |
| LLM_TIMEOUT_READ | 60s | LLM 读取超时 |
| LLM_MAX_RETRIES | 2 | LLM 最大重试次数 |
| LLM_RETRY_DELAY_BASE | 1s | LLM 重试基础延迟 |
| EMBEDDING_CACHE_SIZE | 10000 | 文本嵌入 LRU 缓存容量 |
| CLIP_CACHE_SIZE | 1000 | CLIP 图像嵌入 LRU 缓存容量 |
| STATS_CACHE_TTL | 60s | 统计端点缓存 TTL |
| ENTITY_CACHE_TTL | 30s | 实体查询缓存 TTL |
| DB_BUSY_TIMEOUT | 5000ms | SQLite 忙等待超时 |
| DB_WAL_CHECKPOINT | 1000 pages | WAL 自动 checkpoint 阈值 |



---

## 附录 C（扩展）: MemoryForgeDB 全函数级深度伪代码

本节针对 db.py 模块中所有公开与内部核心函数，给出逐步骤的、可直接翻译为 Python 代码的完整伪代码。每一节均包含函数签名、完整调用链、全部分支条件、异常处理路径、事务边界、日志与审计触点、性能注意事项。阅读时可将每一步视为一个语句或一个小的语句块。

### C.1 remember_fact 完全展开伪代码（含去重、降置信、事务与触发器联动）

函数签名: remember_fact(content: str, entity_id: str, confidence: float = 0.5, tags: Optional[list] = None, source: str = 'user_input') -> dict

第一步，进入函数体后立即执行参数规范化与校验。取 content_raw = content，若 content_raw 的类型不是 str，则尝试用 str() 强制转换，若转换失败抛出 ERR-VAL-001。定义 norm_content = content_raw.strip()，判断 if len(norm_content) == 0: 抛出 ValidationError(code='ERR-VAL-001', message='content must not be empty after trimming')。对 entity_id 同样执行 strip，判断 if not entity_id: 抛出 ERR-VAL-001，message 为 'entity_id must not be empty'。检查 confidence，if confidence < 0.0 or confidence > 1.0: 抛出 ERR-VAL-002，提示合法区间。执行 clamp 操作——若 tags 为 None 则 tags = []；遍历 tags 的每一项，若标签长度超过 50 字符则截断到 50；若 tags 中的元素不是 str，强制 str()。对 source 执行默认赋值——if not source: source = 'user_input'。

第二步，执行写前去重查询。构造 SQL 常量 DEDUP_SQL = 'SELECT id, confidence, state FROM memories WHERE entity_id = ? AND content = ? AND state NOT IN ("EXPIRED", "MERGED") ORDER BY updated_at DESC LIMIT 1'。使用 cursor.execute(DEDUP_SQL, (entity_id, norm_content)) 查询。调用 row = cursor.fetchone() 获取结果。分支判断——若 row 非空，则命中重复记忆：取 existing_id = row[0]，existing_confidence = row[1]，existing_state = row[2]。计算 effective_confidence = max(existing_confidence, confidence)。若 effective_confidence > existing_confidence 且 existing_state != 'COLD'，则执行 UPDATE memories SET confidence = effective_confidence, updated_at = CURRENT_TIMESTAMP, state = 'HOT' WHERE id = existing_id，因为提高置信度可能让一条即将过期的记忆重新进入活跃状态，让更新后的记忆拥有完整生命周期。随后写入审计日志，operation_type 为 'update_dedup'，target_type 为 'memory'，target_id 为 existing_id，entity_id 为 entity_id，old_value 为 json.dumps({'confidence': existing_confidence})，new_value 为 json.dumps({'confidence': effective_confidence, 'state': 'HOT'})。最后返回 {'status': 'updated', 'memory_id': existing_id, 'content_preview': norm_content[:100], 'state': 'HOT'}。若 row 为空，则继续向下走全新创建路径。

第三步，准备新记录数据。生成 memory_id = str(uuid.uuid4())。生成当前 UTC 时间戳 now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'，保证微秒精度且可排序。序列化标签 tags_json = json.dumps(tags, ensure_ascii=False)。根据 confidence 分支决定初始状态与 TTL——若 confidence < 0.1，state = 'COLD'，ttl_days = 45；若 confidence < 0.3，state = 'HOT'，ttl_days = 45（低置信度 TTL 折半，CONSTRAINTS-02 中的设计决策）；其他情形 state = 'HOT'，ttl_days = 90。

第四步，打开发起写事务。调用 self.begin_transaction()，其内部执行 BEGIN IMMEDIATE 获取排他写锁。从此刻起到 COMMIT 之间所有语句构成一个原子单元。用 try 包裹后续全部写操作，任何异常时 goto FINAL_EXCEPTION 处理。

第五步，插入主表记录。执行 INSERT INTO memories (id, entity_id, type, content, category, confidence, source, tags, state, ttl_days, created_at, updated_at, last_recalled_at, metadata, times_recalled) VALUES (?, ?, 'semantic', ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, '{}', 0)，绑定参数为 (memory_id, entity_id, norm_content, confidence, source, tags_json, state, ttl_days, now, now, now)。执行后取 rowid = cursor.lastrowid，此 rowid 是 SQLite 隐式整型主键，用于连接 vec_memories 虚拟表。

第六步，生成文本嵌入。尝试加载嵌入模型——使用懒加载单例，self._embed_model 首次为空时调用 EmbedModelLoader.get_instance() 加载 all-MiniLM-L6-v2。调用 embedding = self._embed_model.encode(norm_content, normalize_embeddings=True)。此调用返回 numpy.ndarray，shape 为 (embedding_dim,)，即 (384,) 或 (768,)，dtype=float32。若嵌入模型模块缺失或加载失败，分支处理：记录 WARNING 日志 '[WARN][db] embedding model unavailable, memory stored without vector, id=%s'，并把 embedding 置为 None；此分支不阻断主流程，因为全文搜索 FTS5 仍然可用。

第七步，写入向量索引。分支判断——若 embedding 不为 None，执行 INSERT INTO vec_memories (rowid, embedding) VALUES (?, ?)，绑定 (rowid, embedding.tobytes())。sqlite-vec 会按 schema 声明的维度解析字节序列，384 维 float32 恰好为 1536 字节。若第 8 步式 FTS5 由触发器自动完成，本步失败（如向量维度不符）则抛出 ERR-VEC-001，触发回滚。

第八步，FTS5 触发器自动同步。本步骤无显式代码——CREATE TRIGGER fts_memories_insert 在 INSERT 到 memories 后自动执行 INSERT INTO fts_memories(rowid, content) VALUES (new.rowid, new.content)。开发者无需也不应手动写入 FTS5 表，避免双写导致的行 id 不一致。

第九步，写入审计日志。INSERT INTO audit_trail (timestamp, operation_type, target_type, target_id, entity_id, agent_id, old_value, new_value, hash_chain) 计算——hash_chain 取 audit_trail 表中最近一条的 hash_chain 进行 SHA256 级联：prev = SELECT hash_max FROM (SELECT hash_chain FROM audit_trail ORDER BY event_id DESC LIMIT 1)，new_hash = hashlib.sha256((prev or '') + memory_id + now).hexdigest()。new_value = json.dumps({'content': norm_content[:100], 'confidence': confidence, 'state': state})。agent_id 参数取 source。

第十步，更新扫描计数器。执行 upsert——INSERT INTO scan_counter (entity_id, write_count, updated_at) VALUES (?, 1, ?) ON CONFLICT(entity_id) DO UPDATE SET write_count = write_count + 1, updated_at = excluded.updated_at。随后读取 count = SELECT write_count FROM scan_counter WHERE entity_id = ?。若 count >= self.config.scan_trigger_count（默认 100），调用 self.trigger_learning_pipeline(entity_id)，并把 pipeline 的返回值暂存以便合并到最终结果中。

第十一步，提交事务。执行 self.db.commit()。若此前任一步抛出异常，goto FINAL_EXCEPTION——执行 self.db.rollback()，记录 ERROR 日志并重新抛出原异常或包装为 MemoryForgeError。

第十二步，性能与结果组织。记录 INFO 日志 '[INFO][db] memory stored id=%s type=semantic entity=%s conf=%.2f embed=%s'，其中 embed 为 True/False 表示是否成功生成了向量。返回字典 {'status': 'stored', 'memory_id': memory_id, 'content_preview': norm_content[:100], 'state': state, 'confidence': confidence, 'created_at': now, 'entity_id': entity_id}。若第 5 步命中去重分支，返回体的 status 为 'updated'。

### C.2 recall_semantic 完全展开伪代码（含 L1 与 L2 内联扫描）

函数签名: recall_semantic(entity_id: str, limit: int = 10, min_confidence: float = 0.0) -> list

第一步，参数校验。若 limit < 1 或 limit > 50，抛出 ERR-VAL-003，提示 limit 需在 1 到 50 之间。若 min_confidence < 0.0 或 > 1.0，抛出 ERR-VAL-002。规范化 entity_id——strip 后若为空抛出 ERR-VAL-001。

第二步，L1 内联 TTL 扫描。为了性能，将 L1 的条件合并为单个 UPDATE 语句——UPDATE memories SET state = 'EXPIRED', updated_at = CURRENT_TIMESTAMP WHERE entity_id = ? AND state = 'HOT' AND (julianday('now') - julianday(created_at)) > (CASE WHEN confidence < 0.3 THEN ttl_days * 0.5 ELSE ttl_days END)。此单条语句利用 idx_memories_entity_state 索引，先按 entity_id 与 state 定位扫描范围，再在行内做 TTL 判断，最坏情况下百万行扫描低于 50 毫秒。注意 UPDATE 无法返回受影响行 id 列表，因此若需要审计逐条记录，需先 SELECT id FROM memories WHERE entity_id=? AND state='HOT' AND <ttl 条件> 取得 id 列表，再执行 UPDATE ... WHERE id IN (...)。生产实现默认走"先查后更"以保留审计信息，除非开启 fast_l1 配置项（该模式牺牲审计换取极速）。逐条写入审计日志 operation_type='l1_expire'，old_value={'state':'HOT'}，new_value={'state':'EXPIRED','reason':'ttl_expired'}。

第三步，L2 内联访问衰减扫描。首先 SELECT id, last_recalled_at FROM memories WHERE entity_id = ? AND state = 'HOT'，仅取两列以减少内存占用。对每行计算 days_since = (datetime.now(utc) - parse(last_recalled_at)).total_seconds() / 86400。若 days_since >= self.config.l2_inactive_days（默认 7），计算 access_score = math.exp(-0.05 * days_since)。分支判断——若 access_score < self.config.l2_scan_threshold（默认 0.1）且 days_since >= 7，则将该 id 加入 decay_ids 列表。循环结束后，若 decay_ids 非空，执行 UPDATE memories SET state = 'WARM', updated_at = CURRENT_TIMESTAMP WHERE id IN (...) AND state = 'HOT'，绑定一个占位符列表。逐条写入审计日志 operation_type='l2_decay'。

第四步，执行主检索查询。构造 SQL——SELECT id, content, type, state, confidence, tags, created_at, updated_at, last_recalled_at, times_recalled FROM memories WHERE entity_id = ? AND state = 'HOT' AND type = 'semantic' AND confidence >= ? ORDER BY updated_at DESC LIMIT ?。绑定 (entity_id, min_confidence, limit)。执行并取得全部行。

第五步，强化访问。对查询返回的每一行，执行 UPDATE memories SET times_recalled = times_recalled + 1, last_recalled_at = CURRENT_TIMESTAMP WHERE id = ?。此步骤使被访问的记忆在下一次 L2 扫描中 access_score 重置（因为 last_recalled_at 更新），实现"访问强化"。

第六步，组装结果。将每行转换为字典——tags 从 JSON 字符串 json.loads() 解析；category 若为 NULL 保持 None；embedding 不返回（向量体积大且调用方不需要）。最终返回列表，按 updated_at 降序。若查询结果为空但不存在该实体报不报错？——设计为不报错，返回空列表，由上游提示"该实体暂无记忆"。

### C.3 forget 完全展开伪代码（软删除与硬删除双路径）

函数签名: forget(memory_id: str, permanent: bool = False, reason: str = 'user_request') -> dict

第一步，读取目标记忆。执行 SELECT id, entity_id, state, content FROM memories WHERE id = ?。若 fetchone() 返回 None，抛出 ERR-NF-001，message 为 'memory not found: %s'。保存 old_state = row['state']，old_content = row['content'][:100]。

第二步，分支判断 permanent。若 permanent 为 False（默认软删除）——生成新时间戳 now，执行 UPDATE memories SET state = 'EXPIRED', updated_at = ? WHERE id = ?。然后删除向量索引——DELETE FROM vec_memories WHERE rowid = (SELECT rowid FROM memories WHERE id = ?)。注意此时的 SELECT rowid 依然能取到（软删除不物理删除行）。FTS5 索引在 soft delete 场景下仍保留该 content 以支持历史全文检索，但所有业务查询均以 state 过滤，因此 'EXPIRED' 记录不会被正常检索命中。若 permanent 为 True（硬删除）——在事务内依次执行 DELETE FROM memories WHERE id = ?；DELETE FROM vec_memories WHERE rowid = (SELECT rowid FROM memories WHERE id = ?)（需在删 memories 前先取 rowid 存变量）；DELETE FROM entity_memory_links WHERE memory_id = ?；DELETE FROM fts_memories WHERE rowid = ?（手动清理触发器不会自动处理硬删除，因为 DELETE 触发器触发后 virtual rowid 也会被删，但为保险起见显式执行一次）。硬删除不可逆，因此审计必须完备。

第三步，写入审计。operation_type = 'delete'，target_type = 'memory'，target_id = memory_id，entity_id = 该记忆的 entity_id，old_value = json.dumps({'state': old_state, 'content': old_content})，new_value = json.dumps({'state': 'EXPIRED' if not permanent else 'GONE', 'reason': reason, 'permanent': permanent})。若 permanent=True 在事务提交前写入审计，保证审计与实际数据同生共死。

第四步，返回。返回 {'memory_id': memory_id, 'old_state': old_state, 'new_state': 'EXPIRED' if not permanent else 'PERMANENTLY_DELETED', 'reason': reason}。

### C.4 search_memory 完全展开伪代码（向量 + FTS5 双路融合）

函数签名: search_memory(query: str, entity_id: str = None, top_k: int = 10, modalities: str = 'text', tag_filter: list = None, importance_min: float = None, importance_max: float = None) -> list

第一步，参数校验。query strip 后为空抛出 ERR-VAL-001；top_k 限定 1 到 50；importance_min 与 importance_max 若提供必须满足 0≤min≤max≤1。

第二步，向量检索路径。若 self._embed_model 可用——query_emb = embed(query, normalize_embeddings=True)。构造 sqlite-vec 的 KNN 查询——SELECT rowid, distance FROM vec_memories WHERE embedding MATCH ? AND k = ?，绑定 (query_emb.tobytes(), top_k * 2)。sqlite-vec 返回按距离升序的 k 条。将 distance 转换为相似度 cosine_sim = 1 - distance（因为使用 'metric=cosine'，distance 范围 [0,2]）。用 rowid 反查 memories 表 SELECT id FROM memories WHERE rowid = ?，取得 memory_id。结果存入 vec_candidates 字典 {memory_id: cosine_sim}。若嵌入模型不可用，vec_candidates 为空字典，日志记录降级。

第三步，FTS5 全文检索路径。在 fts_memories 上执行 MATCH 查询——SELECT rowid, rank AS bm25_score FROM fts_memories WHERE fts_memories MATCH ? LIMIT ?，绑定 (query, top_k * 2)。FTS5 默认 BM25 排序，rank 值越小相关度越高。将 rank 归一化为正向分数 bm25_norm = 1.0 / (1.0 + abs(rank))，使分数落在 (0,1] 区间且语义为正相关。用 rowid 反查取得 memory_id。结果存入 fts_candidates {memory_id: bm25_norm}。若 query 中包含无法解析为 FTS5 语法的字符（如括号、OR 单独出现），捕获 sqlite3.OperationalError，回退为 LIKE '%query%' 扫描，记录警告。

第四步，融合排序。创建融合字典 fused = {}。对 vec_candidates 中的每个 (id, cs)——fused[id] = {'vec': cs, 'fts': fused.get(id, {}).get('fts', 0.0)}。对 fts_candidates 中的每个 (id, bm)——同理合并。对每个 fused[id] 计算 final_score = 0.6 * vec_score + 0.4 * fts_score，其中缺失的一路以其模态的典型中值 0.0 计入（若一路完全缺失，则另一路按 0.6 或 0.4 权重折算，不因缺失而降权过猛——折中方案是线性插值 weights 重新归一化，保证 final_score ∈ (0,1]）。

第五步，应用过滤器。若 entity_id 提供——对每个候选，SELECT entity_id FROM memories WHERE id = ?，若与 entity_id 不符则从 fused 中剔除。若 tag_filter 非空——SELECT tags FROM memories WHERE id=?，json.loads 后判断 tags 集合是否包含任一 tag_filter 项，不包含则剔除。若 importance_min/max 提供——SELECT confidence FROM memories WHERE id=?，判断 confidence 是否在区间内，否则剔除。为了减少反复查询，可将所有候选 id 一次性 SELECT id, entity_id, tags, confidence FROM memories WHERE id IN (...) 取出后统一内存过滤，性能更优。

第六步，组装并截断。将 fused.items() 按 final_score 降序排序，取前 top_k 条。每条结果包含 id、content（SELECT 获取）、score=final_score、path 标注 'fused'（向量）或 'fts'（纯全文）或 'dual'（双命中）。返回列表。

### C.5 export_memories 与 import_memories 完全展开伪代码

函数签名 export_memories(entity_id: str, format: str = 'jsonl', filters: dict = None) -> str

第一步，参数校验。format 限定 'jsonl' 或 'sqlite'。filters 若提供，支持 keys：type、state、confidence_min、created_after（ISO 时间）。

第二步，构建行查询。先构造动态 WHERE 子句——基础条件 WHERE entity_id = ?。若 filters 含 type，追加 AND type = ?；含 state 追加 AND state = ?；含 confidence_min 追加 AND confidence >= ?；含 created_after 追加 AND created_at >= ?。绑定参数按顺序收集。

第三步，若 format == 'jsonl'——用游标流式遍历 SELECT * FROM memories WHERE <条件>，对每行构造 JSON 对象（含 id、entity_id、type、content、category、confidence、source、tags、state、ttl_days、created_at、updated_at、last_recalled_at、times_recalled、metadata），写入字符串缓冲，每行 json.dumps(ensure_ascii=False) 后追加换行。将缓冲 join 返回。

第四步，若 format == 'sqlite'——使用 sqlite3.connect(':memory:') 创建临时内存库，把需要的表结构与数据逐表复制（先 CREATE 同级 schema，再 INSERT SELECT）。对 vec_memories 与 fts_memories 这类虚拟表，复制其 rowid 与 embedding/content 数据。随后调用 sqlite3.backup(target_connection) 将内存库以字节流 dump 为 SQL——使用 conn.iterdump()，返回 dump 字符串。此路径较大，建议仅在中小数据量下使用，大数据量走 jsonl。

函数签名 import_memories(data: str, format: str = 'jsonl', conflict_strategy: str = 'skip') -> dict

第一步，校验。format 限定。conflict_strategy 限定 'skip' | 'update' | 'overwrite' 三选一。

第二步，解析 data。若 format=='jsonl' 按行 json.loads；若 format=='sqlite' 用 sqlite3.connect(':memory:) 执行 executescript(data) 后读取目标表结构。

第三步，逐条导入循环。对每条 record——检查主键冲突：若 id 已存在于 memories，依据 conflict_strategy 分支——'skip' 则跳过该条并计数 skipped += 1；'update' 则执行 UPDATE 覆盖非空字段并计数 updated += 1；'overwrite' 则 DELETE 后 INSERT 并计数 overwritten += 1。若无冲突，INSERT 新行（保留传入 id 并重新生成缺失字段的默认值），计数 created += 1。对导入的每条记录，若含 content 且嵌入模型可用，补写 vec_memories 向量；否则该记录仅支持全文检索。

第四步，包裹事务。整个导入过程在单事务内提交，任一条失败则整体回滚并抛出导入异常（保证原子性，避免半导入状态）。返回 {'created': n, 'updated': n, 'skipped': n, 'overwritten': n, 'total': n}。

### C.6 create_entity 与 link_entity 完全展开伪代码

函数签名 create_entity(name: str, entity_type: str, description: str = None, parent_entity: str = None) -> dict

第一步，参数校验。name strip 非空且长度 ≤64；entity_type 必须存在于 entity_types 表（否则尝试 CREATE OR IGNORE 插入新类型，若 schema 允许动态类型则自动注册）。name 在给定 entity_type 下唯一——执行 INSERT 前后做唯一约束检查。

第二步，唯一性预检。SELECT id FROM entities WHERE name = ? AND type = ? COLLATE NOCASE。若命中，返回 {status: 'exists', entity_id: existing_id}（幂等语义，不报错）。

第三步，创建。entity_id = str(uuid.uuid4())，now=当前时间戳。BEGIN IMMEDIATE。INSERT INTO entities (id, name, type, description, metadata, created_at, updated_at) VALUES (?,?,?,?, '{}', now, now)。

第四步，层级父。若 parent_entity 提供——INSERT INTO entity_hierarchy (parent_id, child_id, depth, created_at) VALUES (?,?, 1, now)。若 parent 不存在，抛出 ERR-ENT-001 并回滚。

第五步，审计与提交。operation_type='create'，target_type='entity'。COMMIT。返回 {status: 'created', entity_id, name, type}。

函数签名 link_entity(source: str, target: str, link_type: str, weight: float = 1.0) -> dict

第一步，校验两个实体存在。SELECT id FROM entities WHERE id IN (?, ?)，若某个缺失抛出 ERR-ENT-002。

第二步，链路唯一性。SELECT id FROM relationships WHERE source_entity_id = ? AND target_entity_id = ? AND rel_type = ?。若命中，更新 weight——UPDATE relationships SET weight = ?, updated_at = now WHERE id = ?，返回 {status: 'updated', link_id}。

第三步，创建新链路。INSERT INTO relationships (id, source_entity_id, target_entity_id, rel_type, weight, created_at, updated_at) VALUES (uuid, ?, ?, ?, ?, now, now)。其中 rel_type 表含义如 'coworker'、'frequent_pairing'、'mentor'、'member_of' 等，由 CONSTRAINTS/Appendix-D 定义。

第四步，审计与提交。返回 {status: 'created', link_id, source, target, link_type, weight}。

### C.7 queue_add 与 queue_process 完全展开伪代码

函数签名 queue_add(memory_ids: list, priority: int = 5) -> dict

第一步，校验。memory_ids 必须为非空列表且长度 ≤100；priority 限制 1（最高）到 10（最低）。内存取交集去重——set(memory_ids) 保持顺序。

第二步，逐条插入。对每个 id——先校验该记忆存在（SELECT id FROM memories WHERE id=?，不存在记入 invalid_ids）。INSERT OR REPLACE INTO review_queue (memory_id, priority, status, added_at, attempts) VALUES (?,?, 'pending', now, 0)。若已存在同 memory_id，更新 priority 与 added_at（重新排队）。

第三步，返回统计。{'added': n, 'invalid_ids': invalid_ids_list, 'duplicates_skipped': m}。

函数签名 queue_process(batch_size: int = 10, action: str = 'approve') -> dict

第一步，校验 batch_size 1-50；action 限定 'approve' | 'reject' | 'promote' | 'demote'。

第二步，取出待处理批次。SELECT memory_id, priority FROM review_queue WHERE status = 'pending' ORDER BY priority ASC, added_at ASC LIMIT ?，取 batch_size 条。若为空，返回 {'processed': 0, 'results': []}。

第三步，逐条处理。依据 action 分支——'approve'：将对应记忆提升为新记忆（若原本是待审的低置信度记忆，则 UPDATE memories SET state='HOT', confidence = GREATEST(confidence, 0.5) WHERE id=?，将 confidence 提升到 0.5 下限以"确认"）。更新 review_queue 状态为 'approved'，记录审查时间戳。'reject'：UPDATE memories SET state='EXPIRED' WHERE id=?，review_queue status='rejected'。'promote'：在 review_queue 中临时提高 priority-1（不下探低于1），status 保持 pending。'demote'：priority+1（不超10）。每个动作都写审计。捕获记忆不存在异常时（可能已被删除）标记该队列项状态为 'orphaned'。

第四步，返回。{'processed': len(processed), 'results': [{'memory_id': id, 'action': action, 'new_state': state}]}。

### C.8 get_stats 完全展开伪代码

函数签名 get_stats(entity_id: str = None) -> dict

第一步，若无 entity_id——查询全局统计：SELECT COUNT(*) FROM memories；SELECT state, COUNT(*) FROM memories GROUP BY state；SELECT type, COUNT(*) FROM memories GROUP BY type；SELECT COUNT(*) FROM entities；SELECT COUNT(*) FROM relationships；SELECT COUNT(*) FROM review_queue WHERE status='pending'。拼装 dict。

第二步，若有 entity_id——执行上述查询加 WHERE entity_id=?。额外执行 SELECT AVG(confidence) FROM memories WHERE entity_id=? 得到平均置信度；SELECT SUM(times_recalled) 得到总访问次数。查询该实体最新扫描信息 SELECT last_l3_scan_at, write_count FROM scan_counter WHERE entity_id=?。

第三步，组装并返回。返回 dict 包含 total_memories、by_state 子字典、by_type 子字典、total_entities、total_relationships、pending_review、avg_confidence、total_recalls、last_scan_at、active_entities（若全局）。所有整数保证为原生 int（SQLite 返回的可能是 int64，为 JSON 序列化安全需 cast int()）。

### C.9 trigger_learning_pipeline 完全展开伪代码

函数签名 trigger_learning_pipeline(entity_id: str) -> dict

第一步，初始化结果累加器。merged = 0, concepts = 0, procedures = 0, llm_used = False。检测 LLM 可用性 self.llm.health() 返回状态，若 'healthy' 或 'degraded' 设 llm_used=True。

第二步，L3 整合。SELECT GROUP_CONCAT(content, ' ||| ') AS combined, COUNT(*) AS cnt FROM memories WHERE entity_id=? AND state='HOT' AND type='semantic' GROUP BY entity_id HAVING COUNT(*) >= ?，绑定 l3_threshold(5)。若结果非空，构造 LLM messages 并调用 chat(max_tokens=200, temperature=0.3)。若返回文本非空——生成 summary_id，INSERT 新 memory（type='semantic', state='HOT', content=摘要, merged_from=json.dumps(原id列表), confidence=AVG 原置信），再 UPDATE 原记忆 SET state='WARM', merged_from=summary_id。合并后原记忆将被 L2 扫描进一步降为 COLD。merged += cnt。若 LLM 返回空，走规则降级：以最新一条 content 为骨架，附加其他条条出现频次≥2 的关键词。

第三步，L4 概念抽取。SELECT embedding FROM memories WHERE entity_id=? AND state IN ('HOT','WARM') AND type='semantic' LIMIT 1000。将每个 BLOB 解析为 (384,) 数组，收集成矩阵 X。若 len(X) < l4_threshold(20)，跳过本阶段（concepts 保持 0）。调用 scipy linkage(X, method='average', metric='cosine')，再 fcluster(t=0.15, criterion='distance')。对每个聚类，取簇内样本中心，找到距中心最近的 5 条内容作为命名样本，LLM 命名（max_tokens=100）；LLM 不可用则取中心最近 content 前 15 字符。INSERT INTO concept_nodes (name, description, cluster_id, member_count, entity_id, embedding_center)。concepts += 聚簇数。

第四步，L5 过程蒸馏。SELECT summary, outcome, outcome_success, COUNT(*) AS cnt FROM memories WHERE entity_id=? AND type='episodic' AND state='HOT' GROUP BY entity_id HAVING COUNT(*) >= ?，绑定 l5_threshold(50)。若命中，把 summary 序列拼接送入 LLM（temperature=0.2, max_tokens=250），要求输出结构化 pattern_name/condition/action/confidence。解析 LLM 输出（支持 json 或固定分隔符两种格式）。若解析失败或 LLM 不可用，跳过 L5（不降级）。INSERT procedural_memories（pattern_name, condition, action, confidence, supporting_episodes=cnt, success_rate）。procedures += 入库数。

第五步，收尾。UPDATE scan_counter SET write_count=0, last_l3_scan_at=CURRENT_TIMESTAMP WHERE entity_id=?。若该 entity 无 scan_counter 行，INSERT 新行（write_count=0）。返回 {'entity_id', 'merged', 'concepts', 'procedures', 'llm_used'}。整个 pipeline 在独立于调用线程的 try/except 中执行，任何 LLM 或聚类异常都被捕获并记录，不向上爆破（调度器保证核心读写不受学习管线故障影响）。



---

## 附录 D（扩展）: CLIPRetriever 全函数级深度伪代码

本节覆盖 clip_retriever.py 的全部函数，包括懒加载生命周期、LRU 缓存、图像编码、文本编码、跨模态检索与内存/显存管理。所有编码路径在 torch.no_grad() 下执行以保证线程安全与显存稳定。

### D.1 __init__ 完全展开 (model_name, device, cache_size)

函数签名: __init__(self, model_name: str = 'openai/clip-vit-base-patch32', device: str = None, cache_size: int = 1000)

第一步，参数规范化。records = []。model_name 默认 'openai/clip-vit-base-patch32'。device 若为 None，运行时自动探测——torch.cuda.is_available() 则 'cuda' 否则 'cpu'。cache_size 默认 1000，若小于 100 则警告并将其抬升到 100（避免过小缓存导致频繁失效）。max_image_bytes 由 CONSTRAINTS-02 规定，默认 10MB，也接受环境变量 CLIP_MAX_IMAGE_MB 覆盖。

第二步，初始化内部状态机。self._state = 'UNLOADED'。self.model = None，self.processor = None。self._device = device 的实际解析结果。self._cache = OrderedDict() 用于图像嵌入 LRU，self._text_cache = OrderedDict() 用于文本嵌入 LRU，两者的容量均为 cache_size。self._indexed_images = [] 是运行时驻留内存的已索引图像列表，保存 ImageEmbedding 记录（仅在进程内有效，不做持久化，跨进程用 DB 的 vec_images 表）。

第三步，初始化推理统计。self._encode_count = 0，self._total_encode_ms = 0.0，self._hits = 0，self._misses = 0。这些统计用于 get_stats() 报告吞吐与缓存命中率。对象此时不加载任何模型权重，代价为零，且进程级只会创建一次单例。

### D.2 load_model 完全展开

函数签名: load_model(self) -> None

第一步，状态迁移。若 self._state == 'READY'，幂等返回（已有模型可直接使用）。若 self._state == 'LOADING'，说明并发调用正在加载，等待条件变量 self._load_cv 直到加载完成或超时（30 秒）。若 self._state == 'ERROR'，抛错提示先 reset 再加载。否则置 self._state = 'LOADING'，启动计时 start = time.perf_counter()。

第二步，导入依赖检查。执行 try: from transformers import CLIPModel, CLIPProcessor ; except ImportError: 置 self._state='ERROR'，抛出 ERR-MOD-001，message 明确 'transformers not installed. Run: pip install transformers torch pillow'。

第三步，尝试加载权重。执行 try: self.model = CLIPModel.from_pretrained(model_name); self.processor = CLIPProcessor.from_pretrained(model_name)。包裹异常分支——requests.exceptions.ConnectionError 视为网络失败，置 ERROR 抛出 ERR-MOD-001 message 提示检查网络或 HF_TOKEN 代理；OSError 视为磁盘/缓存问题，提示清理 ~/.cache/huggingface；HF 模型文件损坏时建议删除缓存重下。

第四步，设备迁移。model.to(self.device)。若 device 为 'cuda'，显式调用 model.eval() 并开启 model.eval() 后保持 no_grad（在调用处保证）。为省显存，可设置 torch.cuda.set_per_process_memory_fraction 或用 autocast 混合精度。若 self._device=='cuda' 但显存不足抛出 torch.cuda.OutOfMemoryError——捕获后自动降级到 CPU（置 self._device='cpu'），记录 WARNING '[WARN][clip] GPU OOM, falling back to CPU'。

第五步，预热与状态迁移。用一张 1×1 的随机灰度图执行一次编码，验证模型可推理（可选但推荐，能提前暴露 CUDA lib 问题）。置 self._state='READY'。记录 INFO '[INFO][clip] model loaded model=%s device=%s elapsed=%.2fs'。

### D.3 encode_image 完全展开

函数签名: encode_image(self, image_input: Union[str, Path, PIL.Image.Image]) -> np.ndarray

第一步，守卫。assert self._state == 'READY' else raise ERR-MOD-001。用全局互斥锁 self._encode_lock 串行化编码（CPU 单实例推理线程安全，但锁可避免并发下显存抖动）。

第二步，加载与格式规整。若 image_input 是 str/Path——检查 os.path.exists，不存在 raise ERR-MOD-002。PIL.Image.open 后立即 image.load() 以校验文件完整性。捕获 UnidentifiedImageError → ERR-MOD-002 'corrupted or unsupported image'。统一 image = image.convert('RGB')（RGBA 带透明通道直接丢 alpha；灰度 L 保真；CMYK 先转 RGB）。若输入已是 PIL Image，同样 convert('RGB')。

第三步，尺寸预检。若来自路径，读 os.path.getsize，若 > max_image_bytes 抛 ERR-MOD-003 提示 'too large; consider downscaling'.边界情形——若图像宽或高为 0（异常图像）直接抛 ERR-MOD-002。对超宽图像（>4096px）记录 WARNING 但继续（CLIP processor 会自动 Resize 到 224）。

第四步，缓存命中探测。哈希仅对路径输入有效——path_hash = sha256(file_bytes) 计算，实际为避免重读整文件，可缓存 path→(mtime, hash) 元数据，mtime 未变则复用 hash。若 self._cache.get(path_hash) 命中——return cached，并自增 _hits。PIL 输入无稳定 hash，跳过缓存。

第五步，编码。置 self._state='ENCODING'。inputs = self.processor(images=image, return_tensors='pt')。inputs 移到 device——input_ids 与 attention_mask 转移到 CUDA。with torch.no_grad(): feats = self.model.get_image_features(**inputs)。取 feats[0]。L2 归一化 feats = feats / feats.norm(p=2, dim=-1, keepdim=True)。转 numpy flat——feats.cpu().numpy().astype('float32').flatten()。期望 shape 为 (512,)。若维度不是 512，记录 WARNING 但返回实际维度（下游使用方需适配）。

第六步，后处理。置 self._state='READY'，释放中间 tensor（feats 与 inputs 出作用域即回收）。perf 计时常数——若 elapsed > 500ms WARNING，>2000ms ERROR 提示检查加速。写入缓存（若 path_hash 非空）——self._cache[path_hash]=embedding；若超出 cache_size 则 popitem(last=False) 淘汰最旧。_misses += 1。返回 embedding。

### D.4 encode_text 完全展开

函数签名: encode_text(self, text: str) -> np.ndarray

第一步，守卫与文本规整。assert READY。text 去首尾空白，若为空返回一个零向量（业务层不应依赖此路径，但为稳健返回全零向量）。针对 CLIP 文本上限 77 token——预裁剪 text 至 1500 字符（中文约 700 字内）以避免 processor tokenize 后显式超限。

第二步，文本缓存。text_cache_key = hashlib.sha256(text.encode('utf-8')).hexdigest()。若命中 self._text_cache 直接返回。

第三步，编码。inputs = self.processor(text=[text], return_tensors='pt', truncation=True, padding=True, max_length=77)。device 迁移。with torch.no_grad(): feats = self.model.get_text_features(**inputs)。取 [0]，L2 归一化，转 numpy flat，(512,)。

第四步，缓存与返回。写入 text_cache (LRU, 容量 cache_size)。返回 embedding。

### D.5 search_by_text 完全展开

函数签名: search_by_text(self, query_text: str, top_k: int = 5) -> list[dict]

第一步，守卫与查询向量。assert READY。query_emb = self.encode_text(query_text)。若 query_emb 为零向量（空文本），返回空列表。

第二步，遍历索引。candidates = []。for idx_rec in self._indexed_images：取出 rec.embedding，计算 sim = float(np.dot(query_emb, rec.embedding))（两者已归一化，点积即余弦）。clamp sim 到 [-1, 1]（浮点误差可能越界）。追加 (sim, idx_rec) 到 candidates。若索引非常庞大（>1 万），向量化预读全部 embeddings 为单一矩阵 numpy.stack 再一次性点积，利用 BLAS 加速，可快两个数量级。

第三步，排序截取。candidates.sort(key=lambda x: x[0], reverse=True)。取前 top_k。每条转为 dict——{ 'image_path', 'similarity': sim, 'metadata': rec.metadata, 'indexed_at': rec.indexed_at }。若相似度全部低于一个合理阈值（如 0.25，由 CONSTRAINTS-03 规定），仍返回但附带 'low_confidence': True 供上层提示。

第四步，返回列表。无匹配时返回空列表。

### D.6 search_by_image 完全展开

函数签名: search_by_image(self, image_path: str, top_k: int = 5) -> list[dict]

第一步，查询编码。query_emb = self.encode_image(image_path)（此路径重用 D.3 的全部逻辑，缓存命中率通常高，因为查询图往往刚被索引过）。若失败抛出原错误。

第二步至第四步，与 search_by_text 完全一致（遍历索引计算点积、排序、截取、低置信标记）。可将公共比较逻辑抽取为私有 _rank_against_index(emb, top_k) 供两个方法复用，减少重复代码。

### D.7 index_image 完全展开

函数签名: index_image(self, image_path: str, metadata: dict = None) -> dict

第一步，编码。embedding = self.encode_image(image_path)。

第二步，哈希。path_hash = sha256(file_bytes).hexdigest()（与 encode_image 内部同一来源，保证去重键一致）。

第三步，去重。遍历已有 self._indexed_images，若某条 image_hash == path_hash——更新其 metadata 与 indexed_at（刷新），返回 {status: 'updated', image_hash, index: idx}，不新增重复项。

第四步，追加。构造 ImageEmbedding(image_path, image_hash, embedding, metadata or {}, time.time())。append 到 self._indexed_images。若长度达到硬上限 MAX_INDEX_SIZE（默认 50000，可由 EVLEVEN_CLIP_MAX_INDEX 覆盖），触发裁剪策略——保留最近索引的 70% 并异步把最老的 30% 同步到 vec_images 表（DB 持久层），随后从内存列表剔除，保证驻留内存可控。裁剪逻辑见附录 K 内存管理。

第五步，持久化同步。将新 embedding 与 hash 写入 vec_images 表（INSERT OR REPLACE INTO vec_images(image_hash, embedding, metadata, path)）。返回 {status: 'created', image_hash, index_size: len(self._indexed_images)}。

### D.8 unload 完全展开

函数签名: unload(self) -> None

第一步，仅当 READY 时执行。释放 GPU 引用——del self.model, del self.processor。若 device=='cuda'，调用 torch.cuda.empty_cache() 归还显存。清空两个 LRU 缓存。

第二步，状态迁移至 UNLOADED。记录 INFO '[INFO][clip] model unloaded'.保留 _indexed_images 列表（元数据仍在，仅模型权重释放；重新 load_model 后可继续检索）。返回 None。

---

## 附录 E（扩展）: WhisperTranscriber 全函数级深度伪代码

本节覆盖 whisper_transcriber.py 的 transcribe、transcribe_and_embed、detect_language、load_model 及其辅助函数。转录路径需在 ffmpeg 可用前提下支持 wav/mp3/flac/m4a，并做格式、时长、静音、多说话人多重防线。

### E.1 __init__ 完全展开 (model_size, device, compute_type)

函数签名: __init__(self, model_size: str = 'tiny', device: str = 'cpu', compute_type: str = 'int8')

第一步，参数校验。model_size 必须属于 {'tiny','base','small','medium','large','large-v2','large-v3','turbo'}，非法值落到 'tiny' 并 WARNING。device 默认 'cpu'（Whisper 推荐 CPU，tiny 在 CPU 已足够快）。compute_type 默认 'int8'——用于减小量化模型内存（如 faster-whisper 风格的 CTranslate2 int8_float16），纯 openai-whisper 路径忽略此项但记录保留给 future-accelerator 适配层。

第二步，状态机。self._state='UNLOADED'。self.model=None。self._transcribe_lock = threading.Lock() 串行化转录（同一模型并发转录会竞争显存/CPU）。配置 self.max_duration_seconds 默认 1800，语言 self.default_language=None。

第三步，运行时 probe 工具。预检 ffmpeg 是否可用——shutil.which('ffmpeg') 非空则 self._ffmpeg_ok=True，否则 False，并在 load_model 后 WARNING 指出 mp3/m4a 需要 ffmpeg。

### E.2 load_model 完全展开

函数签名: load_model(self) -> None

第一步，状态迁移至 LOADING。记录 start。

第二步，导入 whisper——try: import whisper except ImportError: 置 ERROR 抛 ERR-MOD-004 message 'openai-whisper not installed: pip install openai-whisper'。

第三步，加载模型。with self._transcribe_lock: self.model = whisper.load_model(self.model_size, device=self.device, in_memory=True)。模型首次下载到 ~/.cache/whisper/。若选择量化加速路径且 faster_whisper 可用——用 WhisperModel(model_size, device, compute_type=compute_type) 替代。包装异常：网络失败 ERR-MOD-004；磁盘不足同样 ERR-MOD-004 附加清理提示。

第四步，置 READY，记录耗时。self._state='READY'。返回 None。整个加载是进程单例级别的，重复调用幂等。

### E.3 transcribe 完全展开

函数签名: transcribe(self, audio_path: str, language: str = None, task: str = 'transcribe') -> Transcript

第一步，守卫。assert READY else ERR-MOD-004。获取互斥锁 self._transcribe_lock 进入临界区（用 try/finally 保证释放）。用 with 上下文也可。

第二步，存在性与格式。os.path.exists(audio_path) else ERR-MOD-005。ext = os.path.splitext(path)[1].lower()。assert ext in {'.wav','.mp3','.flac','.m4a'} else ERR-MOD-005（建议 ffmpeg 转换）。若 ext 在 mp3/m4a 且 self._ffmpeg_ok 为 False——raise ERR-MOD-005 'ffmpeg required for this format'。

第三步，默认语言回退。eff_language = language or self.default_language（仍可为 None，表示自动检测）。

第四步，加载音频。audio = whisper.load_audio(audio_path)——返回 float32 numpy，自动重采样到 16kHz 单声道。length 秒数 = len(audio)/16000。若加载失败（空文件/损坏）抛 ERR-MOD-005 包装底层异常。

第五步，时长约束。if length > self.max_duration_seconds——截断 audio = audio[:max_duration_seconds*16000]，WARNING '[WARN][whisper] truncated from %.0fs'.duration = min(length, max_duration)。

第六步，状态迁移 TRANSCRIBING 并计时。

第七步，执行转录。kwargs 组装——dict(language=eff_language, task=task, fp16=(self.device=='cuda'), no_speech_threshold=0.6, logprob_threshold=-1.0, compression_ratio_threshold=2.4)。调用 result = self.model.transcribe(audio, **kwargs)。包装底层运行时异常（如 CUDA OOM）捕捉后降级 device 为 cpu 重试一次，仍失败则抛 ERR-MOD-004。

第八步，解析 result。text = (result.get('text') or '').strip()。segments = result.get('segments', [])。lang = result.get('language')（若无 segments 则 lang 由 detect_language 补充）。计算置信——若 self.device cpu 且无 logprob，用 segments 的平均 no_speech_prob 反推；否则取 AVG(seg['avg_logprob']) 映射。简化策略：all_conf = [s.get('confidence') or 0 for s in segments]；conf = mean(all_conf) if all_conf else (0.9 if text else 0.0)。

第九步，后处理三防线。防线一：if length <= 0.5 or text == '': 推断静音，has_background_noise=True, confidence 设 0.1。防线二：if target text 的长度与时长显著不匹配（如 60 秒音频只有 2 词且置信极低），标 has_background_noise=True。防线三：说话人估计——使用简单启发式（引号交替、出现"他说/她说/然后我说"）估计 speaker_count，若完全无法判断取 1。

第十步，状态恢复与返回。self._state='READY'.构造 Transcript object（text, segments, language=lang, confidence=conf, duration=duration, has_background_noise, speaker_count）。耗时日志。返回。

### E.4 transcribe_and_embed 完全展开

函数签名: transcribe_and_embed(self, audio_path: str) -> Tuple[Transcript, Optional[np.ndarray]]

第一步，transcript = self.transcribe(audio_path)。若 transcript.text 为空——直接返回 (transcript, None)，不浪费嵌入资源。

第二步，嵌入。embedding = self._embed_transcript_text(transcript.text)——复用全局嵌入模型单例（all-MiniLM-L6-v2）encode 归一化得 384 维。若嵌入模型不可用返回 None 并 WARNING（转录仍会入库，仅无向量语义检索）。

第三步，返回 (transcript, embedding)。

### E.5 detect_language 完全展开

函数签名: detect_language(self, audio_path: str) -> str

第一步，守卫与非侵入。不需要完整转录——加载 audio 后取前 30 秒切片（语言检测只需少量语音样本，缩短耗时）。若整段不足 30 秒用全量。

第二步，调用 model.detect_language(audio_slice)（openai-whisper 的底层 API，返回 dict {lang_code: prob}）。取概率最高的 key。

第三步，返回双字符 ISO code（如 'zh'/'en'/'ja'）。若 detect_language 失败，回退到 transcribe 结果中的 language，再失败返回 'unknown'。此方法独立于 transcribe 可单独被调度器用于批量语言标注。

---

## 附录 F（扩展）: CodeASTParser 全函数级深度伪代码

本节覆盖 code_ast.py 的 parse、extract_functions、extract_classes、compute_structure_vector、supported_languages 及初始化。tree-sitter 解析失败时无缝降级到 text_only_mode，保证系统在缺乏语言语法包时仍可用。

### F.1 __init__ 完全展开 (languages)

函数签名: __init__(self, languages: list = None)

第一步，默认语言集。default = ['python', 'javascript', 'typescript', 'go', 'rust', 'sql']。languages 若 None 用 default；否则取指定集合并过滤未知项。

第二步，导入 tree_sitter。try: from tree_sitter import Language, Parser。若 ImportError——置 self.text_only_mode=True，self.parsers={}，WARNING '[WARN][ast] tree-sitter unavailable, AST analysis disabled'，直接返回（系统可运行但代码记忆退化为纯文本）。

第三步，逐语言初始化。对每个 lang——尝试 Language(get_language_map()[lang])（tree-sitter-languages 包装）或 Language('vendor/tree-sitter-<lang>', lang)。创建 Parser，parser.set_language(lang_obj)，self.parsers[lang]=parser。若某个语言加载失败（缺 .so），从 self.parsers 移除该语言并 WARNING，不整体失败。

第四步，状态迁移。self._state='READY'（或 text_only_mode 下仍 READY 但语义为降级）。记录已支持语言列表。

### F.2 supported_languages 完全展开

函数签名: supported_languages(self) -> list[str]

第一步，返回已成功初始化的语言集合：list(self.parsers.keys()) 按字母排序。若 text_only_mode 返回空列表。该函数被 MCPServer 的 resource memory://code/languages 调用，向客户端宣告可解析语言。

### F.3 parse 完全展开

函数签名: parse(self, code: str, language: str) -> ASTNode

第一步，守卫。若 self.text_only_mode 或 language 不在 self.parsers——返回一个 text_only 标记的 ASTNode（type='text', name='', children=[], text_vector 由外部负责），不抛错（设计为软降级）。

第二步，截断。code_length = len(code)。若 > MAX_CODE_LENGTH(5000)——截取前 5000 并在 metadata 记录 truncated=True, original_length。此截断保证 AST 大小可控，防止恶意超长代码拖垮内存。

第三步，解析。置 self._state='PARSING'。bytes 化 tree = parser.parse(bytes(code, 'utf8'))。解析本身不抛语法异常——tree-sitter 对残缺代码返回带 ERROR 节点的树。用遍历查找 root_node 下的 ERROR 节点——若存在，用 type='syntax_error' 标记并收集其行号与文本，返回 partial AST + warnings 列表。若 ERROR 节点数量过多或覆盖根，则判断为严重错误——仍返回 partial tree + error flag，让上层决定是否拒绝入库。

第四步，构造轻量 AST。以 walk 方式从 root 递归转换为 dict 化 ASTNode——type（节点类型名如 function_definition）、name（若节点有关键字字段）、start_point[0]+1、end_point[0]+1 行号、children 子节点列表。为避免整树过深过大，限制最大递归深度 200，超出部分折叠为 type='collapsed' 占位节点。

第五步，置 self._state='READY'。返回 ASTNode。metadata 附上 language、truncated 标记、解析耗时。

### F.4 extract_functions 完全展开

函数签名: extract_functions(self, root: ASTNode, language: str) -> list[FunctionSignature]

第一步，按语言选择查询模式。维护一个 dict QUERIES——python: 'function_definition' + 提取 name、parameters、decorator、return_type；javascript/typescript: 'function_declaration'/'method_definition'+ 提取 name、parameters;go: 'func_declaration';rust: 'function_item';sql: 不适用返回空的函数列表。

第二步，遍历。用 BFS 队列遍历 ASTNode 树，命中目标 node type 时——name 取 node 的 name 子节点或 identifier 文本；parameters 取 parameters/parameter 子节点的文本合并;记录 start_line/end_line；若有装饰器/修饰符（python decorator list）一并记录到 decorators 字段。

第三步，收集与去重。把所有命中节点转 FunctionSignature(name, params, return_type, decorators, start_line, end_line, body_snippet_length)。按出现顺序排序（与源码顺序一致）。返回列表。若传入的 root 是 text_only 标记，返回空列表。

### F.5 extract_classes 完全展开

函数签名: extract_classes(self, root: ASTNode, language: str) -> list[ClassInfo]

第一步，同 extract_functions 的查询选择。python: 'class_definition'；js/ts: 'class_declaration'；rust: 'struct_item'/'enum_item'(作类)；go: 'type_declaration'。

第二步，遍历提取。对每个 class 节点——name 取紧随的关键字；bases 取父类列表文本（python 的 superclasses 子节点，js 的 extends 子节点）；methods 通过在该 class 子树内继续用 extract_functions 模式匹配 method_definition/function_definition 得到方法签名列表；class_vars 匹配 assign 语句取左侧标识符。

第三步，组装 ClassInfo(name, bases, methods, class_vars, start_line, end_line, is_enum)。返回列表（按源码顺序）。

### F.6 compute_structure_vector 完全展开

函数签名: compute_structure_vector(self, root: ASTNode, language: str) -> np.ndarray

第一步，特征统计。遍历树统计一系列标量：total_nodes、max_depth（递归深度）、function_count、class_count、max_params（最大参数数）、avg_body_lines（平均函数体行数）、control_flow_count（if/for/while/match/case 节点总数）、lambda_or_closure_count、string_literal_count、numeric_literal_count、identifier_count、binary_op_count、call_count。type_histogram = 每个节点类型的出现频次字典。

第二步，编码为固定维度向量 384。分配方式——前 256 维：type_histogram 的归一化频次嵌入到一个固定长度的类型槽数组（预定义常见类型顺序，超出种类型归入 'other' 槽合计）。第 256-280 维：上述标量统计特征经 Log1p 变换（压缩长尾）。第 280-384 维：代码 token 的 TF 风格哈希特征（hashing trick，固定分桶）。最终拼接得到 (384,) float32 向量。

第三步，归一化 L2。若向量模长接近 0（空/极小代码），返回全零向量并标记。返回 numpy.ndarray。

### F.7 语言适配表 (supported_languages 详情)

对六种默认语言给出解析要点——python 用 function_definition/class_definition/article；javascript 用 function_declaration/class_declaration；typescript 增加 interface_declaration/type_alias；go 用 func_declaration/type_declaration；rust 用 function_item/struct_item/enum_item；sql 无 AST，直接标记 text_only。对 sql 记忆，extract_functions 与 extract_classes 返回空，compute_structure_vector 退化为仅用文本特征哈希（把 SQL 关键字如 SELECT/FROM 当作词典标记统计），保证 SQL 代码记忆仍可被语义检索到。



---

## 附录 G（扩展）: CrossModalFusion 全函数级深度伪代码

本节覆盖 cross_modal.py 的 search、route_modality、parallel_fetch、weighted_fusion、deduplicate 以及状态管理与降级链。目标是让 AI 编码代理能独立复现完整的跨模态协调逻辑。

### G.1 search 完全展开

函数签名: search(self, query: str, modalities: str = 'all', top_k: int = 10, weights: dict = None) -> list[FusionResult]

第一步，入口守卫与状态迁移。assert self._state in ('IDLE','DONE') else raise（避免重入）。置 self._state='ROUTING'。规范化 query（strip；空则返回 []）。top_k clamp 到 [1, 50]。

第二步，模态解析。调 self.route_modality(query, modalities) 返回 (target_modalities, eff_weights)。若 target_modalities 为空（全部被过滤掉），返回 []。

第三步，并行拉取。调 self.parallel_fetch(target_modalities, query, top_k) 返回 {modality: list[candidate]}。此步并发执行四个后端检索，容错跳过不可用模态。

第四步，融合与排序。调 self.weighted_fusion(modal_results, eff_weights) 得到原始 FusionResult 字典列表。随后 self.deduplicate(raw_results) 处理重叠。

第五步，归一化与标注。对去重后的结果——若存在 cross-modal 命中（同一条记忆被 ≥2 个模态命中），在 result.matched_modalities 中列出并可附 high_rank 标记。计算 final order 按 fusion_score 降序，为每条赋 rank。

第六步，截取与清态。取前 top_k。置 self._state='DONE'。返回 FusionResult 列表。

### G.2 route_modality 完全展开

函数签名: route_modality(self, query: str, modalities: str) -> (list[str], dict)

第一步，展开 modalities。若 == 'all'——target = ['text','image','audio','code']。否则按逗号拆分并 strip 小写，保留在 VALID_MODALITIES 中的项。若展开后为空且原意不是 all，WARNING 并回退到 ['text']（保底）。

第二步，权重初始化。eff_weights = weights（若 None 用默认）DEFAULT = {'text':0.40,'image':0.30,'audio':0.15,'code':0.15}的深拷贝。校验权重和——若 sum 偏离 1.0 超过 0.01，归一化。

第三步，关键词引导路由。定义三组关键词表（与附录 A 一致，并补充英文变体）。对 query 做大小写不敏感的包含检测——命中 VISUAL_KEYWORDS：image_weight 提升 0.15（上限 0.50），其余按比例缩小；命中 AUDIO_KEYWORDS：audio 提升 0.15；命中 CODE_KEYWORDS：code 提升 0.15，text 相应下调。若同时命中多组（罕见），按顺序叠加并对超 1.0 的部分归一。

第四步，模态可用性过滤。对 target 中每个模态检查其后端是否就绪——image 需 clip._state=='READY'；audio 需 whisper 已加载或 DB 有 audio_transcripts 表可用；code 需 ast 非 text_only 或 DB 有 code_memories 可用；text 几乎总是可用。不可用的模态从 target 移除并将权重重分配给其余模态（按比例）。若移除后 target 空则回退 text。

第五步，返回 (target, eff_weights)。

### G.3 parallel_fetch 完全展开

函数签名: parallel_fetch(self, modalities: list, query: str, top_k: int) -> dict

第一步，构造任务表。tasks = []。对每个 mod 追加一个 (mod, callable)——text: lambda self.db.search_memory(query, top_k=top_k*2)；image: lambda self.clip.search_by_text(query, top_k*2)；audio: lambda self.db.search_audio_transcripts(query, top_k*2)；code: lambda self.db.search_code_memory(query, top_k*2)。audio 与 code 若 DB 无对应表，则返回空列表的 stub。

第二步，并发执行。置 self._state='FETCHING'。results = {'text':[], 'image':[], 'audio':[], 'code':[]}。创建 ThreadPoolExecutor(max_workers=min(4, len(modalities)))。对每个 task 用 future = executor.submit(callable) 提交。记录 future 与 mod 映射。

第三步，收集与容错。for future in as_completed(futures)：取出 mod 与结果，写入 results[mod]。捕获异常——若 future.exception() 非空，取该异常的 msg 判断类型——ERR-MOD-001/ERR-MOD-004（模型未加载）记录 WARNING 'modal X skipped (model not loaded)'；其他异常记录 ERROR 并把该 mod 结果置空列表。绝不让单模态失败污染整体。

第四步，归还线程池。executor.shutdown(wait=True)。置 self._state='IDLE'（FETCHING 完成进入后续）。返回 results。

### G.4 weighted_fusion 完全展开

函数签名: weighted_fusion(self, modal_results: dict, weights: dict) -> dict

第一步，归一化。对每个模态收集其原始分数列表 scores_mod。max_mod = max(scores_mod) 或 1e-9（防除零）。该模态每条 candidate 的 nscore = raw / max_mod。若某个模态结果为空，跳过归一化。

第二步，聚合到统一键空间。agg = {}（key 统一取记忆主键）。对每个模态 m 及每条 candidate c——唯一键取 c['id'] 或 c['memory_id'] 或 c['image_path']（跨模态统一用 md5 规约成 memory key）。若 key 不在 agg，初始化条目 rec = {key, columns 记录各模态分数字段，modality_hits: set()}。rec['scores'][m] = nscore。rec['modality_hits'].add(m) 累加。

第三步，加权求和。对 agg 中每条 rec——fusion = sum(weights[m] * rec.scores.get(m, 0.0) for m in weights if m in rec.scores)。注意只对命中模态加权，未命中模态贡献 0。将 fusion 存入 rec['fusion_score']。

第四步，补充内容预览。对每条 rec，若上游 candidate 已带 content_preview 则保留；否则惰性 SELECT content FROM memories WHERE id=key 取前 100 字符。

第五步，返回 rec 列表（未排序）。rec 已含 modality_hits（list 化）、各模态得分、fusion_score。

### G.5 deduplicate 完全展开

函数签名: deduplicate(self, results: list[dict]) -> list[FusionResult]

第一步，确认已按主键聚合（weighted_fusion 已天然合并）。残余去重针对同源多记录——同一 image_path 的多条、同一实体多条强相似文本。

第二步，键规范化。对每条 rec 计算 canonical_key = rec.get('memory_id') or md5(rec.get('image_path'))。用 dict 以 canonical_key 为键，冲突时保留 fusion_score 较高者（覆盖）。记录被丢弃的数量 discarded。

第三步，记录重叠关系。对保留项，若 len(modality_hits) > 1——标记 rec['cross_modal']=True，并统计 co-hits 的组合（如 text+image）。

第四步，转 FusionResult 并返回。对每条 rec 构造成 FusionResult(item_id, modality_hits(list), text_score/image_score/audio_score/code_score, fusion_score, rank 占位, content_preview)。返回列表（未排序，由 search 末尾排序赋 rank）。

### G.6 降级链与状态机补充

降级状态由 G.3 的容错隐式实现。L1（CLIP down）→ image 结果空；L2（CLIP+Whisper down）→ image+audio 空；L3（全部后端 down）→ parallel_fetch 返回全空，search 在 fusion 阶段收到空字典，触发最后防线——直接调用 db 的 FTS5-only search_memory(modalities='text') 作为结果。此最后防线保证"记忆服务器永不因模型缺失而无法回答问题"。状态转换：IDLE→ROUTING→FETCHING→(IDLE)→fusion/dedup→DONE→IDLE 复位。

---

## 附录 H（扩展）: ForgetScheduler 全函数级深度伪代码

本节覆盖 scheduler.py 的 l1_scan、l2_scan、l3_scan、l4_scan、l5_scan、trigger_learning_pipeline 以及后台扫描线程的协调。所有扫描在独立工作线程执行，通过队列与主线程解耦。

### H.1 l1_scan 完全展开

函数签名: l1_scan(self, entity_id: str, fast_mode: bool = False) -> int

第一步，查询待过期集合。SELECT id FROM memories WHERE entity_id=? AND state='HOT' AND (julianday('now') - julianday(created_at)) > (CASE WHEN confidence < 0.3 THEN ttl_days/2.0 ELSE ttl_days END)。使用 LIMIT 分批（每批 500）以控制事务大小。收集 id 列表 all_ids（若数量极大则循环批处理而非一次性全拿）。

第二步，批量更新。若 fast_mode——单条 UPDATE ... WHERE entity_id=? AND state='HOT' AND <ttl 条件>，跳过逐条审计，返回 affected count。否则对每个批次——UPDATE memories SET state='EXPIRED', updated_at=CURRENT_TIMESTAMP WHERE id IN (batch)。

第三步，审计。非 fast 模式下对每批写入 batch 审计——INSERT INTO audit_trail(timestamp, operation_type='l1_expire', target_type='memory', target_id=NULL, entity_id=?, ...) 用一条聚合记录（count 字段记录批量数量）减少日志行爆炸。返回过期条数 expired_count。

第四步，性能上报。将耗时与条数写入 self._l1_stats 环形记录。若单次过期条数 > 10_000，WARNING 提示实体可能已堆积大量死记忆，建议执行整理（VACUUM 在后台另行触发）。

### H.2 l2_scan 完全展开

函数签名: l2_scan(self, entity_id: str) -> int

第一步，拉取 HOT 记忆的时间字段。SELECT id, last_recalled_at, times_recalled FROM memories WHERE entity_id=? AND state='HOT'。this 只取三列控制内存。

第二步，逐条衰减判定。now_epoch = time.time()。对每行——last_epoch = parse(last_recalled_at) 转时间戳。days_since = (now_epoch - last_epoch) / 86400。若 days_since < l2_inactive_days(7) ——跳过（未达衰减观察窗）。否则 access_score = exp(-0.05 * days_since)。分支——若 access_score < 0.1（约 46 天）→ 加入 to_warm。若 times_recalled 极大（>100）而 recent——说明高频访问，`跳过`衰减（强化护盾）。命中强化护盾的写入审计 trend='high_frequency'。

第三步，批量状态迁移。to_warm 非空则 UPDATE memories SET state='WARM', updated_at=CURRENT_TIMESTAMP WHERE id IN (to_warm) AND state='HOT'。逐条或聚合审计（operation_type='l2_decay'）。

第四步，返回迁移数量。随后把 WARM 中超过 COLD 阈值（>90 天未访问）的进一步降为 COLD——SELECT id FROM memories WHERE entity_id=? AND state='WARM' AND (julianday('now')-julianday(last_recalled_at)) > 90，UPDATE 为 COLD。

### H.3 l3_scan 完全展开

函数签名: l3_scan(self, entity_id: str) -> dict

第一步，分组整合候选。SELECT GROUP_CONCAT(id, ',') AS ids, GROUP_CONCAT(content, ' ||| ') AS joined, GROUP_CONCAT(confidence, ',') AS confs, COUNT(*) AS cnt FROM memories WHERE entity_id=? AND state IN ('HOT','WARM') AND type='semantic' GROUP BY entity_id HAVING COUNT(*) >= l3_threshold(5)。若为空返回 {'merged': 0,'skipped_reason':'below_threshold'}。

第二步，LLM 整合尝试。构造 messages=[system 咨询，user 携带 joined]。max_tokens=200, temperature=0.3。调用 chat。分支：
A) 返回非空且非任何已知降级标记——使用该摘要。llm_used=True。
B) 返回 None 或空——规则降级：以 cnt 条中 last_recalled_at 最新的一条 content 为骨架，统计其余内容的词频，保留出现 ≥2 次的 token 作为后缀补充。llm_used=False，WARNING。

第三步，入库新摘要。summary_id=uuid。BEGIN IMMEDIATE。INSERT INTO memories(id, entity_id, type='semantic', content=summary, state='HOT', confidence=avg(confs)， ttl_days=DEFAULT_TTL_SEMANTIC, merged_from=json.dumps(id_list), times_recalled=0, created_at=now, updated_at=now, last_recalled_at=now)。生成摘要向量（嵌入模型可用则写 vec_memories）→ 使新摘要可被语义检索，这是整合后最重要的性质。

第四步，标记原记忆。UPDATE memories SET state='WARM', merged_from=summary_id, updated_at=CURRENT_TIMESTAMP WHERE id IN (id_list)。若原记忆 confidence 全部极低（<0.3），直接把原记忆置 EXPIRED 而非 WARM，加速清理。

第五步，审计与提交。operation_type='l3_merge', 记录 merged_count=cnt, llm_used。COMMIT。返回 {'merged': cnt, 'summary_id': summary_id, 'llm_used': llm_used}。

### H.4 l4_scan 完全展开

函数签名: l4_scan(self, entity_id: str) -> dict

第一步，取样向量。SELECT embedding FROM memories WHERE entity_id=? AND state IN ('HOT','WARM') AND type='semantic' AND embedding IS NOT NULL LIMIT 1000。将每行 BLOB 解析成 (384,) 放入矩阵 X。若 len(X) < l4_threshold(20) 返回 {'concepts':0,'skipped_reason':'insufficient_samples'}。

第二步，层次聚类。linkage_matrix = linkage(X, method='average', metric='cosine')。labels = fcluster(linkage_matrix, t=0.15, criterion='distance')。收集 clusters = {}——按 labels 分组索引。只保留 size >= l4_threshold 的簇（聚类中心）。若无可达阈值簇返回。

第三步，逐簇命名。对每个簇——取中心（均值向量），找到距中心余弦最近的 5 条记忆 content 作为 samples。LLM 命名 prompt（≤15字名称 + ≤50字描述），max_tokens=100。LLM 不可用则 name = 距中心最近 content 的 tokens 前几字摘要，description 同为最短摘要。INSERT INTO concept_nodes(name, description, cluster_id=anon, member_count=size, entity_id, embedding_center=(384,)blob)。

第四步，返回 {'concepts': created_count, 'clusters': len(clusters)}。写审计 l4_concept_created 逐条。

### H.5 l5_scan 完全展开

函数签名: l5_scan(self, entity_id: str) -> dict

第一步，拉取情景记忆序列。SELECT summary, outcome, outcome_success, COUNT(*) AS cnt FROM memories WHERE entity_id=? AND type='episodic' AND state='HOT' GROUP BY entity_id HAVING COUNT(*) >= l5_threshold(50)。若空返回 {'procedures':0,'skipped_reason':'below_threshold'}。

第二步，构建蒸馏样本。取最近 cnt 条（LIMIT 200）的 summary 序列，拼接为 timeline。构造 LLM prompt 要求输出 max_tokens=250 的 JSON（pattern_name/condition/action/confidence）。设置 temperature=0.2 提高输出确定性。

第三步，解析与过滤。LLM 返回后尝试 json.loads（若输出被 markdown 包裹则剥离 ``` 再 parse）。分支解析失败或字段缺失——视为无效，跳过该模式（不做规则降级，因为程序记忆纯度要求高，宁缺勿滥），WARNING 记录解析失败样本。

第四步，可信度校准。计算 pattern_purity = 该模式在样本中被复现的次数/样本总数；success_rate = outcome_success 为真的比例。分支——若 purity < 0.6 降低 confidence 至 0.3（低纯度模式置信打折）；若 purity > 0.9 保持高置信。INSERT INTO procedural_memories(pattern_name, condition, action, confidence, supporting_episodes=cnt, success_rate)。写审计 l5_procedure_created。

第五步，返回 {'procedures': created, 'pattern': pattern_name}。

### H.6 trigger_learning_pipeline 完全展开

函数签名: trigger_learning_pipeline(self, entity_id: str) -> dict

第一步，防抖与并发闸。先检查该 entity 是否已在运行 pipeline（self._running.add(entity_id) 原子 add 返回 False 表示已在跑→直接返回 {'skipped': True}）。用 with 返回后 finally remove。这防止重复写触发导致的重叠学习。

第二步，串行执行三阶段。merged_result = self.l3_scan(entity_id)；concept_result = self.l4_scan(entity_id)；procedure_result = self.l5_scan(entity_id)。每阶段用 try/except 独立包裹——单阶段异常记录 ERROR 并继续下一阶段（L3 失败不阻断 L4/L5）。

第三步，重置扫描计数器。UPDATE scan_counter SET write_count=0, last_l3_scan_at=CURRENT_TIMESTAMP WHERE entity_id=?。聚合结果 dict。写审计学习管线完成。

第四步，部署通知。将 pipeline 结果通过事件总线发到 WebPanel 的 push（触发 'l3_completed'/'l4_completed'/'l5_completed' 事件），供前端实时展示。

第五步，返回综合 dict——{entity_id, merged, concepts, procedures, llm_used, llm_errors}。

---

## 附录 I（扩展）: MCPServer 15 个工具 Handler 深度伪代码

本节为 server.py 中每个 FastMCP tool handler 给出签收、校验、委托、异常映射、返回封装的完整流程。工具层是薄壳，负责把 JSON 参数转化为底层方法调用并把异常映射为 MCP 标准错误码。

### I.1 工具分发架构总览

FastMCP 通过 @mcp.tool(description='...') 装饰器把 Python 函数注册为 JSON-RPC 可调用工具。每个 handler 遵循统一四段框架——
第一段，接收 kwargs 并做 FastMCP 自动的类型强转（Pydantic 模型校验，非法类型直接返回 MCP 参数错误。
第二段，手工业务约束校验（如 top_k 范围、必填字段、标签长度），任何失败抛 ValueError 让 FastMCP 转成 -32602 InvalidParams。
第三段，调用底层模块方法，包在 try/except 映射自定义异常 MemoryForgeError/ModalityError/LLMError → 语义化错误消息（含 ERR 码）。
第四段，返回干净 dict（FastMCP 自动序列化，datetime/numpy 需先转 JSON 安全类型）。
以下按工具逐个展开。

### I.2 memory_create（→ db.remember_fact）

第一步，取参数 content, entity_id, confidence=0.5, tags=None, source='user_input'。
第二步，校验——content 非空 str（Pydantic 已保证类型），strip 后非空；entity_id 非空；confidence 落入 [0,1]；tags 若是 list 则每项为 ≤50 字符。
第三步，调 db.remember_fact(**params)。
第四步，异常映射——ValidationError→-32602 带 ERR-VAL 码；MemoryForgeError SQLITE 系→-32000 内部错误带 ERR-DB 码。
第五步，返回 {status, memory_id, content_preview, state, created_at}。

### I.3 memory_read（→ db.read_memory）

第一步，取 memory_id。
第二步，校验非空。
第三步，调 db.read_memory(memory_id) 返回单条（含 content、state、tags 已反序列化、metadata）。
第四步，未找到抛 ERR-NF-001 → 返回空 dict 或 -32601 错误（按客户端约定，本实现返回带 'not_found': True 的 200 结果体更利于 MCP 幂等）。
第五步，返回单条 dict。

### I.4 memory_update（→ db.update_memory）

第一步，取 memory_id, content=None, confidence=None, tags=None。
第二步，校验——至少提供一个可更新字段（content/confidence/tags 任一非 None），否则 InvalidParams。若 content 提供需 strip 非空。
第三步，取原有记录，构造 dynamic UPDATE——仅 SET 提供字段，WHERE id=?。并更新 updated_at。
第四步，若 content 变化且嵌入可用，重算向量 UPDATE vec_memories。
第五步，审计 update。返回 {memory_id, updated_fields: list}。

### I.5 memory_delete（→ db.forget permanent=False）

第一步，取 memory_id, reason='user_request'。
第二步，校验 memory_id 非空。
第三步，调 db.forget(memory_id, permanent=False, reason=reason)。
第四步，返回 {memory_id, old_state, new_state='EXPIRED', reason}。

### I.6 memory_delete_permanent（→ db.forget permanent=True）

第一步，取 memory_id, reason。
第二步，二次确认参数——permanent 操作在企业部署下要求 reason 必填，缺省抛 InvalidParams。
第三步，调 db.forget(permanent=True)。
第四步，返回 {memory_id, old_state, new_state='PERMANENTLY_DELETED', reason}。审计在 DB 层已强保证。

### I.7 memory_search（→ db.search_memory）

第一步，取 query, entity_id=None, top_k=10, modalities='text', tag_filter=None, importance_min=None, importance_max=None。
第二步，校验——query 非空；top_k∈[1,50]；importance_min/max 若给需 0≤min≤max≤1。
第三步，调 db.search_memory（内部做向量+FTS5 融合）。
第四步，返回 {'results': list, 'query': query, 'total': len}。

### I.8 memory_queue_add（→ db.queue_add）

第一步，取 memory_ids(list), priority=5。
第二步，校验——list 非空且 ≤100；priority∈[1,10]。
第三步，调 db.queue_add。
第四步，返回 {added, invalid_ids, duplicates_skipped}。

### I.9 memory_queue_process（→ db.queue_process）

第一步，取 batch_size=10, action='approve'。
第二步，校验——batch_size∈[1,50]；action∈{approve,reject,promote,demote}。
第三步，调 db.queue_process。
第四步，返回 {processed, results}。action=promote/demote 仅改队列优先级不改记忆状态。

### I.10 memory_export（→ db.export_memories）

第一步，取 entity_id, format='jsonl', filters=None。
第二步，校验 format∈{jsonl,sqlite}。
第三步，调 db.export_memories。将返回的长字符串放入 result 字段（对超大导出，MCP 响应可能超限——设计上限 8MB，超限时返回提示改用文件路径模式）。
第四步，返回 {entity_id, format, size_bytes, data}。

### I.11 memory_import（→ db.import_memories）

第一步，取 data(str), format, conflict_strategy='skip'。
第二步，校验 data 非空；format/conflict_strategy 合法。
第三步，调 db.import_memories（事务原子导入）。
第四步，返回 {created, updated, skipped, overwritten, total}。

### I.12 entity_create（→ db.create_entity）

第一步，取 name, entity_type, description=None, parent_entity=None。
第二步，校验 name strip 非空 ≤64；parent_entity 若给需先存在。
第三步，调 db.create_entity。
第四步，返回 {status, entity_id, name, type}。若已存在返回 exists 幂等结果（不覆盖）。

### I.13 entity_link（→ db.link_entity）

第一步，取 source, target, link_type, weight=1.0。
第二步，校验两实体存在、link_type 非空、weight∈[0,1]（或允许 0+）。
第三步，调 db.link_entity。
第四步，返回 {status, link_id, source, target, link_type, weight}。

### I.14 memory_stats（→ db.get_stats）

第一步，取 entity_id=None。
第二步，调 db.get_stats(entity_id)。
第三步，数值 cast int/float 保 JSON 安全。返回 sum 化 dict。

### I.15 memory_create_image（→ remember_visual + clip.encode_image）

第一步，取 content, image_path, entity_id, confidence=0.5, ocr_text=None, image_type='photo'。
第二步，校验 image_path 文件存在（缺则 InvalidParams/missing file）。
第三步，若 clip 未加载且配置允许自动加载调 clip.load_model()；否则捕获 ERR-MOD-001 降级——记录 image 不入向量库但文本 content 入库（WARNING）。
第四步，clip_emb = clip.encode_image(image_path)（≥512 维，来自附录 D）。可选 OCR——若 ocr_text 未给且检测到 Tesseract 可用则提取。
第五步，调 db.remember_visual(content, image_path, image_hash, clip_emb, ocr_text, image_type, width, height, entity_id, confidence)。
第六步，返回 {memory_id, status, has_clip_embedding}。

### I.16 memory_create_audio（→ remember_audio + whisper.transcribe_and_embed）

第一步，取 audio_path, entity_id, content=None, confidence=0.5, language=None。
第二步，校验文件存在。若 whisper 未加载且配置允许自动加载则加载。
第三步，transcript, emb = whisper.transcribe_and_embed(audio_path)。若转录失败降级——WARNING，记录 content（若提供）为纯文本记忆。
第四步，调 db.remember_audio(content or transcript.text, audio_path, audio_hash(sha256), transcript.text, emb, duration, sample_rate, transcript.language, entity_id, confidence)。
第五步，返回 {memory_id, transcript_excerpt, language, duration, confidence}。

### I.17 memory_search_cross_modal（→ cross_modal.search）

第一步，取 query, modalities='all', top_k=10, weights=None。
第二步，校验 query 非空、top_k∈[1,50]。
第三步，调 cross_modal.search，内部路由+并行+融合+去重。
第四步，返回 {'results': FusionResult 列表（含 modality_hits, fusion_score, rank）, 'router': 路由摘要}。

### I.18 统一异常映射表

MCP 错误码——-32700 解析错误、-32600 无效请求、-32601 方法不存在、-32602 无效参数（ValidationError/ERR-VAL-*）、-32000 服务器内部（MemoryForgeError DB/嵌入/模型/LLM 系）。每个 ERR 码映射规则集中于 helper map_error(e)，避免各 handler 重复。工具层不吞异常到静默，统一抛给框架转 JSON-RPC error 响应。



---

## 附录 J（扩展）: LLMClient 完整深度伪代码

本节覆盖 llm.py 的 chat、health、fallback_chain、token_count 以及 DeepSeek/DashScope 双 Provider 的实现细节。所有 Provider 遵循统一接口，任何一家的故障都不阻断整体，由调用方按降级链路处理。

### J.1 __init__ 与配置装载

函数签名: __init__(self, config: LLMConfig = None)

第一步，config 装载。读环境变量——DEEPSEEK_API_KEY、DASH_SCOPE_API_KEY（均为必填之一，否则懒加载时报错）、EVLEVEN_LLM_TIMEOUT_CONNECT(默认10)、EVLEVEN_LLM_TIMEOUT_READ(默认60)、EVLEVEN_LLM_MAX_RETRIES(默认2)。组装 self.config。

第二步，Provider 预注册。self.providers = [DeepSeekProvider(config), DashScopeProvider(config)] 依序作为主/备。self.session = requests.Session()（共享连接池，线程安全）。self._stats = {'calls':0,'failures':0,'total_tokens':0,'total_cost':0.0}。

第三步，令牌计数器初始化。self._tokenizer = None（懒加载，首次 token_count 调用时初始化）。

### J.2 chat 完全展开

函数签名: chat(self, messages: list, model: str = None, temperature: float = 0.3, max_tokens: int = 512, json_mode: bool = False) -> Optional[str]

第一步，规范化。messages 必须非空 list；若 model 为 None 用主 Provider 默认模型（deepseek-chat）。温度 clamp 到 [0, 2]。max_tokens clamp 到 [1, 8192]。

第二步，进入 fallback_chain。走 self.fallback_chain(messages, model, temperature, max_tokens, json_mode)。

第三步，返回链上第一个成功响应的 content——有效分支。若全链失败返回 None，调用方按降级处理（如 scheduler 用规则降级）。

第四步，记账与日志。每次成功调用后自增 _stats，输出日志 '[LLM] provider=%s model=%s tokens=%d cost=¥%.4f duration=%.1fs'。

### J.3 health 完全展开

函数签名: health(self) -> dict

第一步，并发探测。对 self.providers 中每个 provider 启动独立线程（或顺序）调用 provider.health()——发送一个极小的探测请求（prompt='ping', max_tokens=1, temperature=0）测量 connect+read 延迟与 HTTP 状态。

第二步，聚合状态。若任一 provider healthy→整体 status='healthy'，latency_ms=最快者。若全部请求失败但存在 connect 成功→'degraded'。若全部网络异常→'down'。

第三步，返回 {'status', 'latency_ms', 'providers': [{'name', 'status', 'latency_ms'} for each]}。监控前端据此显示 LLM 可用性。

### J.4 fallback_chain 完全展开

函数签名: fallback_chain(self, messages, model, temperature, max_tokens, json_mode) -> Optional[str]

第一步，对主备 provider 依序遍历。for idx, provider in enumerate(self.providers)——对每个 provider 执行尝试循环。

第二步，单 provider 重试循环。backoff = 0。for attempt in range(1, max_retries+2)——(初始化时 retries= max_retries+1 total attempts)。try: resp = provider.chat(...)。分支——若返回串并校验非空且非 weasel 空响应 → 立即 return。若抛 TimeoutException → 计算 backoff = base_delay * (2 ** attempt) + 随机 0.2 抖动（退避避免雪崩），sleep(backoff)，continue 同 provider 重试。若抛 AuthError/401 → 此 provider 配置错误，不重试，直接 next provider（记 ERROR）。若抛 RateLimit/429 → 该 provider 暂时限流，next provider（把流量切走）。若抛 ConnectionError/5xx → sleep backoff 重试。

第三步，provider 用尽后切换。若主 provider 全部尝试失败→推进 idx 到 fallback provider 重复第二步。若所有 provider 都耗尽→记 ERROR 'ALL LLM providers unavailable after fallback'，return None。

第四步，幂等与注入。json_mode=True 时请求体加 response_format={'type':'json_object'}；并对返回串强制剥离 markdown 代码围栏。最终 return content。

### J.5 token_count 完全展开

函数签名: token_count(self, text: str) -> int

第一步，懒初始化 tokenizer。若 self._tokenizer 为 None——采用轻量方案 tiktoken 'cl100k_base'（可被环境变量切换成 'o200k_base'）；若 tiktoken 未安装回退到近似启发式——中文按每字约 1.3 token、英文按每词约 1.3 token 估算（中文：len(text)（字符）、英文：ceil(len(text.split())*1.3)）。记录使用哪种方案。

第二步，实际统计。tiktoken 路径 tokens = self._tokenizer.encode(text, disallowed_special=())；估算路径 tokens = 估算值。cache 用 LRU（dict 上限 1000 条目）缓存 text→count 加速高频重复 prompt 计费。

第三步，返回 tokens。供调度器做 prompt 预算控制（避免超 max_tokens 被 provider 截断关键指令）。

### J.6 Provider 抽象基类（含 DeepSeek/DashScope 具体实现）

基类定义契约——chat(messages, model, temperature, max_tokens, json_mode)->str|None；health()；name。DeepSeekProvider——endpoint https://api.deepseek.com/v1/chat/completions，model 默认 deepseek-chat，header Authorization Bearer $DEEPSEEK_API_KEY；请求体组装 + stream=False；timeout=(10,60)；响应取 choices[0].message.content，usage 解析 prompt_tokens/completion_tokens，按 ¥1/百万 token 定价计 cost。DashScopeProvider——endpoint https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions（OpenAI 兼容网关），model 默认 qwen-max，Header Authorization Bearer $DASH_SCOPE_API_KEY；timeout 同；定价 ¥2/百万。两者响应 schema 兼容（OpenAI-compatible），因此解析逻辑可抽象到基类 _parse_response，子类仅差异 endpoint/model/key/定价。

### J.7 密钥安全与日志脱敏

API Key 永不落日志。构造请求时若 logging 开启，只记录 provider 名与后 4 位。断点调试输出统一经过 sanitize_key(key)='***' + key[-4:]。AuthError 上报仅含 HTTP 状态与 provider 名，不含 header。此保证符合 CONSTRAINTS-10（隐私）。

---

## 附录 K（扩展）: WebPanel 完整深度伪代码

本节覆盖 web.py 的所有 REST endpoints 与 WebSocket 推送。HTTP 层是 REST 门面，WebSocket 提供实时感知；两者共享一个可插拔的后端调用内核，保证 MCP 与 Web 行为一致。

### K.1 启动与路由表总览

__init__ 时构建 handler 方法到 URL 的映射——method+path 正则表。HTTP 服务器线程独立于主 MCP 循环（独立线程 + 独立只读 DB 连接，写操作委托主连接经队列）。启动方法 start(host='127.0.0.1', port=8765) 绑定并创建后台 ThreadingHTTPServer（每请求一个线程）。stop() 发送 shutdown。前端静态文件 serve 自 templates/ 目录（/panel/*）。

认证中间件——从 Authorization: Bearer <token> 提取，与 EVLEVEN_API_TOKEN 常量比对（constant-time compare：hmac.compare_digest 防时序攻击）。无 token 或错误返回 401。CORS 头部对管理面板放行本地端口，其余拒绝。

### K.2 endpoint_health（GET /health）

第一步，汇总探活。调 llm.health()（LLM 状态）、db 的 ping（SELECT 1 量测延迟）、clip/whisper 是否 READY、当前 queue 深度。第二步，构造 payload——{'status': 'ok'|'degraded', 'uptime_seconds', 'db_latency_ms', 'llm_status', 'models': {'clip': bool, 'whisper': bool, 'ast': bool}, 'pending_review': n}。第三步，返回 JSON 200。

### K.3 endpoint_list_memories（GET /api/v1/memories）

第一步，解析 query_params——entity_id(必填或全局)、type、state、offset(默认0)、limit(默认50, max 200)、tag。第二步，校验 entity_id 与 limit。第三步，跑 DB 查询 SELECT ... WHERE entity_id=? [AND type=?] [AND state=?] [AND tags LIKE %tag%] ORDER BY updated_at DESC LIMIT ? OFFSET ?。第四步，同时 SELECT COUNT(*) 得总数填 X-Total-Count header。第五步，返回 {'items': [...], 'offset', 'limit', 'total'}。

### K.4 endpoint_get_memory（GET /api/v1/memories/{id}）

第一步，路径提取 id。第二步，db.read_memory(id)。第三步，不存在时 404 {'error': 'ERR-NF-001'}；存在返回单条 dict（含 extension 字段 based on type）。

### K.5 endpoint_create_memory（POST /api/v1/memories）

第一步，body json 解析，缺 content/entity_id→400。第二步，识别 kind 字段——'text'/'image'/'audio'/'code' 分发到对应 db.remember_*。第三步，成功 201 {memory_id, status}；校验失败 400；DB 错误 500。第四步，成功后向该 entity 的 WebSocket channel 广播 'memory.created' 事件（异步，不阻塞响应）。第五步，写审计（operation_type='create', 来源 'web_api'）。

### K.6 endpoint_update_memory（PUT /api/v1/memories/{id}）

第一步，取 id + body（content/confidence/tags 任一）。第二步，db.update_memory。第三步，广播 'memory.updated'。返回 200 {memory_id, updated_fields}。

### K.7 endpoint_delete_memory（DELETE /api/v1/memories/{id}）

第一步，id 校验。第二步，body 支持 permanent 布尔与 reason。第三步，db.forget。第四步，广播 'memory.forgotten'。返回 200 {memory_id, removed: true} 或 404。

### K.8 endpoint_list_entities（GET /api/v1/entities）

第一步，GET 列表——SELECT 全部实体 + 各实体计数（关联 memories 的 COUNT 子查询）。第二步，可选 type 过滤。返回 {'items': [{id,name,type,memory_count,...}]}。

### K.9 endpoint_entity_stats / endpoint_stats（GET /api/v1/stats）

第一步，调 db.get_stats。第二步，对统计端点做 60 秒缓存（TTL）减少重复查询。返回聚合 dict（总量、by_state、by_type、实体数、LLM 成本累计）。

### K.10 endpoint_queue_view（GET /api/v1/queue）

第一步，分页读 review_queue 的 pending 项——SELECT memory_id, priority, added_at, attempts FROM review_queue WHERE status='pending' ORDER BY priority ASC, added_at LIMIT ? OFFSET ?。第二步，联表取每条的 content 预览。第三步，返回 {'pending': n, 'items': [...]}。

### K.11 endpoint_search（GET /api/v1/search?q=&entity_id=&top_k=&modalities=）

第一步，参数 q 必填非空。第二步，依据 modalities 分派——'all' 走 cross_modal.search，纯 'text' 走 db.search_memory，特定模态单走。第三步，返回 {'query', 'results':[含 score、content_preview、modality_hits]}。

### K.12 WS_WebSocket 推送机制（/ws/{entity_id}）

第一步，握手——WS Upgrade 请求 URL 带 entity_id；token 从 query 或子协议头验证（失败 401 拒连）。第二步，维护 pubsub——登记 self._ws_clients[entity_id].append(ws)；空闲超时(60s)检测；心跳 pong 保活。第三步，事件分发——内部 publish(entity_id, event_dict) 把事件放入对应 client 的发送队列；后台 dispatcher 线程异步写出，避免阻塞业务线程。第四步，支持事件：memory.created/updated/forgotten、stats.changed、review.new、l3/l4/l5_completed、alert。第五步，断连清理——on_close 从注册表移除该 ws 并关闭其队列。第六步，广播内存上限——单 channel 积压超 500 条丢最旧并记录（防慢消费者打爆内存）。

### K.13 endpoint_files（静态资源 /panel/*）

第一步，路径规范化防穿越——只允许 templates/ 下真实存在的文件，拒绝 .. 序列。第二步，set 正确 Content-Type（.js/.css/.html/.png/.svg）。第三步，返回文件字节。跨目录读取被中间件拦截返回 403。

### K.14 错误与日志

WebServer 所有 handler 包统一 try/except——未知异常返回 500 {'error': 'internal_error', 'ref': uuid}（ref 供日志关联）。启动时设置 werkzeug/http.server 日志级别，请求行脱敏（不打印 query 中的 token）。此层保证 WebPanel 不给 MCP 核心引入新故障面，任何面板自身异常不影响记忆服务恢复。

---

## 附录 L（扩展）: 线程安全机制详解

本节逐组件说明为何如此并发设计、锁/模型选择、死锁与竞态规避、以及可重入性边界。目标是让实现者对每个共享状态的并发正确性有充分依据，避免自行引入未协调的同步导致数据错乱。

### L.1 MemoryForgeDB 并发模型

核心决策——进程级单连接，所有写操作借由该连接内的显式事务串行化，读操作利用 WAL 与主连接共享。SQLite 的 threading 约束是"同一连接默认单线程模式"（check_same_thread=True 时跨线程访问抛错），因此本模块为连接加一把 RLock（可重入，允许触发器等内部回调再次 acquire）。WAL 的核心价值是读写并发——写事务持排他写锁时读仍可进行，busy_timeout=5000 让写锁竞争等待而非立刻失败。所有方法入口先 acquire lock，任何路径用 try/finally 释放，杜绝锁泄漏导致死锁。跨组件一致性——scheduler 与 CRUD 共享同一连接（天然串行），这是有意的设计权衡：牺牲写并发换取整体简单性与原子性。代价是高频写时 scheduler 的 L3 批量插入会阻塞普通写——缓解策略见附录 O 优化建议。审计与业务数据在同事务内写入，失败回滚二者一致，不会出现审计超前或滞后。

### L.2 CLIPRetriever 并发模型

单实例 + 单把 _encode_lock 串行化全部编码。原因——CLIP 推理在 torch.no_grad() 下对同一模型张量并发调用虽"通常线程安全"，但 GPU 显存分配与缓存竞争可能引发非确定性显存峰值；CPU 推理本身接近串行瓶颈。设计上完全规避不确定性。锁在 encode_image/encode_text 全程持有，确保 _cache 与 _indexed_images 的读改写原子。只读检索（search_by_text 遍历索引并点积）不持锁但要求索引在此刻不被并发修改——由调用方保证（search 全部在 fetch 阶段一次性读取快照副本，见附录 G）。load_model/unload 用独立 _load_cv（条件变量）使并发加载请求等待而非重复加载，加载完成后 broadcast。unload 与 encode 用同一把锁，防止卸载中途编码访问已释放模型——encode 先查 state 再锁，unload 先锁再置 state，顺序固定避免 TOCTOU。

### L.3 WhisperTranscriber 并发模型

单实例 + _transcribe_lock 串行化转录。理由同 CLIP——Whisper 转录是 CPU/GPU 密集操作，单模型并发会互相争抢算力且片段化；串行让每次转录可预测。detect_language 全量读取音频切片后调用同一模型，同样持锁。transcribe_and_embed 内先取锁转录，释放后再做嵌入（嵌入走全局嵌入模型单例，其自身有锁），因此两把锁不嵌套——避免 ABBA 死锁风险。load_model 用条件变量等待；unload 类似。多实例部署（每实例独立进程）由外部编排层负责，本模块单进程内保证一致。

### L.4 CodeASTParser 并发模型

无状态设计——不持有可变共享状态（解析器每次 parse 时新造 Parser 实例或复用但加锁），因此天然线程安全。compute_structure_vector 与 extract_* 仅读取传入的不可变 ASTNode，无副作用。它唯一的可变字段是 self._state（状态机），该字段的读写用轻量锁原子保护，不参与性能路径。由于线程安全推导简单，本组件可在 ThreadPoolExecutor 中随任务分发而不需额外同步。

### L.5 CrossModalFusion 并发模型

自身状态 self._state 是单线程迁移（search 由单个调用线程驱动），因此 state 读写在调用线程内一致。并行检索用的 ThreadPoolExecutor 内部是安全的——各 future 的例外收集用 as_completed 在一个线程消费，写入 results dict 是主线程在 as_completed 循环中完成，不存在多写竞争。它调用的四个后端各自带自己的锁，因此不会引入锁嵌套死锁（各后端锁独立作用域）。deduplicate 与 fusion 均为纯函数式，无共享状态。若未来并发发起多个 search，需为 _state 加锁或将状态机改为请求内局部变量——本版本保持单请求驱动、串行假设。

### L.6 ForgetScheduler 并发模型

后台扫描线程与 CRUD 主连接共享，因此 pipeline 内每个 SQL 操作都自然串行。并发闸用 self._running 集合（set.add 原子）防止同一 entity 重叠扫描。多 entity 并发扫描（如一次性触发 10 个实体）以串行队列方式执行，严格先进先出，避免大量事务交错导致 WAL 膨胀。LLM 调用在扫描线程内进行，期间不持有 DB 写锁（仅持共享连接做读），因此长时间 LLM 等待不会阻塞写——这也是把 LLM 调用放在事务外的原因；若 LLM 期间需跨步写则使用短事务分段提交。扫描完成事件发布走 WebPanel 的事件总线（该总线内部有队列锁）不会反向阻塞。

### L.7 LLMClient 并发模型

requests.Session 官方线程安全，多个并发 chat 可共享一个 Session 连接池而无锁。fallback_chain 中每个 provider 实例只保存不可变的 endpoint/key 配置，无内部可变缓冲，因此并发安全。_stats 计数器用 threading 锁（或 GIL 下原子 int 更新通常安全，但为严谨加锁）保护累加。token_count 缓存 dict 用 LRU + 锁，或使用基于 OrderedDict 的锁内操作。整体上 LLM 层几乎没有需要串行化的热点，瓶颈在网络 IO，并发度高。

### L.8 WebPanel 并发模型

HTTP 服务器用 ThreadingHTTPServer（每请求一线程）。所有请求 handler 使用独立只读 DB 连接（每线程新建或从连接池取），写操作不直接碰主连接——而是通过写入队列委托给主线程的写执行器（避免跨线程 SQLite 违规）。WebSocket 连接集合与 pubsub 映射用服务级 RLock 保护。事件分发后台线程向各 ws 队列写，ws 队列自身有锁。生命周期——stop() 先置关闭标志阻止新事件入队，再 drain 已有队列，最后 join 服务器线程，避免半关闭下对已释放连接写入。

### L.9 全局竞态规避清单

总结——1) 所有 SQLite 访问必须在持有连接 RLock 路径内；2) 模型类（CLIP/Whisper）编码/转录必须持自己的串行锁；3) 锁严格按照"获取顺序固定"（需多锁时先 DB 后模型）避免死锁；4) 任何异步回调（WebSocket 分发、扫描完成）不得在持锁中调用可能阻塞的 LLM；5) 状态机字段统一加锁访问，不允许裸读。遵守此清单，任何组合调用都不会引入数据竞态。

---

## 附录 M（扩展）: 内存管理策略

### M.1 DB 层内存与磁盘平衡

embedding_dim=384，每条记忆向量 1536 字节 + 索引开销约 1.7KB。100 万条 → vec 表约 1.7GB 磁盘。设计策略：向量库不做常驻内存——sqlite-vec 按页惰性加载，未被检索的向量页不占内存；L4 扫描一次最多取 1000 条向量进内存做聚类，聚类后立刻释放。审计表仅 INSERT 且按天分区（可配置保留 90 天，超期后台清除）。WAL 文件用 wal_autocheckpoint 控制，后台维护线程在空闲期执行 PRAGMA wal_checkpoint(TRUNCATE) 收缩日志，防止 WAL 无限增长。长文本 content 上限 2000 字符、代码 5000——约束单行内存抖动。

### M.2 CLIP 显存与 LRU 缓存

CLIP-ViT-B/32 权重约 340MB（fp32）；加载到 GPU 按 fp16 推理可减半。显存管理——encode 在 torch.no_grad() 下进行，中间张量出作用域即回收；torch 缓存分配器会保留已分配显存，必要时调用 torch.cuda.empty_cache()。CPU+GPU 双策略——显存紧张时 device 自动降级 CPU。图像嵌入 LRU 缓存上限 cache_size=1000，每项 512 float32 = 2KB，总计约 2MB，安全。索引列表硬上限 50000 条（见 D.7 裁剪）——超出部分异步转存 vec_images 表并释放内存。Unload 时全部释放权重并空缓存。

### M.3 Whisper 模型驻留

Whisper-tiny fp32 权重约 151MB（in_memory=True 驻留 RAM）。int8 / CTranslate2 量化可压至 ~44MB。单实例驻留。转录中间态——audio float32（16kHz×时长秒数×4 字节），30 秒音频约 1.9MB 临时缓冲，转录后释放。超长音频截断在加载阶段即执行，避免把整段 30 分钟音频一次性放内存。转录结果 segments 列表在返回后由调用方入库 release 引用。

### M.4 嵌入模型缓存

全局文本嵌入模型单例 all-MiniLM-L6-v2（约 22MB）常驻。嵌入结果本身有 LRU——文本向量缓存 10000 条（384×4=1.5KB/条 ≈ 15MB），优先缓存高频查询串与摘要向量。命中率由 stats 上报。缓存淘汰策略为 LRU 最近最少使用，防止冷向量长期占内存。

### M.5 WebPanel 与事件总线内存

WebSocket 客户端队列积压上限 500 条/通道，超限丢最旧，防慢消费者撑爆内存。前端静态资源按需加载不常驻。Request body 大小限制 8MB（超限 413），防止超大导入/导出拖垮 HTTP 线程。事件总线 dict 只保留活跃连接引用，断连即清理，不累积僵尸引用。

### M.6 内存峰值失控防护总则

设置软硬两类限制——硬限制：单条记忆 content/代码长度、图像/音频文件大小、客户端队列上限；软限制：LRU 容量、索引驻留上限、审计保留期、WAL autocheckpoint，均可在 config 调参。当 RSS 超阈值（如 80% 物理内存）触发降级——优先卸载 Whisper（最重）→ CLIP → 清空 LRU → 暂停 L3-L5 学习管线（只保留核心读写），恢复后再逐级回升。此策略在 CONSTRAINTS-06 成本与 07 故障要求下平衡了功能完整性与内存安全。

---

## 附录 N（扩展）: 性能瓶颈分析与优化建议

### N.1 现状瓶颈排序

按实测/理论概率排序瓶颈——
一，CLIP 每次图像编码在 CPU 上约 300-800ms，是单图像记忆创建路径的最慢点；GPU 可回落至 5-20ms，量级差距显著。
二，Whisper 转录在 CPU 上对 30 秒语音约需 3-10 秒（tiny），长音频按比例放大——音频记忆创建是第二慢路径。
三，SQLite 高频写竞争——L3 批量游标插入与普通写共享主连接，批量扫描期间普通写可能排队数百毫秒。
四，embedding 计算（all-MiniLM-L6-v2）单批 CPU 约 5-15ms，被高频调用（每个新记忆 + 每次搜索）放大。
五，LLM 调用 10-60 秒是异步路径与 WebPanel 一致等待点，但被重试与退避放大到分钟级最坏情况。

### N.2 DB 层优化

一，索引审计——高频查询路径（entity_id+state、entity_id+type）已有覆盖索引；建议为 memories(updated_at DESC) 反向索引优化排序查询。二，批量写——L1/L2 状态迁移必须用 IN 批处理而非逐行 UPDATE（已实现），单条事务内提交 500 行降低 commital 次数。三，WAL autocheckpoint 调至 2000 页并配后台 TRUNCATE，避免 checkpoint 偶发卡顿。四，查询分页——WebPanel 列表用 keyset pagination（WHERE updated_at < last_seen ORDER BY updated_at DESC）替代 OFFSET，大数据量避免全表扫描。五，向量检索——sqlite-vec 的 KNN 在 100 万行全扫描约 200-500ms；可引入 maxlevel/量化或预滤波（先用 FTS5 缩到候选集再向量精排），先粗后精多阶段检索，把候选收窄到千级再算向量，速度可提升 20 倍。

### N.3 模型层优化

CLIP——a) 图像编码结果持久化到 vec_images 表，进程重启不重复编码；b) 索引时批量编码（batch_size=32）利用 GPU/CPU 批处理并行；c) 对超大图先缩略到 ≤1024px 再编码，降低预处理开销；d) 支持半精度 autocast 推理省显存提速。Whisper——a) 配置 faster-whisper/CTranslate2 int8 后端，CPU 提速 4-8 倍（50ms 级）；b) 对已存在 transcript 的记忆跳过重复转录，靠 audio_hash 去重；c) 可选择 v1/v2 更小变体在低配置环境。嵌入模型——a) embedding 结果入库复用、LRU 缓存命中高频串;b) 对 bulk 记忆写入时批量 encode（一次 encode list 比逐条快 5-10 倍）;c) 考虑 int8 量化的嵌入模型（少量精度损失换 2-3 倍吞吐）。

### N.4 学习管线优化

L3 整合——用 GROUP_CONCAT 单查 + 单次 LLM 调用，避免逐组多轮 LLM（已优化）；对超多记忆分组拆分批量处理。L4 聚类——scipy linkage 对 1000 点 O(n²) 尚可；对大样本可下采样至 500 或用 k-means 预粗聚再层次精聚。L5 蒸馏——用窗口滑动避免一次性塞入过长 timeline 超 max_tokens。所有 LLM 阶段统一池化并发（调度器内部最多 2 个并发 LLM 请求），避免对 provider 造成限流。学习管线空闲期错峰运行——配置在秒级 peek 之外（如每 5 分钟窗口）触发聚合，减少与业务写竞争的频率。

### N.5 并发与连接池优化

WebPanel 的连接池——每线程独立连接对高并发（>50 并发请求）会耗尽文件描述符；改造成进程级连接池（sqlite 只读连接池 4-8 个）复用。MCP 路径——FastMCP stdio 天然单请求串行，瓶颈在模型；若部署网络传输（sse/http）用 asyncio 提升吞吐。模型推理并行——多 GPU/多实例时可水平扩展（每个进程独立模型 + DB 共享），由 load balancer 分发。线程模型——把 scheduler 后台扫描与 HTTP 响应线程完全解耦，不让扫描阻塞面板响应。

### N.6 缓存命中率调优

衡量指标——clip 缓存命中率、嵌入缓存命中率、实体查询缓存 TTL。调优建议——a) 图像记忆常以相同 path 重复检索，确保 path→hash 元数据缓存（mtime 未变复用），命中率可达 70%+；b) 搜索热词文本按前缀归一（空格折叠、大小写 lower）提升文本缓存命中；c) 统计端点 60s TTL 对外提供一致快照，避免热点每秒重建。通过 stats 上报监控命中率漂移，低于 40% 时告警提示增大缓存容量或修正 key 计算逻辑。

### N.7 端到端延迟预算表

给出目标预算——MCP 写路径（text）：去重查询 <5ms + 嵌入 10ms + 插入 <2ms ≈ 20ms 内；MCP 写路径（image）：图像加载 10-50ms + CLIP 编码 300-800ms（CPU）+ DB 5ms ≈ 350-900ms；单条搜索：嵌入 10ms + 向量 KNN 20-50ms + FTS5 10ms ≈ 50ms 内；跨模态检索：并行四路 ≈ max(单路)≈100-800ms（限 CLIP 慢路）。WebPanel 面板翻页 <80ms;WS 事件推送到前端 <20ms。超出预算的路径在日志/WARNING 阈值内被标记，供性能监控报表筛出异常。

### N.8 可观测性挂钩

在关键路径埋点——DB 方法耗时（avg/max/p95 环形缓冲）、模型编码吞吐、缓存命中率、LLM 延迟与失败、学习管线耗时。统一格式 [PERF] component=... op=... ms=... 。这些指标经 WebPanel stats、日志或未来 Prometheus exporter 暴露。附录 Q 提供各组件优化清单的落地检查项，供维护者逐条对照。

---

## 附录 O（扩展）: 组件职责边界与调用契约速查

### O.1 模块依赖图（无环）

config.py ← 所有模块；db.py 是数据中枢；embed 模型单例被 db/clip/web 复用；clip、whisper、ast 是模态处理器；cross_modal 依赖 db+clip+whisper+ast；scheduler 依赖 db+llm；server 依赖全部；web 依赖 db+llm+cross_modal。明确依赖方向保证无循环 import——任何模块不得反向 import server/web，画成 DAG。

### O.2 关键返回契约（JSON 安全）

所有对外返回必须 JSON 可序列化——datetime 转 ISO 字符串、numpy 转 list 或省略、Decimal 转 float、bytes 转 base64。db/clip/whisper/ast 的返回在边界层（server/web）统一经 _to_json_safe() 清洗，防止 float64 溢出与大数组混入响应体。

### O.3 冷启动顺序与显式加载策略

启动按 config 决定加载哪些模型——除非 EVLEVEN_AUTOLOAD_MODELS 显式开启，否则 CLIP/Whisper 均延迟到首次使用（懒加载）以缩短冷启动。首次用到时若加载失败，持久降级不阻塞服务。对依赖模型可用性的工具（memory_create_image 需 CLIP），在工具层返回清晰的"模型不可用，请先加载"信息而非静默失败。

### O.4 版本与升级契约

SQLite schema 用 schema_version pragma 控制迁移。模型权重版本（CLIP/Whisper/嵌入）与代码版本绑定，升级代码后若缓存权重不匹配会自动重下。Provider 响应格式若升级（如 qwen 出新 compatible v2），Provider 基类负责抽象不暴露到上层。所有跨境契约修改须同步更新 DIS/TST/Appendices 文档，形成单一事实来源。

---

## 附录 P（扩展）: 治理、可测试性与生产就绪清单

### P.1 测试钩子

为便于 TST.md 的单元测试，关键组件暴露可注入端口——db 接受内存库路径(':memory:')；clip/whisper 提供 mock 模式（用户可传入预先计算的固定 embedding 以隔离模型依赖）；llm 支持 FakeProvider（返回确定性串）。cross_modal 的四个后端可用 monkeypatch 替换为 stub 以测融合逻辑。所有方法返回纯数据便于断言。

### P.2 生产健康检查（liveness/readiness）

liveness=进程存活（DB 可 SELECT 1）；readiness=依赖就绪（模型已加载、LLM 探测通过、DB 非 ERROR）。WebPanel /health 区分两类。MCP 侧以 health resource 暴露。Kubernetes 式探针只是目标，落地用启动脚本或 supervisor 循环调用。

### P.3 故障演练建议

按 DEP.md 的错误模式设计演练——a) 拔网线模拟 LLM down → 验证学习管线降级到规则合并；b) 磁盘写满 → 验证 WAL 提交失败被映射 ERR-DB-003 且自动仅读模式；c) 删模型缓存 → 重启自动重下；d) 大量并发写 → 观察 WAL checkpoint 与连接池行为。每项演练有通过判据，记录到生产日志供复盘。

### P.4 版本与演进记录

本附录扩展由 evleven full-pipeline evleven-calibration 生成，基于 TECH-ANCHOR（Python3.11/ SQLite+sqlite-vec+FTS5/ CLIP-ViT-B-32/ Whisper-tiny/ all-MiniLM-L6-v2/ tree-sitter / DeepSeek-v4-pro / DashScope-qwen-max / Apache-2.0）与禁止项约束（无 ChromaDB/Pinecone/Docker/PostgreSQL/Elasticsearch/Redis/RabbitMQ/OpenAI-API/LangChain/LlamaIndex）。本节是对主文档 §2-§13 的代码级落地细化，与附录 A/B 互补——附录 A 覆盖少数核心函数，本节向全部函数、跨模块协调、并发、内存、性能与治理展开到可直接编码的完整程度。


---

## 附录 Q（扩展）: 编码代理落地核对表与跨模块一致性校验

### Q.1 逐组件落地核对表

本表供 AI 编码代理实现完成后逐条核对，也供评审代理按此清单做覆盖度检查。每条对应本扩展文档中的具体小节与步骤号（引用的 A/B 指主文档原有附录，C-P 指本节扩展）。

db.py——verify 状态机五态齐全（UNINITIALIZED/INITIALIZING/READY/TRANSACTION/ERROR）且每态转移条件可触发；__init__ 的 8 个初始化步骤全部实现（建目录→连库→WAL→sqlite-vec→15 表→3 虚拟表→索引→触发器）；remember_fact 12 步骤含去重、置信截断、FTS 触发器联动、审计 hash_chain、write_count 阈值触发学习管线；remember_episode/remember_procedure/remember_visual/remember_audio/remember_code 五个变体各自填正确扩展字段（session_id/outcome、pattern_name/action、image 扩展 8 字段、audio 扩展 7 字段、code 扩展 6 字段）并复用 embedding 写入与审计路径；recall_semantic 内联 L1+L2 且返回按 updated_at 降序；forget 软硬双路径且永久删除清理数据与向量与链接；search_memory 向量+FTS5 双路融合权重 0.6/0.4、应用 entity/tag/confidence 三重过滤器；export jsonl 流式、sqlite 用 dump；import 事务原子 + conflict 三策略；get_stats 全局与 per-entity 两形态且数值 cast；queue_add/process 支持四动作；create_entity 幂等 + 层级父检查；link_entity 更新或新建。每个 public 方法都写审计。对照 C.1-C.9。

clip_retriever.py——懒加载与 state 迁移完整；encode_image 九步含类型规整、尺寸预检、缓存 hash、L2 归一、性能日志、LRU 写；encode_text 77-token 截断与文本缓存；search_by_text/image 用点积、低置信标记、向量化 top_k 加速；index_image 去重+持久化+超限裁剪；unload 归还显存。对照 D.1-D.8。

whisper_transcriber.py——load_model 二择一（openai-whisper 或 faster_whisper 量化）；transcribe 十一步含格式/时长/ffmpeg/静音/说话人防线；transcribe_and_embed 空文本短路；detect_language 独立走 30 秒切片。对照 E.1-E.5。

code_ast.py——初始化六语言 + text_only 降级；parse 三阶段（拦截→树→轻量化）与 ERROR 节点容忍；extract_functions/classes 按语言查询表；compute_structure_vector 固定 384 维三段编码；supported_languages 返回 list。对照 F.1-F.7。

cross_modal.py——search 六步路由→并行→融合→去重→标注→截取；route_modality 关键词提权 + 后端可用性过滤 + 权重再归一；parallel_fetch ThreadPool 四路容错 + 最后防线 FTS5 兜底；weighted_fusion 先除 max 归一再加权聚合；deduplicate 键规约 + cross-modal 标记；五态状态机复位。对照 G.1-G.6。

scheduler.py——l1 批处理 + fast_mode；l2 衰减 + 强化护盾 + 再降 COLD；l3 整合 + 规则降级 + 摘要向量化；l4 层次聚类 + 簇中心命名 + 库中心持久化；l5 蒸馏 + 纯度置信校准 + 宁缺勿滥；trigger pipeline 并发闸串行三阶段 + 计数器重置 + 事件广播。对照 H.1-H.6。

server.py——18+ 工具 handler（15 工具 + 扩展 3 个）统一四段框架；异常映射表 err_map；Pydantic 参数强转；numpy/bytes/datetime JSON 安全清洗。对照 I.1-I.18。

llm.py——chat 规范化→fallback_chain→记账；health 并发探测聚合；fallback_chain 退避、限流切流、AuthError 即弃、json_mode 剥离围栏；token_count tiktoken/启发式双方案 + LRU；Provider 基类抽象共享解析。对照 J.1-J.7。

web.py——全部 11 个 REST endpoint（health、memories CRUD、entities、stats、queue、search、files）+ WebSocket 推送；认证 constant-time 比对；分页 + X-Total-Count；CORS 收紧；body 上限 8MB；WS 队列上限 500。对照 K.1-K.14。

### Q.2 跨组件一致性不变式

不变式一（数据一致）——任何内存态在成功返回后与 DB 一致：CLIP 索引更新后立即同步 vec_images 表；摘要记忆创建后立即写向量；实体删除需先解关联。不变式二（状态一致）——状态机字段只在合法转移间移动，任何异常路径必须先回滚状态再抛错，杜绝"卡在 LOADING/ENCODING"。不变式三（审计完备）——任何 create/update/delete/link/unlink/import/export/l1-l5 动作都留下可追责审计且与业务同事务，硬删除尤其。不变式四（幂等）——create_entity、remember 重复写入、import skip 冲突、queue promote 均表现为幂等或可重放。不变式五（无循环依赖）——模块依赖图保持 DAG，server/web 不反向 import 数据与调度模块。这些不变式是回归测试的锚点，任何实现一旦违反即视为缺陷。

### Q.3 建议的单元测试映射（呼应 TST.md）

对每个处理器与工具给出最少需要覆盖的测试角——db 的 TTL 边界（过期前一刻/后一刻）、置信分档（0.1/0.3 阈值）、软硬删除差分、KNN 与 FTS5 单路缺失回退；clip 的未加载守卫、图格式拒绝、超限拒绝、缓存命中与淘汰、L2 归一化范数=1 断言；whisper 的空文本、超长截断、无 ffmpeg 抛错、语言定位；ast 的 text_only 降级、超长截断、语法错误容忍、结构向量维度断言、SQL 无 AST 退化；cross_modal 的降级链 L0 到 L3、权重归一、跨模态去重保留高 score、单模态故障不影响整体；scheduler 的并发闸、LLM 失败降级、批量审计；llm 的 autherror 即切备、限流切备、json 剥离、token 双方案一致性；web 的认证 401、分页边界、WS 断连清理、body 超限 413。全部断言建议沿用 TST.md 命名以获得文档-测试溯源。

---

## 附录 R（扩展）: 六型记忆写入路径的补充完整伪代码

主文档 §2.8 列出六个 remember_* 变体，本附录对其中主文档仅列签名的五个变体补齐与 remember_fact 同等颗粒度的伪代码，确保实现者不因缺步而无法下笔。

### R.1 remember_episode 完整伪代码

函数签名: remember_episode(entity_id, session_id, event_type, summary, detail, outcome) -> dict

第一步，参数校验——entity_id、session_id、event_type、summary 四者必填非空；event_type ∈ {decision, interaction, observation, task_complete, task_failed, error_encountered, user_request} 或其扩展；summary ≤500 字符（长的事件先由调用方压缩）。outcome 可选字符串记录结果。

第二步，去重——SELECT id FROM memories WHERE entity_id=? AND session_id=? AND event_type=? AND summary=? AND type='episodic' AND state != 'EXPIRED'。命中则更新 detail/outcome 并返回 updated。

第三步，走与 remember_fact 相同的插入骨架——生成 uuid、now、BEGIN IMMEDIATE、INSERT memories(... 'episodic', ttl_days=DEFAULT_TTL_EPISODIC=30, ...)。默认 ttl 30 天体现情景记忆时效性强、应更快过期。

第四步，嵌入与向量写入——用 summary + 可选 detail 拼接为一个可检索文本（defense：单独 summary 可能过短无法表达语义）。将拼接文本编码写入 vec_memories。FTS5 触发器自动同步。

第五步，审计（operation_type='create', 记录 event_type/session_id/outcome 摘要）。计数器 +1 并检查触发学习管线阈值。COMMIT。

第六步，返回 {status, memory_id, event_type, session_id}。若 outcome 字段携带明确成功/失败标记（如 'succeeded'/'failed'），该记忆会作为 L5 蒸馏的最值样本。

### R.2 remember_procedure 完整伪代码

函数签名: remember_procedure(entity_id, pattern_name, condition, action, confidence, supporting_episodes) -> dict

第一步，校验——pattern_name、condition、action 必填；pattern_name ≤50 字符；confidence∈[0,1]；supporting_episodes 为 episode id 列表（可空）。

第二步，查重——SELECT id FROM procedural_memories WHERE entity_id=? AND pattern_name=?。命中则合并——UPDATE ... SET confidence=avg, condition=?, action=?, supporting_episodes=CONCAT(旧,新去重), 返回 updated。此为模式强化（多次证据合并到同一模式实体）。

第三步，新建——uuid、now、BEGIN。INSERT INTO procedural_memories(id, entity_id, pattern_name, condition, action, confidence, supporting_episodes, success_rate, usage_count=1, created_at, updated_at)。

第四步，反向关联——把 supporting_episodes 里的 episode 记忆标记状态（若为非 EXPIRED）并在 audit 记录其被采纳为程序依据。这是 L5 蒸馏的人工/外部注入等价物（外部系统可手工递送模式）。

第五步，审计 create_procedural + COMMIT。返回 {status, procedure_id, pattern_name, confidence}。程序记忆默认 ttl 365 天，反映其通用性强、长期复用。

### R.3 remember_visual 完整伪代码

函数签名: remember_visual(content, image_path, image_hash, clip_embedding, ocr_text, image_type, width, height, entity_id, confidence) -> dict

第一步，校验——content 或 image_path 至少一个非空；image_hash 必填（去重核）；image_type ∈ {photo, chart, diagram, screenshot, pdf_page}；宽高非负整数。image_hash 缺失时可即时对文件计算 sha256。

第二步，去重——SELECT id FROM memories WHERE image_hash=? AND type='visual' AND state!='EXPIRED'。命中返回 updated（同一图像不重复归档，只更新 confidence/tags）。

第三步，主体写入——uuid、now、BEGIN、INSERT memories(... 'visual', ttl_days=DEFAULT_TTL_VISUAL=180, metadata 含视觉扩展字段 ...)。所有 visual 扩展字段（image_path/hash/ocr/image_type/width/height/file_size/dominant_colors）存放在 memories.metadata 的 JSON 中（或单独列视 schema 选择，本规格以 metadata JSON 承载）。

第四步，CLIP 向量——clip_embedding 已是 512 维；写入 vec_images 表（image_hash 为键），并可选同步到 vec_memories（若希望视觉记忆与文本记忆统一空间检索，则需将其投影到 384 维或单独维护 visual KNN 索引——本设计采用独立 vec_images + visual KNN，融合在 cross_modal 层完成）。

第五步，OCR 文本——若 ocr_text 非空，作为 content 的补充索引写 FTS5（把 ocr_text 拼进 content 一并存储以便全文命中）。审计 + 计数器 + COMMIT。

第六步，返回 {status, memory_id, image_hash, has_clip_embedding}。

### R.4 remember_audio 完整伪代码

函数签名: remember_audio(content, audio_path, audio_hash, transcript, transcript_embedding, duration, sample_rate, language, entity_id, confidence) -> dict

第一步，校验——audio_path、transcript 至少一个非空；audio_hash 必填；duration≥0；sample_rate 标准值(8000/16000/44100/48000)。

第二步，去重——按 audio_hash 查 visual 同款逻辑（SELECT ... WHERE audio_hash=? AND type='audio'）。命中返回 updated。

第三步，写入——INSERT memories(type='audio', content = transcript or content, ttl_days=DEFAULT_TTL_AUDIO=90)。audio 扩展字段入 metadata JSON——audio_path/hash/transcript(duration_word)/sample_rate/language=transcript.language。speaker_count、has_background_noise 由 whisper 产出后填充。

第四步，向量——transcript_embedding 384 维（由 transcribe_and_embed 产出，见 E.4）写入 vec_memories，与 text 向量同空间——因此音频转录可用任意文本向量检索命中，这是跨模态"用文字搜语音"的关键。若 embedding 缺失（whisper/嵌入不可用）则该音频记忆仅全文可检索。

第五步，FTS5 同步 transcription 全文。审计 + 计数器 + COMMIT。

第六步，返回 {status, memory_id, language, duration, has_background_noise}。

### R.5 remember_code 完整伪代码

函数签名: remember_code(content, language, ast_json, function_sigs, class_names, imports, entity_id, confidence) -> dict

第一步，校验——content 与 language 必填；language ∈ supported_languages ∪ {'sql'}；content ≤5000 字符（超长先截断并标记）。function_sigs/class_names/imports 为列表可空。

第二步，去重——按 content 的 SHA256（snippet_hash）查码库去重。命中返回 updated。

第三步，写入——INSERT memories(type='code', content=code, ttl_days=DEFAULT_TTL_CODE=365)。code 扩展字段（language、function_signatures、class_names、imports、dependencies、token_count）入 metadata JSON。

第四步，向量——结构向量 ast_structure_vector(384, 见 F.6) 与纯文本向量 text_vector(384) 双写。融合决策——语义检索默认用 text_vector（对自然语言查询更贴合）；AST 相似补召回用 structure_vector（在 DB 内单独列或同一 vec 表存第二个 rowid 向量，采用独立 code_ast_v Index 或复用 text Index 并列权重）。实现选择以 CONSTRAINTS-03 为准——两路取 max 而非加权平均，避免互相稀释。

第五步，FTS5 同步代码全文。审计 + 计数器 + COMMIT。

第六步，若 ast_json 非空且 DB 有 code_asts 表，同步写入 AST 明细供 code 记忆读取工具返回结构化形态。返回 {status, memory_id, language, token_count}。

### R.6 五个变体与 remember_fact 的公共骨架复用

为消除重复，抽出 _insert_memory(conn, type, ..., extension_metadata, vector_write) 私有辅助。所有变体共用——UUID/now/事务/审计 hash_chain/ write_count 阈值回调/嵌入与向量写入/ FTS 触发器依赖。差异仅在——type 常量、默认 ttl、扩展字段、向量来源（text-transcript/CLIP/structure/text）、去重键（content/image_hash/audio_hash/snippet_hash）。实现宜提取差异参数表驱动五个函数，保证新增第六种类型只需扩表。审计 target_type 均为 'memory'。

---

## 附录 S（扩展）: 综合伪代码示例与真实调用链走查

本附录以三个贯穿式场景展示前述所有组件的协作顺序，供实现者理解正确调用次序与会话级数据流。

### S.1 场景一：用户写入一张架构截图并随后用文字召回

调用链——用户在 MCP 客户端调用 memory_create_image(content='服务器部署架构图', image_path='/tmp/arch.png', entity_id='e1', image_type='diagram')。
server handler 校验参数→确认 entity 存在→检查 clip 懒加载状态（未加载则 load_model，见 D.2）→调用 clip.encode_image(image_path)（见 D.3，含缓存 hash、尺寸预检、L2 归一）→调用 db.remember_visual(...)（见 R.3，事务写 memories + vec_images + FTS5 + 审计 + write_count+1）。若 write_count 恰达 100，触发 scheduler.trigger_learning_pipeline('e1')——该管线在后台线程串行跑 L3/L4/L5（见 H.6）并在完成后向 WebPanel 广播 l3_completed 事件（见 K.12）。
随后用户在另一个会话调用 memory_search(query='网络拓扑图', entity_id='e1', modalities='all') → server 分发 cross_modal.search（见 G.1）→ route_modality 因 query 含"图"提升 image 权 0.15 → parallel_fetch 并行跑 text(DB 融合) / image(clip.search_by_text, 用 encode_text 查询图向量) / audio / code → image 路命中该视觉记忆（余弦高）→ weighted_fusion 融合 → deduplicate 报告 cross_modal=True（可能同时被 text 语义命中）→ 返回 FusionResult 带 rank。WebPanel push 'memory.created' 已实时展示新记忆，且 stats 端点同步刷新。

### S.2 场景二：录制一段会议录音并提取结构化模式

调用链——memory_create_audio(audio_path='mtg.wav', entity_id='e2') → handler → whisper 懒加载（CPU tiny，见 E.2）→ whisper.transcribe_and_embed（见 E.4，转录 11 步防线 + 嵌入）→ db.remember_audio（见 R.4，transcript 384 向量入库 + FTS5 自动）→ write_count 累加。
当 e2 的 episodic memory 达到 L5 阈值(50) 时（可能是跨多次会议累积），trigger_learning_pipeline 的 l5_scan（见 H.5）把 50 条 episode 序列送入 LLM → 提炼出 pattern_name='周会决策记录', condition='每周一 10:00', action='整合行动项并分配给负责人', confidence=0.85 → INSERT procedural_memories。此后用户搜"上次会议我们定了什么"可经文本向量命中相关 episode；搜"每周一开什么会"可命中该 procedure（程序记忆上下文匹配）。WebPanel 在 l5_completed 事件后展示新出现的程序记忆卡片。

### S.3 场景三：代码片段入库并用自然语言检索

调用链——memory_create via server 的 code 分支 → 校验 language='python' → code_ast.parse(...)（见 F.3，得到 ASTNode + 可能的 warning）→ extract_functions/extract_classes（见 F.4/F.5）→ compute_structure_vector（见 F.6，384 维三段编码）→ db.remember_code（见 R.5，结构向量 + 文本向量 + AST 明细入库）→ FTS5 同步。
检索"找找处理超时的函数"→ cross_modal 关键词含"函数"提升 code 权→ parallel_fetch 的 code 路做 AST 语义 + 文本匹配→ 若 query 是"超时重试逻辑"（不含代码语气词）则文本向量优先命中。两条路径（text vs structure）取 max 决定排序，见 R.5 第四步策略。返回结果 attach content_preview + language + function_signatures 摘要，让客户端无需打开原码即可判断是否命中。

### S.4 贯穿一致性提醒

三个场景都遵循——先校验再处理；先 DB 后模型（避免持锁等模型）；模型懒加载；向量与 FTS5 双通道；写路径必审计；write_count 汇聚到学习管线；事件广播不阻塞业务。任何实现若在这些不变式上打折，会破坏附录 O 的调用契约与 Q.2 的不变式，视为与规格背离。实现者可把 S.1-S.3 作为端到端集成测试的真实走查脚本，在 TST.md 中以同样命名挂测试，确保文档描述路径在实际系统可复现。

---

## 附录 T（扩展）: 配置参考表与默认值语义

结合主文档附录 B 与各组件 config，给出一份完整且含语义解释的参考配置表，供运维在 CFG.md 之外对齐运行时行为。KV 格式，均为环境变量或 config 对象字段。

EVLEVEN_DB_PATH：默认 ./data/memory_forge.db，SQLite 主库路径，父目录自动建。EVLEVEN_EMBEDDING_DIM：384 或 768，须与嵌入模型输出一致，变更后需重建向量索引。EVLEVEN_EMBED_MODEL：默认 all-MiniLM-L6-v2（维度 384）。EVLEVEN_SCAN_TRIGGER_COUNT：100，每次写累计达此值触发学习管线。EVLEVEN_L3_THRESHOLD：5，L3 整合最少相似语义记忆数。EVLEVEN_L4_THRESHOLD：20，L4 聚类最少样本数。EVLEVEN_L5_THRESHOLD：50，L5 蒸馏最少情景数。EVLEVEN_L2_DECAY_RATE：0.05，访问衰减率（越小衰减越慢）。EVLEVEN_L2_INACTIVE_DAYS：7，衰减观察窗。EVLEVEN_DEFAULT_TTL_SEMANTIC/EPISODIC/VISUAL/AUDIO/PROCEDURAL/CODE：90/30/180/90/365/365 天，六型默认存活期。EVLEVEN_MAX_CONTENT_LENGTH：2000，文本记忆最大字符。EVLEVEN_MAX_CODE_LENGTH：5000。EVLEVEN_MAX_IMAGE_MB：10，单图上限。EVLEVEN_MAX_AUDIO_DURATION_SEC：1800。EVLEVEN_FUSION_WEIGHT_TEXT/IMAGE/AUDIO/CODE：0.40/0.30/0.15/0.15，跨模态默认权重。EVLEVEN_LLM_TIMEOUT_CONNECT/READ/MSX_RETRIES：10s/60s/2 次。EVLEVEN_CLIP_CACHE_SIZE/MAX_INDEX：1000/50000。EVLEVEN_EMBEDDING_CACHE_SIZE：10000。EVLEVEN_WEB_PORT：8765。EVLEVEN_WEB_TOKEN：管理面板认证 token。EVLEVEN_STATS_CACHE_TTL/ENTITY_CACHE_TTL：60/30 秒。EVLEVEN_DB_BUSY_TIMEOUT/CHECKPOINT：5000ms/2000 页。EVLEVEN_AUTOLOAD_MODELS：0（默认关，CLIP/Whisper 懒加载）。EVLEVEN_WHISPER_SIZE：tiny。EVLEVEN_CLIP_MODEL：openai/clip-vit-base-patch32。EVLEVEN_LLM_PRIMARY/LLM_FALLBACK：deepseek/dashscope。

语义注意——调整融合权重注意保持和≈1（route_modality 会再归一，但设值阶段建议自洽）；调整 TTL 影响 L1 过期节奏与 L2 观察窗重叠；调大 scan_trigger_count 降低学习管线触发频率但延迟概念/模式发现；调大 L4 阈值减少聚类噪声但可能错过小簇概念。任何参数的修改都应在 CFG.md 与运维告警阈值同步更新，保持单一事实来源。

（本节全部正文均为中文纯文本描述，符合零代码块约束；与主文档及既有附录互补，构成对 evleven 各模块到可直接编码程度的完整规格。）


---

## 附录 U（扩展）: 模型生命周期、降级恢复与运维深度走读

本附录补充前述各组件未完全展开的生命周期细节、恢复策略、数据库 VACUUM 与备份、以及长时间运行下的稳定机制。它解答实现者最常问的"当模型缓存损坏怎么自动修复、当 DB 膨胀到多大需要干预、长期运行内存会不会越界"三类问题。

### U.1 CLIP 模型的加载失败分级恢复

CLIP 加载可能经历的失败及其恢复阶梯——第一级网络失败（ConnectionError）：模型文件未在本地缓存。恢复——记录 retry_window（如 15 分钟指数退避后自动重试一次）；若环境配置了 HF 离线镜像或手动预下载路径（EVLEVEN_CLIP_CACHE_DIR 指向已存在权重目录），直接加载本地权重避免网络依赖。第二级文件损坏（加载时 torch 报 size mismatch / 校验失败）：删除损坏缓存文件，重新下载一次；仍失败则该实例标记 clip 为 permanent_degraded 并从 cross_modal 权重中移除 image 模态（L1 降级），但保留其余功能。第三级 CUDA 不可用/显存不足：自动降级 device 为 cpu，记录一次 alarm 事件到 WebPanel；cpu 路径能保证功能可用只是偏慢。整个恢复过程不阻塞记忆服务主线程——load_model 在工具调用线程内进行，失败即返回错误信息给调用方（可重试），绝不因模型问题挂起服务。

### U.2 Whisper 模型的生命周期与批量转录节流

Whisper 单实例驻留约 150MB（fp32 tiny）。运维可选择常驻或按需加载——若音频记忆写入稀疏（如每小时 <5 条），采用 evict_after_idle 策略：转录完成后记录 last_used，若 10 分钟无新转录则 unload 释放内存，下次需要再懒加载。批量转录（一次性导入大量音频）时启用节流队列——最大并发 1（串行）、单条最长 30 分钟、总体积按天配额（如日均 2GB 音频）防止单日转录超出成本预算（对应 CONSTRAINTS-06）。转录结果全部以 transcription + transcript_embedding 持久化，因此即使卸载模型也不影响已有音频记忆的检索——检索走文本向量与 FTS5，不依赖 whisper 在线。

### U.3 嵌入模型单例与重建向量索引

all-MiniLM-L6-v2 单例进程内常驻 22MB。当 DB 中记忆不含向量（早期写入在嵌入不可用时段发生）时，运维可在应用层触发"补向量"后台任务——SELECT id, content, type FROM memories WHERE <无对应的 vec_memories 行> LIMIT 分批，对每批调用嵌入模型批量 encode（batch=64）再 INSERT OR REPLACE 进 vec_memories。若嵌入模型升级（如换成 768 维）导致 embedding_dim 不匹配——需重建：新建 vec_memories_v2 虚拟表（768 维）→ 全量重嵌入 → 原子切换索引名 → 删除旧表。这两条路径在实现中提供 apply_embedding_backfill(entity_id=None, batch_size, dry_run) 与 rebuild_vector_index(new_dim) 两个管理入口。

### U.4 SQLite 长期运行的膨胀控制与备份

长期高频写入量（L1/L2 批量更新、审计追加、learning pipeline 插入）会使 SQLite 文件与 WAL 增长。膨胀控制三件套——一，定期 VACUUM：定义 maintenance window（可配置，默认每周日凌晨 3 点，避开业务峰值）执行 PRAGMA wal_checkpoint(TRUNCATE) 后 VACUUM，回收删除产生的空闲页。二，审计表滚动：audit_trail 按 created 保留 90 天，超期由维护任务 DELETE 并 VACUUM；保留期可在 CFG 调整。三，低水位告警：DB 文件超过告警阈值（默认 2GB）触发 WARNING 并建议归档。备份策略——在线热备：用 sqlite3 backup API（target 副本）在低峰执行一致性快照（WAL 模式下安全）；增量思路——对 vec_memories 这种巨型表若需增量备份，可用 rowid 断点分批导出 jsonl。所有备份从存储路径排除缓存目录（模型权重可由 HF 重下，不纳入备份以省空间）。

### U.5 WebPanel 长连接与断线重连

WebSocket 客户端断线（网络抖动/页面刷新）——服务端 30 秒无心跳即清理连接并移除订阅；客户端 SDK 提供指数退避自动重连，重连后重放最近事件（服务端为每个 entity 保留最近 50 条未 ACK 事件的可选缓冲，供重连同步）。多浏览器窗口——同一 entity 允许多个连接同时订阅，事件广播 fan-out 到所有活跃连接。慢消费者——任何连接的发送队列超 500 条丢弃最旧并标记 dropped_count，上报 stats 供前端提示"连接过慢"。这些机制保证面板实时性对偶发的弱网环境有弹性。

### U.6 学习管线长跑的资源失控防护

L3-L5 学习管线是最容易失控的部分——超大数据量、LLM 长时间响应、聚类大矩阵都可能拖长扫描。防护策略——一，管线级超时：整条 pipeline 设 timeout（默认 300 秒，可配），超时强制中止并记录 incomplete 状态，下次触发可从断点续跑（用 scan_counter 记录已处理位置）。二，内存护栏：L4 聚类强制取样上限 1000 条，杜绝向量矩阵超内存；LLM 输入按 max_tokens 裁剪预检。三，失败隔离：三阶段各自 try/except，单阶段失败仅记录并跳过，不中断其余；同一实体并发触发被 _running 集合阻断。四，限流：管线期间最多 2 个并发 LLM 请求，且 LLM 调用本身有超时与重试上限，避免外部 provider 限流拖垮管线。最终每个管线执行产生一份 per-run 报告（阶段耗时、条数、LLM 调用数与次数），写审计并推送到面板。

### U.7 跨进程/多实例运行的协调约束

单进程模型下所有锁天然成立。若未来做多实例（如 MCP 网关 + 独立调度器），协调约束——DB 写仍走主实例的串行连接（其他实例只读或经网关转发）；模型权重与向量库通过共享盘或对象存储同步；实体级锁升级为 DB 行级锁（用 sqlite 的 BEGIN IMMEDIATE 竞争）。文档当前默认单进程部署（符合 APACHE-2.0 轻量与禁止容器/Docker 的约束），多实例属演进规划而非当前实现边界，但接口设计保持可扩展（所有同步点可替换为分布式实现）。

### U.8 启动自检与灰度降载

启动序列结束时执行一次 self-check 五连——DB 可写（插事务后删除），嵌入模型可 encode（1 个向量），CLIP/Whisper 若启用则各 encode 一次探针，LLM health 探测，WebSocket/HTTP 能 bind。任一失败对应产出 degraded 状态并记录，但服务照常启动（功能降级不整体 down）。灰度降载——当负载检测（请求率、DB 排队深度、模型队列长度）超阈值，先停学习管线，再停批量转录，再停可选面板，最后才拒绝新记忆写入；恢复顺序相反。这与附录 M.6 的内存降级互为配合，保证 CPU/内存/IO 任一方面过载时系统的优先保全顺序——读写核心 > 检索 > 学习 > 面板。

### U.9 与既有文档、测试与运维的衔接

本附录 U 的运维条目在 OPS.md、DEP.md 中应有对应操作说明；可测试策略（TTL 重建、备份一致性、管线超时、重连重放）应在 TST.md 补测试；CLIP/Whisper 缓存目录、VACUUM 窗口、告警阈值等配置已并入附录 T 配置表。实现顺序建议——先核心读写（db）→ 检索（clip/whisper/ast/cross_modal）→ 工具层（server）→ 调度（scheduler/llm）→ 面板（web）→ 运维完善（VACUUM/备份/自检/降载）。此顺序让每一步产出都可独立测试并入主线，推进由测试驱动（呼应 TST.md）。

---

## 附录 V（扩展）: 语义、情景、程序记忆的检索接口细化

### V.1 recall_episodic 完整伪代码

函数签名: recall_episodic(entity_id, time_range=None, event_type=None, limit=10) -> list

第一步，校验——entity_id 必填；time_range 为 (start_iso, end_iso) 可选元组；event_type 可选；limit∈[1,50]。第二步，L1 内联 TTL 扫描（与 recall_semantic 共用，保证情景记忆同样按时效过期）。第三步，构造 WHERE——基础 entity_id=? AND type='episodic' AND state='HOT'；若 time_range 提供 AND created_at BETWEEN ? AND ?；若 event_type 提供 AND json_extract(metadata,'$.event_type')=?（或单独列，视 schema）。ORDER BY created_at DESC LIMIT ?。第四步，强化访问（times_recalled+1、last_recalled_at 刷新）。返回按时间降序的 episode 列表，每条含 summary/detail/outcome/session_id/event_type/created_at。

### V.2 recall_procedural 完整伪代码

函数签名: recall_procedural(entity_id, context, top_k=5) -> dict

第一步，校验——context 为自由文本（描述当前情境）；top_k∈[1,10]。第二步，将 context 编码为向量；从 procedural_memories 关联的向量库做 KNN，或对 procedural_memories 的 condition/action 文本做语义检索（procedural_memories 表内嵌 condition/action 词向量）。第三步，结合 L3 摘要——返回 top_k 条 procedure，每条附 pattern_name、condition、action、confidence、supporting_episodes 数与 usage_count；usage_count 每次被采纳时 +1（用于排序时加权，采纳越多的模式越靠前）。第四步，若某 procedure 的 condition 与 context 高度匹配（相似度 > 0.8），返回体附加 matched_by='semantic' 标记。返回 {'results': [...], 'context_hash': md5(context)} 供调用端缓存。

### V.3 read_memory 与 update_memory 细化

read_memory(memory_id) ——单条查，含依据 type 反序列化的扩展字段（视觉→图像、音频→转录摘要、代码→签名列表）；ID 不存在返回 None（调用方决定 404 或空）。update_memory(memory_id, content=None, confidence=None, tags=None)——动态 UPDATE 仅更动非空字段；若 content 变更则重算文本向量并替换 vec_memories 对应行；confidence 变更影响后续 L1 判定；tags 全量替换；审计 update；返回更新后全量单条。两个函数均要求 entity 级隔离参数不强制（工具层会传 entity_id 作会话作用域检查）。

### V.4 search_audio_transcripts 与 search_code_memory（cross_modal 内部方法）

search_audio_transcripts(query, top_k)——在 audio 记忆的转录文本上做 FTS5 + 向量双路，语料即 memories(type='audio').content（存的是 transcript）。返回带 language、duration、transcript_excerpt。search_code_memory(query, top_k)——对 memories(type='code') 做文本向量检索与 FTS5，并在 DB 端用结构向量做相似召回，三路取 max 排序（见 R.5）。两者均可被 cross_modal 的 parallel_fetch 单独调用（附录 G.3 的 tasks 表所列 stub 的实际实现即此二函数）。实现时只需针对 memories 表加 type 过滤即可复用 search_memory 的融合骨架，避免重写。

### V.5 检索边界与一致性

所有 recall/search 统一遵守——只返回 state='HOT'（或显式 WARM 的变体），不返回 EXPIRED/MERGED；向量与 FTS5 两路任一缺失时另一路照常返回并标注来源；limit 恒有上界；返回内容永远包含 content_preview 与 created_at 便于客户端排序展示。这些边界保证六种记忆类型在语义、时间、程序三条检索接口上行为一致，符合 CONSTRAINTS-03 的检索契约。

---

## 附录 W（扩展）: 安全与隐私的工程落地细节

对照 CONSTRAINTS-09（安全）与 10（隐私），给出工程化的逐项落地清单与实现注意点。

### W.1 敏感内容处理（脱敏与不落盘）

LLM 请求前——调用方（scheduler/server）对 content 做敏感扫描：识别邮箱、手机号、身份证、密钥格式（正则），默认脱敏为 [REDACTED] 才送入 LLM（因为 LLM 请求可能离开本机）。写库路径——content 不显式脱敏（用户有权存储自有数据），但对含疑似密钥的记忆在 metadata 打 redaction_flagged 标记，供导出时二次提醒。日志永不记录原始 content 全文，审计只存前 100 字符。Token 与 API Key 永不落盘日志（J.7）。

### W.2 认证与授权细化

MCP 传输（stdio）默认可信本机（OS 用户权限边界），若走 TCP/SSE 则强制 Token——从标准 MCP 头的 bearer 或参数取，constant-time 比对。WebPanel 每一次请求鉴权（U.8 认证中间件）。实体隔离——entity_id 作为数据寻址主键贯穿所有 DB 查询，杜绝跨实体泄漏；工具层把调用方的 entity 上下文强制注入查询。管理类操作（删除永久、导入导出、queue 清空）要求更高权限 token（EVLEVEN_ADMIN_TOKEN，可独立于查看 token 配置）。

### W.3 输入边界与注入防护

所有用户提供的字符串当 SQL 参数绑定（禁止字符串拼接进 SQL）。FTS5 MATCH 的查询串做 token 转义，阻止 FTS5 表达式注入（非法操作符周围加引号或捕获 parse 异常回退 LIKE）。导出路径禁止任意文件写——只允许导出到配置的 EVLEVEN_EXPORT_DIR 或用内存返回。导入 JSON 做 schema 白名单校验（多余字段丢弃、主键类型强转），拒绝任意对象反弹射。图像路径仅接受配置的 data 目录内绝对路径，配合前缀校验防目录穿越。

### W.4 隐私删除与忘记权

用户可对单条记忆执行永久删除（forget permanent=True）——数据、向量、链接、FTS content 一并清除。实体级删除——递归删除其全部记忆、概念、程序记忆、层级关系与审计中的引用（保持审计仅存匿名 id/时间以便追责，实体名在删除后散列化不再明文关联）。提供"一键抹除实体"管理入口并写入不可逆审计。数据导出支持为留档做脱敏副本（redact_secrets=True 选项，导出时对 content 应用 W.1 的脱敏正则），满足合规诉求。

### W.5 审计防篡改链

audit_trail 的 hash_chain——每条记录存前一跳 hash，构成链式依赖，任何人改动历史某条会导致其后所有 hash 失联，便于检测篡改（TAMPERE_DETECTED）。实现细节——hash 计算纳入 event_id、timestamp、operation_type、target_id、old/new_value、prev_hash 的规范序列化；校验函数 verify_chain() 从最新回溯校核。此机制不保证绝对安全（攻击者可重算整链），但提供较高的纵深防御（结合只读 media/独立目录权限提升成本）。

### W.6 运行时安全默认值清单

token 在内存中为普通 str（符合轻量定位），但设置文件权限 600 且不在健康检查响应中回传；http.server 绑定默认 127.0.0.1（避免误暴露局域网）；CORS 仅允许显式配置的来源；WebSocket 心跳不夹带敏感数据；模型缓存目录与数据目录分开，备份跳过模型缓存。以上全部符合 Apache-2.0 轻量自托管定位，无需引入重安全组件。

---

## 附录 X（扩展）: 端到端验收走查与常见实现陷阱

本附录以"实现者在编码中易踩的坑"与"验收可观察信号"两个视角收尾，形成可操作的验收依据。

### X.1 高频实现陷阱清单

陷阱一——向 vec_memories 写入前忘记取 rowid 用 lastrowid 关联 memories，导致向量与记忆无法反查。规避：remember_* 路径统一先 INSERT memories 再 lastrowid。陷阱二——FTS5 触发器未创建却仍尝试 SELECT 全文，报 no such table fts_memories。规避：初始化步骤七必须执行 CREATE TRIGGER 三件套。陷阱三——软删除后 FTS5 仍能命中 EXPIRED content，导致已遗忘内容出现在结果。规避：所有检索 WHERE 显式 state='HOT' 过滤，而非依赖 FTS5 自身。陷阱四——WHISPER 无 ffmpeg 时对 mp3 抛的是底层 OSError 而非 ERR-MOD-005。规避：E.2 预检 shutil.which('ffmpeg') 显式判错。陷阱五——cross_modal 在 image 模态不可用却未从权重中移除，导致 fusion 归一化除零。规避：G.4 用 max 值取 1e-9 下限，且 G.2 已过滤不可用模态。陷阱六——numpy.float32 直接进 json.dumps 报错。规避：所有对外返回值过 _to_json_safe()（O.2）。陷阱七——LLM 返回含 markdown 围栏导致 json 解析失败。规避：J.4 显式剥离 ```。陷阱八——学习管线同时触发同一 entity 两次重叠扫描。规避：H.6 _running 集合原子 add 阻断。陷阱九——SQLite 跨线程访问报 check_same_thread。规避：L.1 统一连接 RLock + 写委托主线程。陷阱十——大导出把整个字符串塞内存导致 OOM。规避：export 流式写缓冲、8MB 上限。

### X.2 验收可观察信号（通过判据）

写路径——新记忆能查到实体列表且 state=HOT；同 content 二次写入返回 updated 且 count 不增。检索——对已知语义插入后，用同义查询能向量命中且 score 合理；FTS5 关键字查询精确命中。忘记——软删后列表不再出现（但历史全文可查）；硬删后向量与链接均消失。跨模态——图库中存在 CAT 图，query "猫" 能经 text×image 融合返回且 modality_hits 含 image；仅停用 clip 后同查询仍走降级返回 text 结果。调度——write_count 达阈值自动触发 pipeline；审计出现 l3/l4/l5 记录；pipeline 期间网页可见事件推送到 channel。LLM——主 provider 返回正常计入成本；断网后 fallback 到备 provider 或 None 时调用方正确降级。Web——读面板分页与 X-Total-Count 正确；WS 连接断线清理无僵尸；认证错误 401 不泄露内部错误。运维——VACUUM 后文件收缩；审计滚动删除后无孤儿 id；自检五连通报告 degraded 与 ok。

### X.3 收尾

至此，本深度实现规格扩展（附录 C 至 X）覆盖了 evleven 各模块从函数级伪代码、跨模块协作、并发与内存、性能优化、运维到安全与验收的完整闭环。它与主文档 §2-§13 及原有附录 A/B、配套的 TST.md 与运维文档共同构成可直接支撑编码与测试的单一事实来源。实现者按附录顺序推进、按 Q.1 逐项核对、按 X.1 规避陷阱、按 X.2 验收信号回归，即可产出与规格语义一致的生产级实现。
