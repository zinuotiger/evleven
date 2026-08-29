# KEY-FINDINGS: evleven 核心发现总结

> 版本: v1.0 | 日期: 2026-07-31 | 来源: 竞品调研 + 技术调研

---

## Top 10 竞品差异点

| # | 发现 | 竞品状态 | evleven 方案 | 优先级 |
|---|------|---------|-------------|:---:|
| 1 | L3-L5 学习能力空白 | 7 竞品全部 0 支持 | 压缩+概念提取+经验蒸馏，覆盖全模态 | P0 |
| 2 | 多模态记忆稀缺 | 仅 SimpleMem 支持(非MCP) | CLIP+Whisper+tree-sitter 三大引擎 | P0 |
| 3 | 跨模态检索空白 | 0 竞品实现 | 统一向量空间+加权融合排序 | P0 |
| 4 | 遗忘机制稀缺 | 仅 Dakera 有 L1-L2 | 五级完整生命周期，覆盖全模态 | P0 |
| 5 | 零依赖部署未覆盖 | Mem0 需云/Zep 需 Docker | pip install 一行 | P0 |
| 6 | MCP-Native 深度不足 | 官方浅/Mem0 包装 | 从零 MCP-native + 15 Tools + 6 Resources | P0 |
| 7 | 代码记忆结构化 | 0 竞品 | tree-sitter AST 解析→结构化向量 | P1 |
| 8 | 实体隔离不完整 | 官方无/Mem0 云隔离 | SQLite entity_id 分区+共享协议 | P1 |
| 9 | 审计日志缺失 | 大部分无 | INSERT-only 不可篡改 | P2 |
| 10 | Web 管理面板 | Mem0 有(付费) | 开源免费替代 | P2 |

---

## 关键技术推荐

| # | 领域 | 推荐 | 替代 | 理由 |
|---|------|------|------|------|
| 1 | 文本向量 | sqlite-vec | ChromaDB | 零进程、同事务、单文件 |
| 2 | 图像向量 | CLIP ViT-B/32 | ColPali | 轻量(150MB)、CPU 可跑、跨模态天然支持 |
| 3 | 音频转录 | Whisper tiny | API 方案 | 39MB 本地、完全离线、隐私安全 |
| 4 | 代码解析 | tree-sitter | regex | 结构化 AST、多语言支持、精准提取 |
| 5 | LLM 主力 | DeepSeek v4-pro | 其他 | ¥1/百万 Token、中文优质、中国可达 |
| 6 | 嵌入模型 | all-MiniLM-L6-v2 | 其他 | 22MB 本地、384 维够用 |
| 7 | MCP 框架 | FastMCP | raw SDK | 装饰器简洁、开发高效 |

---

## 关键数字

| 指标 | 数值 |
|------|:---:|
| 记忆类型 | 6 (语义/情景/程序/视觉/音频/代码) |
| MCP Tools | 15 (12 文本 + 3 多模态) |
| MCP Resources | 6 (4 基础 + 2 多模态) |
| 遗忘级别 | 5 (L1-L5) |
| 错误码 | 75+ |
| 竞品分析 | 8 竞品 × 12 维度 |
| 嵌入模型 | 2 (CLIP 512-dim + all-MiniLM 384-dim) |
| 模型总大小 | ~211MB (CLIP 150MB + Whisper 39MB + all-MiniLM 22MB) |
| 许可证 | Apache 2.0 |
