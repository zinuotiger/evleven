# evleven — 数据模型与 ERD 设计附录 (Appendix-D)

> 项目: evleven (第11个项目)
> 定位: MemoryForge MCP × 多模态记忆引擎
> 类型: 🟢 Agent型
> 版本: v1.0
> 日期: 2026-07-31
> 状态: 草案 → 评审中
> 文档负责人: 子Agent D1
> 关联文档: TECH-ANCHOR.md, PRD-Core.md, Appendix-A.md (竞品深度), Appendix-B.md (API规格), Appendix-C.md (基准测试), Appendix-E.md (LLM安全), ADD.md (架构决策)
> 技术约束: SQLite 3.40+ WAL模式, sqlite-vec (文本384维), CLIP ViT-B/32 (图像512维), FTS5全文索引, Whisper tiny本地转录, tree-sitter代码AST, 零依赖单文件部署

---

## 文档说明

本文档是 evleven 项目的数据建模附录，承载六型记忆、实体图谱、多模态扩展、学习管线输出、审计与运维支撑等全部持久化层的完整设计。它是后端工程师实现 schema 定义的权威依据，也是数据库迁移、索引优化、触发器开发、性能调优的输入规格。

### 与 PRD-Core 的对照关系

- PRD-Core 第4章「认知模型」定义了六型记忆的概念语义，本文档第2章的持久化结构与之对应。
- PRD-Core 第5章「五级遗忘生命周期」定义了 HOT/WARM/COLD/EXPIRED/MERGED 五种状态，本文档在 memories 表和 semantic_memory 等表中落实为 lifecycle 字段及状态字段。
- PRD-Core 第6章「MCP工具设计」定义了对外工具契约，本文档的字段与约束是工具实现读写的数据底座。
- PRD-Core 第7章「跨模态检索引擎」定义了检索流程，本文档的向量虚拟表、FTS5表、融合检索索引策略与之配套。

### 阅读约定

| 记号 | 含义 |
|------|------|
| PK | 主键，唯一标识一行 |
| FK | 外键，引用另一表的列，保证引用完整性 |
| UNIQUE | 唯一约束，列值在表内不可重复 |
| NOT NULL | 非空约束，列必须填写 |
| DEFAULT | 默认值，插入未指定时自动填充 |
| CHECK | 检查约束，限制合法取值域 |
| AUTOINCREMENT | 自增主键属性，保证 ID 单调递增不重用 |

### 类型映射约定

本文档采用与 SQLite 3.40+ 一致的 storage class 表达，兼容多种 ORM 绑定。类型背后对应关系如下：

| 文档类型 | SQLite storage class | 说明 | 典型用途 |
|----------|----------------------|------|----------|
| INTEGER | INTEGER | 有符号 64 位整数，可作自增主键 | ID、计数、时间戳(epoch秒) |
| TEXT | TEXT | UTF-8 文本，支持任意长度 | 内容、摘要、路径、JSON |
| REAL | REAL | IEEE 754 浮点数 | 置信度、成功率、向量元素的离散浮点表示 |
| BLOB | BLOB | 二进制字节串 | 向量原始字节、哈希、AST序列化 |
| CHAR(n) | TEXT | 定长文本的上界约束 | 语言代码、类型枚举 |
| VARCHAR(n) | TEXT | 变长文本加上界约束 | 名称、类型、状态 |
| BOOLEAN | INTEGER | 0/1 整型表达布尔 | 成功标志、噪声标志 |


---

# 1. 实体-关系图 (ERD)

## 1.1 全库 ASCII ERD 总览

本图展示 evleven 单数据库文件中全部持久化表的组织关系。下方 ASCII 图中，横向代表主链路，纵向代表支撑扩展链路。字段仅标出主键、外键、核心业务字段，完整字段见第2章逐表定义。

<pre>
                        ┌─────────────────────────────────────────────────┐
                        │                   memories                       │  ← 核心多型记忆主表
                        │  id INTEGER PK                                    │     (六型记忆统一入口)
                        │  type VARCHAR(20)  semantic/episodic/procedural/ │
                        │       visual/audio/code                           │
                        │  state HOT/WARM/COLD/EXPIRED/MERGED                │
                        │  content TEXT(≤2000)  entity_id FK  ...           │
                        └───────┬────────────────────┬────────────┬────────┘
                                │ type=semantic      │ type=epis  │ type=proc
                                │ 1:1                │ 1:1        │ 1:1
                                │                    │            │
        ┌───────────────────────▼──┐   ┌─────────────▼──┐  ┌───────▼──────────────┐
        │   semantic_memory        │   │ episodic_memory │  │ procedural_memory    │
        │  semantic_memory_id PK    │   │ episodic_mem_id PK│ │ procedural_mem_id PK │
        │  content, category,       │   │ session_id,       │ │ pattern_name,        │
        │  confidence, embedding    │   │ event_type,       │ │ condition, action,   │
        │  ttl_days(90), lifecycle  │   │ summary, detail,  │ │ supporting_episodes, │
        │                           │   │ outcome,          │ │ success_rate,        │
        │                           │   │ outcome_success,  │ │ ttl_days(365)        │
        └───────────────────────────┘   └──────────────────┘  └─────────────────────┘



        ┌───────────────────────────┐   ┌──────────────────┐  ┌─────────────────────┐
        │        visual_memory      │   │   audio_memory   │  │     code_memory     │  ← 三张多模态扩展表(新增)
        │  visual_memory_id PK       │   │  audio_memory_id PK│  │  code_memory_id PK   │     (V2 引入)
        │  image_path, image_hash,  │   │  audio_path,       │  │  code_snippet(≤5000),│
        │  ocr_text, image_type,    │   │  audio_hash,       │  │  language, ast_json, │
        │  width, height, file_size │   │  duration_seconds, │  │  function_signatures,│
        │  ttl_days(180)            │   │  ttl_days(90)      │  │  ttl_days(365)       │
        └───────────┬───────────────┘   └─────────┬────────┘  └─────────┬───────────┘
                    │ image_memory_id FK          │ audio_memory_id FK   │ code_memory_id FK
                    ▼ 1:1                        ▼ 1:1                 ▼ 1:1
        ┌──────────────────────┐      ┌────────────────────────┐  ┌──────────────────────┐
        │      vec_images      │      │     audio_transcripts  │  │       code_asts       │  ← 多模态向量/结构化表
        │  image_memory_id PK/FK│      │  audio_memory_id PK/FK  │  │  code_memory_id PK/FK  │
        │  embedding BLOB       │      │  transcript TEXT,       │  │  language, ast_type,  │
        │  (CLIP 512×4B=2048B) │      │  language, confidence,  │  │  node_count, max_depth│
        │  [sqlite-vec virtual] │      │  word_timestamps(JSON)  │  │  function_defs,       │
        └──────────────────────┘      └────────────────────────┘  └──────────────────────┘
                                                                        类_defs
                                                                    (见下方 text 嵌入行)
        ┌─────────────────────────────────────────────────────────┐
        │                       vec_memories                      │  ← 文本向量虚拟表(全部文本类记忆)
        │  rowid INTEGER PK  embedding BLOB(384×4B=1536B)         │
        │  [sqlite-vec virtual table, text 384维]                 │
        └─────────────────────────────────────────────────────────┘
                                   ▲
                                   │ rowid ↔ memories.id (多态关联)
                                   │ 覆盖 semantic/episodic/procedural/
                                   │       visual的ocr/transcript/audio/code文本

        ┌──────────────────────────────────────────────────────────┐
        │                       fts_memories                       │  ← FTS5 全文索引虚拟表
        │  rowid INTEGER  content TEXT  ocr_text TEXT               │
        │  transcript TEXT  code_snippet TEXT                       │
        │  [FTS5 virtual table, 中文分词扩展, contentless外部内容表] │
        └──────────────────────────────────────────────────────────┘
                                   ▲
                                   │ rowid ↔ memories.id
</pre>

**实体图谱链路**（知识图谱支撑，独立回路）:

<pre>
        ┌────────────────────┐        ┌────────────────────┐      ┌──────────────────────┐
        │    entity_types    │        │  entity_hierarchy  │      │       entities       │
        │  type_id PK         │<───────│  entity_id FK       │      │  entity_id PK         │
        │  type_name UNIQUE  │        │  parent_id FK       │      │  name UNIQUE          │
        │  description       │        │  depth INT           │      │  entity_type FK       │
        └────────────────────┘        └────────────────────┘      │  metadata TEXT(JSON)  │
               ▲ 1:N                                                        │
               │                                                            │
        ┌──────┴───────────────────────────────────────────────────────────▼──────┐
        │                         relationships                                     │
        │  relationship_id PK                                                       │
        │  source_entity_id FK  target_entity_id FK        (实体-实体有向边)        │
        │  relationship_type VARCHAR(50)  evidence_count                              │
        │  confidence REAL  weight REAL  ...                                         │
        └──────┬────────────────────────────────────────────────────────────────────┘
               │
        ┌──────▼─────────────────────────────┐
        │      entity_memory_links           │   ← 实体↔记忆 多对多连接表
        │  link_id PK                         │
        │  entity_id FK  memory_id FK         │
        │  role VARCHAR(50)  strength REAL    │
        └─────────────────────────────────────┘

        memories ─────► entity_memory_links ◄───── entities   (多对多)
</pre>

**学习管线输出与运维支撑**（L3/L4/L5 产物 + 审计 + 运维）:

