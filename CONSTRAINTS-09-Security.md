# CONSTRAINTS-09: 安全约束
> evleven | MemoryForge MCP × 多模态记忆引擎

## STRIDE 威胁摘要
欺骗(Spoofing): Agent 令牌伪造、实体冒充。防: API token 验证、entity_id 强制绑定。篡改(Tampering): 记忆内容篡改、审计日志破坏。防: 审计表 INSERT-only、hash 链验证。抵赖(Repudiation): 操作否认。防: 所有操作记录审计日志含时间戳和 Agent ID。信息泄露(Information Disclosure): 跨实体记忆泄露、API Key 泄露。防: SQL WHERE entity_id 隔离、日志脱敏。拒绝服务(DoS): 向量检索过量、大文件上传。防: 速率限制、文件大小限制。权限提升(EoP): 跨实体权限绕过。防: 共享协议审批机制。

## CVE 依赖扫描
定期执行 pip-audit 扫描 Python 依赖的已知漏洞。关键依赖——sqlite-vec (C 扩展，关注内存安全)、transformers (关注 pickle 反序列化漏洞)、sentence-transformers (同上)。建议——使用 safety 或 pip-audit 在 CI 中自动扫描。

## 如果发现安全漏洞怎么办
内部发现: 修复后在 CHANGELOG 中记录，发布补丁版本。外部报告: 提供 security@ 邮箱接收报告，72 小时内响应。严重漏洞: 发布安全公告，提供热修复补丁。
