from __future__ import annotations
import re
from typing import Dict, List, Optional, Set, Tuple

from .models import (
    InputSchema, SchemaNode, NodeKind, TokenType, Constraint,
    Lang, SchemaSource,
)
from .cpp_types import CppTypes

try:
    import tree_sitter_cpp as _tscpp
    from tree_sitter import Language as _TsLanguage, Parser as _TsParser
    _CPP_LANGUAGE = _TsLanguage(_tscpp.language())
    _PARSER = _TsParser(_CPP_LANGUAGE)
    AST_AVAILABLE = True
except Exception:
    AST_AVAILABLE = False
    _PARSER = None


MAX_INLINE_DEPTH = 4
_COUNT_LIKE = ("n", "m", "k", "q", "t", "p", "r", "cnt", "sz")


def _bridge_scanner(code: str):
    from . import analyzer as _rx
    b = object.__new__(_rx.CppScanner)
    b.code = code
    b.lines = code.splitlines()
    b.vars = {}
    b.reads = []
    b.issues = []
    b.warnings = []
    b.confidence = 1.0
    return b


_LOOP_MACRO_NAMES = {"rep", "REP", "FOR", "FORN", "forn", "RFOR", "rfor",
                     "repeat", "REPEAT", "loop", "LOOP", "rep1", "rep0", "FORE"}