<pre>
        ┌───────────────────────┐   ┌───────────────────────┐   ┌───────────────────────┐
        │       patterns        │   │     concept_nodes      │   │  procedural_memories  │
        │  pattern_id PK         │   │  concept_id PK          │   │  (见上方, L5 落地)     │
        │  name UNIQUE           │   │  name VARCHAR(255)      │   │                       │
        │  pattern_type(L3)      │   │  description TEXT       │   │  procedural 主表      │
        │  ...                   │   │  domain VARCHAR(50)     │   │  即L5学习者产出       │
        └───────────────────────┘   │  ttl_days(180)           │   └───────────────────────┘
                                              ▲
                                              │ 由 L4 抽象学习者生成
                                              │
        ┌───────────────────────┐   ┌───────────────────────┐   ┌───────────────────────┐
        │      audit_trail      │   │     review_queue       │   │     scan_counter      │
        │  audit_id PK           │   │  review_id PK           │   │  stat_id PK            │
        │  action VARCHAR(50)   │   │  memory_type VARCHAR   │   │  scan_type VARCHAR    │
        │  entity_type          │   │  reason VARCHAR        │   │  total_scanned INT    │
        │  entity_id            │   │  priority VARCHAR      │   │  merged_count INT     │
        │  [append-only]        │   │  status(queued/reviewed)│  │  expired_count INT    │
        └───────────────────────┘   └───────────────────────┘   │  last_run_at          │
                                                                 │  [每L层一行, 单飞行]  │
                                                                 └───────────────────────┘
</pre>

## 1.2 关系基数汇总

| 左表 | 关系 | 右表 | 基数 | 说明 |
|------|------|------|:----:|------|
| memories | type 判别 | semantic_memory | 1:1(可空) | 语义型记忆详情，非语义型为 NULL |
| memories | type 判别 | episodic_memory | 1:1(可空) | 情景型记忆详情 |
| memories | type 判别 | procedural_memory | 1:1(可空) | 程序型记忆详情 |
| memories | type 判别 | visual_memory | 1:1(可空) | 视觉型记忆详情 (V2) |
| memories | type 判别 | audio_memory | 1:1(可空) | 音频型记忆详情 (V2) |
| memories | type 判别 | code_memory | 1:1(可空) | 代码型记忆详情 (V2) |
| semantic_memory | embedding 关联 | vec_memories | 1:1 | 向量行，多态复用 |
| visual_memory | 1:1 | vec_images | 1:1 | 图像 CLIP 向量 |
| audio_memory | 1:1 | audio_transcripts | 1:1 | 转录结果 |
| code_memory | 1:1 | code_asts | 1:1 | AST 结构 |
| all memories | 全文 | fts_memories | 1:1 | FTS5 索引行 |
| entities | N:1 | entity_types | N:1 | 实体归属类型 |
| entities | N:1 | entity_hierarchy | N:1 | 实体父节点 |
| entity_hierarchy | 1:N | entity_hierarchy | 递归 | 父子层级 |
| entities | M:N | memories | M:N | 经 entity_memory_links |
| entities | M:N | entities | M:N | 经 relationships |
| (任意表写操作) | 1:N | audit_trail | 1:N | 追加式审计 |
| (合并候选) | 1:N | review_queue | 1:N | 待审核池 |

## 1.3 数据流：从写入到检索的物理路径

一张图片被 `memory_create_image` 接收后，物理落库路径如下：

1. 写入 `memories` 主表一行，type=visual，state=HOT。
2. 写入 `visual_memory` 详情行，存储文件元数据、OCR 文本、哈希。
3. CLIP 编码 → `vec_images` 虚拟表写入 512 维向量 BLOB。
4. 文本派生内容（OCR文本、文件名、描述）→ `vec_memories` 写入 384 维文本向量。
5. 同步写入 `fts_memories` 的 ocr_text 与 content 全文索引列。
6. 若关联了实体，写 `entity_memory_links`。
7. 写 `audit_trail` 一条 memory_create 记录。

检索时，模式路由算法决定入口表：关键词查询走 FTS5，语义查询走 vec_memories 或 vec_images，跨模态融合由第7章融合排序器聚合各路召回。

## 1.4 多态关联设计说明

evleven 的记忆实体采用「主表 + 类型分表」的多态持久化模式，而非在 memories 上堆砌所有列。理由：

- **写放大控制**：非本类型的列恒为 NULL，堆砌会造成行宽巨大、空间浪费、索引失效。
- **类型演进**：新增记忆类型只需新增分表 + 主表 type 枚举扩展，不改既有表结构。
- **查询聚焦**：按类型过滤可直接命中分表，避免全宽表扫描。

多态关联以 memories.id 作为分表外键，类型由主表 type 字段判别，分表主键与 memories.id 同名并兼任 FK（1:1 语义）。这是关系数据库表达"共性与个性"的经典超类-子类模式。

---

# 2. 数据模型定义 (逐表规格)

本章为 evleven 数据库中全部持久化表给出权威定义，含表用途、完整字段表、索引清单、触发器等。表按功能域分组：核心记忆域、多模态扩展域、实体图谱域、学习管线域、审计运维域。

---

## 2.1 核心记忆主表: memories

### 用途

memories 是六型记忆的统一主表，也是整个系统的枢纽。每一型记忆（语义、情景、程序、视觉、音频、代码）在写入时首先在此表创建一行，随后根据 type 在对应分表写入详情。memories 承担类型判别、生命周期状态机、热度、审计关联、向量与全文索引的多态入口等职责。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | INTEGER | PK, AUTOINCREMENT | — | 记忆唯一标识，兼作多态关联的公共外键与向量/全文索引的 rowid |
| type | VARCHAR(20) | NOT NULL | — | 记忆类型枚举：semantic/episodic/procedural/visual/audio/code |
| content | TEXT | NULL 允许 | NULL | 规范的文本表述（语义<2000、代码<5000 详见分表约束），多模态记忆为派生描述 |
| state | VARCHAR(20) | NOT NULL, CHECK(state IN ('HOT','WARM','COLD','EXPIRED','MERGED')) | 'HOT' | 五级遗忘生命周期状态 |
| source | VARCHAR(50) | NULL | NULL | 记忆来源：user/session/ai_memory_scan/manual_import/extension/others |
| scope | VARCHAR(100) | NULL | NULL | 作用域/命名空间（多 Agent 隔离用） |
| is_deleted | BOOLEAN | NOT NULL | 0 | 软删除标记，硬删仅在迁移时执行 |
| entity_count | INTEGER | NOT NULL | 0 | 关联实体计数，冗余便于图谱概览 |
| access_count | INTEGER | NOT NULL | 0 | 访问次数，参与热度计算 |
| last_accessed_at | INTEGER | NULL | NULL | 最近访问时间戳(epoch秒) |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间戳 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间戳，由触发器自动维护 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_memories_type | (type) | 普通 | 按类型快速过滤 |
| idx_memories_source | (source) | 普通 | 来源统计与筛选 |
| idx_memories_state | (state) | 普通 | 扫描器按状态批量处理 |
| idx_memories_type_state | (type, state) | 复合 | 类型+状态联合过滤，扫描管线主查询 |
| idx_memories_created_at | (created_at) | 普通 | 时间排序、过期扫描 |
| idx_memories_updated_at | (updated_at) | 普通 | 变更追踪、增量扫描 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_memories_updated_at | AFTER UPDATE | 自动将 updated_at 更新为 CURRENT_TIMESTAMP |
| trg_memories_audit_insert | AFTER INSERT | 向 audit_trail 追加 memory_create 审计记录 |
| trg_memories_audit_update | AFTER UPDATE | 向 audit_trail 追加 memory_update（含旧/新 state 对比） |
| trg_memories_audit_delete | AFTER DELETE | 向 audit_trail 追加 memory_delete 审计记录 |

---

## 2.2 六型记忆分表（第3章详述）

语义、情景、程序、视觉、音频、代码六张分表的完整设计集中在第3章，以避免重复。其在 memories 之外均遵循以下共同约定：

- 每张表主键与 memories.id 同名，兼任外键指向 memories.id（ON DELETE CASCADE）。
- 每张表特有字段在此前追加，公共透明度/热度字段见 memories。
- 每张表定义与主表相同的 updated_at 自动维护触发器（或由应用层统一维护）。<br>
（推荐：分表不单独维护 updated_at，统一以 memories.updated_at 为准，减少触发器数量；本文档采用"统一维护"方案，分表仅保留业务专属字段。）

---

## 2.3 文本向量虚拟表: vec_memories

### 用途

vec_memories 是一张 sqlite-vec 虚拟表，存储三类文本型记忆（语义、情景、程序）以及多模态记忆的文本派生（OCR、转录、代码片段）的 384 维文本向量。文本嵌入由 all-MiniLM-L6-v2 模型生成，向量以 4 字节浮点 BLOB 存储，与 memories 主表通过 rowid 建立多态关联。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| rowid | INTEGER | PK (virtual) | — | 与 memories.id 一一对应，1:1 多态关联 |
| embedding | BLOB | NOT NULL | — | 384 维 float32 向量，字节长度 384×4=1536 字节 |

说明：sqlite-vec 虚拟表以 embedding 作为向量列，rowid 作为主键。该表亦为 vec0 类型，内置 vec_distance_l2 / vec_distance_cosine 等标量函数供最近邻查询使用。

### 索引

sqlite-vec 虚拟表使用自身的向量索引机制；本表不建常规 B 树索引，检索靠 vec_search 扩展（top-k 扫描）。物理验证与性能基线见 Appendix-C。

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_vec_memories_sync | AFTER INSERT ON memories | 当插入语义/情景/程序记忆时，应用层同步写向量行；虚拟表内部不含业务触发器，同步逻辑在应用层事务内完成 |
| trg_vec_memories_cleanup | AFTER DELETE ON memories | 删除记忆时同一事务删除对应向量行 |

### 多态写入约定

一份 JSON 内容可能在 memories 链路上产生多条向量，例如：语义记忆 → 一行 384 维向量；视觉记忆 → OCR 文本 → 一行 384 维向量；音频记忆 → 转录文本 → 一行 384 维向量；代码记忆 → 代码片段 → 一行 384 维向量。每条文本向量都在 vec_memories 中占一行，rowid 均指向对应 memories.id，避免对 memories 各分表重复建向量表。

---

## 2.4 图像向量虚拟表: vec_images (V2 新增)

### 用途

