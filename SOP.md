# SOP: evleven 标准操作流程

> 版本: v1.0 | 日期: 2026-07-31

---

## 1. 开发环境搭建

步骤一: Python 3.11+ 环境——uv venv 创建虚拟环境，source .venv/bin/activate 激活。步骤二: 安装依赖——uv pip install fastmcp sqlite-vec sentence-transformers transformers torch pillow openai-whisper tree-sitter。步骤三: 配置 API Key——export DEEPSEEK_API_KEY=xxx，export DASHSCOPE_API_KEY=yyy。步骤四: 验证——python -c "import fastmcp, sqlite_vec, sentence_transformers" 无报错。步骤五: 可选安装多模态——pip install evleven-mcp[vision,audio]。

## 2. 测试运行

单元测试: pytest tests/unit/ -v --cov --cov-report=term。集成测试: pytest tests/integration/ -v --timeout=120。E2E 测试: pytest tests/e2e/ -v --timeout=300。全部测试: pytest tests/ -v。

## 3. 发布流程

步骤一: 更新 CHANGELOG.md。步骤二: bump version——setup.py 或 pyproject.toml 中修改 version 字段。步骤三: git tag v1.x.x。步骤四: git push --tags。步骤五: PyPI 发布——python -m build && twine upload dist/*。

## 4. 部署流程

Local: pip install evleven-mcp → 配置 config.json → 添加 MCP Client 配置 → 重启 Client。Remote: pip install → 配置 HTTPS 证书 → 设置 OAuth → systemd enable → systemctl start。

## 5. 故障恢复

LLM 全 down: 自动降级规则引擎，无需人工干预。DB 损坏: ①stop 服务 ②从 latest backup 恢复 ③重启 ④验证。磁盘满: ①VACUUM ②DELETE EXPIRED ③迁移大磁盘。

## 6. 文档维护

代码变更后同步更新 DIS.md（实现规格）、Appendix-B.md（API 变更）、TST.md（新增测试用例）。技术选型变更后更新 ADD.md（新 ADR 记录）。版本发布后更新 README.md（版本号和文档索引）。