class AstScanner:


    def __init__(self, code: str):
        self.orig_code = code
        self.src = code.encode("utf-8", errors="replace")
        self.tree = _PARSER.parse(self.src)
        self.vars: Dict[str, str] = {}
        self.array_dims: Dict[str, int] = {}
        self.types = CppTypes(code)
        self.vec_size: Dict[str, str] = {}
        self._bridge = _bridge_scanner(code)
        self._bridge.vars = self.vars
        self._has_T = False
        self._t_var = ""
        self.read_count = 0

    def text(self, node) -> str:
        return self.src[node.start_byte:node.end_byte].decode("utf-8", errors="replace")

    def find_all(self, node, typ):
        if node.type == typ:
            yield node
        for c in node.children:
            yield from self.find_all(c, typ)

    def collect_declarations(self, root):
        for decl in self.find_all(root, "declaration"):
            self._process_declaration(decl)

    def _base_type_str(self, type_node) -> str:
        if type_node is None:
            return "int"
        t = type_node.type
        txt = self.text(type_node)
        if t == "template_type":
            name_node = type_node.child_by_field_name("name")
            base_name = self.text(name_node).strip() if name_node else txt.split("<")[0]
            targs = type_node.child_by_field_name("arguments")
            elem = "int"
            if targs is not None:
                for c in targs.children:
                    if c.type == "type_descriptor":
                        elem = self.text(c).strip()
                        break
            if base_name == "vector":
                return f"vector<{elem}>"
            return base_name
        if "char" in txt.split():
            return "char"
        if t == "type_identifier" and txt.strip() == "string":
            return "string"
        if "string" in txt.split():
            return "string"
        if "float" in txt or "double" in txt:
            return "float"
        return "int"

    def _register_declarator(self, node, base_type: str, type_text: str = ""):
        depth = 0
        n = node
        while n is not None:
            if n.type == "array_declarator":
                depth += 1
                n = n.child_by_field_name("declarator")
            elif n.type in ("init_declarator", "function_declarator",
                            "pointer_declarator", "reference_declarator"):
                if n.type == "init_declarator":
                    val = n.child_by_field_name("value")
                    nm = n.child_by_field_name("declarator")

                    if (val is not None and val.type == "argument_list" and val.named_children
                            and nm is not None and nm.type == "identifier"):
                        self.vec_size[self.text(nm)] = self.text(val.named_children[0]).strip()
                nxt = n.child_by_field_name("declarator")
                if nxt is None:
                    return
                n = nxt
            elif n.type == "identifier":
                name = self.text(n)
                self.vars[name] = base_type
                if depth:
                    self.array_dims[name] = max(self.array_dims.get(name, 0), depth)
                if type_text:
                    self.types.declare(name, type_text, depth)
                return
            else:
                return

    def _process_declaration(self, decl):
        type_node = decl.child_by_field_name("type")
        base_type = self._base_type_str(type_node)
        declarators = list(decl.children_by_field_name("declarator"))
        if not declarators:
            return
        type_text = self.text(type_node) if type_node is not None else ""
        for d in declarators:
            self._register_declarator(d, base_type, type_text)

    def _tok_type_for(self, var: str, subscript_count: int) -> TokenType:

        tt = self.types.tok_type(var, subscript_count)
        if tt is not None:
            return tt
        declared = self.vars.get(var, "")
        if declared.startswith("vector<") and declared.endswith(">"):
            elem = declared[len("vector<"):-1].strip()
            if "float" in elem or "double" in elem:
                return TokenType.FLOAT
            if elem == "char":
                return TokenType.CHAR
            if elem == "string":
                return TokenType.STRING
            return TokenType.INT
        if "float" in declared or "double" in declared:
            return TokenType.FLOAT
        if declared == "char":
            dims = self.array_dims.get(var, 0)
            return TokenType.STRING if (dims - subscript_count) >= 1 else TokenType.CHAR
        if declared == "string":
            return TokenType.STRING
        return TokenType.INT

    def _infer_constraint(self, var: str, tt: TokenType) -> Constraint:
        return self._bridge._infer_constraint(var, tt)

    def _operand_name_and_depth(self, node) -> Tuple[Optional[str], int]:
        n = node
        while n is not None and n.type == "parenthesized_expression":
            named = n.named_children
            if not named:
                return None, 0
            n = named[0]
        if n is not None and n.type == "binary_expression":
            left = n.child_by_field_name("left")
            if left is not None:
                n = left


        field_suffix = ""
        depth = 0
        while n is not None and n.type in ("field_expression", "subscript_expression"):
            if n.type == "field_expression":
                field_node = n.child_by_field_name("field")
                obj_node = n.child_by_field_name("argument")
                if field_node is None or obj_node is None or field_node.type != "field_identifier":
                    return None, 0
                field_suffix = "." + self.text(field_node) + field_suffix
                n = obj_node
            else:
                depth += 1
                n = n.child_by_field_name("argument")
        if n is not None and n.type == "identifier":
            return self.text(n) + field_suffix, depth
        return None, 0

    def _is_cin_chain(self, node) -> bool:
        n = node
        seen = 0
        while n is not None and n.type == "binary_expression" and seen < 64:
            left = n.child_by_field_name("left")
            if left is None:
                return False
            n = left
            seen += 1
        return n is not None and n.type == "identifier" and self.text(n) == "cin"

    def _flatten_cin_chain(self, node) -> List:
        operands = []
        n = node
        seen = 0
        while n is not None and n.type == "binary_expression" and seen < 64:
            right = n.child_by_field_name("right")
            if right is not None:
                operands.append(right)
            n = n.child_by_field_name("left")
            seen += 1
        operands.reverse()
        return operands

    def _emit_cin_chain(self, expr, container: SchemaNode):
        operands = self._flatten_cin_chain(expr)
        nodes = []
        for opnd in operands:
            name, depth = self._operand_name_and_depth(opnd)
            if name is None:
                continue
            self.read_count += 1
            tt = self._tok_type_for(name, depth)
            con = self._infer_constraint(name, tt)
            kind = NodeKind.STRING if tt == TokenType.STRING else NodeKind.SCALAR
            nodes.append(SchemaNode(kind=kind, name=name, tok_type=tt, constraint=con))
        _emit_read_group(nodes, container)

    def walk_block(self, block, container: SchemaNode, helpers: Dict[str, object],
                    inlining: frozenset, depth: int):
        if block is None:
            return
        stmts = block.named_children if block.type == "compound_statement" else [block]
        i = 0
        while i < len(stmts):
            stmt = stmts[i]
            macro_hit = self._match_loop_macro_stmt(stmt)
            if macro_hit is not None and i + 1 < len(stmts):
                idx_var, count_expr = macro_hit
                body_stmt = stmts[i + 1]
                sub = SchemaNode(kind=NodeKind.ROOT)
                self.walk_block(body_stmt, sub, helpers, inlining, depth + 1)
                self._finalize_loop_children(sub, container, count_expr or "n")
                i += 2
                continue
            self.walk_stmt(stmt, container, helpers, inlining, depth)
            i += 1

    def _match_loop_macro_stmt(self, stmt) -> Optional[Tuple[str, Optional[str]]]:


        if stmt.type != "expression_statement" or not stmt.named_children:
            return None
        call = stmt.named_children[0]
        if call.type != "call_expression":
            return None
        fname_node = call.child_by_field_name("function")
        if fname_node is None or fname_node.type != "identifier":
            return None
        fname = self.text(fname_node)
        if fname not in _LOOP_MACRO_NAMES:
            return None
        args_node = call.child_by_field_name("arguments")
        if args_node is None:
            return None
        args = args_node.named_children
        if not args or args[0].type != "identifier":
            return None
        idx_var = self.text(args[0])
        count_expr = None
        if len(args) >= 3:
            count_expr = self.text(args[2]).strip()
        elif len(args) == 2:
            count_expr = self.text(args[1]).strip()
        return idx_var, count_expr

    def walk_stmt(self, stmt, container: SchemaNode, helpers, inlining, depth):
        t = stmt.type
        if t == "declaration":
            self._process_declaration(stmt)
        elif t == "expression_statement":
            named = stmt.named_children
            if named:
                self._handle_expr(named[0], container, helpers, inlining, depth)
        elif t == "for_statement":
            self._handle_for(stmt, container, helpers, inlining, depth)
        elif t == "while_statement":
            self._handle_while(stmt, container, helpers, inlining, depth)
        elif t in ("if_statement",):
            cons = stmt.child_by_field_name("consequence")
            alt = stmt.child_by_field_name("alternative")
            condition = stmt.child_by_field_name("condition")
            cond_text = self.text(condition).strip() if condition is not None else "condition"
            true_schema = SchemaNode(kind=NodeKind.ROOT)
            false_schema = SchemaNode(kind=NodeKind.ROOT)
            if cons is not None:
                self.walk_block(cons, true_schema, helpers, inlining, depth)
            if alt is not None:
                inner = alt.named_children[0] if alt.type == "else_clause" and alt.named_children else alt
                self.walk_block(inner, false_schema, helpers, inlining, depth)

            true_nodes, false_nodes = true_schema.children, false_schema.children
            if not true_nodes and not false_nodes:
                return
            if self._schema_signature(true_nodes) == self._schema_signature(false_nodes):
                container.children.extend(true_nodes)
            else:
                branch = SchemaNode(kind=NodeKind.BRANCH, name="branch",
                                    branch_var=cond_text[:20], comment=f"if ({cond_text[:40]})")
                branch.branches = [
                    (f"if ({cond_text[:30]})", true_nodes),
                    ("else", false_nodes),
                ]
                container.children.append(branch)
        elif t == "compound_statement":
            self.walk_block(stmt, container, helpers, inlining, depth)
        elif t in ("for_range_loop",):

            body = stmt.child_by_field_name("body")
            right = stmt.child_by_field_name("right")
            if body is not None:
                count = None
                if right is not None and right.type == "identifier":
                    count = self.vec_size.get(self.text(right))
                sub = SchemaNode(kind=NodeKind.ROOT)
                self.walk_block(body, sub, helpers, inlining, depth + 1)
                self._finalize_loop_children(sub, container, count or "n")
        else:
            for c in stmt.named_children:
                self.walk_stmt(c, container, helpers, inlining, depth)

    @staticmethod
    def _schema_signature(nodes):
        return tuple((node.kind, node.name, node.tok_type, node.count_expr,
                      AstScanner._schema_signature(node.children)) for node in nodes)

    def _handle_expr(self, expr, container, helpers, inlining, depth):
        if expr.type == "call_expression":
            fname_node = expr.child_by_field_name("function")
            fname = None
            if fname_node is not None:
                if fname_node.type == "identifier":
                    fname = self.text(fname_node)
                elif fname_node.type == "qualified_identifier":
                    last = fname_node.named_children[-1] if fname_node.named_children else None
                    if last is not None and last.type == "identifier":
                        fname = self.text(last)
            if fname is not None:
                args = expr.child_by_field_name("arguments")
                if fname == "scanf" and args is not None:
                    self._emit_scanf(args, container)
                    return
                if fname == "getline" and args is not None:
                    self._emit_getline(args, container)
                    return
                no_args = args is None or args.named_child_count == 0
                if (no_args and fname in helpers and fname not in inlining
                        and len(inlining) < MAX_INLINE_DEPTH):
                    body = helpers[fname].child_by_field_name("body")
                    if body is not None:
                        self.walk_block(body, container, helpers, inlining | {fname}, depth)
            return
        if expr.type == "binary_expression" and self._is_cin_chain(expr):
            self._emit_cin_chain(expr, container)
            return
        if expr.type == "assignment_expression":
            return

    def _emit_getline(self, args_node, container: SchemaNode):





        named = args_node.named_children
        if len(named) < 2:
            return
        name, _ = self._operand_name_and_depth(named[1])
        if name is None:
            return
        self.read_count += 1
        con = self._infer_constraint(name, TokenType.STRING)
        container.children.append(SchemaNode(kind=NodeKind.STRING, name=name,
                                             tok_type=TokenType.STRING, constraint=con))

    def _emit_scanf(self, args_node, container: SchemaNode):



        named = args_node.named_children
        if len(named) < 2:
            return
        from .analyzer import _scanf_argument_types
        fmt = self.text(named[0]) if named[0].type in ("string_literal", "concatenated_string") else ""
        spec_types = _scanf_argument_types(fmt)
        nodes = []
        for i, arg in enumerate(named[1:]):
            if i < len(spec_types) and spec_types[i] is None:
                continue
            n = arg
            if n.type == "pointer_expression":
                inner = [c for c in n.named_children]
                if inner: n = inner[0]
            name, depth = self._operand_name_and_depth(n)
            if name is None:
                continue
            self.read_count += 1

            tt = spec_types[i] if i < len(spec_types) else self._tok_type_for(name, depth)
            con = self._infer_constraint(name, tt)
            kind = NodeKind.STRING if tt == TokenType.STRING else NodeKind.SCALAR
            nodes.append(SchemaNode(kind=kind, name=name, tok_type=tt, constraint=con))
        _emit_read_group(nodes, container)

    def _loop_count_from_condition(self, cond, idx_var: Optional[str]) -> Optional[str]:
        if cond is None or cond.type != "binary_expression":
            return None
        left = cond.child_by_field_name("left")
        right = cond.child_by_field_name("right")
        if left is None or right is None:
            return None
        between = self.src[left.end_byte:right.start_byte].decode("utf-8", "replace").strip()
        ltext = self.text(left).strip()
        rtext = self.text(right).strip()
        if idx_var and ltext == idx_var and between in ("<=", "<"):
            return rtext
        if idx_var and rtext == idx_var and between in (">=", ">"):
            return ltext
        return None

    def _for_index_var(self, init) -> Optional[str]:
        if init is None:
            return None
        if init.type == "declaration":
            for d in init.children_by_field_name("declarator"):
                n = d
                while n is not None and n.type == "init_declarator":
                    n = n.child_by_field_name("declarator")
                if n is not None and n.type == "identifier":
                    return self.text(n)
        elif init.type == "expression_statement" and init.named_children:
            e = init.named_children[0]
            if e.type == "assignment_expression":
                l = e.child_by_field_name("left")
                if l is not None and l.type == "identifier":
                    return self.text(l)
        return None

    def _handle_for(self, stmt, container, helpers, inlining, depth):
        init = stmt.child_by_field_name("initializer")
        cond = stmt.child_by_field_name("condition")
        body = stmt.child_by_field_name("body")
        idx_var = self._for_index_var(init)
        count_expr = self._loop_count_from_condition(cond, idx_var) if cond is not None else None
        if body is None:
            return
        if count_expr is None:
            count_expr = "n"

        sub = SchemaNode(kind=NodeKind.ROOT)
        self.walk_block(body, sub, helpers, inlining, depth + 1)
        self._finalize_loop_children(sub, container, count_expr)

    def _match_decrement_pattern(self, cond_expr) -> Optional[str]:

        n = cond_expr
        if n.type == "binary_expression":
            left = n.child_by_field_name("left")
            if left is not None:
                n = left
        if n.type == "update_expression":
            ident = None
            for c in n.children:
                if c.type == "identifier":
                    ident = c
            if ident is not None:
                return self.text(ident)
        return None

    def _handle_while(self, stmt, container, helpers, inlining, depth):
        cond_clause = stmt.child_by_field_name("condition")
        body = stmt.child_by_field_name("body")
        if cond_clause is None or body is None:
            return
        inner = cond_clause.named_children[0] if cond_clause.named_children else None
        if inner is None:
            return

        cnt_var = self._match_decrement_pattern(inner)
        if cnt_var:
            is_top_level_T = (
                depth == 0 and not self._has_T and len(container.children) == 1
                and container.children[-1].kind == NodeKind.SCALAR
                and container.children[-1].name == cnt_var
                                                                           
                                                                          
                and cnt_var.lower() in {"t", "tc", "test", "tests", "testcase", "testcases", "cases"}
            )
            if is_top_level_T:
                container.children.pop()
                self._has_T = True
                self._t_var = cnt_var
                self.walk_block(body, container, helpers, inlining, depth)
            else:
                sub = SchemaNode(kind=NodeKind.ROOT)
                self.walk_block(body, sub, helpers, inlining, depth + 1)
                self._finalize_loop_children(sub, container, cnt_var)
            return

        cin_part = None
        sentinel_val = None
        if self._is_cin_chain(inner):
            cin_part = inner
        elif inner.type == "binary_expression":
            l = inner.child_by_field_name("left")
            r = inner.child_by_field_name("right")
            if l is not None and self._is_cin_chain(l):
                cin_part = l
                if r is not None and r.type == "binary_expression":
                    rr = r.child_by_field_name("right")
                    if rr is not None and rr.type == "string_literal":
                        sentinel_val = self.text(rr).strip('"').strip("'")
        if cin_part is not None:
            operands = self._flatten_cin_chain(cin_part)
            head_children: List[SchemaNode] = []
            if operands:
                name, sd = self._operand_name_and_depth(operands[0])
                if name:
                    self.read_count += 1
                    tt = self._tok_type_for(name, sd)
                    con = self._infer_constraint(name, tt)
                    kind = NodeKind.STRING if tt == TokenType.STRING else NodeKind.SCALAR
                    head_children.append(SchemaNode(kind=kind, name=name, tok_type=tt, constraint=con))
            sub = SchemaNode(kind=NodeKind.ROOT)
            sub.children.extend(head_children)
            self.walk_block(body, sub, helpers, inlining, depth + 1)
            rep = SchemaNode(kind=NodeKind.REPEAT, name="items", count_expr="5")
            rep.children = sub.children
            rep.comment = (f"đọc tới khi gặp '{sentinel_val}' - kiểm tra lại thủ công"
                           if sentinel_val else
                           "đọc tới hết input (EOF) - kiểm tra lại thủ công")
            container.children.append(rep)
            self._sentinel_warning = rep.comment

    def _find_paired_size_var(self, container: SchemaNode, count_var: str) -> Optional[str]:






        for child in container.children:
            if child.kind == NodeKind.LINE:
                nums = [c.name for c in child.children
                        if c.kind == NodeKind.SCALAR and c.tok_type == TokenType.INT]
                if count_var in nums and len(nums) == 2:
                    other = [nm for nm in nums if nm != count_var]
                    if other:
                        return other[0]
        return None

    def _finalize_loop_children(self, sub: SchemaNode, container: SchemaNode, count_expr: str):
        kids = sub.children
        if not kids:
            return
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