vec_images 存储图像记忆的 CLIP 联合嵌入，512 维 float32 向量（字节长度 2048 字节）。CLIP 的文本-图像联合嵌入空间使"文搜图""图搜图"成为可能，是跨模态检索的图像端入口。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| rowid | INTEGER | PK (virtual) | — | 对应 visual_memory 记录 ID |
| image_memory_id | INTEGER | FK, UNIQUE | — | 关联的视觉记忆 ID，指向 memories.id(type=visual) |
| embedding | BLOB | NOT NULL | — | CLIP ViT-B/32 输出 512 维 float32，字节长度 512×4=2048 字节 |

### 索引

sqlite-vec 向量索引作为虚拟表内部结构维护。

### 触发器

与 vec_memories 相同模式：visual_memory 插入后同步写入；删除时级联清理。

### 降级策略

若部署环境缺少 CLIP（Optional 依赖），TECH-ANCHOR 允许降级：将图像向量另行存入独立 SQLite 表（平替 schema），并以 vec_images 相同的语义暴露给检索层，应用层对两种后端透明。默认路径为 vec_images 虚拟表。

---

## 2.5 全文索引虚拟表: fts_memories

### 用途

fts_memories 是一张 FTS5 虚拟表，为全部记忆的文本字段提供子串/highlight/短语/布尔/中文分词检索能力，作为向量检索的关键词补充路径。采用 contentless 外部内容表模式，rowid 关联 memories.id，避免重复存储大文本。

### 字段定义

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| rowid | INTEGER | PK (virtual) | 与 memories.id 对应 |
| content | TEXT | 索引列 | 语义/情景/程序记忆的正规文本 |
| ocr_text | TEXT | 索引列 | 视觉记忆的 OCR 文本 |
| transcript | TEXT | 索引列 | 音频记忆的转录文本 |
| code_snippet | TEXT | 索引列 | 代码记忆的代码片段 |
| summary | TEXT | 索引列 | 情景记忆的摘要 |

### 索引

FTS5 内部倒排索引配置 tokenizer。中文场景启用 trigram tokenizer 或 unicode61 + 预分词扩展，以保证中文短语匹配质量。详见 Appendix-C 分词基准。

### 触发器

contentless 模式要求应用层在 memories 增删改时维护 fts 行（插入/更新同步执行 upsert 到 fts_memories；删除时 DELETE）。可由应用层统一实现，或部署 INSERT/DELETE/UPDATE 三级触发器。推荐应用层事务内同步维护，以便向量与全文原子一致。

---

## 2.6 实体类型表: entity_types

### 用途

entity_types 定义实体类型字典，如 person、organization、document、url、task、project、meeting、product 等。实体类型作为 entities 表的外键枚举参照，保证命名空间统一、统计口径一致。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| type_id | INTEGER | PK, AUTOINCREMENT | — | 类型唯一标识 |
| type_name | VARCHAR(50) | NOT NULL, UNIQUE | — | 类型名，全局唯一（person/chart/module...） |
| description | TEXT | NULL | NULL | 类型语义说明 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |

### 索引

内置 UNIQUE 约束即满足等值命名查询；可选低频扩展索引（如按创建时间）视规模决定，默认不建。

### 触发器

无业务触发器。（类型字典为人工/LLM 维护的静态数据。）

---

## 2.7 实体表: entities

### 用途

entities 存储被记忆系统认识的世界要素：人、组织、文档、代码模块、URL、会议、项目等。实体是知识图谱的节点，也是记忆检索的稳定锚点。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| entity_id | INTEGER | PK, AUTOINCREMENT | — | 实体唯一标识 |
| name | VARCHAR(255) | NOT NULL, UNIQUE | — | 实体名，入库前规范化（去除空格差异） |
| entity_type | VARCHAR(50) | NOT NULL | 'person' | 引用 entity_types.type_name |
| summary | TEXT | NULL | NULL | 实体摘要（可由 LLM 提炼） |
| metadata | TEXT | NULL | NULL | JSON 扩展元数据（别名、属性、偏好等） |
| is_internal | BOOLEAN | NOT NULL | 0 | 是否为系统内部实体 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_entities_type | (entity_type) | 普通 | 按类型筛选实体 |
| idx_entities_name | (name) | UNIQUE | 名字查重、去别名的命中路径 |

### 触发器

trg_entities_updated_at：AFTER UPDATE 维护 updated_at；trg_entities_audit：INSERT/UPDATE 写 audit_trail。

---

## 2.8 实体层级表: entity_hierarchy

### 用途

entity_hierarchy 以"实体为节点、父节点为另一实体"的有向森林方式表达层级（组织树、项目树、代码目录树等）。它是 entities 上的递归自引用结构，一个实体至多一个父节点（nodes 为树）。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| hierarchy_id | INTEGER | PK, AUTOINCREMENT | — | 层级关系唯一标识 |
| entity_id | INTEGER | FK, NOT NULL, UNIQUE | — | 子实体 ID，每个实体在树中至多出现一次作为节点 |
| parent_id | INTEGER | FK, NULL | NULL | 父实体 ID；NULL 表示根节点 |
| depth | INTEGER | NOT NULL | 0 | 距根深度；根为 0 |
| path | VARCHAR(1024) | NOT NULL | '' | 物化路径，如 "root/sub/sub2"，加速祖先/后代查询 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_entity_hier_parent | (parent_id) | 普通 | 按父查子 |
| idx_entity_hier_entity | (entity_id) | UNIQUE | 实体→节点 反查 |
| idx_entity_hier_depth | (depth) | 普通 | 层级深度过滤 |

注：path 列是反范式字段，用于避免递归 CTE；更新父节点时会级联重写子树 path，详见 ADD.md。

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_entity_hierarchy_cycle_guard | BEFORE INSERT/UPDATE | 阻止插入导致环的边（parent 链回自身） |
| trg_entity_hierarchy_path | AFTER UPDATE | 父节点变更时重写该子树所有 path |

---

## 2.9 实体-记忆连接表: entity_memory_links

### 用途

entity_memory_links 实现 entities 与 memories 之间的多对多关联。一条记忆可关联多个实体（如一篇文档被多个项目引用），一个实体也可关联多条记忆。该表是实体图谱与记忆主表联结的桥梁，也是词义消歧、去重的辅助参照。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| link_id | INTEGER | PK, AUTOINCREMENT | — | 连接唯一标识 |
| entity_id | INTEGER | FK, NOT NULL | — | 关联实体 |
| memory_id | INTEGER | FK, NOT NULL | — | 关联记忆 |
| role | VARCHAR(50) | NULL | NULL | 实体在记忆中的角色（subject/object/author/mentions） |
| strength | REAL | NOT NULL | 1.0 | 关联强度(0~1)，随引用次数/置信度更新 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 建立时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_emlinks_entity | (entity_id) | 普通 | 由实体查记忆 |
| idx_emlinks_memory | (memory_id) | 普通 | 由记忆查实体 |
| idx_emlinks_unique | (entity_id, memory_id) | UNIQUE | 防重复关联 |

### 触发器

trg_emlinks_check：BEFORE INSERT 校验 entity 与 memory 均存在（外键已保证）。

---

## 2.10 关系表: relationships

### 用途

relationships 存储两类关系：实体与实体之间的有向边（如 A 是 B 的成员、A 依赖 B、A 提到了 B），以及实体与记忆之间的归属关系（作为增强路径）。该表构成知识图谱的边集合，权重与置信度参与图谱排序与联想检索。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| relationship_id | INTEGER | PK, AUTOINCREMENT | — | 关系唯一标识 |
| source_entity_id | INTEGER | FK, NOT NULL | — | 关系起点实体 |
| target_entity_id | INTEGER | FK, NULL | NULL | 关系终点实体（实体-实体时必填） |
| source_memory_id | INTEGER | FK, NULL | NULL | 关系起点记忆（实体-记忆关系时填充） |
| target_memory_id | INTEGER | FK, NULL | NULL | 关系终点记忆 |
| relationship_type | VARCHAR(50) | NOT NULL | — | 关系类型（works_on/mentions/depends_on/belongs_to...） |
| relationship_desc | TEXT | NULL | NULL | 人类可读描述 |
| confidence | REAL | NOT NULL | 0.9 | 抽取置信度(0~1) |
| weight | REAL | NOT NULL | 1.0 | 关系强度，用于排序加权 |
| evidence_count | INTEGER | NOT NULL | 0 | 支撑该关系的证据（记忆/事实）条数 |
| is_active | BOOLEAN | NOT NULL | 1 | 启用标记，L3/L5 冗余合并可软禁用 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 关系类型约束

一条关系行必须满足：要么 source_entity_id 存在且 target_entity_id 存在（实体-实体），要么 source_entity_id 存在且 source_memory_id 存在（实体-记忆锚定），其余组合由 CHECK 约束限制为上述两种合法形态，避免关系语义歧义。

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_rel_source_entity | (source_entity_id) | 普通 | 由源实体的出边 |
| idx_rel_target_entity | (target_entity_id) | 普通 | 由目标实体的入边 |
| idx_rel_unique_ee | (source_entity_id, target_entity_id, relationship_type) | UNIQUE | 实体-实体去重 |
| idx_rel_type | (relationship_type) | 普通 | 类型过滤 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_rel_check_mode | BEFORE INSERT | 校验关系形态为实体-实体或实体-记忆之一 |
| trg_rel_updated_at | AFTER UPDATE | 维护 updated_at |

---

## 2.11 审计表: audit_trail

### 用途

audit_trail 是系统的不可变审计日志，追加式写入、禁止更新/删除（由触发器硬约束）。它记录所有对记忆、实体、关系、图谱的写操作，是合规追溯、故障定位、LLM 安全审计的核心依据（与 Appendix-E 联动）。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| audit_id | INTEGER | PK, AUTOINCREMENT | — | 审计记录唯一标识 |
| timestamp | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 操作时间 |
| action | VARCHAR(50) | NOT NULL | — | 操作类型（memory_create/update/delete, entity_*...） |
| entity_type | VARCHAR(50) | NULL | NULL | 被操作对象类型（memory/entity/relation...） |
| entity_id | INTEGER | NULL | NULL | 被操作对象 ID |
| actor | VARCHAR(100) | NOT NULL | 'system' | 执行者（user/agent_id/system） |
| before_state | TEXT | NULL | NULL | 变更前 JSON（修改/删除时记录） |
| after_state | TEXT | NULL | NULL | 变更后 JSON |
| ip | TEXT | NULL | NULL | 客户端来源（仅远程/多端场景） |
| trace_id | VARCHAR(64) | NULL | NULL | 分布式追踪 ID，串联一次请求内的多次写 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_audit_entity | (entity_type, entity_id) | 复合 | 按对象审计追踪 |
| idx_audit_timestamp | (timestamp) | 普通 | 时间范围查询 |
| idx_audit_trace | (trace_id) | 普通 | 追踪串链 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_audit_readonly_update | BEFORE UPDATE | RAISE(ABORT)：禁止修改已有审计行 |
| trg_audit_readonly_delete | BEFORE DELETE | RAISE(ABORT)：禁止删除审计行 |

