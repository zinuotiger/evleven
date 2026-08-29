# DIS-05: CrossModalFusion 实现规格 (cross_modal.py)
> evleven | 深度实现规格系列 | 5/10 | 版本: v2.0

## 模块职责
CrossModalFusion是多模态检索协调器。接收查询文本，并行调用text/image/audio/code四个检索后端，加权融合排序后返回统一结果列表。

## 状态机
IDLE→ROUTING→FETCHING→RANKING→DONE→IDLE

## 完整方法规格

### search(query, modalities='all', top_k=10, weights=None)
第1步: state='ROUTING'。解析modalities——'all'展开为['text','image','audio','code']。第2步: 模态路由——query关键词检测。VISUAL_KEYWORDS=['图片','图像','图表','架构图','截图','照片']→提升image权重至0.45。AUDIO_KEYWORDS=['音频','录音','会议','语音']→提升audio权重至0.30。CODE_KEYWORDS=['代码','函数','类','API','bug']→提升code权重至0.30。第3步: 默认权重text=0.40/image=0.30/audio=0.15/code=0.15。weights参数可覆盖。第4步: state='FETCHING'。ThreadPoolExecutor(max_workers=4)并行提交四个检索任务。text→db.search_memory(query,top_k*2)。image→clip.search_by_text(query,top_k*2)(CLIP不可用返回[])。audio→db FTS5 over audio_transcripts。code→AST+text search。第5步: 收集结果和异常。某模态不可用时记录WARNING并跳过。第6步: state='RANKING'。标准化各模态分数(normalized=raw/max_score)。加权融合: fusion_score=Σ(w_modality×normalized)。去重(同memory_id取max)。排序取top_k。第7步: state='DONE'。返回FusionResult列表。

### route_modality(query)
分析query特征返回优化的模态权重。使用关键词匹配+启发式规则。中文查询优先text权重，英文查询优先code权重(代码和文档通常英文)。

### 降级链
L0: 全部正常→四模态融合。L1: CLIP不可用→跳过image。L2: CLIP+Whisper不可用→text+code。L3: 全部不可用→FTS5纯文本。

## 关键数据结构
FusionResult: item_id(str), modality_hits(list[str]), text_score(float), image_score(float), audio_score(float), code_score(float), fusion_score(float), rank(int), content_preview(str)。

## 性能基准
四模态并行检索P50=50ms。CLIP单模态P50=35ms。FTS5单模态P50=10ms。融合排序P50=2ms。

## 关联文档: DIS-01~04, TST.md §E
