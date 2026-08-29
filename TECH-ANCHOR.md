# evleven — TECH-ANCHOR & Pre-Dispatch Summary

> 项目: evleven (第11个项目)
> 定位: MemoryForge MCP × 多模态记忆引擎
> 类型: 🟢 Agent型
> 日期: 2026-07-31

---

## TECH-ANCHOR (子Agent强制遵守)

### 必用技术栈
| 层 | 技术 | 理由 |
|----|------|------|
| Python | 3.11+ | AI生态主流，与Ten一致 |
| MCP框架 | FastMCP | 装饰器风格，开发快 |
| 数据库 | SQLite 3.40+ (WAL模式) | 零进程，单文件，与Ten一致 |
| 文本向量 | sqlite-vec + all-MiniLM-L6-v2 (384维) | 同事务，零额外进程 |
| 图像向量 | CLIP ViT-B/32 (512维) | 文本-图像联合嵌入空间，开源 |
| 音频转录 | Whisper tiny/small (本地) | 离线转录，不依赖云API |
| 全文检索 | FTS5 | SQLite内置 |
| LLM | DeepSeek v4-pro → DashScope qwen-max (fallback) | 中国可达，性价比 |
| 代码AST | Python ast模块 + tree-sitter | 结构化代码向量化 |
| 包管理 | uv/pip | 零配置 |
| 许可证 | Apache 2.0 | 完全开源 |

### 禁止技术
| 技术 | 原因 |
|------|------|
| ChromaDB/Pinecone | 需要独立进程/云服务 |
| Docker/PostgreSQL/Elasticsearch | 违反零依赖原则 |
| OpenAI API | 中国不可达 |
| LangChain/LlamaIndex | 过度抽象，增加依赖 |
| Ollama (本地模型服务) | 可选但非强制 |
| Redis/RabbitMQ | 不需要消息队列 |

### 核心技术选型理由

**CLIP vs ColPali for 图像记忆**:
- CLIP: 文本-图像联合嵌入，轻量(150MB)，CPU可跑，跨模态检索天然支持
- ColPali: 视觉文档检索更精确但需GPU，模型大(3B+)
- 决策: CLIP为主力(轻量+跨模态)，ColPali为可选增强(有GPU时)

**Whisper tiny vs API for 音频**:
- Whisper tiny: 39MB本地，CPU可跑，完全离线
- API方案(DeepSeek/DashScope): 加网络依赖
- 决策: Whisper tiny本地转录 → 文本嵌入到统一向量空间

**代码记忆 vs 纯文本**:
- 普通方法: 代码当文本，丢失结构信息
- AST方法: tree-sitter解析 → 提取函数签名、类结构、调用关系 → 结构化嵌入
- 决策: 混合方案(文本+AST)，检索时按需选择

---

## 差异化矩阵 (evleven vs Ten/MemoryForge)

| 维度 | Ten (MemoryForge) | evleven (MemoryForge Multimodal) |
|------|-------------------|----------------------------------|
| 记忆类型 | 3 (语义/情景/程序) | **5 (语义/情景/程序/图像/音频)** |
| 模态 | 纯文本 | **文本 + 图像 + 音频 + 代码** |
| 嵌入模型 | all-MiniLM-L6-v2 (1个) | **all-MiniLM + CLIP (2个)** |
| 检索 | 文本语义(384维) | **文本+图像+音频+代码混合检索** |
| 跨模态 | 不支持 | **文搜图、图搜图、文搜音** |
| 记忆学习(L3-L5) | 仅文本 | **全模态覆盖** |
| 代码记忆 | 无 | **AST结构化嵌入** |
| 竞品差异化 | 唯一L3-L5 | **唯一L3-L5 × 多模态** |
| SimpleMem对比 | — | SimpleMem是研究项目(非MCP); evleven=MCP原生+学习能力 |

---

## 分派计划 (v2.21: 一Agent一文件)

### Agent A (串行): PRD-Core
- 文件: PRD-Core.md (~80KB)
- 内容: 产品定位、用户画像、竞品矩阵(含SimpleMem/Omni-SimpleMem)、四型+多模态认知模型、五级遗忘生命周期、MCP Tools设计

### 第2b波并行 (每批≤2个Agent)

**Batch 1**: 
| Agent | 文件 | 目标 |
|:---:|------|:---:|
| B1 | Appendix-A.md (竞品深度/STRIDE/FMEA) | 80KB |
| B2 | Appendix-B.md (API规格+错误码) | 80KB |

**Batch 2**:
| Agent | 文件 | 目标 |
|:---:|------|:---:|
| C1 | Appendix-C.md (基准测试/性能) | 80KB |
| C2 | Appendix-D.md (数据模型/ERD) | 80KB |

**Batch 3**:
| Agent | 文件 | 目标 |
|:---:|------|:---:|
| D1 | Appendix-E.md (LLM安全/审计) | 80KB |
| D2 | ADD.md (架构决策) | 80KB |

**Batch 4**:
| Agent | 文件 | 目标 |
|:---:|------|:---:|
| E1 | DIS.md (深度实现规格) | 60KB |
| E2 | DEP.md (部署规格) | 40KB |

**Batch 5**:
| Agent | 文件 | 目标 |
|:---:|------|:---:|
| F1 | ADI.md (API集成) | 40KB |
| F2 | OPS.md (运维手册) | 40KB |

### 子Agent配置
- timeout: 1200s (20分钟)
- model: deepseek-chat
- max_iterations: 40
- max_concurrent_children: 2

### 第2.8~2.11波 (主Agent + 子Agent)
- 约束文档(11份独立) + FLC系列(7册) + README
- specs/编码规格(≥12份)
- 多模态特有: CLIP集成规格、Whisper集成规格、AST代码解析规格

### 第3波后处理
- OPS/SOP/KEY-FINDINGS/IMPACT-MATRIX (4子Agent并行)
- 自动修复(IMPACT-MATRIX驱动, 最多2轮)

### 预估产出
- 第1会话: ~1MB (16-20文件)
- 完整交付: 70-80文件, ≥3MB (比Ten多5-10个多模态专属文件)

---

## 关键风险
| 风险 | 缓解 |
|------|------|
| CLIP+Whisper增加依赖(~200MB) | 可选安装, 基础模式纯文本可用 |
| 多模态L3-L5 LLM token消耗大 | DeepSeek v4-pro ¥1/百万Token |
| simple-vec 可能不支持CLIP 512维 | 降级: 独立SQLite表存图像向量 |
| 第1会话子Agent超时 | v2.21一Agent一文件, 超时就主Agent接管 |

---

## 第1会话目标
- PRD-Core (Agent A串行)
- Appendix A~E (Batch 1-3并行)
- ADD + DIS + DEP (Batch 3-4)
- ADI + OPS (Batch 5)
- README初版
- 目标: 16-18文件, ~1MB

注意: 完整模式3MB需要2-3会话。第1会话追1MB，后续扩容。
