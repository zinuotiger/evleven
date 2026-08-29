# ARCHITECTURE-DECISIONS-DEEP: 架构决策深度展开
> evleven | 版本: v1.0 | 日期: 2026-07-31
> 12个ADR的完整背景、选项对比、决策理由、后果回顾

## ADR-1: sqlite-vec vs ChromaDB vs FAISS

背景: evleven需要一个向量存储方案来支持语义检索。三个候选方案——sqlite-vec(SQLite扩展，零进程)、ChromaDB(专用向量数据库，Python进程)、FAISS(Meta的向量检索库，C++库通过Python绑定调用)。

选项对比: sqlite-vec——优点: 与SQLite同进程同事务，备份恢复简单(单文件)，部署零成本(pip install)。缺点: 不支持近似搜索(全量线性扫描)，大规模(>100万)时性能退化，社区较新(2024年发布)。ChromaDB——优点: 专用向量数据库功能完善，内置元数据过滤，近似搜索(HNSW索引)。缺点: 需要独立进程，增加部署复杂度，违反零依赖原则。FAISS——优点: 工业级性能，支持GPU加速，多种索引类型(IVF/HNSW/PQ)。缺点: C++依赖，安装复杂(需要编译)，Python绑定不稳定。

决策: 选择sqlite-vec。理由: 零依赖原则是evleven的核心设计哲学——用户应该pip install一行就能跑。对于10万条记忆以下的场景(覆盖90%用户)，全量线性扫描的性能完全够用(P99<200ms)。如果未来需要扩展到百万级，可以考虑将FAISS作为可选加速(opt-in)，但不作为默认依赖。

后果: 正面——部署极简、备份恢复简单、事务一致性完美。负面——无法处理超大规模数据(>100万条)，需要后续迭代中考虑水平分片或可选FAISS加速。

## ADR-2: CLIP ViT-B/32 vs ColPali vs SigLIP

背景: 图像记忆需要一个嵌入模型。三个候选——CLIP ViT-B/32(OpenAI, 150MB, 512d)、ColPali(PaliGemma-based, 3B, 视觉原生文档检索)、SigLIP(Google优化版CLIP, 精度略高但模型更大)。

选项对比: CLIP ViT-B/32——优点: 轻量(150MB)，CPU可跑(P50=50ms)，文本-图像联合嵌入天然支持跨模态检索，HuggingFace生态成熟。缺点: 224×224分辨率丢失细节，对中文图像文本理解弱。ColPali——优点: 视觉原生检索(不需要OCR)，ViDoRe基准SOTA，Late Interaction精确匹配。缺点: 需要GPU(PaliGemma 3B)，模型大(>3GB)，与零依赖原则冲突。SigLIP——优点: 精度比CLIP高3-5%。缺点: 模型更大(430MB)，社区不如CLIP成熟。

决策: 选择CLIP ViT-B/32作为默认，ColPali作为GPU环境下的可选增强。理由: CLIP是唯一同时满足"轻量+CPU可跑+跨模态检索"的方案。ColPali的高精度来自大模型，与evleven的轻量定位冲突——但作为可选增强(opt-in via pip install evleven-mcp[colpali])是合理的。

## ADR-3: Whisper tiny vs base vs API方案

背景: 音频转录需要一个方案。三个选项——Whisper tiny(39MB本地)、Whisper base(74MB)、API方案(DeepSeek Audio API或DashScope ASR)。

选项对比: Whisper tiny——优点: 最小(39MB)，CPU可跑(P50=1.5s/30s音频)，完全离线。缺点: 中文识别WER约25%("今天讨论系统架构"可能识别为"今天讨论系统加购")。Whisper base——优点: 中文WER降至约15%，模型仅74MB。缺点: 比tiny慢约2倍。API方案——优点: 精度最高(商业级)，不需要本地模型。缺点: 违反零依赖和隐私优先原则(音频上传第三方)，网络依赖，成本(约¥0.01/分钟)。

决策: 选择Whisper tiny作为默认，建议中文场景升级到base模型。理由: tiny模型虽然中文识别率不高，但39MB的体积和完全离线的特性符合evleven的设计哲学。对于需要高精度中文转录的场景，文档明确建议使用base模型(仅需pip install时指定model_size='base')。