---

## 2.12 审核队列表: review_queue

### 用途

review_queue 存放需要人工或二次校验的记忆/关系候选，常见来源：低置信度 LLM 抽取、合并冲突、跨模态疑似重复、安全敏感内容（见 Appendix-E）。审核完成后，队列项进入已处理状态或回滚写操作。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| review_id | INTEGER | PK, AUTOINCREMENT | — | 队列项唯一标识 |
| memory_type | VARCHAR(20) | NULL | NULL | 关联记忆类型 |
| related_entity_id | INTEGER | FK, NULL | NULL | 关联实体 |
| related_memory_id | INTEGER | FK, NULL | NULL | 关联记忆 |
| reason | VARCHAR(255) | NOT NULL | — | 入队原因（low_confidence/conflict/dup/security） |
| priority | VARCHAR(20) | NOT NULL | 'normal' | 处理优先级（low/normal/high/critical） |
| status | VARCHAR(20) | NOT NULL | 'queued' | 状态（queued/in_progress/reviewed/rejected/merged） |
| payload | TEXT | NULL | NULL | 待审核上下文 JSON |
| reviewed_by | VARCHAR(100) | NULL | NULL | 处理者 |
| reviewed_at | INTEGER | NULL | NULL | 处理时间 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 入队时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_review_status | (status) | 普通 | 按状态取队列 |
| idx_review_priority | (priority) | 普通 | 优先级排序 |
| idx_review_created | (created_at) | 普通 | 先进先出 |

### 触发器

无强制触发器；状态由应用服务流转。

---

## 2.13 扫描计数表: scan_counter

### 用途

scan_counter 记录 L1-L5 各层扫描器的运行统计，支持幂等续跑、状态可观测、以及防止扫描器在写操作并发时重复计数。每种扫描类型（scan_l1/scan_l2_l3/merge/procedural_extract/concept_extract 等）一行，单飞行（single-flight）语义防止并发重复扫描。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| stat_id | INTEGER | PK, AUTOINCREMENT | — | 统计唯一标识 |
| scan_type | VARCHAR(50) | NOT NULL, UNIQUE | — | 扫描/处理类型 |
| total_scanned | INTEGER | NOT NULL | 0 | 本次累计扫描记忆条数 |
| resolved_count | INTEGER | NOT NULL | 0 | 解析/结构化成功的数量 |
| merged_count | INTEGER | NOT NULL | 0 | L3/L5 合并去重数量 |
| expired_count | INTEGER | NOT NULL | 0 | 遗忘/过期转移数量 |
| last_run_at | INTEGER | NULL | NULL | 最近一次运行时间 |
| last_run_duration_ms | INTEGER | NULL | NULL | 最近一次耗时毫秒 |
| in_progress | BOOLEAN | NOT NULL | 0 | 是否正在运行（单飞行锁） |

### 索引

内置 UNIQUE(scan_type) 满足按类型定位；时间序列可另建 last_run_at 索引，默认以内置为主。

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_scan_singleflight | BEFORE UPDATE | 若 in_progress=1 且目标仍为运行中，新扫描必须等待或跳过（应用层 CAS 更新实现） |

---

## 2.14 模式表: patterns (L3 输出)

### 用途

patterns 是 L3「模式学习者」的产物，从记忆正文中抽取反复出现的结构化模式（用户偏好、回答问题模板、重复任务流程、命名规范、对话套路等），供上层程序记忆与实体提炼复用。每一次 L3 扫描产出若干 pattern 行。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| pattern_id | INTEGER | PK, AUTOINCREMENT | — | 模式唯一标识 |
| name | VARCHAR(255) | NOT NULL, UNIQUE | — | 模式名（规范化表述） |
| pattern_type | VARCHAR(50) | NOT NULL | 'general' | 模式类型（preference/behavior/process/template...） |
| description | TEXT | NULL | NULL | 模式语义描述 |
| schema_rel | VARCHAR(50) | NULL | NULL | 影响到的对象（meeting/url/document...） |
| rationale | TEXT | NULL | NULL | 推导理由/证据说明 |
| confidence | REAL | NOT NULL | 0.0 | 挖掘置信度 |
| support_count | INTEGER | NOT NULL | 0 | 支撑该模式的记忆条数（≥阈值才成立） |
| is_validated | BOOLEAN | NOT NULL | 0 | 是否经 review 验证 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_patterns_name | (name) | UNIQUE | 模式去重 |
| idx_patterns_conf | (confidence, is_validated) | 复合 | 高置信已验证优先 |

### 触发器

trg_patterns_updated_at：AFTER UPDATE 维护 updated_at。

---

## 2.15 概念节点表: concept_nodes (L4 输出)

### 用途

concept_nodes 是 L4「抽象学习者」的产物，将若干高度相关、可归并的记忆提炼为更高层的抽象概念（概念、命题、领域知识）。concept_node 与实体图谱解耦但可外链实体，作为知识泛化的持久代表。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| concept_id | INTEGER | PK, AUTOINCREMENT | — | 概念唯一标识 |
| name | VARCHAR(255) | NOT NULL | — | 概念名 |
| description | TEXT | NULL | NULL | 概念描述/命题文本 |
| domain | VARCHAR(50) | NULL | NULL | 所属领域（programming/math/personal/work...） |
| related_entity_id | INTEGER | FK, NULL | NULL | 可选关联实体锚点 |
| ancestor_concept_id | INTEGER | FK, NULL | NULL | 上层父概念（概念层级） |
| ttl_days | INTEGER | NOT NULL | 180 | 概念有效期（可配置） |
| confidence | REAL | NOT NULL | 0.0 | 抽象置信度 |
| source_memory_ids | TEXT | NULL | NULL | JSON 数组：构成该概念的源记忆 ID 集 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_concept_domain | (domain) | 普通 | 领域过滤 |
| idx_concept_ancestor | (ancestor_concept_id) | 普通 | 概念树遍历 |
| idx_concept_name | (name) | 普通 | 概念名检索 |

### 触发器

trg_concept_updated_at：AFTER UPDATE 维护 updated_at。

---

## 2.16 程序记忆表: procedural_memories (L5 输出)

### 用途

procedural_memories 是 L5「程序学习者」的落地表，同时服务于六型记忆中的 procedural 型记忆分表。其独特处在于通过 supporting_episodes（支撑情景数）与 success_rate（成功率）累积，从≥50 条成功情景中固化为「条件-动作」型程序知识。见 3.3 节完整定义。

### 字段定义

见第 3.3 节 procedural_memory 完整字段表 – 该表同时作为程序记忆的持久层。

### 索引

见第 3.3 节索引清单。

### 触发器

trg_proc_updated_at：维护 updated_at；trg_proc_support：supporting_episodes 或 success_rate 变更时写审计。

---

## 2.17 scan_counter_daily（可选）

若需按日统计扫描趋势，可在 scan_counter 之外增加日粒度汇总视图（视图或物化表）。本文档标记为可选增强，不纳入 V1/V2 强制 schema。

---

# 3. 六型记忆数据模型 (核心)

本章给出六型记忆分表的权威字段定义。统一遵循第 2.1 节多态主表约定：主键即 memories.id（兼任 FK）。

---

## 3.1 语义记忆: semantic_memory

### 用途

semantic_memory 存储语义型记忆，即确定性事实与知识（"用户的邮箱是xxx"、"项目使用FastAPI"等），这是 evleven 最基础、最常用的记忆类型。语义记忆受五级遗忘生命周期管理，默认 TTL 90 天，过期后进入 COLD/EXPIRED 并允许被 L3 合并。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| semantic_memory_id | INTEGER | PK, FK→memories.id, ON DELETE CASCADE | — | 语义记忆 ID（即 memories.id） |
| content | TEXT | NOT NULL, CHECK(LENGTH(content) <= 2000) | — | 记忆内容正文，硬上限 2000 字符，超长需截断或拆条 |
| category | VARCHAR(50) | NOT NULL | 'general' | 语义分类（general/preference/fact/user_info/project/knowledge...） |
| confidence | REAL | NOT NULL, CHECK(confidence >= 0 AND confidence <= 1) | 0.8 | 语义置信度(0~1)，来源可信度与校验结果 |
| embedding | BLOB | NOT NULL | — | 384 维文本向量（冗余存储，与 vec_memories 保持一致性；可只读引用 vec_memories 而冗余此处加速单表查询） |
| metadata | TEXT | NULL | NULL | JSON 附加信息（来源上下文、标签、校验状态） |
| ttl_days | INTEGER | NOT NULL | 90 | 有效天数，过期结合 state 与时间判定 |
| lifecycle | VARCHAR(20) | NOT NULL | 'HOT' | 生命周期状态：HOT/WARM/COLD/EXPIRED/MERGED（与 memories.state 同步冗余） |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间，由触发器维护 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_sem_category | (category) | 普通 | 按分类筛选语义记忆 |
| idx_sem_lifecycle | (lifecycle) | 普通 | 生命周期批量处理（过期/合并） |
| idx_sem_ttl | (ttl_days, created_at) | 复合 | 按 TTL 与创建时间判断待过期集合 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_sem_updated_at | AFTER UPDATE | 维护 updated_at，并与 memories.state 同步 |

### 生命周期规则

