# llm.py — 编码规格
> evleven | 模块: LLMClient | 行数估算: ~300

## 模块职责
Provider 抽象的 LLM 客户端。DeepSeek 主力 + DashScope 备选。自动 fallback 链。Token 成本跟踪。

## 函数清单

### chat(messages, model='deepseek-chat', temperature=0.7, max_tokens=1000) -> Optional[str]
### health() -> dict
### estimate_tokens(messages) -> int

Fallback 链: DeepSeek(30s)→retry(1s)→retry(4s)→DashScope(30s)→retry(1s)→None

## 关联文档: DIS.md §9
