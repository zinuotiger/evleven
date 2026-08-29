# cross_modal.py — 编码规格
> evleven | 模块: CrossModalFusion | 行数估算: ~250

## 模块职责
多模态检索协调器。接收跨模态查询，路由到 CLIP/文本/Whisper/AST 四个后端并行检索，收集结果后进行加权融合排序。

## 函数清单

### search(query, modalities='all', top_k=10, weights=None) -> list[FusionResult]
伪代码: ① 解析 modalities ② query 关键词检测→调整权重 ③ ThreadPoolExecutor 并行提交 text/image/audio/code 任务 ④ 收集结果 ⑤ 归一化分数 ⑥ weighted_fusion ⑦ 去重 ⑧ 排序取 top_k ⑨ 返回

## 关联文档: DIS.md §6, TST.md §模块E
