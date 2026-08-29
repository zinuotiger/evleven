# CONSTRAINTS-01: 硬约束
> evleven | MemoryForge MCP × 多模态记忆引擎
> 版本: v1.0 | 日期: 2026-07-31

## 语言约束
Python 3.11+ 为唯一开发语言。禁止使用 TypeScript、Go、Rust 等其他语言编写核心模块。Python 3.11 的最低版本约束来自 sqlite-vec 的 Python 绑定要求。所有依赖必须兼容 Python 3.11（不允许需要 3.12+ 特性的库）。

## 数据库约束
SQLite 3.40+ 为唯一数据库。禁止引入 PostgreSQL、MySQL、MongoDB、Redis 等需要独立进程的数据库系统。WAL 模式必须开启。sqlite-vec extension 为向量检索的唯一方案，禁止使用 ChromaDB、Pinecone、Weaviate、Milvus、Qdrant 等外部向量数据库。FTS5 为唯一全文检索引擎。

## 操作系统约束
支持 Linux (x86_64, ARM64)、macOS (Apple Silicon, Intel)、Windows 10+。不支持移动端操作系统（iOS/Android）。

## 部署约束
pip install 为唯一安装方式。禁止使用 Docker、docker-compose、Kubernetes 作为部署方案。不依赖任何云服务（AWS/GCP/Azure 的 PaaS 产品）。单文件 SQLite 数据库支持直接复制迁移。

## 网络约束
不强制要求互联网连接。核心 CRUD 功能完全离线可用。LLM 功能需要 DeepSeek 或 DashScope API 的网络连接，但离线时自动降级为规则引擎。

## 如果 SQLite 3.40 不可用怎么办
若操作系统自带的 SQLite 版本低于 3.40（如 macOS 默认的 3.37），使用 pysqlite3-binary 包替换——pip install pysqlite3-binary，然后在代码中 import pysqlite3 as sqlite3。这个包的二进制 wheel 内嵌了最新版 SQLite，无需系统升级。
