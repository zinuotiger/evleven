# evleven — 实体关系图完整版 (ERD.md)
> 版本: v2.0 | 日期: 2026-07-31

## 表关系完整映射

evleven 的数据库包含 17 张核心表，分为五个功能组:

数据组(4表): memories(核心), visual_memory_fields, audio_memory_fields, code_memory_fields
索引组(3虚拟表): vec_memories(文本向量384d), vec_images(图像向量512d), fts_memories(全文搜索)
实体组(4表): entities, entity_types, entity_hierarchy, entity_memory_links
管理组(5表): audit_trail, review_queue, scan_counter, concept_nodes, procedural_memories
辅助组(3表): audio_transcripts, code_asts, patterns

## 每张表的完整字段说明

### memories 表详细字段说明

id(TEXT PRIMARY KEY): UUIDv7格式，36字符。选择UUIDv7而非自增整数——支持分布式场景下的唯一ID生成，无需中心化序列。UUIDv7的时间有序性保证B-tree索引的插入性能。

entity_id(TEXT NOT NULL): 外键关联entities.id。这是实体隔离的物理基础——所有查询自动追加WHERE entity_id=?。entity_id在写入时从MCP请求上下文中提取，不允许调用方手动指定。

type(TEXT NOT NULL CHECK IN): 六种枚举值——semantic/episodic/procedural/visual/audio/code。type决定了memory记录中哪些扩展字段有效——type='visual'时image_path/clip_embedding有效，type='audio'时audio_path/transcript有效。使用TEXT而非ENUM——便于未来新增记忆类型而无需ALTER TABLE。

content(TEXT NOT NULL 1-5000): 记忆的主要内容。不同type的content语义不同——semantic存储事实陈述，episodic存储事件摘要，procedural存储模式描述，visual存储图像的文字描述+OCR文本，audio存储转录文本，code存储代码片段。

confidence(REAL CHECK 0-1): 置信度评分。双重作用——①低置信度(<0.3)加速过期(TTL折半) ②低置信度(<0.1)直接进入审查队列。confidence由以下因素决定——来源可信度(用户直接输入=0.8, Agent推断=0.5, LLM生成=0.4)、与其他记忆的一致性(与已有事实一致+0.1, 矛盾-0.2)、访问频率(高频访问+0.05)。

state(TEXT NOT NULL CHECK IN): 五级遗忘状态——HOT(活跃,默认), WARM(冷却中), COLD(休眠), EXPIRED(已过期), MERGED(已被整合)。状态迁移由L1(TTL过期)和L2(访问衰减)扫描驱动。

ttl_days(INTEGER CHECK 1-730): 存活天数。不同type的默认值——semantic=90, episodic=30, procedural=365, visual=180, audio=90, code=365。低置信度记忆TTL折半——ttl_days=ttl_days/2 if confidence<0.3。

times_recalled(INTEGER DEFAULT 0): 累计访问次数。这是L2衰减扫描的核心输入——被访问次数多的记忆衰减慢。也是统计热度的指标——可以在Web Panel中展示"最常访问的记忆"。

merged_from(TEXT): 被合并到的目标记忆ID。仅当state='MERGED'时非空。用于追溯——从MERGED记忆可以找到所有被合并的原始记忆。反向追溯——从原始记忆的merged_from可以找到合并后的MERGED记忆。

metadata(TEXT DEFAULT '{}'): JSON格式的扩展元数据。预留字段，用于存储尚未定义schema的额外信息。使用JSON而非新增列——避免频繁的ALTER TABLE。但也带来了查询不便的问题——SQLite的JSON函数性能一般，如果需要频繁按metadata中的字段查询，应考虑新增列。

### 其他表略(详见Appendix-D.md的完整定义)

## 索引设计原理

索引设计的核心原则——以最常见的查询模式为指导。evleven最常见的查询是"某实体下状态为HOT的记忆"，因此idx_memories_entity_state(entity_id, state)是最重要的复合索引。次常见的是"某实体下特定类型的记忆"，因此有idx_memories_entity_type(entity_id, type)。时间范围查询用idx_memories_created(created_at)。去重查询用idx_memories_dedup(entity_id, content)（部分索引，仅对state!='EXPIRED'）。11个索引的总存储开销约占DB文件的15-20%。
