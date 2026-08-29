# CONSTRAINTS-05: LLM API 约束
> evleven | MemoryForge MCP × 多模态记忆引擎

## Provider 选型约束
DeepSeek v4-pro 为主力 LLM——理由: 性价比高(¥1/百万Token)、中文优质、中国大陆直接可达。DashScope qwen-max 为第一备选——理由: 阿里云稳定性好、中文同等水平、价格略高(¥2/百万Token)。不推荐 OpenAI API——中国大陆不可达。不推荐本地部署模型——增加系统复杂度，违反零依赖原则。

## Token 消耗预算
单次 L3 整合——估计 500-1000 token（含输入记忆文本和输出摘要）。单次 L4 概念命名——估计 200-500 token。单次 L5 过程蒸馏——估计 1000-2000 token。日常场景——每天 500 条记忆写入，触发 5 次 L3 扫描，每次 3 组合并。日均 token 消耗约 15,000-30,000 token，约 ¥0.015-0.030/天，约 ¥5-11/年。

## API Key 管理
DEEPSEEK_API_KEY 和 DASHSCOPE_API_KEY 从环境变量读取，不写入代码或配置文件。API Key 在日志中脱敏显示——sk-***（仅保留前缀）。API Key 在内存中明文存储——用于构造 HTTP Authorization header。建议使用 API Key 轮转策略——每季度生成新 Key。

## 如果所有 LLM 都不可用怎么办
这是系统设计中最重要的问题之一。答案——规则降级。L3 合并: 取最新记忆为主，附加最高置信度的关键词。L4 命名: 使用聚类中心最近的记忆内容。L5 蒸馏: 跳过（程序记忆的自动生成是可选的）。核心 CRUD 功能完全独立于 LLM——记忆的创建、检索、遗忘不受影响。系统日志记录 ERR-LLM-005 并继续运行。
