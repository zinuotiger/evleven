# CONSTRAINTS-03: 检索质量约束
> evleven | MemoryForge MCP × 多模态记忆引擎

## 检索精度目标
LongMemEval 基准——Recall@10 ≥ 90%（参考 Hindsight 91.4%）。LoCoMo 基准——F1 ≥ 88%（参考 Dakera 88.2%）。Mem-Gallery 多模态基准——F1 ≥ 0.82（参考 SimpleMem 0.810）。内部评估——前 5 结果中至少 80% 被用户标记为相关。

## 检索延迟约束
P50 < 100ms，P95 < 300ms，P99 < 500ms。测量条件——10 万条文本记忆的 SQLite 数据库，单次查询。超过 500ms 触发 WARNING 告警，超过 1000ms 触发 CRITICAL 告警。

## 向量检索参数
sqlite-vec 使用余弦相似度（内积在归一化向量上）。默认 top_k=10，可配置 1-100。min_similarity 默认 0.3——低于此阈值的记忆不返回。

## FTS5 检索参数
使用 BM25 排序（默认）。中文分词——使用 Jieba 对中文文本预分词后写入 FTS5 索引。tokenize 参数使用 unicode61（默认）配合外部分词。召回率目标——对精确关键词匹配 100% 召回。

## 如果检索质量不达标怎么办
第一步，检查嵌入模型是否正确加载——确认维度匹配。第二步，检查 FTS5 索引是否同步——SELECT COUNT(*) FROM fts_memories 应与 memories 表一致。第三步，调整 min_similarity 和 BM25 权重。第四步，考虑切换到更高维度的嵌入模型（如 all-mpnet-base-v2 的 768 维）。
