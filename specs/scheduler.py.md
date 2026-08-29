# scheduler.py — 编码规格
> evleven | 模块: ForgetScheduler | 行数估算: ~400

## 函数清单

### l1_ttl_scan(entity_id) -> int
功能: L1 TTL 过期扫描。UPDATE EXPIRED WHERE TTL 已过。返回过期计数。

### l2_access_decay_scan(entity_id) -> int  
功能: L2 访问衰减扫描。access_score = exp(-0.05 × days) < 0.1 → WARM。

### l3_consolidation_scan(entity_id) -> int
功能: L3 记忆整合。5+ 相似→LLM 合并摘要→INSERT MERGED→UPDATE originals。

### l4_concept_extraction_scan(entity_id) -> int
功能: L4 概念抽取。聚类→LLM 命名→INSERT concept_nodes。

### l5_procedure_distillation_scan(entity_id) -> int
功能: L5 过程蒸馏。50+ 情景→LLM 分析模式→INSERT procedural_memories。

### trigger_learning_pipeline(entity_id) -> dict
功能: 触发完整 L3→L4→L5 扫描管道。

## 关联文档: DIS.md §8, TST.md §模块G
