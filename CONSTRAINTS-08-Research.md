# CONSTRAINTS-08: 2026 研究补充
> evleven | MemoryForge MCP × 多模态记忆引擎

## 关键论文
Omni-SimpleMem (Zhang et al., May 2026) — 多模态终身记忆系统，通过自动研究（auto-research）发现最优架构。支持文本/图像/音频/视频四种模态，LoCoMo F1=0.613，Mem-Gallery F1=0.810。关键启发——熵驱动选择性摄入（只存储信息量大的记忆）、金字塔 token 预算扩展（检索时逐步展开更多上下文）、知识图谱增强跨模态推理。evleven 的差异化——L3-L5 学习管道、MCP 原生协议、实体隔离和共享。

## 技术趋势
2026 年记忆赛道三大趋势——多模态化（所有新记忆系统都支持图像和音频）、MCP 标准化（模型上下文协议成为 AI Agent 生态的通用接口）、本地优先（从云依赖转向本地部署）。evleven 同时契合这三个趋势。

## 待关注技术
ColPali/ColQwen——视觉原生文档检索，跳过 OCR 直接对 PDF 页面做 Late Interaction 检索。优点——精度极高（ViDoRe 基准 SOTA）。缺点——需要 GPU（PaliGemma 3B 模型），与 evleven 的零依赖和轻量定位冲突。建议——作为可选增强（GPU 环境下可用）。