## ADR-4: tree-sitter vs regex vs Pygments

背景: 代码分析需要一个解析方案。三个选项——tree-sitter(增量解析库，多语言支持)、正则表达式(最简单但最脆弱)、Pygments(语法高亮库，有token级别的解析)。

选项对比: tree-sitter——优点: 真正的AST解析(非正则近似)，原生支持6种语言，错误恢复(partial AST)，增量解析快。缺点: 需要编译语言语法包(或使用预编译wheel)，学习曲线。Regex——优点: 零依赖，极简。缺点: 无法准确解析嵌套结构(如def foo(): def bar(): pass中的嵌套函数)，每种语言需要不同的正则模式。Pygments——优点: Python原生，支持数百种语言。缺点: 只做词法分析(非语法分析)，无法提取函数体、调用关系等结构化信息。

决策: 选择tree-sitter。理由: 虽然regex是最简单的方案，但代码的结构化分析(提取函数签名、类定义、调用关系)需要真正的AST解析。tree-sitter的错误恢复能力对用户输入的代码片段(可能不完整)特别重要——partial AST比完全解析失败好得多。

## ADR-5: FastMCP vs raw mcp SDK

决策: FastMCP。理由: 装饰器风格(@mcp.tool())比raw SDK的手动注册少50%的样板代码。15个工具+6个资源的注册如果用raw SDK需要约200行配置代码，FastMCP只需约50行装饰器。

## ADR-6: DeepSeek v4-pro vs DashScope qwen-max (主力)

决策: DeepSeek为主力。理由: 价格(¥1 vs ¥2/百万token)、中文质量相当、中国大陆直接可达。DashScope作为备选——当DeepSeek不可用时自动failover。

## ADR-7: STDIO vs HTTP (MVP传输)

决策: STDIO优先。理由: MCP STDIO是Claude Desktop和Hermes Agent的标准传输模式。零网络配置(不需要端口、防火墙、SSL)。HTTP模式作为远程多客户端场景的补充。

## ADR-8: 计数器触发 vs 定时器 (L3-L5调度)

决策: 计数器触发(write_count≥100)。理由: MCP STDIO模式下服务进程随客户端启停——定时器依赖长运行进程，在STDIO模式下不可靠。计数器触发确保只在"真正有新数据"时才扫描，避免空转。缺点: 低频写入场景(如每天只写10条)可能很久不触发学习——通过Web Panel的"手动触发扫描"按钮补充。

## ADR-9: 规则+LLM混合 vs 纯LLM

决策: 混合方案。理由: LLM不可用是常态(网络问题、API限流、欠费等)。纯LLM方案在LLM不可用时完全丧失学习能力。混合方案保证了核心功能永远可用——LLM可用时享受高质量学习，LLM不可用时退化为规则引擎(虽质量下降但功能不中断)。

## ADR-10: 状态机 vs 规则引擎 (遗忘管理)

决策: 显式状态机。理由: 五个状态(HOT/WARM/COLD/EXPIRED/MERGED)+少量迁移边(TTL过期/访问衰减/合并)——状态空间小而确定。状态机可穷举测试(每个"事件×当前状态"的唯一后继可断言)，而规则引擎的规则冲突/重叠/时效性带来不确定性。

## ADR-11: LWW+置信度 vs Vector Clock (冲突解决)

决策: LWW(Last-Writer-Wins)+置信度加权。理由: evleven的写入场景是"同一Agent更新自己的记忆"——不存在真正的分布式并发冲突。LWW足够简单。Vector Clock引入复杂度(需要传递和比较时钟向量)但收益极小。

## ADR-12: 统一向量空间 vs 分离向量空间

决策: 分离向量空间+融合排序。理由: 文本向量(384d)和图像向量(512d)维度不同，无法直接在同一空间比较。将它们映射到统一空间的代价(训练联合嵌入模型如BridgeTower)超过收益。当前方案——各模态独立检索，在分数层面做加权融合——简单有效。
