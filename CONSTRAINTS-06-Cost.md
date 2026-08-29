# CONSTRAINTS-06: 成本约束
> evleven | MemoryForge MCP × 多模态记忆引擎

## LLM API 成本估算
DeepSeek v4-pro: ¥0.001/1K input token + ¥0.002/1K output token。DashScope qwen-max: ¥0.002/1K input + ¥0.004/1K output。典型月均成本——500 条/天 × 30 天 = 15,000 条记忆。触发约 150 次 L3 扫描。每次 L3 约 800 token。月 token 消耗约 120,000 token。月成本约 ¥0.12-0.24。年成本约 ¥1.5-3。说明——LLM 成本极低，不是经济瓶颈。

## 存储成本
SQLite 单文件——10 万条纯文本记忆约 200MB。每万条视觉记忆（含 CLIP 向量）额外约 50MB。每万条音频记忆（仅转录文本）额外约 20MB。每万条代码记忆额外约 30MB。总存储成本——1 万条投入约 300MB。100 万条投入约 3GB。磁盘成本约 ¥0.3/GB/月（云盘），几乎可忽略。

## 内存成本
all-MiniLM-L6-v2: 约 100MB（运行时）。CLIP ViT-B/32: 约 300MB。Whisper tiny: 约 100MB。总计峰值内存约 500MB。实际运行在 1GB RAM 的机器上完全可行（未加载多模态模型时仅约 200MB），适合低配 VPS（¥20-50/月）。

## 如果成本超出预期怎么办
成本超出预期的最可能原因是 LLM 调用频率过高——检查 scan_trigger_count 配置是否过小（建议 100）。如果扫描频率过高，调大阈值。如果 LLM 调用量确实大，DeepSeek 的性价比已经是市场最低——¥1/百万Token 的价位没有更便宜的替代方案。
