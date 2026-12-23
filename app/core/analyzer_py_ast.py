import ast
import re
from typing import Dict, List, Optional, Set, Tuple

from .models import InputSchema, SchemaNode, NodeKind, TokenType, Constraint, SchemaSource, Lang
from .analyzer import PythonScanner

class PythonAstScanner:
    def __init__(self, code: str):
        self.code = code
        self.tree = ast.parse(code)
        self.scanner = PythonScanner(code)
        self.seen: Set[str] = set()
        self.read_aliases: Set[str] = {"input"}
        self.stdin_aliases: Set[str] = {"stdin"}
        self.sys_aliases: Set[str] = {"sys"}
        self.read_count = 0
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "sys":
                        self.sys_aliases.add(alias.asname or "sys")
            elif isinstance(node, ast.ImportFrom) and node.module == "sys":
                for alias in node.names:
                    if alias.name == "stdin":
                        self.stdin_aliases.add(alias.asname or alias.name)
                    elif alias.name == "input":
                        self.read_aliases.add(alias.asname or alias.name)

    def _tok_type(self, var: str) -> TokenType:
        return self.scanner._tok_type(var)

    def _constraint(self, var: str, tt: TokenType) -> Constraint:
        return self.scanner._constraint(var, tt)

    def _names(self, target) -> List[str]:
        if isinstance(target, ast.Name): return [target.id]
        if isinstance(target, (ast.Tuple, ast.List)):
            return [name for elt in target.elts for name in self._names(elt)]
        return []

    def _dotted_name(self, expr) -> str:
        if isinstance(expr, ast.Name): return expr.id
        if isinstance(expr, ast.Attribute):
            base = self._dotted_name(expr.value)
            return f"{base}.{expr.attr}" if base else expr.attr
        return ""

    def _is_read(self, expr) -> bool:
        if not isinstance(expr, ast.Call): return False
        fn = expr.func
        return ((isinstance(fn, ast.Name) and fn.id in self.read_aliases) or
                self._is_line_reader(fn))

    def _is_line_reader(self, expr) -> bool:
        name = self._dotted_name(expr)
        for alias in self.sys_aliases:
            if name in (f"{alias}.stdin.readline", f"{alias}.stdin.buffer.readline"):
                return True
        for alias in self.stdin_aliases:
            if name in (f"{alias}.readline", f"{alias}.buffer.readline"):
                return True
        return False

    def _strip_read(self, expr):
        while isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr in ("strip", "rstrip", "lstrip"):
            expr = expr.func.value
        return expr

    def _is_split_read(self, expr) -> bool:
        expr = self._strip_read(expr)
        return (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute)
                and expr.func.attr == "split" and self._is_read(self._strip_read(expr.func.value)))

    def _is_int_map(self, expr) -> bool:
        expr = self._strip_read(expr)
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "list" and expr.args:
            expr = expr.args[0]
        return (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "map"
                and len(expr.args) >= 2 and isinstance(expr.args[0], ast.Name) and expr.args[0].id == "int"
                and self._is_split_read(expr.args[1]))

    def _range_var(self, expr) -> str:
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "range" and expr.args:
            arg = expr.args[-1]
            if isinstance(arg, ast.Name): return arg.id
        return "n"

    def _add_nodes(self, container: SchemaNode, kind: str, vars_: List[str], count_var: str = ""):
        fresh = [v for v in vars_ if v and v not in self.seen]
        if not fresh: return
        self.read_count += len(fresh)

        if kind == "scalar" or kind == "float":
            tt = TokenType.FLOAT if kind == "float" else TokenType.INT
            for v in fresh:
                container.children.append(SchemaNode(
                    kind=NodeKind.SCALAR, name=v, tok_type=tt, constraint=self._constraint(v, tt)))
        elif kind == "string":
            for v in fresh:
                container.children.append(SchemaNode(
                    kind=NodeKind.STRING, name=v, tok_type=TokenType.STRING, constraint=self._constraint(v, TokenType.STRING)))
        elif kind == "line":
            if len(fresh) == 1:
                v = fresh[0]
                tt = self._tok_type(v)
                container.children.append(SchemaNode(
                    kind=NodeKind.SCALAR, name=v, tok_type=tt, constraint=self._constraint(v, tt)))
            else:
                line_node = SchemaNode(kind=NodeKind.LINE, name="line")
                for v in fresh:
                    tt = self._tok_type(v)
                    line_node.children.append(SchemaNode(
                        kind=NodeKind.SCALAR, name=v, tok_type=tt, constraint=self._constraint(v, tt)))
                container.children.append(line_node)
        elif kind == "array":
            v = fresh[0]
            tt = self._tok_type(v)
            container.children.append(SchemaNode(
                kind=NodeKind.ARRAY, name=v, tok_type=tt, constraint=self._constraint(v, tt), count_expr=count_var or "n"))
        elif kind == "matrix_direct":
            v = fresh[0]
            tt = self._tok_type(v)
            container.children.append(SchemaNode(
                kind=NodeKind.MATRIX, name=v, tok_type=tt, constraint=self._constraint(v, tt), count_expr="n", count_expr2="m"))
        elif kind == "rows_str_direct":
            v = fresh[0]
            tt = TokenType.STRING
            container.children.append(SchemaNode(
                kind=NodeKind.ARRAY_NL, name=v, tok_type=tt, constraint=self._constraint(v, tt), count_expr="n"))
        elif kind in ("line_str", "array_str"):
            v = fresh[0]
            tt = TokenType.STRING
            container.children.append(SchemaNode(
                kind=NodeKind.ARRAY, name=v, tok_type=tt, constraint=self._constraint(v, tt), count_expr=count_var or "n"))

        self.seen.update(fresh)

    def _assignment(self, node: ast.AST, container: SchemaNode):
        target = node.targets[0] if isinstance(node, ast.Assign) and node.targets else getattr(node, 'target', None)
        if not target: return
        value = node.value
        vars_ = self._names(target)
        if not vars_: return

        if len(vars_) == 1 and (self._is_line_reader(value)
                                or (isinstance(value, ast.Name) and value.id in self.read_aliases)):
            self.read_aliases.add(vars_[0])
            return

        if isinstance(value, ast.ListComp) and value.generators:
            count = self._range_var(value.generators[0].iter)
            elt = value.elt
            if self._is_int_map(elt) or (isinstance(elt, ast.ListComp) and self._is_int_map(elt.elt)):
                self._add_nodes(container, "matrix_direct", vars_, count); return
            if self._is_read(self._strip_read(elt)):
                self._add_nodes(container, "rows_str_direct", vars_, count); return

        if self._is_int_map(value):
            self._add_nodes(container, "line" if len(vars_) > 1 else "array", vars_); return

        if self._is_split_read(value):
            self._add_nodes(container, "line_str" if len(vars_) > 1 else "array_str", vars_); return

        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in ("int", "float") and value.args and self._is_read(self._strip_read(value.args[0])):
            self._add_nodes(container, "scalar" if value.func.id == "int" else "float", vars_); return

        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "list" and value.args and self._is_read(self._strip_read(value.args[0])):
            self._add_nodes(container, "string", vars_); return

        if self._is_read(self._strip_read(value)):
            self._add_nodes(container, "string", vars_)

    def _find_paired_size_var(self, container: SchemaNode, count_expr: str) -> Optional[str]:
        for c in container.children:
            if c.kind == NodeKind.LINE:
                for sc in c.children:
                    if sc.name == count_expr:
                        idx = c.children.index(sc)
                        if idx + 1 < len(c.children):
                            return c.children[idx+1].name
            elif c.kind == NodeKind.SCALAR and c.name == count_expr:
                idx = container.children.index(c)
                if idx + 1 < len(container.children):
                    nxt = container.children[idx+1]
                    if nxt.kind == NodeKind.SCALAR:
                        return nxt.name
        return None

    def _finalize_loop_children(self, sub: SchemaNode, container: SchemaNode, count_expr: str):
        kids = sub.children
        if not kids: return
        existing_names = {c.name for c in container.children if c.name}
        if len(kids) == 1:
            only = kids[0]
            if only.kind == NodeKind.SCALAR:
                name = only.name
                if name in existing_names:
                    name = f"{only.name}_{count_expr}"
                container.children.append(SchemaNode(
                    kind=NodeKind.ARRAY, name=name, tok_type=only.tok_type,
                    constraint=only.constraint, count_expr=count_expr))
                return
            if only.kind == NodeKind.STRING:
                con = only.constraint
                width_var = self._find_paired_size_var(container, count_expr)
                if width_var:
                    con = con.clone()
                    con.len_lo = width_var; con.len_hi = width_var
                container.children.append(SchemaNode(
                    kind=NodeKind.ARRAY_NL, name=only.name, tok_type=only.tok_type,
                    constraint=con, count_expr=count_expr))
                return
            if only.kind == NodeKind.ARRAY:
                container.children.append(SchemaNode(
                    kind=NodeKind.MATRIX, name=only.name, tok_type=only.tok_type,
                    constraint=only.constraint, count_expr=count_expr,
                    count_expr2=only.count_expr))
                return
            if only.kind == NodeKind.LINE and len(only.children) >= 2:
                rep = SchemaNode(kind=NodeKind.REPEAT, name="items", count_expr=count_expr)
                rep.children = [only]
                container.children.append(rep)
                return

        rep = SchemaNode(kind=NodeKind.REPEAT, name="items", count_expr=count_expr)
        rep.children = kids
        container.children.append(rep)

    def walk(self, statements, container: SchemaNode):
        for node in statements:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                self._assignment(node, container)
            elif isinstance(node, ast.For):
                count_expr = self._range_var(node.iter)
                sub = SchemaNode(kind=NodeKind.ROOT)
                self.walk(node.body, sub)
                self._finalize_loop_children(sub, container, count_expr)
            elif isinstance(node, ast.While):
                sub = SchemaNode(kind=NodeKind.ROOT)
                self.walk(node.body, sub)
                self._finalize_loop_children(sub, container, "n")
            elif isinstance(node, ast.If):
                self.walk(node.body, container)
            elif hasattr(node, 'body') and isinstance(node.body, list):
                self.walk(node.body, container)

    def _detect_t_wrapper(self, root: SchemaNode) -> int:
        if len(root.children) < 2: return 0
        first = root.children[0]
        if first.kind == NodeKind.SCALAR and first.name.upper() in ("T", "TC", "TESTS", "Q"):
            for idx, c in enumerate(root.children[1:], 1):
                if c.kind == NodeKind.REPEAT and c.count_expr == first.name:
                    return idx
        return 0

def analyze_python_ast(code: str) -> InputSchema:

    try:
        scanner = PythonAstScanner(code)
    except Exception as e:
        raise ValueError("Lỗi cú pháp Python") from e

    schema = InputSchema(source=SchemaSource.AUTO, lang=Lang.PYTHON)
    root = SchemaNode(kind=NodeKind.ROOT)

    functions = {node.name: node for node in scanner.tree.body if isinstance(node, ast.FunctionDef)}
    main_func = functions.get("main") or functions.get("solve")

    if main_func:
        scanner.walk(main_func.body, root)
    else:
        scanner.walk(scanner.tree.body, root)

    idx = scanner._detect_t_wrapper(root)
    if idx > 0:
        schema.has_T = True
        schema.T_var = root.children[0].name
        schema.T_range = (1, 10)
        rep = root.children[idx]
        root.children = rep.children

    if scanner.read_count == 0:
        raise ValueError("AST parser did not detect any reads")

    schema.root = root
    schema.issues = scanner.scanner.issues
    schema.warnings = scanner.scanner.warnings
    schema.confidence = 0.95
    return schema
