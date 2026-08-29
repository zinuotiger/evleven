# IMPACT-MATRIX: evleven 影响矩阵

> 版本: v1.0 | 日期: 2026-07-31

---

## 文档间影响矩阵

| 源文档 | 目标文档 | 影响类型 | 说明 |
|--------|---------|:---:|------|
| PRD-Core.md | ADD.md | 需求→架构 | PRD 定义六型记忆，ADD 决定 CLIP/Whisper/tree-sitter 选型 |
| PRD-Core.md | Appendix-B.md | 需求→API | PRD 定义 15 工具，App-B 定义参数和错误码 |
| PRD-Core.md | TST.md | 需求→测试 | PRD 定义功能边界，TST 定义验证方法 |
| ADD.md | DIS.md | 架构→实现 | ADR 决定技术选型，DIS 定义具体实现 |
| ADD.md | DEP.md | 架构→部署 | ADR-8 计数器触发影响部署配置 |
| Appendix-B.md | TST.md | API→测试 | 错误码目录指导测试用例设计 |
| Appendix-D.md | DIS.md | 数据→实现 | Schema 定义驱动 CRUD 实现 |
| DIS.md | TST.md | 实现→测试 | 伪代码级规格指导白盒测试 |
| DEP.md | OPS.md | 部署→运维 | 错误模式目录指导故障排查 |

## 变更影响半径

| 变更类型 | 最少影响文档 | 典型影响文档 |
|---------|:---:|------|
| 新增 MCP 工具 | 3 | PRD + Appendix-B + TST |
| 修改数据模型 | 4 | PRD + Appendix-D + DIS + TST |
| 技术选型变更 | 4 | ADD + DIS + DEP + PRD |
| 新增模态 | 6 | PRD + ADD + Appendix-B/D + DIS + TST + DEP |
| 安全策略调整 | 3 | Appendix-A + Appendix-E + DEP |

## 质量门禁

| 检查项 | 通过标准 | 验证方法 |
|--------|---------|----------|
| TECH-ANCHOR 合规 | 0 禁止词 + 0 代码块 | grep 扫描 |
| 文档体量 | 核心文档 ≥ 目标 KB | wc -c |
| 交叉引用 | 每文档 ≥ 3 关联 | 人工检查关联文档表 |
| 一致性 | 无矛盾声明 | IMPACT-MATRIX 驱动检查 |