- HOT：最近活跃，检索默认路径。
- WARM：近期访问但活跃度下降，仍参与全量检索但降权。
- COLD：访问极少，仅实体/图谱锚点可触发召回。
- EXPIRED：超过 ttl_days 且未刷新，进入待合并/删除。
- MERGED：被 L3 去重后合并至更高置信/更完整条目，原记录标记 MERGED 不再参与常规检索。

### 写入校验规则

1. content 必填且非空，统一去除首尾空白。
2. content 长度 ≥2001 字符时，由应用层优先截断而非拒写（策略可配），并记录 metadata.truncated=true。
3. category 若不在内置枚举内，首次出现时向 entity_types 或 review_queue 登记，避免误建。
4. confidence 低于 0.5 的语义记忆写入后自动进入 review_queue（reason=low_confidence）。

---

## 3.2 情景记忆: episodic_memory

### 用途

episodic_memory 存储情景型记忆，即"发生了什么"的时序事件。每条情景记忆对应一次会话内具体事件，附带结果(outcome)与成败判断(outcome_success)，为 L5 程序学习提供支撑情景。默认 TTL 30 天，比语义更短，因为情景时效性强。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| episodic_memory_id | INTEGER | PK, FK→memories.id, ON DELETE CASCADE | — | 情景记忆 ID |
| session_id | VARCHAR(100) | NOT NULL | — | 所属会话 ID（跨会话追踪事件归属） |
| event_type | VARCHAR(100) | NOT NULL | 'general' | 事件类型（message/action/result/failure/success...） |
| summary | TEXT | NULL | NULL | 事件摘要（对现状、前情、要求的精炼） |
| detail | TEXT | NULL | NULL | 事件细节/原始记录（可长，JSON 化或纯文本） |
| outcome | TEXT | NULL | NULL | 事件结果/产出（做了什么、得到什么） |
| outcome_success | BOOLEAN | NULL | NULL | 结果是否成功（三态：NULL=未知, 0=失败, 1=成功） |
| embedding | BLOB | NOT NULL | — | 384 维文本向量（摘要+详情嵌入） |
| key_context | TEXT | NULL | NULL | 关键上下文（涉及URL/文件名/参数等） |
| metadata | TEXT | NULL | NULL | JSON（时间线、相关实体、源消息 ID） |
| ttl_days | INTEGER | NOT NULL | 30 | 有效期天数 |
| lifecycle | VARCHAR(20) | NOT NULL | 'HOT' | 生命周期状态（与 memories.state 同步） |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 事件发生时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_epi_session | (session_id) | 普通 | 按会话拉取事件流（情景回放） |
| idx_epi_event_type | (event_type) | 普通 | 按事件类型过滤 |
| idx_epi_created | (created_at) | 普通 | 时间线排序 |
| idx_epi_lifecycle | (lifecycle) | 普通 | 生命周期批量处理 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_epi_updated_at | AFTER UPDATE | 维护 updated_at 并同步 state |

### 情景回放/支撑查询

L5 程序学习者按「条件（相似 session 或相似事件模式）」聚合情景记忆，收集 outcome_success=1 的成功样本累计 supporting_episodes。每条情景的 detail 与 outcome 是 L5 固化程序的条件与动作素材。

---

## 3.3 程序记忆: procedural_memory

### 用途

procedural_memory 存储程序型记忆，即"怎么做"的步骤知识，表达为「条件-动作」对。它是 L5 程序学习者的核心产物：当支持情景数达到阈值（≥50 条成功情景）、成功率稳定时，才固化为正式程序记忆。默认 TTL 365 天，是所有类型中最长的，因为程序知识最难获得也最稳定。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| procedural_memory_id | INTEGER | PK, FK→memories.id, ON DELETE CASCADE | — | 程序记忆 ID |
| pattern_name | VARCHAR(255) | NOT NULL | — | 程序/模式名称（规范命名） |
| condition | TEXT | NULL | NULL | 适用条件：何时触发该程序（上下文/前置条件） |
| action | TEXT | NOT NULL | — | 动作步骤：执行什么（多步骤、JSON 或步骤序号列表） |
| confidence | REAL | NOT NULL, CHECK(confidence BETWEEN 0 AND 1) | 0.8 | 程序置信度，随证据累积上升 |
| supporting_episodes | INTEGER | NOT NULL | 0 | 支撑情景数，达到阈值(如≥50)才固化为正式程序 |
| success_rate | REAL | NOT NULL, CHECK(success_rate BETWEEN 0 AND 1) | 0.0 | 成功率（成功情景/总支撑情景） |
| success_threshold | REAL | NOT NULL | 0.9 | 固化所需成功率下限（配置） |
| evidence_ids | TEXT | NULL | NULL | 支撑证据的 episodic_memory_id 列表（JSON 数组） |
| metadata | TEXT | NULL | NULL | JSON（来源扫描批次、参数模板） |
| ttl_days | INTEGER | NOT NULL | 365 | 有效期天数 |
| lifecycle | VARCHAR(20) | NOT NULL | 'HOT' | 生命周期状态（与 memories.state 同步） |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_proc_name | (pattern_name) | UNIQUE | 程序名去重（同模式合并） |
| idx_proc_conf | (confidence, success_rate) | 复合 | 高置信高成功率优先检索 |
| idx_proc_lifecycle | (lifecycle) | 普通 | 生命周期批量处理 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_proc_updated_at | AFTER UPDATE | 维护 updated_at 并同步 state |
| trg_proc_promote | AFTER UPDATE | 当 supporting_episodes ≥ 阈值且 success_rate ≥ success_threshold 时，写 review_queue 触发正式固化确认 |

### 固化规则（L5）

- 候选程序仅在 supporting_episodes ≥ 配置阈值（默认 50）且 success_rate ≥ 0.9 时由触发器标记待固化。
- 未达阈值的条目保留为"候选程序"（lifecycle=WARM），不参与正式检索，仅在学习过程中计数。
- 固化写入 memory_create_procedural 工具，source 标记为 ai_memory_scan。

---

## 3.4 视觉记忆: visual_memory (V2 新增)

### 用途

visual_memory 存储图像/截图/图表/PDF 页面等视觉记忆。每张图像通过 CLIP ViT-B/32 编码为 512 维联合嵌入存入 vec_images，OCR 文本（如有）存入 ocr_text 供全文检索，同时派生文本进入 384 维文本向量实现文搜图、图搜图。默认 TTL 180 天。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| visual_memory_id | INTEGER | PK, FK→memories.id, ON DELETE CASCADE | — | 视觉记忆 ID |
| image_path | VARCHAR(1024) | NOT NULL | — | 图像文件路径（相对数据目录存相对路径，绝对路径不进库） |
| image_hash | VARCHAR(64) | NOT NULL, UNIQUE | — | SHA-256 十六进制哈希，用于去重（V2 索引策略重点） |
| clip_embedding | BLOB | NOT NULL | — | CLIP 512 维 float32 向量（2048 字节），与 vec_images 一致 |
| ocr_text | TEXT | NULL | NULL | OCR 识别文本（若有），供中文全文检索 |
| image_type | VARCHAR(20) | NOT NULL | 'photo' | 图像类型：photo/chart/diagram/screenshot/pdf_page |
| width | INTEGER | NOT NULL | 0 | 图像像素宽度 |
| height | INTEGER | NOT NULL | 0 | 图像像素高度 |
| file_size | INTEGER | NOT NULL | 0 | 文件字节大小 |
| dominant_colors | TEXT | NULL | NULL | 主色调 JSON 数组（'#FF8800','#...'）供视觉偏好分析 |
| description | TEXT | NULL | NULL | LLM/人工生成的图像语义描述（提升文搜图精度） |
| source_url | VARCHAR(1024) | NULL | NULL | 来源 URL（若来自网络） |
| metadata | TEXT | NULL | NULL | JSON（拍摄/截图时间、来源应用、EXIF 摘要） |
| ttl_days | INTEGER | NOT NULL | 180 | 有效期天数 |
| lifecycle | VARCHAR(20) | NOT NULL | 'HOT' | 生命周期状态 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_visual_hash | (image_hash) | UNIQUE | 图像去重（新增，核心） |
| idx_visual_type | (image_type) | 普通 | 按图像类型过滤 |
| idx_visual_lifecycle | (lifecycle) | 普通 | 生命周期批量处理 |
| idx_visual_created | (created_at) | 普通 | 时间倒序浏览最近图像记忆 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_visual_updated_at | AFTER UPDATE | 维护 updated_at 并同步 state |
| trg_visual_vec_sync | AFTER INSERT | 插入时同步写 vec_images（若原环境支持 CLIP） |

### 检索路径

- 文搜图：查询文本经 CLIP 编码 → 与 vec_images 的 512 维向量最近邻 → 关联 visual_memory。
- 图搜图：参考图像经 CLIP 编码 → 与 vec_images 最近邻。
- 关键词：ocr_text 走 fts_memories.ocr_text。

---

## 3.5 音频记忆: audio_memory (V2 新增)

### 用途

audio_memory 存储音频记忆（会议录音、语音备忘、播客片段等）。音频经 Whisper tiny/small 本地转录为 transcript，转录文本同时写入 384 维文本向量（文搜音）与 fts_memories.transcript（关键词检索）。默认 TTL 90 天。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| audio_memory_id | INTEGER | PK, FK→memories.id, ON DELETE CASCADE | — | 音频记忆 ID |
| audio_path | VARCHAR(1024) | NOT NULL | — | 音频文件路径（相对数据目录） |
| audio_hash | VARCHAR(64) | NOT NULL, UNIQUE | — | SHA-256 音频哈希，去重（新增强化） |
| transcript | TEXT | NULL | NULL | Whisper 转录文本（副本，权威在 audio_transcripts） |
| transcript_embedding | BLOB | NOT NULL | — | 384 维文本向量（转录文本嵌入） |
| duration_seconds | REAL | NOT NULL | 0 | 音频时长（秒） |
| sample_rate | INTEGER | NOT NULL | 16000 | 采样率（Hz，转录输入规格） |
| language | VARCHAR(10) | NULL | NULL | 检测/指定语种（zh/en/...） |
| speaker_count | INTEGER | NULL | NULL | 检测到的说话人数（语音分离可选增强） |
| has_background_noise | BOOLEAN | NOT NULL | 0 | 是否含明显背景噪声（转录质量提示） |
| title | VARCHAR(255) | NULL | NULL | 音频标题/描述 |
| metadata | TEXT | NULL | NULL | JSON（录制时间、设备、来源应用） |
| ttl_days | INTEGER | NOT NULL | 90 | 有效期天数 |
| lifecycle | VARCHAR(20) | NOT NULL | 'HOT' | 生命周期状态 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_audio_hash | (audio_hash) | UNIQUE | 音频去重（新增，核心） |
| idx_audio_lang | (language) | 普通 | 按语种过滤 |
| idx_audio_lifecycle | (lifecycle) | 普通 | 生命周期批量处理 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_audio_updated_at | AFTER UPDATE | 维护 updated_at 并同步 state |

