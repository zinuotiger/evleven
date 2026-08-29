# code_ast.py — 编码规格
> evleven | 模块: CodeASTParser | 行数估算: ~350

## 模块职责
使用 tree-sitter 解析代码为结构化 AST JSON。支持 Python/JS/TS/Go/Rust/SQL。提取函数签名、类定义、导入语句。生成代码结构向量（基于 AST 节点分布）。

## 函数清单

### parse(code, language) -> ASTNode
功能: 解析代码为 AST。
伪代码: ① 检查语言支持 ② 截断至 5000 字符 ③ tree_sitter parser.parse ④ 递归遍历提取函数/类/导入 ⑤ 异常处理: 语法错误→partial AST+warning ⑥ 生成结构向量 ⑦ 返回 ASTNode

## 关联文档: DIS.md §5, TST.md §模块D
