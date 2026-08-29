# evleven — 多Agent协作 (MULTI.md)
> 版本: v1.0 | 日期: 2026-07-31

## 多Agent记忆共享协议

### 实体隔离

每个 Agent 绑定一个 entity_id。所有记忆写入时强制记录 entity_id。所有查询自动追加 WHERE entity_id = ? 条件——隔离在 SQL 层实现。一个 Agent 无法读取另一个 Agent 的记忆，除非通过共享协议显式授权。

### 共享协议

步骤一: Agent A 发起共享请求——指定要共享的记忆 UUID 和目标 entity_id。步骤二: 请求进入 review_queue，等待目标 Agent 审批。步骤三: Agent B 审批——同意则创建 shared_access 记录，拒绝则通知发起方。步骤四: 共享建立后，Agent B 可以读取 Agent A 的记忆。

### 共享范围

三种共享级别——单条记忆共享（agent A 共享 memory_id 给 agent B）、实体级共享（agent A 共享整个 entity 的所有记忆给 agent B）、概念共享（共享 L4 概念节点及其关联的所有记忆）。

### 权限模型

读取——被共享方可以读取记忆内容和元数据。写入——被共享方不能修改源记忆（只读共享）。转发——被共享方可以将共享权限转授给第三方（需配置允许链式共享）。

### 冲突解决

当两个 Agent 对同一记忆给出不同的置信度评分时——取最高值（LWW 策略）。当两个 Agent 创建了内容矛盾的新记忆时——系统检测矛盾（通过 L4 概念层的矛盾检测），标记为需要人工审查。

### 审计

每次共享操作记录在 audit_trail——operation_type='share'/'unshare'/'approve_share'/'reject_share'。共享关系可追溯——从记忆 → shared_access → 所有曾经访问过的 Agent。