### 检索路径

- 文搜音：查询文本经文本编码 → 与 transcript_embedding(384维) 最近邻。
- 关键词：transcript 走 fts_memories.transcript。
- 新音频复用：audio_hash 命中时直接复用既有转录，避免重复计算（V2 去重索引的意义）。

---

## 3.6 代码记忆: code_memory (V2 新增)

### 用途

code_memory 存储代码型记忆。相较于纯文本，它额外保留 tree-sitter 解析的结构（AST），以及函数签名、类名、依赖等结构化元数据，支持按语言/结构/依赖检索与影响面分析。默认 TTL 365 天。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| code_memory_id | INTEGER | PK, FK→memories.id, ON DELETE CASCADE | — | 代码记忆 ID |
| code_snippet | TEXT | NOT NULL, CHECK(LENGTH(code_snippet) <= 5000) | — | 代码片段正文，硬上限 5000 字符 |
| language | VARCHAR(20) | NOT NULL | 'python' | 编程语言（python/typescript/go/rust/java/sql...） |
| ast_json | TEXT | NULL | NULL | tree-sitter AST 序列化（JSON），存储结构树 |
| function_signatures | TEXT | NULL | NULL | 提取的函数签名列表（JSON 数组） |
| class_names | TEXT | NULL | NULL | 提取的类名列表（JSON 数组） |
| imports | TEXT | NULL | NULL | 导入的模块列表（JSON 数组） |
| dependencies | TEXT | NULL | NULL | 依赖关系（函数调用图/模块依赖，JSON 或边列表组） |
| token_count | INTEGER | NOT NULL | 0 | 代码 token 数（近似，用于上下文预算与去重） |
| file_path_hint | VARCHAR(512) | NULL | NULL | 来源文件路径提示 |
| repo_hint | VARCHAR(255) | NULL | NULL | 来源仓库标识 |
| metadata | TEXT | NULL | NULL | JSON（AST 版本、解析器版本、行号范围） |
| ttl_days | INTEGER | NOT NULL | 365 | 有效期天数 |
| lifecycle | VARCHAR(20) | NOT NULL | 'HOT' | 生命周期状态 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_code_lang | (language) | 普通 | 按语言过滤 |
| idx_code_lifecycle | (lifecycle) | 普通 | 生命周期批量处理 |
| idx_code_token | (token_count) | 普通 | 规模过滤（查找大/小函数）|

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_code_updated_at | AFTER UPDATE | 维护 updated_at 并同步 state |

### AST 存储与检索

- ast_json 存储 tree-sitter 生成的语法树 JSON；结构化提取（函数签名、类名、导入）写入独立列以便 SQL 过滤。
- code_asts 表（见第 4.3 节）维护 AST 的数值统计（节点数、深度、函数/类定义数），供结构检索与复杂度评估。
- 影响面查询：给定函数名，检索函数签名或依赖边中包含该函数的代码记忆。

---

# 4. 多模态扩展表

本章定义与三种新增记忆类型配套的专用持久表：vec_images（图像向量）、audio_transcripts（转录）、code_asts（代码结构统计）。这三张表进一步把"原始模态"与"抽象模态"分层解耦。

---

## 4.1 图像向量表: vec_images 详解

### 建表与实现要点

vec_images 采用 sqlite-vec 的 vec0 虚拟表实现。核心规模约束：512 维 float32 向量 = 2048 字节 BLOB。CLIP ViT-B/32 输出归一化后可直接写入。

| 项目 | 设计 | 说明 |
|------|------|------|
| 表类型 | sqlite-vec vec0 虚拟表 | 支持向量最近邻标量函数 |
| 主键 | rowid（关联 visual_memory_id） | 与 memories.id 对齐 |
| 向量列 | embedding BLOB(2048B) | 128 字节对齐，建议开内存缓存 |
| 外部文件字段 | image_memory_id FK | 冗余明确关联，查询走整型 |
| 检索函数 | vec_distance_l2/vec_distance_cosine | 距离度量为联合空间相似度 |

### 降级平替方案

当 CLIP 未安装（Optional 依赖不满足）时，TECH-ANCHOR 指定降级：在普通表（非虚拟表）以相同字段存储向量，检索退化为"全表余弦扫描 + 索引加速"。这是为了满足零依赖前提下仍可用，代价是大规模时性能下降（见 Appendix-C 非向量索引基线）。

---

## 4.2 音频转录表: audio_transcripts

### 用途

audio_transcripts 存储 Whisper 转录的权威结果，包括逐字词时间戳。它作为 audio_memory 的 1:1 扩展表，将转录文本、语种、置信度、时间戳与主表解耦，便于按需读取大文本而不拖慢 audio_memory 的普通查询。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| audio_memory_id | INTEGER | PK, FK→audio_memory.audio_memory_id, ON DELETE CASCADE | — | 关联音频记忆 ID（1:1） |
| transcript | TEXT | NOT NULL | — | 完整转录文本（Whisper output，走全文检索） |
| language | CHAR(5) | NOT NULL | 'zh' | 转录语种代码（zh/en/ja/ko...，ISO 639 短码） |
| confidence | REAL | NOT NULL, CHECK(confidence BETWEEN 0 AND 1) | 0.8 | Whisper 平均置信度(0~1) |
| word_timestamps | TEXT | NULL | NULL | JSON 数组：[{'word':'..','start':0.0,'end':1.2}...]，供逐词定位/字幕 |
| segment_count | INTEGER | NOT NULL | 0 | 转录分段数 |
| avg_noise_db | REAL | NULL | NULL | 平均噪声估计（dB，供质量分级） |
| model_name | VARCHAR(50) | NOT NULL | 'whisper-tiny' | 使用的转录模型标识 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 转录创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_atts_lang | (language) | 普通 | 按语种过滤转录 |
| idx_atts_conf | (confidence) | 普通 | 高质量转录优先 |
| (transcript 全文) | 由 fts_memories.transcript 承担 | FTS5 | 关键词检索转录正文 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_atts_updated_at | AFTER UPDATE | 维护 updated_at |
| trg_atts_fts_sync | AFTER INSERT/UPDATE | 将 transcript 同步到 fts_memories.transcript（应用层事务内优先） |

### 转录流程落库

1. 音频文件写入 → 计算 audio_hash → 命中则复用（review_queue 提示 duplicate）。
2. Whisper 转录音频 → 生成 transcript、language、confidence、word_timestamps。
3. 写入 audio_transcripts，同时更新 audio_memory 的 transcript 副本与 transcript_embedding。
4. 转录文本进入 384 维向量，建立文搜音能力。

---

## 4.3 代码结构表: code_asts

### 用途

code_asts 存储 tree-sitter 对代码片段解析所得的结构统计信息，以数值指标量化 AST，支持按结构特征检索（哪些函数复杂、哪些文件依赖多）和影响面分析。它作为 code_memory 的 1:1 扩展表，与 ast_json（原始树）解耦，只保留可用 SQL 过滤的统计字段。

### 字段定义

| 列名 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| code_memory_id | INTEGER | PK, FK→code_memory.code_memory_id, ON DELETE CASCADE | — | 关联代码记忆 ID（1:1） |
| language | VARCHAR(20) | NOT NULL | 'python' | 编程语言（与 code_memory.language 冗余） |
| ast_type | VARCHAR(50) | NULL | NULL | AST 形态（module_ast/expression_tree/class_hierarchy/sql_ast...） |
| node_count | INTEGER | NOT NULL | 0 | AST 总节点数（复杂度代理指标） |
| max_depth | INTEGER | NOT NULL | 0 | AST 最大嵌套深度（圈复杂度相关） |
| function_defs | INTEGER | NOT NULL | 0 | 函数定义数 |
| class_defs | INTEGER | NOT NULL | 0 | 类定义数 |
| call_graph_edges | INTEGER | NOT NULL | 0 | 调用图边数（函数间调用关系数） |
| import_deps | INTEGER | NOT NULL | 0 | 依赖模块导入数 |
| has_syntax_error | BOOLEAN | NOT NULL | 0 | 解析是否含语法错误（低置信提示） |
| parser_version | VARCHAR(50) | NULL | NULL | tree-sitter 解析器版本标识 |
| created_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | INTEGER | NOT NULL | CURRENT_TIMESTAMP | 更新时间 |

### 索引

| 索引名 | 列 | 类型 | 用途 |
|--------|----|------|------|
| idx_casts_lang_type | (language, ast_type) | 复合 | 语言+结构类型联合过滤（V2 新增核心索引） |
| idx_casts_complexity | (language, node_count) | 复合 | 复杂度排名/过滤（找最复杂函数） |
| idx_casts_lang_func | (language, function_defs) | 复合 | 按函数规模筛选 |

### 触发器

| 触发器 | 事件 | 动作 |
|--------|------|------|
| trg_casts_updated_at | AFTER UPDATE | 维护 updated_at |

### 结构统计口径

- node_count 与 max_depth 由 tree-sitter 遍历树累加得出；node_count 高而 function_defs 低通常表示深嵌套或表达式复杂，是圈复杂度与重构候选的信号。
- has_syntax_error=1 时，该代码记忆默认标记低置信并进入 review_queue（reason=low_confidence），避免污染结构检索。

