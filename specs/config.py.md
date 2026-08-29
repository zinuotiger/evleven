# config.py — 编码规格
> evleven | 模块: Config | 行数估算: ~150

## 模块职责
环境变量读取和验证。生成 Config dataclass。

## 函数清单

### load_config() -> Config
功能: 读取所有环境变量→类型转换→范围校验→返回 Config 对象。
必填: DEEPSEEK_API_KEY, DASHSCOPE_API_KEY
