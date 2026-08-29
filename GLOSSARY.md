# GLOSSARY: evleven 术语表
> 版本: v1.0 | 日期: 2026-07-31 | 80+ 术语

## A-C

AST (Abstract Syntax Tree): 抽象语法树。代码解析后的树形结构表示。tree-sitter将源代码解析为AST后提取函数、类、导入等结构化信息。evleven用AST生成代码的结构向量(384维)。

Audit Trail: 审计日志。evleven的audit_trail表记录所有状态变更操作(create/update/delete/link/share)。仅支持INSERT(不可篡改)，含hash链验证。保留期365天。

Backpressure: 背压机制。当异步任务队列积压超过阈值时，自动退化为同步处理以避免内存无限增长。在FLC-01中应用于摄入管道。

BM25: 全文搜索排序算法。FTS5的默认排序方式。基于词频(TF)和逆文档频率(IDF)计算相关性分数。在混合检索中与向量相似度融合(权重0.4)。

CLIP (Contrastive Language-Image Pre-training): OpenAI的图像-文本联合嵌入模型。ViT-B/32变体将图像和文本映射到同一512维向量空间。evleven用CLIP实现文本搜图和以图搜图。

Cosine Similarity: 余弦相似度。在归一化向量上等价于点积。sqlite-vec使用余弦相似度进行向量检索。range: -1到1(归一化后实际为0到1)。

Cross-Modal Retrieval: 跨模态检索。用文本查询图像/音频/代码，或用图像查询相似图像。evleven通过CrossModalFusion模块协调四个检索后端并加权融合排序。

## D-F

DeepSeek: evleven的主力LLM Provider。v4-pro模型，API端点https://api.deepseek.com/v1/chat/completions。价格约¥1/百万token。中国大陆直接可达。

DashScope: 阿里云的AI服务平台。qwen-max模型作为evleven的LLM备选Provider。价格约¥2/百万token。

Entity Isolation: 实体隔离。每个Agent绑定一个entity_id。所有查询自动追加WHERE entity_id=?条件。跨实体访问需通过共享协议显式授权。

Fallback Chain: 降级链。LLM调用DeepSeek→重试2次→DashScope→重试→返回None(caller规则降级)。多模态检索CLIP→跳过image→Whisper→跳过audio→FTS5纯文本。

FTS5: SQLite内置全文搜索引擎。evleven使用FTS5虚拟表存储记忆的可搜索文本。通过触发器自动同步(INSERT/UPDATE/DELETE时自动维护)。使用BM25排序。

FastMCP: MCP协议的Python高级封装。装饰器风格(@mcp.tool(), @mcp.resource())。evleven用FastMCP注册15个工具和6个资源。

## G-L

L1 TTL Scan: 第一级遗忘扫描。每次recall前inline执行。UPDATE state='EXPIRED' WHERE创建时间+ttl_days超过当前时间。低置信度记忆TTL折半。

L2 Access Decay Scan: 第二级遗忘扫描。与L1同次执行。access_score=exp(-0.05×days_since_access)。score<0.1→state='WARM'。

L3 Consolidation: 第三级学习——记忆整合。write_count≥100触发。5+相似语义记忆→LLM合并为一条摘要。原记忆state→WARM。

L4 Concept Extraction: 第四级学习——概念抽取。随L3触发。20+相似向量聚类→LLM命名概念。概念存入concept_nodes表。

L5 Procedure Distillation: 第五级学习——过程蒸馏。随L3触发。50+情景记忆→LLM分析行为模式→生成程序记忆(procedural_memories)。

LRU Cache: 最近最少使用缓存。evleven的嵌入缓存和CLIP图像缓存使用LRU淘汰策略。容量上限: 文本嵌入10000条，图像嵌入1000张。

## M-R

MCP (Model Context Protocol): 模型上下文协议。Anthropic推出的AI Agent与外部工具交互的标准协议。evleven完全遵循MCP STDIO和HTTP两种传输模式。

OCR (Optical Character Recognition): 光学字符识别。从图像中提取文字。evleven视觉记忆的可选增强——对架构图/截图提取文字用于FTS5精确匹配。

Prompt Injection: 提示注入攻击。攻击者通过在输入中嵌入指令试图控制LLM行为。evleven在L3整合前对content进行指令过滤。

RPO (Recovery Point Objective): 恢复点目标。可接受的数据丢失最大时间窗口。evleven的RPO: WAL模式下约1-2秒(事务级别)，每日备份模式下约24小时。

RTO (Recovery Time Objective): 恢复时间目标。从故障到恢复服务的最大时间。evleven的RTO: 30分钟(从检测到完成恢复)。

## S-Z

SM-2 Algorithm: SuperMemo-2间隔重复算法。evleven审查队列使用的调度算法。根据review_quality(0-5)调整ease_factor和下次审查间隔。

sqlite-vec: SQLite的向量搜索扩展。虚拟表vec0支持余弦相似度检索。evleven使用sqlite-vec存储文本(384d)和图像(512d)向量。零额外进程——所有操作在同一SQLite事务中。

STDIO Transport: MCP的标准输入输出传输模式。Client通过子进程STDIN/STDOUT与Server通信。evleven的默认传输模式——适合本地单用户场景。

tree-sitter: 增量解析库，支持多语言语法解析。evleven使用tree-sitter实现代码的结构化AST解析。支持Python/JS/TS/Go/Rust/SQL六种语言。

TTL (Time To Live): 存活时间。记忆的默认保留天数。六型记忆的默认TTL: semantic=90d, episodic=30d, procedural=365d, visual=180d, audio=90d, code=365d。

UUIDv7: 时间有序的UUID版本。前48位为Unix毫秒时间戳。evleven使用UUIDv7作为主键——B-tree索引插入性能优于UUIDv4(random)。

WAL (Write-Ahead Logging): SQLite的写前日志模式。写入先追加到WAL文件，后台合并到主DB。evleven强制开启WAL——支持读写并发，防止SQLITE_BUSY。

Whisper: OpenAI的语音识别模型。evleven使用Whisper tiny(39MB)在CPU上进行音频转录。支持多语言自动检测(zh/en/ja等)。

Zero-Dependency: 零依赖原则。evleven的核心设计原则之一。纯文本模式仅需Python 3.11+ + SQLite 3.40+(操作系统自带)。多模态模型(CLIP/Whisper)为可选安装。