---

# 5. 索引策略

本章汇总 evleven 全库的索引设计决策，含覆盖索引、向量索引、FTS5 索引导航与新增多模态去重索引。目标是：等值/范围查询走 B 树，相似度查询走向量索引，关键词走 FTS5，三者互补无重叠。

---

## 5.1 覆盖索引设计

覆盖索引（covering index）使查询所需全部列都包含在索引中，无需回表，显著降低读放大。evleven 在核心热路径上采用以下覆盖索引：

### 实体-状态覆盖

| 索引名 | 列覆盖 | 覆盖的查询场景 | 说明 |
|--------|--------|----------------|------|
| idx_memories_entity_state | (entity_id, state) | 按实体 + 状态过滤记忆（取某实体的活跃记忆） | 将 entity_id 前导、state 尾随，等值+范围可覆盖 |
| idx_memories_entity_type_state | (entity_id, type, state) | 按实体 + 类型 + 状态（某实体的情景记忆活跃集） | 覆盖 entity_memory_links→memories 的联合路径 |
| idx_memories_type_state_life | (type, state, lifecycle) | 扫描器按类型/状态生命周期批量处理 | 覆盖扫描主查询，避免每次回表 |

设计要点：

- 覆盖索引遵循最左前缀原则：查询条件中固定的等值列（entity_id/type）放前，范围/排序列（state/lifecycle/created_at）放后。
- 对于高频只取少量列的场景（id, type, state），覆盖索引可将 (id, type, state) 整体装入索引叶，直接输出，免回表。
- 冗余覆盖索引会占用写路径与磁盘，故仅在扫描器与检索热路径建立，非热路径不另行加索引。

### 关联表覆盖

| 索引名 | 列覆盖 | 场景 |
|--------|--------|------|
| idx_emlinks_entity_covered | (entity_id, memory_id, strength) | 由实体取记忆 ID + 强度排序，免回 entity_memory_links |
| idx_rel_covered | (source_entity_id, target_entity_id, relationship_type, weight, confidence) | 图谱邻居遍历 + 权重排序一次取全 |

---

## 5.2 向量索引: sqlite-vec 默认行为

### 文本向量 (vec_memories)

- 采用 sqlite-vec 的 vec0 虚拟表默认向量索引（brute-force k-NN 扫描 + 可选聚类索引）。
- 维度 384，数据类型 float32。查询用 vec_distance_cosine（文本语义相似度常用）或 vec_distance_l2。
- 规模在数十万行内，默认线性扫描已可满足（见 Appendix-C 延迟基线）；规模更大时可启用 sqlite-vec 的聚类 partition 提升召回速度。

### 图像向量 (vec_images)

- 维度 512（相较于文本更高），BLOB 2048 字节。默认同样走 vec0 线性扫描。
- CLIP 联合空间下建议用 cosine（对归一化向量等价于内积），文搜图与图搜图统一 cosine。
- 降级路径（无 CLIP）下，图像向量退化为普通表 + 余弦扫描（全表），性能预算高于默认路径，依赖覆盖索引等效物。

### 向量查询统一入口

跨模态检索融合排序器调用统一抽象：

1. 按模态路由：文本查 vec_memories，图像查 vec_images，音频转录查 vec_memories(384)，代码查 vec_memories(384)。
2. 每路召回 top-k，带出 score。
3. 融合排序器以 RRF（Reciprocal Rank Fusion）或加权池化汇总各路，输出统一结果列表（PRD 第7章）。

---

## 5.3 FTS5 索引: 全文检索路径

fts_memories 为以下列提供全文索引：

| 索引列 | 来源 | 检索场景 |
|--------|------|----------|
| content | semantic/episodic/procedural 记忆正文 | 关键词命中事实/情景/程序 |
| ocr_text | visual_memory 的 OCR | 文本搜到截图/图表 |
| transcript | audio_transcripts | 文本搜到音频内容 |
| code_snippet | code_memory 的代码 | 搜代码片段内的标识符/注释 |
| summary | episodic_memory 摘要 | 搜事件摘要关键词 |

### 配置要点

- tokenizer：中文场景启用 trigram tokenizer（对中文不需大词需预分词，三角字串即可支持短语与子串匹配），另可叠加 unicode61 兜底；英文/代码 token 用 unicode61 或 porter 变体。
- contentless 外部内容表：fts_memories 不存储原文，只存倒排索引 + rowid，正文从 memories 按需拉取，杜绝重复存储（PRD「零冗余」原则）。
- 高亮与摘要：FTS5 的 highlight()/snippet() 用于检索结果展示（MCP memory_query 的摘要字段）。
- 与向量检索的关系：FTS5 提供"精确/短语/布尔"路径，向量提供"语义近似"路径，融合排序器做兜底合并（关键词无结果时向量放大召回）。

---

## 5.4 新增多模态去重与结构索引 (V2)

V2 引入三张新增表的专属索引，重点解决"模态去重"与"结构过滤"两类新需求：

| 索引名 | 表 | 列 | 类型 | 解决的问题 |
|--------|----|----|------|-----------|
| idx_visual_hash | visual_memory | (image_hash) | UNIQUE | 重复图像入库拦截（同一截图重复保存） |
| idx_audio_hash | audio_memory | (audio_hash) | UNIQUE | 重复音频转录拦截（同一录音重复上传） |
| idx_casts_lang_type | code_asts | (language, ast_type) | 复合 | 按语言+结构类型检索代码记忆 |
| idx_casts_complexity | code_asts | (language, node_count) | 复合 | 复杂度过滤（找最复杂函数候选） |
| idx_visual_type | visual_memory | (image_type) | 普通 | 按图像类别（chart/diagram/screenshot）筛选 |
| idx_audio_lang | audio_memory | (language) | 普通 | 按语种筛选音频 |

### 去重索引的幂等语义

image_hash / audio_hash 的 UNIQUE 约束在「写入 → 命中 → 复用既有记忆」三步中承担幂等。新增音频时，先查 idx_audio_hash，命中则返回既有 audio_memory_id 与转录，不重复调用 Whisper（节省算力、避免重复记忆条目），并写 review_queue 提示可合并。

---

## 5.5 索引维护与代价

### 写放大预算

- 一条语义记忆写入将同时更新：memories 主表索引（type/state/source/...）、semantic_memory 索引（category/lifecycle/ttl）、vec_memories 向量、fts_memories 倒排。
- 多模态记忆写入（例如一张图）写放大更高：memories + visual_memory + vec_images + fts_memories(ocr) + 派生 vec_memories。
- 预算：单图片写入约新增 8-12 个索引结构条目，在 WAL 模式下以批处理/异步建索引策略（VACUUM 后 REBUILD）控制延迟峰值。性能基线见 Appendix-C。

### 碎片与重建

- 频繁增删改会产生索引碎片。周期任务（cron）低峰运行 PRAGMA optimize 与必要时的 REBUILD。
- sqlite-vec 索引在数据集中删除操作频繁时，建议定期重建，保证召回率稳定。

---

# 6. 迁移策略

本章规定 evleven 从 V1（三型纯文本记忆，Ten 同源）升级到 V2（六型多模态记忆）的数据库迁移策略，以及长期演进时的渐进式升级原则。

---

## 6.1 版本基线

| 版本 | 记忆类型 | 新增内容 | 说明 |
|------|----------|----------|------|
| V1 | semantic / episodic / procedural | 实体图谱、审计、扫描计数、L3-L5 输出表 | 核心文本记忆 + 知识图谱 + 学习管线（与 Ten 同源） |
| V2 | + visual / audio / code | visual_memory、audio_memory、code_memory、vec_images、audio_transcripts、code_asts、去重索引 | 多模态记忆 + 扩展表 + 跨模态检索 |

---

## 6.2 V1 → V2 迁移清单

### 新增表（CREATE IF NOT EXISTS）

| 新表 | 说明 | 迁移动作 |
|------|------|----------|
| visual_memory | 视觉记忆详情 | 新建 |
| audio_memory | 音频记忆详情 | 新建 |
| audio_transcripts | 转录权威表 | 新建 |
| code_memory | 代码记忆详情 | 新建 |
| code_asts | 代码结构统计 | 新建 |
| vec_images | 图像 CLIP 向量 | 新建 |
| fts_memories(新增列) | FTS5 扩展列 ocr_text/transcript/code_snippet | 若 FTS5 无法加列，则重建 fts_memories 索引 |

### 新增列（ALTER TABLE ... / 或新建时一并声明）

迁移脚本对既有表如新增列，采用「先查 schema、缺则补列」的幂等方式，避免一次失败中断整个迁移。具体新增列见第 3、4 章新增表字段。若 SQLite 版本低于 3.35（不支持 ADD COLUMN IF NOT EXISTS），迁移器先用 schema 探测（PRAGMA table_info）再决定是否补列。

### 新增索引

V2 新增索引清单见第 5.4 节。迁移脚本在迁移结尾统一 CREATE INDEX IF NOT EXISTS。

---

## 6.3 向后兼容

### 旧记忆类型不变

V1 已存在的 semantic/episodic/procedural 记忆在 V2 中保持原 type 枚举值、原 schema、原语义，不做任何内部重命名或迁移改写。即"旧数据读起来跟 V1 一样"，这是零停机、可回滚的前提。

- memories.id 保持稳定，成为 V2 一切新表外键的对齐锚点。
- 既有向量（vec_memories 384 维）与新视觉/音频向量并存，互不覆盖。
- 既有实体、关系、审计、图谱数据原样保留，仅增加新类型扩展点。

### 向后兼容的具体表现

| 兼容维度 | 保证 |
|----------|------|
| 既有工具 | memory_search/memory_create 等文本工具不感知 V2，行为不变 |
| 既有数据文件 | 迁移不破坏原 SQLite 文件，失败则回滚到原文件（迁移前自动备份） |
| 增量能力 | 未安装 CLIP/Whisper 时基础模式仍完整可用（视觉/音频仅缺向量，仍可存原始文件与 OCR/转录骨架） |