def _emit_read_group(nodes: List[SchemaNode], container: SchemaNode):



    if not nodes:
        return
    if len(nodes) == 1:
        container.children.append(nodes[0])
        return
    numeric = any(n.tok_type in (TokenType.INT, TokenType.FLOAT) for n in nodes)
    if all(n.kind == NodeKind.SCALAR for n in nodes) or numeric:
        for n in nodes:
            n.kind = NodeKind.SCALAR
        container.children.append(SchemaNode(kind=NodeKind.LINE, name="line", children=nodes))
    else:
        container.children.extend(nodes)


def _find_no_arg_functions(scanner: AstScanner) -> Dict[str, object]:
    helpers = {}
    for fn in scanner.find_all(scanner.tree.root_node, "function_definition"):
        decl = fn.child_by_field_name("declarator")
        while decl is not None and decl.type in ("pointer_declarator", "reference_declarator"):
            decl = decl.child_by_field_name("declarator")
        if decl is None or decl.type != "function_declarator":
            continue
        name_node = decl.child_by_field_name("declarator")
        if name_node is None or name_node.type != "identifier":
            continue
        name = scanner.text(name_node)
        if name == "main":
            continue
        params = decl.child_by_field_name("parameters")
        if params is not None and params.named_child_count > 0:
            continue
        if fn.child_by_field_name("body") is not None:
            helpers[name] = fn
    return helpers


