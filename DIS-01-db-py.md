# DIS-01: MemoryForgeDB 实现规格 (db.py)
> evleven | 深度实现规格系列 | 1/10 | 版本: v2.0
> 本文档可独立指导 AI 编码 Agent 写出完整的 db.py 模块

## 模块职责
MemoryForgeDB 是 evleven 的数据访问层。所有记忆的 CRUD、向量索引管理、全文搜索、审计日志、扫描计数器均由此模块实现。约 800 行，是系统中最复杂、调用最频繁的模块。

## 类结构
MemoryForgeDB 类——属性: db(sqlite3.Connection), embed_model(SentenceTransformer), config: Config, _state: str。方法: 22 个公开方法 + 8 个私有方法。状态机: UNINITIALIZED→INITIALIZING→READY⇄TRANSACTION→ERROR。

## 完整方法规格

### 1. __init__(db_path, embedding_dim=384)

第1步，解析db_path提取目录——若目录不存在则os.makedirs创建。第2步，建立SQLite连接——connect(db_path)，立即执行WAL模式+journal_mode=WAL、busy_timeout=5000、foreign_keys=ON三个PRAGMA。第3步，加载sqlite_vec扩展——enable_load_extension后load_extension('sqlite_vec')。若扩展文件不存在(ImportError)，抛出ERR-DB-005并提示pip install sqlite-vec。第4步，创建15张核心表(全部IF NOT EXISTS)——memories、entities、entity_types、entity_hierarchy、entity_memory_links、relationships、audit_trail、review_queue、scan_counter、concept_nodes、procedural_memories、patterns、audio_transcripts、code_asts、vec_images。第5步，创建虚拟表——vec_memories(vec0, 384维)和fts_memories(FTS5)。第6步，创建15个索引。第7步，创建3个FTS5同步触发器(INSERT/UPDATE/DELETE)。第8步，加载嵌入模型(SentenceTransformer('all-MiniLM-L6-v2'))。第9步，state='READY'。

### 2. remember_fact(content, entity_id, confidence=0.5, tags=None, source='user_input')

完整42行伪代码:

第1行: 参数校验——content非空且strip后不为空，entity_id非空，confidence在[0,1]内。不符合则抛出ERR-VAL-001或ERR-VAL-002。

第2行: 标准化——content截断至2000字符，tags序列化为JSON字符串，默认空列表。

第3行: 去重查询——SELECT id, confidence FROM memories WHERE entity_id=? AND content=? AND state!='EXPIRED'。若命中，new_conf = max(old_conf, confidence)。若new_conf>old_conf则UPDATE并记录审计日志。返回{status:'updated', memory_id}。

第4行: 生成新记忆——memory_id=uuid.uuid4()(UUIDv7时间有序)，now=datetime.now(timezone.utc).isoformat()。

第5行: 状态决策——confidence<0.1→state='COLD'/ttl=45，confidence<0.3→state='HOT'/ttl=45(TTL折半)，else→state='HOT'/ttl=90。

第6行: BEGIN IMMEDIATE开启事务。

第7行: INSERT INTO memories——所有17个字段写入。FTS5触发器自动同步content到fts_memories。

第8行: 生成嵌入——embedding = self.embed_model.encode(content, normalize_embeddings=True)。若模型不可用(ImportError等)，记录WARNING日志，embedding=None，记忆仍可写入。

第9行: 写入向量索引——若embedding不为None，INSERT INTO vec_memories(rowid=lastrowid, embedding=embedding.tobytes())。

第10行: 写入审计日志——INSERT INTO audit_trail(operation_type='create', target_type='memory', target_id, entity_id, agent_id=source, new_value=JSON{content前100字,confidence})。

第11行: 更新扫描计数器——INSERT OR REPLACE INTO scan_counter，write_count+1。若write_count>=scan_trigger_count(默认100)，调用trigger_learning_pipeline(entity_id)。

第12行: COMMIT提交事务。若异常则ROLLBACK——SQLITE_FULL→ERR-DB-003, SQLITE_CORRUPT→ERR-DB-004。

第13行: 返回{status:'stored', memory_id, content_preview, state, confidence, created_at}。

### 3. recall_semantic(entity_id, limit=10, min_confidence=0.0)

第1行: 校验limit∈[1,50]，否则ERR-VAL-003。

第2行: L1 TTL扫描——UPDATE EXPIRED WHERE created_at+ttl_days<now。置信度<0.3的记忆TTL折半。

第3行: L2衰减扫描——对每条HOT记忆计算days_since_access。score=exp(-0.05×days_since_access)。若score<0.1且>7天未访问，UPDATE state='WARM'。

第4行: 主查询——SELECT WHERE entity_id+state='HOT'+type='semantic'+confidence>=min_confidence ORDER BY updated_at DESC LIMIT limit。

第5行: 访问记录——对每条返回记忆UPDATE times_recalled+=1, last_recalled_at=now。

第6行: 返回JSON数组(不含embedding字段)。

### 4. forget(memory_id, permanent=False, reason='user_request')

第1行: SELECT记忆——不存在返回ERR-NF-001。记录old_state。

第2行: 若permanent=True——级联DELETE memories+vec_memories+entity_memory_links。若permanent=False——UPDATE state='EXPIRED', DELETE vec_memories。

第3行: 写入审计日志。

第4行: 返回{memory_id, old_state, new_state, reason}。

### 5. search_memory(query, entity_id=None, top_k=10, tag_filter=None, importance_range=None)

第1行: 向量搜索——embed_query→vec_memories cosine→top_k×2 candidates。
第2行: FTS5搜索——fts_memories MATCH query→top_k×2 candidates。
第3行: 融合——final_score=0.6×cosine+0.4×bm25。
第4行: 去重+过滤+排序+截取top_k。返回JSON数组。

## 关联文档
| 文档 | 章节 | 关系 |
|------|------|------|
| DIS-02 | clip_retriever | 图像嵌入存储 |
| Appendix-D.md | §3 数据模型 | 表结构定义 |
| TST.md | §A | 单元测试 |
