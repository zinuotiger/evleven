# DIS-04: CodeASTParser 实现规格 (code_ast.py)
> evleven | 深度实现规格系列 | 4/10 | 版本: v2.0

## 模块职责
CodeASTParser负责代码的结构化解析。使用tree-sitter解析器，支持Python/JavaScript/TypeScript/Go/Rust/SQL六种语言。提取函数签名、类定义、导入语句，生成代码结构向量(基于AST节点分布)。

## 状态机
UNINITIALIZED→PARSING→ANALYZING→READY→ERROR

## 完整方法规格

### parse(code, language)
第1步: 检查language在支持列表中({python, javascript, typescript, go, rust, sql})。不在→text_only_mode=True。第2步: 截断code至5000字符。第3步: tree_sitter.Language(language).parser.parse(bytes(code,'utf8'))。第4步: 若抛出异常(语法错误)——轻微错误(缺分号/多余逗号)返回partial AST+warning+错误行号，严重错误(括号完全不匹配)返回ERR-MOD-008。第5步: 递归遍历AST——使用Query API匹配function_definition/class_definition/import_statement/call_expression节点。第6步: 提取函数签名(名称+参数列表+返回类型+装饰器+行号)、类定义(名称+父类+方法列表+类变量)、导入语句(模块名+导入项)。第7步: 生成结构向量——统计节点类型分布(函数数/类数/最大嵌套深度/各类占比)→384维向量。第8步: 返回ASTNode JSON。

### extract_functions(ast_root)
递归遍历AST树，收集所有function_definition和method_definition节点，返回[{name, params, return_type, decorators, start_line, end_line, body_length}]。

### extract_classes(ast_root)
收集所有class_definition节点，返回[{name, superclasses, methods, class_variables, start_line}]。

### compute_structure_vector(ast_root)
统计特征——total_nodes, max_depth, function_count, class_count, import_count, call_count, avg_function_length。各节点类型占比直方图(用10-bucket编码)。拼接为384维向量。这是代码的"结构指纹"。

## 关键数据结构
ASTNode: type(str), name(str), children(list[ASTNode]), start_line(int), end_line(int), metadata(dict)。CodeEmbedding: snippet_hash(str,SHA256), ast_structure_vector(ndarray 384), text_vector(ndarray 384), language(str)。

## 已知限制
tree-sitter语法包滞后于语言演进(TS 4.0+新语法可能解析失败)；超5000字符需截断；不支持C/C++/Java等语言(降级纯文本)；语法错误时partial AST可能不完整。

## 关联文档: DIS-01(db存储), TST.md §D