def _find_main(scanner: AstScanner):
    for fn in scanner.find_all(scanner.tree.root_node, "function_definition"):
        decl = fn.child_by_field_name("declarator")
        while decl is not None and decl.type in ("pointer_declarator", "reference_declarator"):
            decl = decl.child_by_field_name("declarator")
        if decl is None or decl.type != "function_declarator":
            continue
        name_node = decl.child_by_field_name("declarator")
        if name_node is not None and name_node.type == "identifier" and scanner.text(name_node) == "main":
            return fn
    return None


def analyze_code_ast(code: str) -> InputSchema:

    if not AST_AVAILABLE:
        raise RuntimeError("tree_sitter chưa được cài")

    scanner = AstScanner(code)
    scanner.collect_declarations(scanner.tree.root_node)

    main_fn = _find_main(scanner)
    if main_fn is None:
        raise ValueError("Không tìm thấy hàm main()")
    main_body = main_fn.child_by_field_name("body")
    if main_body is None:
        raise ValueError("main() không có thân hàm")

    helpers = _find_no_arg_functions(scanner)

    root = SchemaNode(kind=NodeKind.ROOT)
    scanner._sentinel_warning = None
    scanner.walk_block(main_body, root, helpers, frozenset(), depth=0)

    error_scopes = [main_body] + [helpers[n].child_by_field_name("body") for n in helpers]
    for scope in error_scopes:
        if scope is not None and any(scanner.find_all(scope, "ERROR")):
            raise ValueError(
                "AST phát hiện cú pháp C++ không phân tích được trong main() "
                "hoặc hàm nhập liệu phụ trợ.")

    b = scanner._bridge
    schema = InputSchema(source=SchemaSource.AUTO, lang=Lang.CPP)
    schema.file_in, schema.file_out = _detect_file_io_ast(scanner)

    schema.has_T = scanner._has_T
    schema.T_var = scanner._t_var or "T"
    if schema.has_T:
        schema.T_range = (1, 10)

    from .analyzer import GRAPH_HINT, TREE_HINT
    warnings: List[str] = []
    if scanner.read_count == 0:
        warnings.append("AST chưa nhận diện được lệnh nhập dữ liệu trong main()")
    if GRAPH_HINT.search(code): warnings.append("Phát hiện đồ thị - kiểm tra schema Graph")
    if TREE_HINT.search(code):  warnings.append("Phát hiện cây - kiểm tra schema Tree")
    if getattr(scanner, "_sentinel_warning", None):
        warnings.append(
            "Phát hiện vòng lặp đọc tới khi gặp giá trị đặc biệt/hết input "
            f"({scanner._sentinel_warning}) - hệ thống chỉ xấp xỉ được, "
            "hãy kiểm tra và chỉnh lại số lần lặp/điều kiện dừng cho đúng.")
    if schema.file_in:
        warnings.append(f"Phát hiện freopen(\"{schema.file_in}\") - hãy comment trước khi sinh test")

    schema.root = root
    schema.warnings = warnings
    schema.issues = []
    b._fill_custom_charsets(root)
    from .analyzer import clamp_count_vars
    clamp_count_vars(root)

    schema.confidence = (0.2 if scanner.read_count == 0 else
                         0.95 if not warnings else max(0.5, 0.95 - 0.1 * len(warnings)))
    return schema


def _detect_file_io_ast(scanner: AstScanner) -> Tuple[Optional[str], Optional[str]]:

    file_in = file_out = None
    for call in scanner.find_all(scanner.tree.root_node, "call_expression"):
        fn = call.child_by_field_name("function")
        if fn is None or fn.type != "identifier" or scanner.text(fn) != "freopen":
            continue
        args = call.child_by_field_name("arguments")
        values = args.named_children if args is not None else []
        if len(values) < 3 or values[0].type != "string_literal":
            continue
        filename = scanner.text(values[0]).strip('"')
        stream = scanner.text(values[2]).strip()
        if stream == "stdin":
            file_in = filename
        elif stream == "stdout":
            file_out = filename
    return file_in, file_out
