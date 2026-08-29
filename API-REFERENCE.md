# API-REFERENCE: API 快速参考
> evleven | 版本: v1.0 | 日期: 2026-07-31

## MCP Tools (15个)

### memory_create
创建文本语义记忆。参数: content(str,必填,1-2000), entity_id(str,必填,1-64), confidence(float,0-1,默认0.5), tags(list[str],默认[]), source(str,默认'user_input')。返回: {status,memory_id,content_preview,state,confidence,created_at}。错误: ERR-VAL-001(content空), ERR-VAL-002(confidence越界)。

### memory_read
读取单条记忆。参数: memory_id(str,必填,UUID)。返回: {id,content,type,state,confidence,tags,entity_id,created_at,updated_at,last_recalled_at,times_recalled}。错误: ERR-NF-001(不存在), ERR-VAL-004(UUID格式错误)。

### memory_update
更新记忆。参数: memory_id(必填), content(str,可选), confidence(float,可选), tags(list[str],可选)。返回: 更新后的完整MemoryRecord。错误: ERR-NF-001, ERR-VAL-002。

### memory_delete
软删除记忆。参数: memory_id(必填), permanent(bool,默认false), reason(str,默认'user_request')。返回: {memory_id,old_state,new_state,reason}。错误: ERR-NF-001。

### memory_delete_permanent
硬删除记忆(不可逆)。参数: memory_id(必填), confirm(bool,必填true), reason(str)。返回: {memory_id,old_state,new_state='DELETED',reason}。错误: ERR-NF-001, ERR-VAL(confirm不为true)。

### memory_search
混合检索(向量+FTS5)。参数: query(str,必填), entity_id(str,可选), top_k(int,1-100,默认10), min_similarity(float,0-1,默认0.3), tag_filter(list[str],可选), importance_min(float,可选), importance_max(float,可选)。返回: [{id,content,similarity_score,state,type,tags}]。错误: ERR-VAL-003(top_k越界), ERR-VAL-001(query空)。

### memory_queue_add
添加到审查队列。参数: memory_ids(list[str],必填,最多50), priority(str,默认'normal',可选urgent/high/normal/low)。返回: {queued_count,positions}。错误: ERR-VAL(超过50个), ERR-NF-001(记忆不存在)。

### memory_queue_process
处理审查队列。参数: batch_size(int,1-25,默认10), action(str,默认'review',可选review/skip/defer), reschedule_date(str,可选,defer时必填)。返回: {processed:[{memory_id,action,review_quality}]}。错误: ERR-VAL(batch_size越界)。

### memory_export
导出记忆。参数: entity_id(str,可选), format(str,默认'jsonl',可选jsonl/sqlite), filters(dict,可选含tag/date/importance)。返回: 导出文件路径或base64内容。错误: ERR-DB(数据库错误)。

### memory_import
导入记忆。参数: data(str,必填,JSON Lines或base64), format(str,默认'jsonl'), conflict(str,默认'skip',可选skip/overwrite/merge), dry_run(bool,默认false)。返回: {total,imported,skipped,overwritten,merged,errors}。错误: ERR-VAL(data格式错误)。

### entity_create
创建实体。参数: name(str,必填,1-255), entity_type(str,必填,枚举), description(str,可选,≤4096), parent_entity(str,可选)。返回: {entity_id,name,type,created_at}。错误: ERR-VAL-005(name超长), ERR-VAL-006(type非法), ERR-VAL-009(重名)。

### entity_link
创建实体间链接。参数: source(str,必填,实体UUID), target(str,必填,实体UUID), link_type(str,必填,枚举), weight(float,0-1,默认1.0)。返回: {link_id,source,target,link_type,weight}。错误: ERR-NF-002(实体不存在)。

### memory_stats
统计信息。参数: entity_id(str,可选), time_range(str,可选)。返回: {total_count,hot_count,warm_count,queue_depth,avg_confidence,...}。错误: 无(空store返回零值)。

### memory_create_image
创建图像记忆。参数: content(str,必填,描述), image_data(str,必填,base64), entity_id(str,必填), confidence(float,默认0.5), tags(list[str],默认[])。返回: {status,memory_id,image_dimensions,clip_loaded}。错误: ERR-MOD-001(CLIP未加载), ERR-MOD-002(格式不支持), ERR-MOD-003(>10MB)。

### memory_create_audio
创建音频记忆。参数: content(str,必填,描述), audio_data(str,必填,base64), entity_id(str,必填), confidence(float,默认0.5), language(str,可选)。返回: {status,memory_id,transcript_preview,language,duration}。错误: ERR-MOD-004(Whisper未加载), ERR-MOD-005(格式不支持), ERR-MOD-006(>30min)。

### memory_search_cross_modal
跨模态检索。参数: query(str,必填), modalities(str,默认'all',可选text/image/audio/code/all), top_k(int,默认10), weights(dict,可选)。返回: [{item_id,modality_hits,fusion_score,rank,content_preview}]。错误: ERR-MOD-007(所有后端不可用)。

## MCP Resources (6个)

memory://{uuid}: 单记忆资源，支持read+subscribe。
entity://{name}: 实体资源，支持read+subscribe(变更推送)。
queue://status: 队列状态资源，read-only。
stats://summary: 统计摘要资源，30秒缓存。
memory://image/{uuid}: 图像记忆资源，read-only。
memory://audio/{uuid}: 音频记忆资源，含转录文本。

## REST API (Web Panel)

GET /health: 健康检查→{database,clip,whisper,deepseek,dashscope,uptime}
GET /api/v1/memories?offset=0&limit=50: 记忆列表
POST /api/v1/memories: 创建记忆(JSON body)
GET /api/v1/memories/{id}: 读取单记忆
PATCH /api/v1/memories/{id}: 更新记忆
DELETE /api/v1/memories/{id}: 删除记忆
GET /api/v1/entities: 实体列表
POST /api/v1/entities: 创建实体
GET /api/v1/stats: 统计信息
GET /api/v1/queue: 审查队列

认证: Authorization: Bearer <EVLEVEN_API_TOKEN>
分页: offset/limit, max limit=200, X-Total-Count header
限流: 读100/min, 写30/min, 搜索10/min
