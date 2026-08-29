"""
evleven - 代码 AST 解析模块
使用 tree-sitter 解析代码为结构化 AST JSON。
支持 Python/JS/TS/Go/Rust/SQL。
提取函数签名、类定义、导入语句。
生成代码结构向量（基于 AST 节点分布）。
"""

import re
import json
import logging
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger("evleven.ast")

# 错误码
ERR_MOD_008 = "ERR-MOD-008"  # Code syntax error
ERR_MOD_010 = "ERR-MOD-010"  # Tree-sitter language grammar not found

# 支持的语言
SUPPORTED_LANGUAGES = {
    "python", "javascript", "typescript", "go", "rust", "sql", "java", "c", "cpp"
}

# 语言到文件后缀的映射
LANG_EXTENSIONS = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".jsx": "javascript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".sql": "sql",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
}


class ASTError(Exception):
    """AST 解析异常"""
    def __init__(self, code: str, message: str, http_status: int = 400):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"{code}: {message}")


@dataclass
class FunctionInfo:
    """函数信息"""
    name: str
    start_line: int
    end_line: int
    parameters: List[str] = field(default_factory=list)
    return_type: Optional[str] = None
    docstring: Optional[str] = None
    decorators: List[str] = field(default_factory=list)


@dataclass
class ClassInfo:
    """类信息"""
    name: str
    start_line: int
    end_line: int
    methods: List[str] = field(default_factory=list)
    bases: List[str] = field(default_factory=list)
    docstring: Optional[str] = None


@dataclass
class ImportInfo:
    """导入信息"""
    module: str
    names: List[str] = field(default_factory=list)
    alias: Optional[str] = None
    line: int = 0


@dataclass
class ASTNode:
    """AST 节点"""
    type: str
    start_byte: int
    end_byte: int
    start_point: Tuple[int, int]  # (row, col)
    end_point: Tuple[int, int]
    children: List["ASTNode"] = field(default_factory=list)
    text: str = ""
    is_named: bool = True

    def to_dict(self, max_depth: int = 10) -> Dict[str, Any]:
        if max_depth <= 0:
            return {"type": self.type, "truncated": True}
        return {
            "type": self.type,
            "start_line": self.start_point[0],
            "start_col": self.start_point[1],
            "end_line": self.end_point[0],
            "end_col": self.end_point[1],
            "text": self.text[:200] if self.text else "",
            "children": [c.to_dict(max_depth - 1) for c in self.children] if self.children else [],
        }


@dataclass
class CodeAST:
    """代码 AST 解析结果"""
    language: str
    root: ASTNode
    functions: List[FunctionInfo] = field(default_factory=list)
    classes: List[ClassInfo] = field(default_factory=list)
    imports: List[ImportInfo] = field(default_factory=list)
    structure_vector: Optional[np.ndarray] = None
    has_errors: bool = False
    error_count: int = 0
    warnings: List[str] = field(default_factory=list)
    line_count: int = 0

    def summary(self) -> Dict[str, Any]:
        return {
            "language": self.language,
            "line_count": self.line_count,
            "function_count": len(self.functions),
            "class_count": len(self.classes),
            "import_count": len(self.imports),
            "has_errors": self.has_errors,
            "error_count": self.error_count,
            "warnings": self.warnings,
            "functions": [f.name for f in self.functions],
            "classes": [c.name for c in self.classes],
            "imports": [i.module for i in self.imports],
        }


