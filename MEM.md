# evleven — 记忆管理策略 (MEM.md)
> 版本: v1.0 | 日期: 2026-07-31

## 记忆生命周期管理

evleven 的记忆管理系统围绕三个核心概念构建——六种记忆类型（语义/情景/程序/视觉/音频/代码）、五级遗忘状态（HOT/WARM/COLD/EXPIRED/MERGED）、三级学习管道（L3 整合/L4 概念/L5 蒸馏）。

### TTL 与衰减策略

| 记忆类型 | 默认 TTL | 衰减率 | 访问刷新 | 说明 |
|---------|:---:|:---:|:---:|------|
| semantic | 90 天 | 标准 | 重置衰减 | 事实知识，中等持久性 |
| episodic | 30 天 | 加速(1.5×) | 不刷新 | 经历事件，快速过期 |
| procedural | 365 天 | 缓慢(0.5×) | 重置衰减 | 行为模式，高持久性 |
| visual | 180 天 | 标准 | 重置衰减 | 图像信息量大，较长保留 |
| audio | 90 天 | 标准 | 重置衰减 | 转录文本与语义记忆一致 |
| code | 365 天 | 缓慢(0.5×) | 重置衰减 | 代码知识持久价值高 |

### 低置信度加速

confidence < 0.3 的记忆 TTL 折半。confidence < 0.1 的记忆直接进入审查队列（不等待 L1 过期）。审查队列中的记忆需要人工确认后才能进入正常生命周期。

### 访问强化机制

每次 memory_read 或 recall_* 调用会——times_recalled 加 1、last_recalled_at 更新为当前时间、衰减值隐式重置（在下一次 L2 扫描时体现为 access_score 回到 1.0）。高频访问的记忆自然获得更长的生命周期。

### L3 整合条件

同一 entity 下 state='HOT' 且 type='semantic' 的记忆达到 l3_threshold（默认 5 条）时，在 scan_counter 达到阈值后触发 LLM 整合。整合后的 MERGED 记忆 state 回到 HOT，原记忆 state 变为 WARM。整合减少冗余，提高检索精度。

### L4 概念抽取条件

state='HOT' 的记忆中，余弦距离 < 0.15 的聚类大小达到 l4_threshold（默认 20 条）时，LLM 为聚类命名和描述。概念节点存储在 concept_nodes 表中，用于知识图谱构建和语义导航。

### L5 过程蒸馏条件

同一 entity 下 type='episodic' 的记忆达到 l5_threshold（默认 50 条）时，LLM 分析事件序列提炼行为模式。程序记忆 confidence 等于模式纯度（events 中符合该模式的比例）。supporting_episodes 记录支撑该模式的原始情景数量。

### 记忆密度指标

记忆密度 = (HOT + WARM) / 总记忆数。目标 ≥ 60%。低于 40% 表示大量记忆未使用，建议调整 TTL 或触发清理。通过 memory_stats 工具的 stats.memory_density 字段获取。
