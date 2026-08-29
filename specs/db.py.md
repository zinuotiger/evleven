# db.py — 编码规格 (v2.0 深度版)
> evleven | 模块: MemoryForgeDB | 行数估算: ~800 | 依赖: sqlite3, uuid, json, numpy, sentence_transformers

## 模块职责
MemoryForgeDB 是 evleven 的数据持久化核心，所有记忆的 CRUD 操作、向量索引管理、全文搜索、审计日志、扫描计数器均通过此模块完成。这是整个系统代码行数最多、调用频率最高、对性能影响最大的模块。

## 类结构
类: MemoryForgeDB。属性——db: sqlite3.Connection, embedding_model: SentenceTransformer, config: Config, _state: str。方法——22 个公开方法（见下）+ 5 个私有方法。

## 公开方法完整规格

### __init__(db_path, embedding_dim=384)
功能: 初始化连接，创建 Schema。
参数: db_path(str,必填,父目录需存在), embedding_dim(int,384,384或768)
伪代码(15行): ① os.makedirs创建父目录 ② connect开WAL+busy_timeout=5000 ③ enable_load_extension ④ load_extension('sqlite_vec') ⑤ 创建15张表(IF NOT EXISTS) ⑥ CREATE VIRTUAL TABLE vec_memories ⑦ CREATE VIRTUAL TABLE fts_memories ⑧ 创建11个索引 ⑨ 创建3个FTS5触发器 ⑩ 加载embedding model ⑪ 设置_state='READY' ⑫ 返回self
异常: ERR-DB-001(路径不可写), ERR-DB-005(sqlite_vec缺失), ERR-DB-006(SQLite版本过低)
关联测试: TC-DB-001

### remember_fact(content, entity_id, confidence=0.5, tags=None, source='user_input')
功能: 创建或更新文本语义记忆。这是最核心的写入方法。
伪代码(40行): ① validate_params: content非空≤2000, confidence∈[0,1] ② SELECT查重WHERE entity_id+content+state!='EXPIRED' ③ 若存在: new_conf=max(old,confidence), UPDATE confidence+updated_at, return updated ④ 生成UUIDv7 ⑤ json.dumps(tags) ⑥ 根据confidence决定初始state: <0.1→COLD, <0.3→HOT+ttl折半, else→HOT ⑦ BEGIN IMMEDIATE ⑧ INSERT memories(id,entity_id,type='semantic',content,category=NULL,confidence,source,tags_json,state,ttl_days,now,now,now,metadata='{}') ⑨ embedding=model.encode(content,normalize=True)→384-dim ⑩ 若embedding成功: INSERT vec_memories(rowid=lastrowid,embedding=embedding.tobytes()) ⑪ FTS5触发器自动同步content ⑫ INSERT audit_trail(operation_type='create',target_type='memory',target_id,entity_id,agent_id=source,new_value=json({content:前100字,confidence})) ⑬ UPDATE scan_counter SET write_count=write_count+1 WHERE entity_id=? ⑭ 若write_count>=100: trigger_learning_pipeline(entity_id) ⑮ COMMIT ⑯ return {status,memory_id,content_preview,state,confidence,created_at}
异常: ERR-VAL-001(content空), ERR-VAL-002(confidence越界), ERR-DB-003(磁盘满)
关联测试: TC-DB-001~005

### recall_semantic(entity_id, limit=10, min_confidence=0.0)
功能: 检索活跃语义记忆，执行L1/L2扫描。
伪代码(25行): ① validate limit∈[1,50] ② L1 scan: UPDATE EXPIRED WHERE julianday('now')-julianday(created_at)>ttl_days, conf<0.3时ttl折半 ③ L2 scan: days_since=now-last_recalled, score=exp(-0.05×days), score<0.1且>7天→WARM ④ SELECT id,content,type,state,confidence,tags,created_at,updated_at,last_recalled_at,times_recalled WHERE entity_id+state='HOT'+type='semantic'+confidence>=min_confidence ORDER BY updated_at DESC LIMIT limit ⑤ UPDATE times_recalled+=1,last_recalled_at=now ⑥ return JSON数组(不含embedding)
异常: ERR-VAL-003(limit越界)
关联测试: TC-DB-006~010

### forget(memory_id, permanent=False, reason='user_request')
伪代码(15行): ① SELECT memory WHERE id=memory_id→不存在返回ERR-NF-001 ② 若permanent==False: UPDATE state='EXPIRED',DELETE FROM vec_memories ③ 若permanent==True: DELETE FROM memories+vec_memories+entity_memory_links ④ INSERT audit_log ⑤ return {memory_id,old_state,new_state,reason}
关联测试: TC-DB-011~013

### search_memory(query, entity_id=None, top_k=10, tag_filter=None, importance_range=None)
伪代码(20行): ① 向量搜索: embed_query→vec_memories cosine→top_k×2 candidates ② FTS5搜索: fts_memories MATCH query→top_k×2 candidates ③ 融合: final_score=0.6×cosine+0.4×bm25 ④ 去重: 同id取max score ⑤ 过滤: entity_id, tag_filter(AND), importance_range ⑥ 排序取top_k ⑦ return list[{id,content,score,state,type}]
关联测试: TC-DB-014~017

### 其他方法
create_entity, link_entity, export_memories(JSON Lines/SQLite dump), import_memories(conflict=skip/overwrite/merge), queue_add, queue_process, get_stats, trigger_learning_pipeline

## 关联文档: DIS.md §2, Appendix-D.md §3, TST.md §模块A