class CodeASTParser:
    """
    代码 AST 解析器。

    使用 tree-sitter 解析代码为结构化 AST。
    支持多种语言，提取函数、类、导入等信息。
    生成代码结构向量用于语义检索。
    """

    def __init__(self):
        self._parsers = {}  # {language: parser}
        self._languages_loaded = set()
        self._state = "INITIALIZING"
        self._parse_count = 0

        # 尝试加载 tree-sitter
        try:
            import tree_sitter
            self._tree_sitter_available = True
            self._state = "READY"
            logger.info("CodeASTParser initialized (tree-sitter available)")
        except ImportError:
            self._tree_sitter_available = False
            self._state = "FALLBACK"
            logger.warning("tree-sitter not available, using regex fallback")

    def _get_parser(self, language: str):
        """获取指定语言的 parser"""
        if language in self._parsers:
            return self._parsers[language]

        if not self._tree_sitter_available:
            return None

        try:
            from tree_sitter import Language, Parser

            # 尝试加载语言 grammar
            lang_build_path = f"./build/{language}.so"
            try:
                lang = Language(lang_build_path, language)
            except Exception:
                # 尝试使用 tree-sitter-languages 包
                try:
                    from tree_sitter_languages import get_language
                    lang = get_language(language)
                except ImportError:
                    logger.warning(f"tree-sitter-languages not installed, cannot parse {language}")
                    return None

            parser = Parser()
            parser.set_language(lang)
            self._parsers[language] = parser
            self._languages_loaded.add(language)
            return parser

        except Exception as e:
            logger.warning(f"Failed to load parser for {language}: {e}")
            return None

    def _ts_node_to_astnode(self, ts_node, source_bytes: bytes) -> ASTNode:
        """将 tree-sitter node 转换为 ASTNode"""
        node = ASTNode(
            type=ts_node.type,
            start_byte=ts_node.start_byte,
            end_byte=ts_node.end_byte,
            start_point=(ts_node.start_point[0], ts_node.start_point[1]),
            end_point=(ts_node.end_point[0], ts_node.end_point[1]),
            is_named=ts_node.is_named,
        )

        # 提取文本（仅叶子节点）
        if ts_node.child_count == 0:
            try:
                node.text = source_bytes[ts_node.start_byte:ts_node.end_byte].decode("utf-8", errors="replace")
            except Exception:
                node.text = ""

        # 递归处理子节点
        for child in ts_node.children:
            node.children.append(self._ts_node_to_astnode(child, source_bytes))

        return node

    def _parse_with_tree_sitter(self, code: str, language: str) -> Optional[CodeAST]:
        """使用 tree-sitter 解析"""
        parser = self._get_parser(language)
        if parser is None:
            return None

        try:
            source_bytes = code.encode("utf-8")
            tree = parser.parse(source_bytes)

            root = self._ts_node_to_astnode(tree.root_node, source_bytes)
            line_count = code.count("\n") + 1

            result = CodeAST(
                language=language,
                root=root,
                line_count=line_count,
            )

            # 检查错误
            error_nodes = self._find_error_nodes(root)
            result.error_count = len(error_nodes)
            result.has_errors = result.error_count > 0
            if result.has_errors:
                result.warnings.append(f"Found {result.error_count} syntax error(s)")

            # 提取函数、类、导入
            result.functions = self._extract_functions(root, language)
            result.classes = self._extract_classes(root, language)
            result.imports = self._extract_imports(root, language)

            # 生成结构向量
            result.structure_vector = self._compute_structure_vector(result)

            return result

        except Exception as e:
            logger.warning(f"tree-sitter parse failed for {language}: {e}")
            return None

    def _find_error_nodes(self, node: ASTNode) -> List[ASTNode]:
        """查找所有错误节点"""
        errors = []
        if node.type == "ERROR" or "error" in node.type.lower():
            errors.append(node)
        for child in node.children:
            errors.extend(self._find_error_nodes(child))
        return errors

    def _extract_functions(self, root: ASTNode, language: str) -> List[FunctionInfo]:
        """提取函数定义"""
        functions = []

        func_types = {
            "python": ["function_definition"],
            "javascript": ["function_declaration", "function_expression", "arrow_function"],
            "typescript": ["function_declaration", "function_expression", "arrow_function", "method_definition"],
            "go": ["function_declaration", "method_declaration"],
            "rust": ["function_item"],
            "java": ["method_declaration"],
            "c": ["function_definition"],
            "cpp": ["function_definition"],
            "sql": [],
        }

        target_types = func_types.get(language, ["function_definition"])

        def walk(node):
            if node.type in target_types:
                # 提取函数名
                name = "anonymous"
                for child in node.children:
                    if child.type in ("identifier", "property_identifier", "name"):
                        name = child.text
                        break

                func = FunctionInfo(
                    name=name,
                    start_line=node.start_point[0],
                    end_line=node.end_point[0],
                )
                functions.append(func)

            for child in node.children:
                walk(child)

        walk(root)
        return functions

    def _extract_classes(self, root: ASTNode, language: str) -> List[ClassInfo]:
        """提取类定义"""
        classes = []

        class_types = {
            "python": ["class_definition"],
            "javascript": ["class_declaration"],
            "typescript": ["class_declaration", "interface_declaration"],
            "java": ["class_declaration"],
            "cpp": ["class_specifier", "struct_specifier"],
            "go": ["type_declaration"],  # 简化处理
            "rust": ["struct_item", "impl_item"],
            "sql": [],
        }

        target_types = class_types.get(language, ["class_definition"])

        def walk(node):
            if node.type in target_types:
                name = "anonymous"
                for child in node.children:
                    if child.type in ("identifier", "type_identifier", "name"):
                        name = child.text
                        break

                cls = ClassInfo(
                    name=name,
                    start_line=node.start_point[0],
                    end_line=node.end_point[0],
                )
                classes.append(cls)

            for child in node.children:
                walk(child)

        walk(root)
        return classes

    def _extract_imports(self, root: ASTNode, language: str) -> List[ImportInfo]:
        """提取导入语句"""
        imports = []

        import_types = {
            "python": ["import_statement", "import_from_statement"],
            "javascript": ["import_statement", "require_statement"],
            "typescript": ["import_statement", "import_statement"],
            "go": ["import_declaration"],
            "rust": ["use_declaration"],
            "java": ["import_declaration"],
            "c": ["preproc_include"],
            "cpp": ["preproc_include"],
            "sql": [],
        }

        target_types = import_types.get(language, ["import_statement"])

        def walk(node):
            if node.type in target_types:
                # 简化：提取模块名
                module = ""
                for child in node.children:
                    if child.type in ("dotted_name", "string", "identifier", "module_name"):
                        module = child.text.strip('"\'')
                        break

                imp = ImportInfo(
                    module=module or "unknown",
                    line=node.start_point[0],
                )
                imports.append(imp)

            for child in node.children:
                walk(child)

        walk(root)
        return imports

    def _compute_structure_vector(self, ast: CodeAST, dim: int = 64) -> np.ndarray:
        """
        计算代码结构向量。
        基于 AST 节点类型分布的直方图。
        """
        # 统计节点类型分布
        node_types = {}

        def walk(node):
            node_types[node.type] = node_types.get(node.type, 0) + 1
            for child in node.children:
                walk(child)

        walk(ast.root)

        # 转换为固定维度向量
        vector = np.zeros(dim, dtype=np.float32)

        # 使用哈希将节点类型映射到维度
        for ntype, count in node_types.items():
            idx = hash(ntype) % dim
            vector[idx] += count

        # 归一化
        norm = np.linalg.norm(vector)
        if norm > 0:
            vector = vector / norm

        return vector

    def _parse_with_regex(self, code: str, language: str) -> CodeAST:
        """使用正则表达式 fallback 解析"""
        line_count = code.count("\n") + 1
        functions = []
        classes = []
        imports = []
        warnings = []

        warnings.append("Using regex fallback (tree-sitter not available)")

        lines = code.split("\n")

        if language == "python":
            # Python 函数定义
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith("def ") and stripped.endswith(":"):
                    name = stripped[4:].split("(")[0].strip()
                    functions.append(FunctionInfo(name=name, start_line=i, end_line=i))
                elif stripped.startswith("class ") and stripped.endswith(":"):
                    name = stripped[6:].split("(")[0].strip()
                    classes.append(ClassInfo(name=name, start_line=i, end_line=i))
                elif stripped.startswith("import ") or stripped.startswith("from "):
                    parts = stripped.split()
                    module = parts[1] if len(parts) > 1 else ""
                    imports.append(ImportInfo(module=module, line=i))

        elif language in ("javascript", "typescript"):
            for i, line in enumerate(lines):
                stripped = line.strip()
                if re.match(r"function\s+\w+\s*\(", stripped):
                    name = re.match(r"function\s+(\w+)", stripped).group(1)
                    functions.append(FunctionInfo(name=name, start_line=i, end_line=i))
                elif re.match(r"class\s+\w+", stripped):
                    name = re.match(r"class\s+(\w+)", stripped).group(1)
                    classes.append(ClassInfo(name=name, start_line=i, end_line=i))
                elif stripped.startswith("import "):
                    imports.append(ImportInfo(module="esm", line=i))
                elif "require(" in stripped:
                    imports.append(ImportInfo(module="cjs", line=i))

        elif language == "go":
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith("func "):
                    name_match = re.match(r"func\s+(\w+)", stripped)
                    if name_match:
                        functions.append(FunctionInfo(
                            name=name_match.group(1), start_line=i, end_line=i
                        ))
                elif stripped.startswith("type ") and "struct" in stripped:
                    name_match = re.match(r"type\s+(\w+)", stripped)
                    if name_match:
                        classes.append(ClassInfo(
                            name=name_match.group(1), start_line=i, end_line=i
                        ))
                elif stripped.startswith("import "):
                    imports.append(ImportInfo(module="go", line=i))

        # 构建最小 AST 节点
        root = ASTNode(
            type="source_file",
            start_byte=0,
            end_byte=len(code),
            start_point=(0, 0),
            end_point=(line_count - 1, len(lines[-1]) if lines else 0),
            text=code[:100],
        )

        result = CodeAST(
            language=language,
            root=root,
            functions=functions,
            classes=classes,
            imports=imports,
            line_count=line_count,
            warnings=warnings,
            has_errors=False,
        )

        # 简单结构向量
        result.structure_vector = self._compute_structure_vector(result)

        return result

    def parse(self, code: str, language: str) -> CodeAST:
        """
        解析代码为 AST。

        Args:
            code: 代码字符串
            language: 编程语言

        Returns:
            CodeAST 对象

        Raises:
            ASTError: 解析失败
        """
        if not code or not code.strip():
            raise ASTError(ERR_MOD_008, "Code is empty")

        if language not in SUPPORTED_LANGUAGES:
            raise ASTError(
                ERR_MOD_010,
                f"Unsupported language: {language}. "
                f"Supported: {', '.join(sorted(SUPPORTED_LANGUAGES))}"
            )

        # 截断至 5000 字符（保护性能）
        truncated = False
        if len(code) > 5000:
            code = code[:5000]
            truncated = True

        # 尝试 tree-sitter
        result = None
        if self._tree_sitter_available:
            result = self._parse_with_tree_sitter(code, language)

        # fallback 到正则
        if result is None:
            result = self._parse_with_regex(code, language)

        if truncated:
            result.warnings.append("Code truncated to 5000 characters")

        self._parse_count += 1
        logger.debug(f"Parsed {language} code: {result.line_count} lines, "
                     f"{len(result.functions)} functions, {len(result.classes)} classes")

        return result

    def parse_file(self, file_path: str) -> CodeAST:
        """
        从文件解析代码。

        Args:
            file_path: 文件路径

        Returns:
            CodeAST 对象
        """
        import os

        if not os.path.exists(file_path):
            raise ASTError(ERR_MOD_008, f"File not found: {file_path}")

        # 从扩展名推断语言
        ext = os.path.splitext(file_path)[1].lower()
        language = LANG_EXTENSIONS.get(ext)
        if not language:
            raise ASTError(
                ERR_MOD_010,
                f"Cannot determine language from extension: {ext}"
            )

        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            code = f.read()

        return self.parse(code, language)

    def detect_language(self, code: str) -> Optional[str]:
        """
        简单的语言检测。
        基于关键字和语法特征。
        """
        scores = {lang: 0 for lang in SUPPORTED_LANGUAGES}

        # Python 特征
        if re.search(r"def\s+\w+\s*\(", code):
            scores["python"] += 2
        if "import " in code and "from " in code:
            scores["python"] += 1
        if re.search(r"print\s*\(", code):
            scores["python"] += 1

        # JS/TS 特征
        if re.search(r"function\s+\w+\s*\(", code):
            scores["javascript"] += 2
            scores["typescript"] += 2
        if "const " in code or "let " in code or "var " in code:
            scores["javascript"] += 1
            scores["typescript"] += 1
        if "=>" in code:
            scores["javascript"] += 1
            scores["typescript"] += 1
        if ": string" in code or ": number" in code or ": boolean" in code:
            scores["typescript"] += 2

        # Go 特征
        if re.search(r"func\s+\w+\s*\(", code):
            scores["go"] += 2
        if "package " in code:
            scores["go"] += 2

        # Rust 特征
        if re.search(r"fn\s+\w+\s*\(", code):
            scores["rust"] += 2
        if "let mut" in code:
            scores["rust"] += 1

        # SQL 特征
        if re.search(r"SELECT\s+", code, re.IGNORECASE):
            scores["sql"] += 2
        if re.search(r"FROM\s+", code, re.IGNORECASE):
            scores["sql"] += 1

        # 返回得分最高的
        best_lang = max(scores, key=scores.get)
        if scores[best_lang] > 0:
            return best_lang
        return None

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "state": self._state,
            "tree_sitter_available": self._tree_sitter_available,
            "languages_loaded": sorted(list(self._languages_loaded)),
            "supported_languages": sorted(list(SUPPORTED_LANGUAGES)),
            "total_parsed": self._parse_count,
        }

    @property
    def state(self):
        return self._state