---

## 6.4 渐进式升级

### 渐进升级原则

- 采用「增量列/表 + IF NOT EXISTS」全程幂等，迁移脚本可重复执行而不报错。
- 迁移在数据库连接时延迟执行（lazy migrate）：应用启动指定 schema_version，低于目标则执行迁移，成功后写 schema_version。
- 迁移与会话写入解耦：迁移期间进入「只读+排队写」窗口，避免 DDL 与 DML 冲突；WAL 模式下迁移通常毫秒级完成。
- 每一项迁移原子提交，任何一步失败仅回滚该步，不污染已提交步骤。

### schema_version 记录

| 表 | 用途 |
|----|------|
| schema_version | 记录当前 schema 版本号与迁移时间（单行），应用唯一信任的版本判据 |

---

## 6.5 迁移回滚与备份

### 备份策略

- 任何 V1→V2 迁移前，自动对原数据库文件执行 WAL 检查点 + 文件快照备份（.bak）。
- 备份保留最近 2 份，避免磁盘膨胀。

### 回滚策略

- 若 V2 迁移后检测到严重不兼容（应用层起始自检失败），优先回滚到备份文件（冷回滚）。
- 热回滚（不改文件）仅当迁移仅为"加表加列"且无数据变换时，可通过 schema_version 回退 + 保留新表为孤儿表完成。正式回滚以冷回滚为主，数据安全优先。

---

## 6.6 长期演进原则

- 所有 schema 变更以「新增维度优先、破坏性变更最小化」为纲：优先加表/加列/加索引，不轻易改列语义或删列。
- 破坏性变更（改语义、删列、重构主键）必须走双轨：新表并存、双写、观察、再切换（strangler 模式，见 ADD.md）。
- 每次变更登记到 schema_version 迁移脚本仓库，保证可复现、可审计（与 audit_trail 配合）。

---

# 7. 实体图谱与多模态记忆的一致性

## 7.1 实体-记忆-模态关联范式

以一张"会议截图 + 录音"为例，实体图谱如何落地：

1. 截图写入 visual_memory（type=visual），OCR 出"第3季度 Q3 目标"文本。
2. 录音写入 audio_memory，转录出"把登录接口迁移到新网关"。
3. LLM/图谱抽取将"登录接口""网关""第3季度"识别为实体，写入 entities。
4. entity_memory_links 将"迁移登录接口"的记忆与"登录接口"实体连接（role=subject）。
5. relationships 建立"登录接口 depends_on 网关"实体-实体边。
6. 检索"登录接口怎么改"可跨图/文/音联召回全部相关记忆。

这一闭合回路是 evleven 图谱与跨模态结合的核心价值。

## 7.2 冗余字段一致性

memories.entity_count、memories.updated_at、各分表 lifecycle 与 memories.state 属于有意的反范式冗余，需由应用层在事务内维护或触发器同步。对账任务（cron）周期性校验并自动修复偏差（见 OPS.md）。

---

# 8. 附录: 表-模态-学习层映射

| 表 | 记忆类型 | 主导模态 | 服务学习层 | 主索引入口 |
|----|----------|----------|-----------|-----------|
| memories | 全六型 | 文本(统一主表) | L1-L5 | type+state |
| semantic_memory | 语义 | 文本 | L1、L3 | category+lifecycle |
| episodic_memory | 情景 | 文本 | L2、L5 | session_id |
| procedural_memory | 程序 | 文本+结构 | L5 | pattern_name |
| visual_memory | 视觉 | 图像 | L2、L3 | image_hash |
| audio_memory | 音频 | 音频→文本 | L2、L3 | audio_hash |
| code_memory | 代码 | 代码→AST | L2、L3 | language |
| vec_memories | 全文本派生 | 384维向量 | 检索 | vec0 |
| vec_images | 图像 | 512维向量 | 检索 | vec0 |
| fts_memories | 全文本 | 全文 | 检索 | FTS5 |
| entities / entity_types / entity_hierarchy | 图谱节点 | 文本 | L3 | name |
| entity_memory_links | 图谱边 | 文本 | L3、L4 | entity_id |
| relationships | 图谱边 | 文本 | L3、L4 | source_entity_id |
| audit_trail | 审计 | 全模态 | — | timestamp |
| review_queue | 审核 | 全模态 | L2.5 | status |
| scan_counter | 运维统计 | — | L1-L5 | scan_type |
| patterns | L3 产物 | 文本 | L3 | name |
| concept_nodes | L4 产物 | 文本 | L4 | domain |
| audio_transcripts / code_asts | 多模态扩展 | 转录/结构 | L2、L3 | FK+cast_idx |

---

# 9. SQLite WAL 事务与并发模型

本章说明持久层依赖的 SQLite 运行模式（WAL、journal、busy、page cache），以及多记忆型写入时的原子性边界。它是迁移与并发正确性的运行前提。

## 9.1 WAL 模式配置

- 数据库以 WAL（Write-Ahead Logging）模式运行（PRAGMA journal_mode=WAL），读者不阻塞写者、写者不阻塞读者，是六型记忆混合频繁读写的关键。
- 同步级别采用 NORMAL（PRAGMA synchronous=NORMAL）：WAL 模式下兼顾性能与崩溃安全，配合 WAL auto-checkpoint（默认 1000 页）平衡 WAL 文件增长。
- 页大小 fixed（通常 4096 字节），缓存大小按机型配置，多模态向量表高缓存命中率。

## 9.2 写入原子性边界

### 六型写入事务

一次"写一条视觉记忆"的事务边界内包含：

1. INSERT memories（type=visual, state=HOT）→ 拿 id；
2. INSERT visual_memory（含哈希、OCR、路径）；
3. INSERT vec_images（512 维向量）或降级普通表；
4. INSERT vec_memories（OCR 派生 384 维文本向量）；
5. INSERT fts_memories（ocr_text/content 全文）；
6. INSERT entity_memory_links（若有关联实体）；
7. INSERT audit_trail（memory_create）。

以上步骤在单一出分布式事务（BEGIN...COMMIT）中完成；任一步失败则整体回滚，保证多态主表、分表、向量、全文、审计五类存储始终一致。同理，删除记忆时反向级联（CASCADE + 显式删除向量/全文行）也在同一事务完成。

### 多记忆批量原子性

memory_create_batch 批量写入同一事务提交，批量内任一条目失败可选择"全批回滚"或"逐条回滚其余成功"，由调用方 flags 决定；默认"全批原子"以保证审计措辞一致。

## 9.3 并发控制

- 单写者模型：SQLite 同一时刻至多一个写事务，evleven 通过应用层单写入连接队列（或 WAL busy_timeout）串行化写。
- 只读检索连接池：检索（向量/全文/图谱）走独立只读连接，WAL 之下与写并发不冲突。
- 扫描器并发：scan_counter 的 in_progress 单飞行锁配合"扫描写"与"用户写"的连接隔离，避免扫描改 state 时与用户写同一行产生 busy。

## 9.4 崩溃恢复

- WAL 模式下崩溃后重启，SQLite 自动从 WAL 重放恢复已提交事务，未提交事务丢弃；应用层配合每一记忆写完成后落 audit_trail 作为可校验的账本。
- 数据完整性自检：启动时 PRAGMA integrity_check（抽样或全量），快速校验结构一致性。

---

# 10. 约束与校验规则汇总

本章汇总全库 CHECK 约束、长度上限、去重语义与枚举口径，作为验收测试的判据来源。

## 10.1 长度上限

| 字段 | 上限 | 违规处理 |
|------|------|----------|
| memories.content | 由分表约束定义 | 语义 2000、代码 5000；超长截断并标记 |
| semantic_memory.content | 2000 字符 | 截断 + metadata.truncated=true |
| code_memory.code_snippet | 5000 字符 | 截断 + metadata.truncated=true |
| entities.name | 255 字符 | 规范化后校验 |
| image_path / audio_path | 1024 字符 | 超长拒绝写入 |

## 10.2 枚举与 CHECK

| 字段 | 合法取值 | 约束位置 |
|------|----------|----------|
| memories.type | semantic/episodic/procedural/visual/audio/code | CHECK + 分表 FK |
| memories.state / lifecycle | HOT/WARM/COLD/EXPIRED/MERGED | CHECK |
| image_type | photo/chart/diagram/screenshot/pdf_page | CHECK（visual_memory） |
| confidence 类 | 0~1 | CHECK（语义/程序/关系/转录） |
| outcome_success | NULL/0/1 | 三态布尔 |
| has_syntax_error / has_background_noise | 0/1 | 布尔 |

## 10.3 唯一性/去重

| 唯一键 | 表 | 作用 |
|--------|----|------|
| image_hash | visual_memory | 图像去重 |
| audio_hash | audio_memory | 音频去重 |
| pattern_name | procedural_memory | 程序合并 |
| pattern.name | patterns | 模式去重 |
| entities.name | entities | 实体规范化去重 |
| (entity_id, memory_id) | entity_memory_links | 防重复关联 |
| scan_type | scan_counter | 单飞行定位 |

---

# 11. 待评审开放问题

以下事项在 V2 评审阶段待进一步确认，涉及 schema 微调：

1. visual_memory.clip_embedding 与 vec_images 是否保留双份（冗余 vs 单一）；倾向保留 clip_embedding 冗余以便单表快速读。
2. fts_memories 中文分词依赖 trigram 还是预分词+uni编码；由 Appendix-C 分词基准实证决定。
3. procedural 固化阈值（50）与成功率下限（0.9）的默认值是否可按租户 scope 覆盖。
4. schema_version 与迁移脚本的存储位置（内嵌升级模块 vs 独立迁移目录），由 ADD.md 定案。
5. 大规模图像向量是否在 sqlite-vec 之上叠加可选的聚类 partition 开关。

---

# 12. 变更记录

| 版本 | 日期 | 变更 | 作者 |
|------|------|------|------|
| v1.0 | 2026-07-31 | 初稿：全库 ERD、六型记忆数据模型、多模态扩展表、索引策略、V1→V2 迁移 | 子Agent D1 |



