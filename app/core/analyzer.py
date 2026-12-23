
from __future__ import annotations
import re
import ast
from typing import Dict, List, Optional, Tuple, Set
from .models import (
    InputSchema, SchemaNode, NodeKind, TokenType, Constraint,
    SubtaskConfig, Lang, SchemaSource
)
from .cpp_types import CppTypes, operand_key


def _okey(raw: str) -> str:

    return operand_key(raw)[0]


CIN_CHAIN  = re.compile(r'cin\s*>>((?:\s*>>\s*[\w\[\]\.]+)+)', re.MULTILINE)
CIN_SINGLE = re.compile(r'cin\s*>>\s*([\w\[\]\.]+)', re.MULTILINE)

SCANF      = re.compile(r'scanf\s*\(\s*"([^"]+)"\s*,([^)]+)\)', re.MULTILINE)

SCANF_SPEC = re.compile(
    r'%(?:%|[-+ 0#]*(\*)?\d*(?:\.\d+)?(hh|h|ll|l|L|q|j|z|t)?([diouxXeEfFgGaAcspn]))'
)


def _scanf_spec_type(mod: str, conv: str) -> Optional[TokenType]:


    if conv in ('e', 'E', 'f', 'F', 'g', 'G', 'a', 'A'):
        return TokenType.FLOAT
    if conv in ('d', 'i', 'o', 'u', 'x', 'X'):
        return TokenType.INT
    if conv == 'p':
        return TokenType.INT
    if conv == 'c':
        return TokenType.CHAR
    if conv == 's':
        return TokenType.STRING
    return None


def _scanf_argument_types(fmt: str) -> List[Optional[TokenType]]:

    types = []
    for suppressed, modifier, conversion in SCANF_SPEC.findall(fmt):
        if suppressed or conversion is None:                               
            continue
        types.append(_scanf_spec_type(modifier, conversion))
    return types

GETLINE    = re.compile(r'getline\s*\(\s*\w+\s*,\s*(\w+)\s*\)', re.MULTILINE)

FREOPEN    = re.compile(r'freopen\s*\(\s*"([^"]+)"', re.MULTILINE)

_CPP_COMMENT_OR_STRING = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\r\n]*|/\*[\s\S]*?\*/'
)


def _strip_cpp_comments(code: str) -> str:

    def replace(match):
        token = match.group(0)
        if token.startswith(("//", "/*")):
            return re.sub(r"[^\r\n]", " ", token)
        return token
    return _CPP_COMMENT_OR_STRING.sub(replace, code)

FOR_LOOP   = re.compile(
    r'for\s*\(\s*(?:\w+\s+)*?(\w+)\s*=\s*([\w\d]+)\s*;\s*\1\s*([<>!]=?)\s*([\w\d]+)\s*;',
    re.MULTILINE)

RANGE_FOR  = re.compile(
    r'\bfor\s*\(\s*(?:const\s+)?[\w:<>, ]+?[&*\s]\s*(\w+)\s*:\s*(\w+)\s*\)', re.MULTILINE)

MACRO_LOOP = re.compile(
    r'\b(?:rep|REP|FOR|For|rof|ROF|ford|FORD)\s*\(\s*(\w+)\s*,\s*([\w\d]+)\s*,\s*([\w\d]+)\s*\)',
    re.MULTILINE)

INT_DECL   = re.compile(
    r'\b(?:int|long long|long|short|unsigned(?:\s+\w+)*|__int64|'
    r'll|LL|lld|i64|I64|int64_t|uint64_t|uint32_t|int32_t|size_t)\b\s+([\w,\s\[\]]+?);')
FLOAT_DECL = re.compile(r'\b(?:float|double|long double)\b\s+([\w,\s\[\]]+?);')
CHAR_DECL  = re.compile(r'\bchar\b\s+([\w,\s\[\]]+?);')
STR_DECL   = re.compile(r'\bstring\b\s+([\w,\s\[\]]+?);')

READ_OPERAND_RE = r'>>\s*\(?\s*([\w\[\]\.]+)(?:\s*[+\-]\s*\d+)?\s*\)?'

_OPERAND_FRAG = r'\(?\s*[\w\[\]\.]+(?:\s*[+\-]\s*\d+)?\s*\)?'
CIN_CHAIN_BODY = rf'(?:>>\s*{_OPERAND_FRAG}\s*)+'

PY_INPUT   = re.compile(r'(\w+)\s*=\s*int\s*\(\s*input\s*\(\)', re.MULTILINE)
PY_MAP     = re.compile(r'(\w+)\s*=\s*(?:list\s*\()?map\s*\(\s*int\s*,\s*input\s*\(\s*\)\.split\s*\(\s*\)\s*\)', re.MULTILINE)
PY_COMP    = re.compile(r'(\w+)\s*=\s*\[\s*int\s*\([^)]*\)\s*for\s+\w+\s+in\s+input\s*\(\)\.split\s*\(\s*\)\s*\]', re.MULTILINE)
PY_SPLIT   = re.compile(r'(\w+)\s*,\s*([\w,\s]+)=\s*(?:map|int)', re.MULTILINE)

WHILE_CIN   = re.compile(r'while\s*\(\s*cin\s*(' + CIN_CHAIN_BODY + r')\)', re.MULTILINE)
PUSH_BACK   = re.compile(r'(\w+)\s*\.\s*push_back\s*\(\s*(\w+)\s*\)', re.MULTILINE)
VEC_DECL    = re.compile(r'vector\s*<\s*(\w+)\s*>\s*([\w,\s]+?)\s*[;=\(]', re.MULTILINE)
DEQUE_DECL  = re.compile(r'(?:deque|list|set|multiset)\s*<\s*\w+\s*>\s*([\w,\s]+?)\s*[;=\(]', re.MULTILINE)

GRAPH_HINT  = re.compile(r'\b(graph|adj|edge|neighbor|addEdge|add_edge)\b', re.IGNORECASE)
TREE_HINT   = re.compile(r'\b(tree|parent|child|root|lca|euler)\b', re.IGNORECASE)
QUERY_HINT  = re.compile(r'\b(query|queries|Q|q)\b')
MATRIX_HINT = re.compile(r'\b(matrix|grid|a\[i\]\[j\]|grid\[i\]\[j\])\b', re.IGNORECASE)
SORTED_HINT = re.compile(r'\bsort\s*\(', re.IGNORECASE)


def _find_block_end_line(code: str, while_start_pos: int) -> int:


    open_pos = code.find('{', while_start_pos)
    if open_pos < 0:
        semi = code.find(';', while_start_pos)
        return code[:semi+1].count('\n') if semi >= 0 else code.count('\n')
    depth = 0
    for i in range(open_pos, len(code)):
        if code[i] == '{':   depth += 1
        elif code[i] == '}':
            depth -= 1
            if depth == 0:
                return code[:i+1].count('\n')
    return code.count('\n')


def _find_stmt_end_line(code: str, pos: int) -> int:





    n = len(code)
    i = pos
    while i < n and code[i] in ' \t\r\n':
        i += 1
    if i >= n:
        return code.count('\n')
    if code[i] == '{':
        depth = 0
        for j in range(i, n):
            if code[j] == '{': depth += 1
            elif code[j] == '}':
                depth -= 1
                if depth == 0:
                    return code[:j+1].count('\n')
        return code.count('\n')
    m = re.match(r'(for|while|if)\s*\(', code[i:])
    if m:
        paren_start = i + m.end() - 1
        depth = 0
        j = paren_start
        while j < n:
            if code[j] == '(': depth += 1
            elif code[j] == ')':
                depth -= 1
                if depth == 0:
                    j += 1
                    break
            j += 1
        return _find_stmt_end_line(code, j)
    depth = 0
    j = i
    while j < n:
        c = code[j]
        if c in '([':  depth += 1
        elif c in ')]': depth -= 1
        elif c == ';' and depth <= 0:
            return code[:j+1].count('\n')
        j += 1
    return code.count('\n')


def _for_loop_body_end_line(code: str, m: "re.Match") -> int:



    paren_start = code.find('(', m.start())
    depth = 0
    j = paren_start
    n = len(code)
    while j < n:
        if code[j] == '(': depth += 1
        elif code[j] == ')':
            depth -= 1
            if depth == 0:
                j += 1
                break
        j += 1
    return _find_stmt_end_line(code, j)


def _inline_helper_functions(code: str) -> str:















    FUNC_DEF = re.compile(
        r'\b(?:void|bool|int|long long|ll|string|double|char)\s+(\w+)\s*\(\s*\)\s*\{',
        re.MULTILINE)
    funcs: Dict[str, str] = {}
    spans: List[Tuple[int, int]] = []
    for m in FUNC_DEF.finditer(code):
        name = m.group(1)
        if name == "main" or name in funcs:
            continue
        brace_start = m.end() - 1
        depth = 0; i = brace_start; n = len(code)
        while i < n:
            if code[i] == '{': depth += 1
            elif code[i] == '}':
                depth -= 1
                if depth == 0: break
            i += 1
        if depth != 0:
            continue
        funcs[name] = code[brace_start + 1:i]
        spans.append((m.start(), i + 1))

    if not funcs:
        return code
    if not re.search(r'\bmain\s*\([^)]*\)\s*\{', code):
        return code

    spans.sort()
    parts = []; cur = 0
    for s, e in spans:
        parts.append(code[cur:s])
        parts.append("\n" * code.count("\n", s, e))
        cur = e
    parts.append(code[cur:])
    code2 = "".join(parts)

    main_m = re.search(r'\bmain\s*\([^)]*\)\s*\{', code2)
    if not main_m:
        return code
    depth = 0; i = main_m.end() - 1; n = len(code2)
    while i < n:
        if code2[i] == '{': depth += 1
        elif code2[i] == '}':
            depth -= 1
            if depth == 0: break
        i += 1
    if depth != 0:
        return code
    main_body = code2[main_m.end():i]

    for _ in range(3):
        did_any = False
        for name, body in funcs.items():
            call_pat = re.compile(rf'\b{re.escape(name)}\s*\(\s*\)\s*;')
            if call_pat.search(main_body):
                main_body = call_pat.sub(lambda mm, b=body: "{\n" + b + "\n}", main_body)
                did_any = True
        if not did_any:
            break

    return code2[:main_m.end()] + main_body + code2[i:]


class CppScanner:


    def __init__(self, code: str):
        self.code    = _inline_helper_functions(code)
        self.types   = CppTypes(self.code)
        self.lines   = self.code.splitlines()
        self.vars: Dict[str, str] = {}
        self.reads:  List[str]    = []
        self.issues: List[str]    = []
        self.warnings: List[str]  = []
        self.confidence = 1.0

    def scan(self) -> InputSchema:
        self._detect_file_io()
        self._detect_declarations()
        self._detect_reads()
        return self._build_schema()

    def _detect_file_io(self):
        self._file_in = self._file_out = None
        code = _strip_cpp_comments(self.code)
        calls = re.finditer(
            r'\bfreopen\s*\(\s*"((?:\\.|[^"\\])*)"\s*,\s*'
            r'"((?:\\.|[^"\\])*)"\s*,\s*(stdin|stdout)\b', code)
        for m in calls:
            name, mode, stream = m.groups()
            is_input = stream == "stdin" or (stream not in ("stdin", "stdout") and mode.startswith("r"))
            if is_input:
                self._file_in = name
            else:
                self._file_out = name
        if self._file_in:
            self.warnings.append(f"Phát hiện freopen(\"{self._file_in}\") - hãy comment trước khi sinh test")

    def _detect_declarations(self):
        self.array_dims: Dict[str, int] = {}

        def _register(raw_token: str, base_type: str):
            tok = raw_token.strip().rstrip(';')
            if not tok: return
            depth = tok.count('[')
            name = tok.split('[')[0].strip()
            if name and re.match(r'^\w+$', name):
                self.vars[name] = base_type
                if depth: self.array_dims[name] = max(self.array_dims.get(name, 0), depth)

        for m in INT_DECL.finditer(self.code):
            for v in re.split(r'[,\s]+', m.group(1)):
                _register(v, "int")
        for m in FLOAT_DECL.finditer(self.code):
            for v in re.split(r'[,\s]+', m.group(1)):
                _register(v, "float")
        for m in CHAR_DECL.finditer(self.code):
            for v in re.split(r'[,\s]+', m.group(1)):
                _register(v, "char")
        for m in STR_DECL.finditer(self.code):
            for v in re.split(r'[,\s]+', m.group(1)):
                _register(v, "string")
        for m in VEC_DECL.finditer(self.code):
            elem_type = m.group(1).strip()
            for v in re.split(r'[,\s]+', m.group(2)):
                v = v.strip()
                if v and re.match(r'^\w+$', v):
                    self.vars[v] = f"vector<{elem_type}>"
        self._push_back: Dict[str, str] = {}
        for m in PUSH_BACK.finditer(self.code):
            container, elem = m.group(1), m.group(2)
            self._push_back[container] = elem

    def _detect_reads(self):

        events: List[Tuple[int, str, str]] = []
        added: set = set()
        self._read_subscript: Dict[Tuple[int, str], int] = {}

        for m in re.finditer(r'cin\s*(' + CIN_CHAIN_BODY + r')[;{]?', self.code):
            ln = self.code[:m.start()].count('\n')
            for var_m in re.finditer(READ_OPERAND_RE, m.group(1)):
                raw = var_m.group(1).strip()
                var = _okey(raw)
                if (ln, var) not in added:
                    added.add((ln, var))
                    events.append((ln, "read", var))
                    self._read_subscript[(ln, var)] = raw.count('[')

        for m in SCANF.finditer(self.code):
            ln = self.code[:m.start()].count('\n')
            fmt = m.group(1)
            args = [_okey(a) for a in m.group(2).split(',')]
            spec_types = _scanf_argument_types(fmt)
            for i, tt in enumerate(spec_types):
                if tt is None:                                                    
                    continue
                if i < len(args) and (ln, args[i]) not in added:
                    if tt == TokenType.FLOAT:   t = "read_float"
                    elif tt == TokenType.STRING: t = "read_str"
                    elif tt == TokenType.CHAR:   t = "read_char"
                    else:                        t = "read"
                    added.add((ln, args[i]))
                    events.append((ln, t, args[i]))

        for m in GETLINE.finditer(self.code):
            ln = self.code[:m.start()].count('\n')
            var = m.group(1).strip()
            if (ln, var) not in added:
                added.add((ln, var))
                events.append((ln, "getline", var))

        events.sort(key=lambda x: x[0])
        self.reads = events

        has_t, t_var = self._detect_T_wrapper()
        self._schema_has_t = has_t
        self._schema_t_var = t_var

        self._query_loop_vars: set = set()
        read_vars = {var for _, _, var in events}
        for m in re.finditer(r'\bwhile\s*\(\s*(\w+)\s*--\s*\)', self.code):
            var = m.group(1)
            if var == getattr(self, '_schema_t_var', ''): continue
            if var in read_vars or var.lower() in ("n","m","k","q","t","p","r","cnt","sz"):
                self._query_loop_vars.add(var)
        for m in re.finditer(r'\bfor\s*\([^;]*;\s*(\w+)\s*--', self.code):
            var = m.group(1)
            if var == getattr(self, '_schema_t_var', ''): continue
            if var in read_vars or var.lower() in ("n","m","k","q","t","p","r","cnt","sz"):
                self._query_loop_vars.add(var)

        self._query_body_vars: set = set()
        for qvar in self._query_loop_vars:
            for m in re.finditer(rf'\bwhile\s*\(\s*{re.escape(qvar)}\s*--', self.code):
                end_ln   = _find_block_end_line(self.code, m.start())
                start_ln = self.code[:m.start()].count('\n')
                body     = "\n".join(self.code.splitlines()[start_ln:end_ln])
                while_col = body.index('while') if 'while' in body else 0
                for vm in re.finditer(r'cin\s*(' + CIN_CHAIN_BODY + r')', body):
                    bln = body[:vm.start()].count('\n')
                    if bln > 0 or vm.start() > while_col + 10:
                        for vv in re.findall(READ_OPERAND_RE, vm.group(1)):
                            self._query_body_vars.add(_okey(vv))

        self._while_cin_vars: List[Tuple[int, List[str]]] = []

        for m in WHILE_CIN.finditer(self.code):
            ln = self.code[:m.start()].count('\n')
            vars_in_cond = [_okey(v) for v in re.findall(READ_OPERAND_RE, m.group(1))]
            if vars_in_cond:
                self._while_cin_vars.append((ln, vars_in_cond))

    def _subscript_at(self, ln: int, var: str) -> int:
        return getattr(self, "_read_subscript", {}).get((ln, var), 0)

    def _build_schema(self) -> InputSchema:
        schema = InputSchema(source=SchemaSource.AUTO, lang=Lang.CPP)
        schema.file_in  = getattr(self, "_file_in",  None)
        schema.file_out = getattr(self, "_file_out", None)
        schema.issues   = self.issues
        schema.warnings = self.warnings

        if not self.reads:
            schema.confidence = 0.2
            schema.warnings.append("Không đọc được biến nào - kiểm tra lại code")
            return schema

        has_t, t_var = getattr(self, '_schema_has_t', False), getattr(self, '_schema_t_var', '')
        schema.has_T  = has_t
        schema.T_var  = t_var
        if has_t: schema.T_range = (1, 10)

        root = SchemaNode(kind=NodeKind.ROOT)
        self._build_nodes(root, has_t, t_var)

        branch_nodes = self._detect_branches(root)
        if branch_nodes:
            for bn in branch_nodes:
                root.children.append(bn)

        if GRAPH_HINT.search(self.code): schema.warnings.append("Phát hiện đồ thị - kiểm tra schema Graph")
        if TREE_HINT.search(self.code):  schema.warnings.append("Phát hiện cây - kiểm tra schema Tree")

        schema.root = root
        self._fill_custom_charsets(root)
        clamp_count_vars(root)
        schema.confidence = self._compute_confidence()
        return schema


    def _detect_branches(self, root: SchemaNode) -> List[SchemaNode]:

        results = []

        already_added = {c.name for c in root.children if c.name}

        branch_pat = re.compile(
            r'\bif\s*\(([^)]+)\)\s*(?:\{([^}]*)\}|([^;{]+;))\s*(?:else\s*(?:\{([^}]*)\}|([^;{]+;)))?',
            re.DOTALL
        )

        for m in branch_pat.finditer(self.code):
            cond = m.group(1).strip()
            if_body = m.group(2) or m.group(3) or ""
            else_body = m.group(4) or m.group(5) or ""

            if_reads   = self._reads_from_body(if_body)
            else_reads = self._reads_from_body(else_body)

            if not if_reads and not else_reads: continue
            if_names  = [v for _,v in if_reads]
            else_names = [v for _,v in else_reads]

            if set(if_names) == set(else_names) and if_names: continue
            if not if_names and not else_names: continue

            branch_node = SchemaNode(kind=NodeKind.BRANCH, name="branch", branch_var=cond[:20])
            branch_node.comment = f"if ({cond[:40]})"
            branch_node.branches = [
                (f"if ({cond[:30]})", self._reads_to_nodes(if_reads)),
                ("else",              self._reads_to_nodes(else_reads)),
            ]
            results.append(branch_node)

            all_branch_vars = set(if_names + else_names)
            root.children = [
                c for c in root.children
                if not (c.kind == NodeKind.SCALAR and c.name in all_branch_vars)
                and not (c.kind == NodeKind.LINE and
                         any(ch.name in all_branch_vars for ch in c.children))
            ]

        return results

    def _reads_from_body(self, body: str) -> List[Tuple[str, str]]:

        reads = []
        for m in re.finditer(r'cin\s*(' + CIN_CHAIN_BODY + r')', body):
            for var_m in re.finditer(READ_OPERAND_RE, m.group(1)):
                var = _okey(var_m.group(1))
                reads.append(("read", var))
        for m in re.finditer(r'scanf\s*\([^)]+\)', body):
            args_m = re.search(r'"[^"]*"\s*,\s*(.+)$', m.group(0))
            if args_m:
                for a in args_m.group(1).split(','):
                    v = _okey(a)
                    if re.match(r'^\w+(?:\.\w+)*$', v): reads.append(("read", v))
        return reads

    def _reads_to_nodes(self, reads: List[Tuple[str,str]]) -> List[SchemaNode]:

        if not reads: return []
        if len(reads) == 1:
            _, v = reads[0]
            return [SchemaNode(kind=NodeKind.SCALAR, name=v,
                               tok_type=TokenType.INT,
                               constraint=self._infer_constraint(v, TokenType.INT))]
        line = SchemaNode(kind=NodeKind.LINE, name="branch_line")
        for _, v in reads:
            line.children.append(SchemaNode(
                kind=NodeKind.SCALAR, name=v, tok_type=TokenType.INT,
                constraint=self._infer_constraint(v, TokenType.INT)))
        return [line]

    def _detect_T_wrapper(self) -> Tuple[bool, str]:

        if not self.reads: return False, "T"
        first = self.reads[0]
        var = first[2] if len(first) > 2 else ""

        if var.upper() in ("T","TC","TESTCASES","NUMCASES","Q"):
            loop_pat = re.compile(rf'\b(?:for|while).*{re.escape(var)}\b', re.IGNORECASE)
            if loop_pat.search(self.code):
                self._t_var_detected = var
                return True, var
        self._t_var_detected = ""
        return False, "T"

    def _build_nodes(self, root: SchemaNode, has_t: bool, t_var: str):

        reads = list(self.reads)
        if has_t and reads: reads = reads[1:]

        while_cin_vars = {v for _, vars_in_cond in getattr(self, '_while_cin_vars', [])
                          for v in vars_in_cond}
        skip_vars = while_cin_vars | getattr(self, '_query_body_vars', set())
        reads = [(ln, typ, var) for ln, typ, var in reads if var not in skip_vars]

        from collections import OrderedDict
        line_groups: OrderedDict = OrderedDict()
        for ln, typ, var in reads:
            line_groups.setdefault(ln, []).append((typ, var))

        seen_vars: set = set()
        prev_count_var: str = ""

        for ln, group in line_groups.items():
            unique_group = []
            for typ, var in group:
                if var not in seen_vars:
                    seen_vars.add(var)
                    unique_group.append((typ, var))
            if not unique_group:
                continue

            if len(unique_group) == 1:
                typ, var = unique_group[0]
                if typ == "getline":
                    node = SchemaNode(kind=NodeKind.STRING, name=var,
                                      tok_type=TokenType.STRING,
                                      constraint=Constraint(len_lo="1", len_hi="100"))
                else:
                    tt = self._var_tok_type(var, typ, self._subscript_at(ln, var))
                    con = self._infer_constraint(var, tt)
                    if tt == TokenType.STRING:
                        node = SchemaNode(kind=NodeKind.STRING, name=var,
                                          tok_type=tt, constraint=con)
                    else:
                        node = SchemaNode(kind=NodeKind.SCALAR, name=var,
                                          tok_type=tt, constraint=con)
                root.children.append(node)
                if var.lower() in ("n","m","k","q","t","p","r") or (len(var)==1 and var.isupper()):
                    prev_count_var = var
            else:
                types_in_group = [self._var_tok_type(var, typ, self._subscript_at(ln, var))
                                   for typ, var in unique_group]
                has_string = any(tt == TokenType.STRING for tt in types_in_group)
                has_int    = any(tt != TokenType.STRING for tt in types_in_group)
                has_num    = any(tt in (TokenType.INT, TokenType.FLOAT) for tt in types_in_group)
                via_getline = any(typ == "getline" for typ, _ in unique_group)

                if has_string and has_num and not via_getline:

                    line_node = SchemaNode(kind=NodeKind.LINE, name="line")
                    for (typ, var), tt in zip(unique_group, types_in_group):
                        line_node.children.append(SchemaNode(kind=NodeKind.SCALAR, name=var, tok_type=tt,
                                                             constraint=self._infer_constraint(var, tt)))
                    root.children.append(line_node)
                elif has_string and has_int:
                    for (typ, var), tt in zip(unique_group, types_in_group):
                        con = self._infer_constraint(var, tt)
                        if tt == TokenType.STRING:
                            node = SchemaNode(kind=NodeKind.STRING, name=var,
                                              tok_type=tt, constraint=con)
                        else:
                            node = SchemaNode(kind=NodeKind.SCALAR, name=var,
                                              tok_type=tt, constraint=con)
                        root.children.append(node)
                        if var.lower() in ("n","m","k","q","t","p","r") or (len(var)==1 and var.isupper()):
                            prev_count_var = var
                elif has_string:
                    for typ, var in unique_group:
                        tt = self._var_tok_type(var, typ, self._subscript_at(ln, var))
                        con = self._infer_constraint(var, tt)
                        root.children.append(SchemaNode(kind=NodeKind.STRING, name=var,
                                                         tok_type=tt, constraint=con))
                else:
                    line_node = SchemaNode(kind=NodeKind.LINE, name="line")
                    for typ, var in unique_group:
                        tt = self._var_tok_type(var, typ, self._subscript_at(ln, var))
                        con = self._infer_constraint(var, tt)
                        line_node.children.append(SchemaNode(kind=NodeKind.SCALAR, name=var,
                                                              tok_type=tt, constraint=con))
                        if var.lower() in ("n","m","k","q","t","p","r") or (len(var)==1 and var.isupper()):
                            prev_count_var = var
                    if line_node.children:
                        root.children.append(line_node)

        self._detect_loops(root, seen_vars, prev_count_var)
        self._reparent_variable_length_groups(root)

    def _reparent_variable_length_groups(self, root: SchemaNode):











        for node in root.children:
            if node.kind != NodeKind.REPEAT: continue
            if len(node.children) != 1 or node.children[0].kind != NodeKind.LINE: continue
            line_vars = {ch.name for ch in node.children[0].children
                         if ch.kind == NodeKind.SCALAR}
            for other in list(root.children):
                if other is node: continue
                if other.kind in (NodeKind.ARRAY, NodeKind.ARRAY_NL,
                                  NodeKind.MATRIX, NodeKind.STRING) \
                   and other.count_expr in line_vars:
                    root.children.remove(other)
                    node.children.append(other)

    def _subscript_depth_in(self, var: str, text: str) -> int:






        m = re.search(rf'\b{re.escape(var)}\s*((?:\[[^\]]*\]\s*)+)', text)
        if not m: return 0
        return m.group(1).count('[')

    def _find_paired_size_var(self, root: SchemaNode, count_var: str) -> Optional[str]:






        for child in root.children:
            if child.kind == NodeKind.LINE:
                nums = [c.name for c in child.children
                        if c.kind == NodeKind.SCALAR and c.tok_type == TokenType.INT]
                if count_var in nums and len(nums) == 2:
                    other = [nm for nm in nums if nm != count_var]
                    if other: return other[0]
        return None

    def _detect_loops(self, root: SchemaNode, seen_vars: set, prev_count_var: str = ""):

        query_loop_vars = getattr(self, '_query_loop_vars', set())
        query_body_lines: set = set()
        for qvar in query_loop_vars:
            for m in re.finditer(rf'\bwhile\s*\(\s*{re.escape(qvar)}\s*--', self.code):
                start_ln = self.code[:m.start()].count('\n')
                for ln in range(start_ln, start_ln + 25):
                    query_body_lines.add(ln)

        loop_matches = []
        for m in FOR_LOOP.finditer(self.code):
            count = m.group(4) if not m.group(4).isdigit() else m.group(2)
            loop_matches.append((m, m.group(1), count, _for_loop_body_end_line(self.code, m)))
        for m in MACRO_LOOP.finditer(self.code):
            count = m.group(3) if not m.group(3).isdigit() else m.group(2)
            loop_matches.append((m, m.group(1), count, _find_stmt_end_line(self.code, m.end() - 1)))

        for m in RANGE_FOR.finditer(self.code):
            sz = re.search(rf'\bvector\s*<[^;]*?>\s*{re.escape(m.group(2))}\s*\(\s*([^,()]+?)\s*[,)]', self.code)
            loop_matches.append((m, m.group(1), sz.group(1) if sz else "n", _for_loop_body_end_line(self.code, m)))

        _loop_ranges = [(self.code[:mm.start()].count('\n'), eln) for mm, _, _, eln in loop_matches]

        for m, idx_var, count, end_ln in loop_matches:
            ln_start = self.code[:m.start()].count('\n')
            body_lines = self.code.splitlines()[ln_start:end_ln + 1]
            body = "\n".join(body_lines)

            nested_ranges = [(s, e) for (s, e) in _loop_ranges
                              if (s, e) != (ln_start, end_ln) and s > ln_start and e <= end_ln]

            reads_in_loop = []
            for rm in re.finditer(r'cin\s*(' + CIN_CHAIN_BODY + r')', body):
                chain = rm.group(1)
                local_line = body[:rm.start()].count('\n')
                abs_line = ln_start + local_line
                if any(s <= abs_line <= e for s, e in nested_ranges):
                    cv_tmp = [_okey(vm.group(1)) for vm in re.finditer(READ_OPERAND_RE, chain)]
                    uses_outer_idx = any(
                        re.search(rf'{re.escape(v)}\s*\[[^\]]*\b{re.escape(idx_var)}\b', chain)
                        for v in cv_tmp)
                    if not uses_outer_idx:
                        continue
                reads_in_loop.append(chain)

            for gm in GETLINE.finditer(body):
                var = gm.group(1).strip()
                local_line = body[:gm.start()].count('\n')
                abs_line = ln_start + local_line
                if any(s <= abs_line <= e for s, e in nested_ranges):
                    continue
                reads_in_loop.append(f'>>{var}')

            all_chains_vars: List[List[str]] = []
            for chain in reads_in_loop:
                cv = [_okey(vm.group(1)) for vm in re.finditer(READ_OPERAND_RE, chain)]
                all_chains_vars.append(cv)
            for fmt, argstr in SCANF.findall(body):
                args = [_okey(a) for a in argstr.split(',')]
                spec_types = _scanf_argument_types(fmt)
                if spec_types:
                    args = [a for i, a in enumerate(args)
                            if a and (i >= len(spec_types) or spec_types[i] is not None)]
                all_chains_vars.append([a for a in args if a])

            if len(all_chains_vars) == 1:
                chain_vars = [v for v in all_chains_vars[0] if v != idx_var]
                def _same_iter_subscript(v: str) -> bool:
                    if not re.search(rf'{re.escape(v)}\s*\[', body):
                        return True
                    return bool(re.search(
                        rf'{re.escape(v)}\s*\[\s*{re.escape(idx_var)}(?:\s*[+\-]\s*\d+)?\s*\]', body))
                has_any_subscript = any(re.search(rf'{re.escape(v)}\s*\[', body) for v in chain_vars)
                all_same_iter = all(_same_iter_subscript(v) for v in chain_vars)
                is_count_controlled = count.lower() in ("n","m","k","q","t","p","r","cnt","sz") or \
                                      any(c.name == count for c in root.children
                                          if c.kind in (NodeKind.SCALAR, NodeKind.LINE))
                if len(chain_vars) == 1 and is_count_controlled:
                    v = chain_vars[0]


                    via_getline = any(gm.group(1).strip() == v for gm in GETLINE.finditer(body))
                    tt = self._var_tok_type(v, "getline" if via_getline else "read",
                                            self._subscript_depth_in(v, body))
                    if tt == TokenType.STRING:
                        con = self._infer_constraint(v, tt)
                        already = any(c.name == v and c.kind in (NodeKind.ARRAY_NL, NodeKind.ARRAY)
                                      for c in root.children)
                        if not already:

                            arr_node = SchemaNode(kind=NodeKind.ARRAY_NL, name=v,
                                                  tok_type=tt, constraint=con, count_expr=count)
                            pos = next((i for i, c in enumerate(root.children)
                                        if c.kind in (NodeKind.STRING, NodeKind.SCALAR) and c.name == v), None)
                            if pos is None:
                                root.children.append(arr_node)
                            else:
                                root.children[pos] = arr_node
                        seen_vars.add(v)
                        continue
                if len(chain_vars) >= 2 and all_same_iter and is_count_controlled:
                    root.children = [c for c in root.children
                                      if not (c.kind in (NodeKind.SCALAR, NodeKind.STRING) and c.name in chain_vars)
                                      and not (c.kind == NodeKind.LINE and c.children and
                                               all(ch.name in chain_vars for ch in c.children))]
                    line_child = SchemaNode(kind=NodeKind.LINE, name="line")
                    for v in chain_vars:
                        tt  = self._var_tok_type(v, "read", self._subscript_depth_in(v, body))
                        con = self._infer_constraint(v, tt)
                        line_child.children.append(SchemaNode(kind=NodeKind.SCALAR, name=v,
                                                                tok_type=tt, constraint=con))
                    already = any(
                        c.kind == NodeKind.REPEAT and c.count_expr == count and
                        len(c.children) == 1 and c.children[0].kind == NodeKind.LINE and
                        {ch.name for ch in c.children[0].children} == set(chain_vars)
                        for c in root.children)
                    if not already:
                        root.children.append(SchemaNode(kind=NodeKind.REPEAT, name="items",
                                                         count_expr=count, children=[line_child]))
                    seen_vars.update(chain_vars)
                    continue

            vars_in_loop = []
            for chain_vars2 in all_chains_vars:
                for v in chain_vars2:
                    if v != idx_var:
                        vars_in_loop.append(v)

            for var in vars_in_loop:
                arr_pat = re.compile(rf'{re.escape(var)}\s*\[')
                has_subscript = bool(arr_pat.search(body))
                is_count_controlled = count.lower() in ("n","m","k","q","t","p","r","cnt","sz") or \
                                      any(c.name == count for c in root.children
                                          if c.kind in (NodeKind.SCALAR, NodeKind.LINE))

                if has_subscript or is_count_controlled:
                    depth = self._subscript_depth_in(var, body)
                    tt = self._var_tok_type(var, "read", depth)
                    con = self._infer_constraint(var, tt)
                    if tt == TokenType.STRING:
                        width_var = self._find_paired_size_var(root, count)
                        if width_var:
                            con.len_lo = width_var; con.len_hi = width_var
                    upgraded = False
                    for i, child in enumerate(root.children):
                        if child.kind == NodeKind.SCALAR and child.name == var:
                            root.children[i] = SchemaNode(kind=NodeKind.ARRAY, name=var,
                                                          tok_type=tt, constraint=con, count_expr=count)
                            upgraded = True; break
                        elif child.kind == NodeKind.STRING and child.name == var:
                            root.children[i] = SchemaNode(kind=NodeKind.ARRAY_NL, name=var,
                                                          tok_type=tt, constraint=con, count_expr=count)
                            upgraded = True; break
                        elif child.kind == NodeKind.ARRAY and child.name == var:
                            if has_subscript:
                                root.children[i] = SchemaNode(kind=NodeKind.MATRIX, name=var,
                                                              tok_type=tt, constraint=con,
                                                              count_expr=child.count_expr, count_expr2=count)
                            else:
                                alt_name = f"{var}_{count}"
                                if alt_name not in {c.name for c in root.children} and alt_name not in seen_vars:
                                    root.children.append(SchemaNode(kind=NodeKind.ARRAY, name=alt_name,
                                                                    tok_type=tt, constraint=con, count_expr=count))
                                    seen_vars.add(alt_name)
                            upgraded = True; break
                        if child.kind == NodeKind.LINE:
                            for j, grandchild in enumerate(child.children):
                                if grandchild.name == var:
                                    root.children.insert(root.children.index(child)+1,
                                        SchemaNode(kind=NodeKind.ARRAY, name=var,
                                                   tok_type=tt, constraint=con, count_expr=count))
                                    upgraded = True; break
                    if not upgraded:
                        existing = {c.name for c in root.children}
                        if var not in existing and var not in seen_vars:
                            root.children.append(SchemaNode(kind=NodeKind.ARRAY, name=var,
                                                            tok_type=tt, constraint=con, count_expr=count))
                    seen_vars.add(var)

        push_back = getattr(self, '_push_back', {})
        while_cin_vars = getattr(self, '_while_cin_vars', [])

        for ln_w, vars_in_cond in while_cin_vars:
            count_var = "n"
            for ln, typ, var in reversed(self.reads):
                if ln < ln_w and var.lower() in ("n","m","k","q","t","p","r","cnt","count","sz","size"):
                    count_var = var; break

            body_start = ln_w
            body_lines = self.code.splitlines()[body_start:body_start+20]
            body = "\n".join(body_lines)

            for elem_var in vars_in_cond:
                container = next((c for c,e in push_back.items() if e == elem_var), None)
                array_name = container or elem_var
                tt = self._var_tok_type(elem_var, "read")
                con = self._infer_constraint(elem_var, tt)
                con.lo = "1"; con.hi = "1000000000"

                if len(vars_in_cond) == 2:
                    v1, v2 = vars_in_cond[0], vars_in_cond[1]
                    all_wvars = set(vars_in_cond)
                    root.children = [c for c in root.children
                                     if not (c.kind == NodeKind.SCALAR and c.name in all_wvars)
                                     and not (c.kind == NodeKind.LINE and
                                              any(ch.name in all_wvars for ch in c.children))]
                    if any(x in body for x in ['edge','adj','graph','addEdge','push_back']):
                        m_node = SchemaNode(kind=NodeKind.GRAPH, name="graph",
                                           tok_type=TokenType.INT,
                                           constraint=Constraint(lo="1",hi="n"),
                                           count_expr=count_var,
                                           count_expr2=count_var)
                        m_node.comment = f"while(cin>>{v1}>>{v2})"
                        if not any(c.kind==NodeKind.GRAPH for c in root.children):
                            root.children.append(m_node)
                        break
                    else:
                        line_child = SchemaNode(kind=NodeKind.LINE, name="pair")
                        for v in vars_in_cond:
                            line_child.children.append(SchemaNode(
                                kind=NodeKind.SCALAR, name=v, tok_type=TokenType.INT,
                                constraint=self._infer_constraint(v, TokenType.INT)))
                        repeat_node = SchemaNode(kind=NodeKind.REPEAT, name="data",
                                                  count_expr=count_var,
                                                  children=[line_child])
                        root.children = [c for c in root.children
                                          if c.name not in vars_in_cond
                                          and not (c.kind==NodeKind.LINE and
                                                   any(ch.name in vars_in_cond for ch in c.children))]
                        root.children.append(repeat_node)
                        break
                else:
                    root.children = [c for c in root.children
                                     if not (c.kind == NodeKind.SCALAR and c.name == elem_var)
                                     and not (c.kind == NodeKind.LINE and
                                              any(ch.name == elem_var for ch in c.children))]
                    arr_node = SchemaNode(kind=NodeKind.ARRAY, name=array_name,
                                          tok_type=tt, constraint=con,
                                          count_expr=count_var)
                    arr_node.comment = f"while(cin>>{elem_var})"
                    if not any(c.name == array_name for c in root.children):
                        root.children.append(arr_node)
                    seen_vars.add(elem_var); seen_vars.add(array_name)
        for qvar in query_loop_vars:
            m_while = None
            for m in re.finditer(rf'\bwhile\s*\(\s*{re.escape(qvar)}\s*--', self.code):
                m_while = m; break
            if m_while is None: continue
            ln_q    = self.code[:m_while.start()].count('\n')
            end_ln  = _find_block_end_line(self.code, m_while.start())
            body    = "\n".join(self.code.splitlines()[ln_q:end_ln])

            inner_line_groups: Dict[int, List[str]] = {}
            while_end_col = len("    while(q--){")
            for inner_m in re.finditer(r'cin\s*(' + CIN_CHAIN_BODY + r')', body):
                bln = body[:inner_m.start()].count('\n')
                if bln == 0:
                    cond_end = body.find('{')
                    if cond_end < 0 or inner_m.start() <= cond_end:
                        continue
                row = [_okey(v) for v in re.findall(READ_OPERAND_RE, inner_m.group(1))]
                existing_vars = {v for row2 in inner_line_groups.values() for v in row2}
                if not any(v in existing_vars for v in row):
                    inner_line_groups[bln] = row

                                                                        
                                                                             
                                                                            
            for inner_m in SCANF.finditer(body):
                bln = body[:inner_m.start()].count('\n')
                if bln == 0:
                    cond_end = body.find('{')
                    if cond_end < 0 or inner_m.start() <= cond_end:
                        continue
                row = [_okey(arg) for arg in inner_m.group(2).split(',')]
                spec_types = _scanf_argument_types(inner_m.group(1))
                if spec_types:
                    row = [arg for i, arg in enumerate(row)
                           if i >= len(spec_types) or spec_types[i] is not None]
                row = [v for v in row if v]
                existing_vars = {v for row2 in inner_line_groups.values() for v in row2}
                if row and not any(v in existing_vars for v in row):
                    inner_line_groups[bln] = row

            if not inner_line_groups:
                for decl_m in re.finditer(r'\bint\s+([\w]+)\s*,\s*([\w]+)', body):
                    v1, v2 = decl_m.group(1), decl_m.group(2)
                    bln = body[:decl_m.start()].count('\n')
                    if bln > 0:
                        inner_line_groups[bln] = [v1, v2]; break

            if not inner_line_groups: continue

            schema_t_var = getattr(self, '_t_var_detected', '')
            is_t_wrapper = bool(schema_t_var) and qvar == schema_t_var
            qvar_in_schema = is_t_wrapper or any(
                c.name == qvar or any(ch.name == qvar for ch in c.children)
                for c in root.children
            )
            if not qvar_in_schema: continue

            repeat_children = []
            for bln in sorted(inner_line_groups.keys()):
                vars_on_line = inner_line_groups[bln]
                if not vars_on_line: continue

                def _node_for_var(v: str) -> SchemaNode:
                    tt = self._var_tok_type(v, "read")
                    con = self._infer_constraint(v, tt)
                    if tt == TokenType.STRING:
                        n = SchemaNode(kind=NodeKind.STRING, name=v,
                                       tok_type=tt, constraint=con)
                    else:
                        n = SchemaNode(kind=NodeKind.SCALAR, name=v,
                                       tok_type=tt, constraint=con)
                    return n

                if len(vars_on_line) == 1:
                    child = _node_for_var(vars_on_line[0])
                else:
                    types = [self._var_tok_type(v, "read") for v in vars_on_line]
                    has_str = any(tt == TokenType.STRING for tt in types)
                    has_int = any(tt != TokenType.STRING for tt in types)
                    if has_str and has_int:
                        for v in vars_on_line:
                            repeat_children.append(_node_for_var(v))
                        continue
                    elif has_str:
                        for v in vars_on_line:
                            repeat_children.append(_node_for_var(v))
                        continue
                    else:
                        child = SchemaNode(kind=NodeKind.LINE, name="query_line")
                        for v in vars_on_line:
                            tt = self._var_tok_type(v, "read")
                            child.children.append(SchemaNode(
                                kind=NodeKind.SCALAR, name=v, tok_type=tt,
                                constraint=self._infer_constraint(v, tt)))
                repeat_children.append(child)

            if repeat_children:
                repeat_var_names = {ch.name for c in repeat_children
                                    for ch in ([c] + list(c.children))}
                root.children = [
                    c for c in root.children
                    if not (c.kind in (NodeKind.SCALAR, NodeKind.LINE) and
                            (c.name in repeat_var_names or
                             any(ch.name in repeat_var_names for ch in c.children)))
                ]
                if is_t_wrapper:
                    for child in repeat_children:
                        root.children.append(child)
                    continue
                q_node = SchemaNode(kind=NodeKind.REPEAT, name="block",
                                    count_expr=qvar, children=repeat_children)

                skip_vars = getattr(self, '_query_body_vars', set())
                seen_lns: set = set(); active_before = []
                for rd_ln, _, rd_var in (getattr(self, 'reads') or []):
                    if rd_var in skip_vars: continue
                    if rd_ln < ln_q and rd_ln not in seen_lns:
                        seen_lns.add(rd_ln)
                        active_before.append(rd_ln)
                insert_idx = min(len(active_before), len(root.children))
                root.children.insert(insert_idx, q_node)

    def _var_tok_type(self, var: str, read_type: str, subscript_count: int = 0) -> TokenType:
        if read_type == "getline":     return TokenType.STRING
        if read_type == "read_float":  return TokenType.FLOAT
        if read_type == "read_str":    return TokenType.STRING
        if read_type == "read_char":   return TokenType.CHAR

        tt = self.types.tok_type(var, subscript_count)
        if tt is not None:
            return tt
        declared = self.vars.get(var, "")
        if declared.startswith("vector<") and declared.endswith(">"):
            elem = declared[len("vector<"):-1].strip()
            if "float" in elem or "double" in elem: return TokenType.FLOAT
            if elem == "char":   return TokenType.CHAR
            if elem == "string": return TokenType.STRING
            return TokenType.INT
        if "float" in declared or "double" in declared: return TokenType.FLOAT
        if declared == "char":
            dims = getattr(self, "array_dims", {}).get(var, 0)
            return TokenType.STRING if (dims - subscript_count) >= 1 else TokenType.CHAR
        if declared == "string": return TokenType.STRING
        return TokenType.INT

    def _infer_constraint(self, var: str, tt: TokenType) -> Constraint:
        con = Constraint()
        v = var.lower()
        v_base = re.sub(r'\d+$', '', v)
        if tt == TokenType.INT:
            if v in ("n","m","k"):        con.lo, con.hi = "1", "1000"
            elif v in ("q","t"):          con.lo, con.hi = "1", "100"
            elif v_base in ("u","v","x","y","l","r") and ("n" in self.vars or "m" in self.vars):
                con.lo, con.hi = "1", ("n" if "n" in self.vars else "m")
            elif v.startswith("w"):       con.lo, con.hi = "1", "1000"
            else:                         con.lo, con.hi = "1", "1000000000"
        elif tt == TokenType.FLOAT:
            con.lo, con.hi = "0.0", "1000.0"
        elif tt == TokenType.STRING:
            con.len_lo, con.len_hi = "1", "100"
            con.charset = self._infer_charset(var)
        elif tt == TokenType.CHAR:
            con.charset = self._infer_charset(var)
        return con

    def _infer_charset(self, var: str) -> str:

        code = self.code
        v_pat = re.escape(var)
        chars: set = set()
        sq, dq = "'", '"'
        chars |= set(re.findall(rf"{v_pat}\s*\[\w+\]\s*==\s*{sq}(.){sq}", code))
        chars |= set(re.findall(rf'{v_pat}\s*\[\w+\]\s*==\s*{dq}(.){dq}', code))
        chars |= set(re.findall(rf"{sq}(.){sq}\s*==\s*{v_pat}\s*\[\w+\]", code))
        chars |= set(re.findall(rf'{dq}(.){dq}\s*==\s*{v_pat}\s*\[\w+\]', code))
        if not chars:
            for c_var in ('c', 'ch', 'x', 'it'):
                c_sq = re.findall(rf"{c_var}\s*==\s*{sq}(.){sq}|{sq}(.){sq}\s*==\s*{c_var}\b", code)
                c_dq = re.findall(rf'{c_var}\s*==\s*{dq}(.){dq}|{dq}(.){dq}\s*==\s*{c_var}\b', code)
                for m in c_sq + c_dq:
                    ch = next((x for x in m if x), '')
                    if ch: chars.add(ch)
                if chars: break
        if not chars:
            if re.search(r"c\s*-\s*'0'|c\s*-\s*\"0\"", code): return "binary"
            if re.search(r"c\s*-\s*'a'|c\s*-\s*\"a\"", code): return "lower"
            if re.search(r"c\s*-\s*'A'|c\s*-\s*\"A\"", code): return "upper"
            return "lower"
        if chars <= {"0","1"}:              return "binary"
        if chars <= set("UDLR"):            return "custom"
        if chars <= set("UDLRNESW"):        return "custom"
        if chars <= set("([{}])"):          return "brackets"
        if chars <= set("+-*/"):            return "custom"
        if all(c.islower() for c in chars): return "lower"
        if all(c.isupper() for c in chars): return "upper"
        if all(c.isalpha() for c in chars): return "mixed"
        if all(c.isdigit() for c in chars): return "digits"
        return "custom"

    def _fill_custom_charsets(self, node):

        from .models import NodeKind
        def _walk(n):
            if n.kind in (NodeKind.STRING, NodeKind.ARRAY_NL) and n.constraint.charset == "custom":
                cc = self._get_custom_charset(n.name)
                if cc: n.constraint.charset_custom = cc
            for child in n.children: _walk(child)
        _walk(node)

    def _get_custom_charset(self, var: str) -> str:

        v_pat = re.escape(var)
        code = self.code
        chars: set = set()
        sq, dq = "'", '"'
        chars |= set(re.findall(rf"{v_pat}\s*\[\w+\]\s*==\s*{sq}(.){sq}", code))
        chars |= set(re.findall(rf'{v_pat}\s*\[\w+\]\s*==\s*{dq}(.){dq}', code))
        chars |= set(re.findall(rf"{sq}(.){sq}\s*==\s*{v_pat}\s*\[\w+\]", code))
        chars |= set(re.findall(rf'{dq}(.){dq}\s*==\s*{v_pat}\s*\[\w+\]', code))
        chars |= set(re.findall(rf"c\s*==\s*{sq}(.){sq}", code))
        chars |= set(re.findall(rf'c\s*==\s*{dq}(.){dq}', code))
        return "".join(sorted(chars))
    def _compute_confidence(self) -> float:
        if not self.reads: return 0.1
        n = len(self.reads)
        score = 1.0
        if n > 20: score -= 0.1
        if self.warnings: score -= 0.1 * len(self.warnings)
        if self.issues:   score -= 0.2 * len(self.issues)
        return max(0.1, min(1.0, score))


_PY_SRC   = r'(?:input\s*\([^)]*\)|sys\.stdin\.readline\s*\([^)]*\))'
_PY_STRIP = r'(?:\.strip\s*\([^)]*\)|\.rstrip\s*\([^)]*\)|\.lstrip\s*\([^)]*\))?'
_PY_SPLIT = r'\.split\s*\([^)]*\)'


class PythonScanner:





    def __init__(self, code: str):
        self.code   = code
        self.lines  = code.splitlines()
        self.issues: List[str]   = []
        self.warnings: List[str] = []

    def scan(self) -> InputSchema:
        schema = InputSchema(source=SchemaSource.AUTO, lang=Lang.PYTHON)
        root   = SchemaNode(kind=NodeKind.ROOT)

        reads = self._parse_reads()
        self._build_nodes(root, reads, schema)

        schema.root       = root
        schema.issues     = self.issues
        schema.warnings   = self.warnings
        schema.confidence = self._confidence(root)
        return schema


    def _parse_reads(self) -> List[Dict]:

        try:
            return self._parse_reads_ast()
        except (SyntaxError, ValueError, TypeError):
            self.warnings.append("Mã Python chưa hoàn chỉnh; dùng nhận diện dự phòng.")
        events = []
        seen_vars: set = set()

        for ln, line in enumerate(self.lines):
            stripped = line.lstrip()
            indent   = len(line) - len(stripped)

            if stripped.startswith('#') or not stripped: continue
            if stripped.startswith('"""') or stripped.startswith("'''"):
                continue

            m = re.match(
                rf'(\w+)\s*=\s*\[\s*(?:list\s*\(\s*)?map\s*\(\s*int\s*,\s*{_PY_SRC}{_PY_STRIP}{_PY_SPLIT}\s*\)*\s*'
                rf'for\s+\w+\s+in\s+range\s*\(\s*(\w+)\s*\)\s*\]|'
                rf'(\w+)\s*=\s*\[\s*\[\s*int\s*\(\w+\)\s*for\s+\w+\s+in\s+{_PY_SRC}{_PY_STRIP}{_PY_SPLIT}\s*\]\s*'
                rf'for\s+\w+\s+in\s+range\s*\(\s*(\w+)\s*\)\s*\]',
                stripped)
            if m:
                var = (m.group(1) or m.group(3) or '').strip()
                cnt = (m.group(2) or m.group(4) or '').strip()
                if var and var not in seen_vars:
                    events.append({'kind': 'matrix_direct', 'vars': [var], 'line': ln,
                                    'indent': indent, 'count_var': cnt})
                    seen_vars.add(var)
                continue

            m = re.match(
                rf'(\w+)\s*=\s*\[\s*{_PY_SRC}{_PY_STRIP}\s*for\s+\w+\s+in\s+range\s*\(\s*(\w+)\s*\)\s*\]',
                stripped)
            if m:
                var, cnt = m.group(1), m.group(2)
                if var not in seen_vars:
                    events.append({'kind': 'rows_str_direct', 'vars': [var], 'line': ln,
                                    'indent': indent, 'count_var': cnt})
                    seen_vars.add(var)
                continue

            m = re.match(
                rf'([\w\s,*]+,[\w\s,*]*)\s*=\s*(?:map\s*\(\s*int\s*,\s*{_PY_SRC}{_PY_STRIP}{_PY_SPLIT}|\[\s*int\s*\(\w+\)\s*for\s+\w+\s+in\s+{_PY_SRC}{_PY_STRIP}{_PY_SPLIT})',
                stripped)
            if m:
                raw = m.group(1)
                varlist = [v.strip().lstrip('*') for v in raw.split(',') if v.strip().lstrip('*')]
                new = [v for v in varlist if v and re.match(r'^\w+$', v) and v not in seen_vars]
                if new:
                    events.append({'kind': 'line', 'vars': new, 'line': ln, 'indent': indent})
                    seen_vars.update(new)
                continue

            m = re.match(
                rf'(\w+)\s*=\s*(?:list\s*\()?\s*map\s*\(\s*int\s*,\s*{_PY_SRC}{_PY_STRIP}{_PY_SPLIT}|'
                rf'(\w+)\s*=\s*\[\s*int\s*\(\w+\)\s*for\s+\w+\s+in\s+{_PY_SRC}{_PY_STRIP}{_PY_SPLIT}',
                stripped)
            if m:
                var = (m.group(1) or m.group(2) or '').strip()
                if var and var not in seen_vars:
                    events.append({'kind': 'array', 'vars': [var], 'line': ln, 'indent': indent})
                    seen_vars.add(var)
                continue

            m = re.match(
                rf'([\w][\w\s,*]*)\s*=\s*{_PY_SRC}{_PY_STRIP}{_PY_SPLIT}\s*$',
                stripped)
            if m:
                raw = m.group(1)
                varlist = [v.strip().lstrip('*') for v in raw.split(',') if v.strip().lstrip('*')]
                new = [v for v in varlist if v and re.match(r'^\w+$', v) and v not in seen_vars]
                if new:
                    lookahead = "\n".join(self.lines[ln:ln + 4])
                    all_intified = all(
                        re.search(rf'\bint\s*\(\s*{re.escape(v)}\s*\)', lookahead) for v in new)
                    if all_intified:
                        events.append({'kind': ('scalar' if len(new) == 1 else 'line'),
                                        'vars': new, 'line': ln, 'indent': indent})
                    else:
                        kind = 'array_str' if len(new) == 1 else 'line_str'
                        events.append({'kind': kind, 'vars': new, 'line': ln, 'indent': indent})
                    seen_vars.update(new)
                continue

            m = re.match(rf'(\w+)\s*=\s*int\s*\(\s*{_PY_SRC}{_PY_STRIP}\s*\)', stripped)
            if m:
                var = m.group(1)
                if var not in seen_vars:
                    events.append({'kind': 'scalar', 'vars': [var], 'line': ln, 'indent': indent})
                    seen_vars.add(var)
                continue

            m = re.match(rf'(\w+)\s*=\s*float\s*\(\s*{_PY_SRC}{_PY_STRIP}\s*\)', stripped)
            if m:
                var = m.group(1)
                if var not in seen_vars:
                    events.append({'kind': 'float', 'vars': [var], 'line': ln, 'indent': indent})
                    seen_vars.add(var)
                continue

            m = re.match(rf'(\w+)\s*=\s*list\s*\(\s*{_PY_SRC}{_PY_STRIP}\s*\)\s*$', stripped)
            if m:
                var = m.group(1)
                if var not in seen_vars:
                    events.append({'kind': 'string', 'vars': [var], 'line': ln, 'indent': indent})
                    seen_vars.add(var)
                continue

            m = re.match(rf'(\w+)\s*=\s*{_PY_SRC}{_PY_STRIP}\s*$', stripped)
            if m:
                var = m.group(1)
                if var not in seen_vars:
                    events.append({'kind': 'string', 'vars': [var], 'line': ln, 'indent': indent})
                    seen_vars.add(var)
                continue

            if re.search(r'sys\.stdin\.read\s*\(\s*\)', stripped):
                self.warnings.append("Phát hiện sys.stdin.read() - không thể phân tích chi tiết")
                continue

            m = re.search(r'(\w+)\s*:=\s*int\s*\(\s*input\s*\(', stripped)
            if m:
                var = m.group(1)
                if var not in seen_vars:
                    events.append({'kind': 'scalar', 'vars': [var], 'line': ln, 'indent': indent})
                    seen_vars.add(var)
                continue

            m = re.match(r'for\s+\w+\s+in\s+range\s*\(\s*(\w+)\s*\)\s*:', stripped)
            if m:
                events.append({'kind': 'for', 'vars': [m.group(1)], 'line': ln, 'indent': indent})
                continue

        return events

    def _parse_reads_ast(self) -> List[Dict]:






        tree = ast.parse(self.code)
        events: List[Dict] = []
        seen: Set[str] = set()
        read_aliases: Set[str] = {"input"}
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        active_functions: Set[str] = set()

        def names(target) -> List[str]:
            if isinstance(target, ast.Name): return [target.id]
            if isinstance(target, (ast.Tuple, ast.List)):
                return [name for elt in target.elts for name in names(elt)]
            return []

        def dotted_name(expr) -> str:
            if isinstance(expr, ast.Name):
                return expr.id
            if isinstance(expr, ast.Attribute):
                base = dotted_name(expr.value)
                return f"{base}.{expr.attr}" if base else expr.attr
            return ""

        def is_read(expr) -> bool:
            if not isinstance(expr, ast.Call): return False
            fn = expr.func
            return ((isinstance(fn, ast.Name) and fn.id in read_aliases) or
                    dotted_name(fn) in ("sys.stdin.readline", "sys.stdin.buffer.readline"))

        def strip_read(expr):
            while isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr in ("strip", "rstrip", "lstrip"):
                expr = expr.func.value
            return expr

        def is_split_read(expr) -> bool:
            expr = strip_read(expr)
            return (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute)
                    and expr.func.attr == "split" and is_read(strip_read(expr.func.value)))

        def is_int_map(expr) -> bool:
            expr = strip_read(expr)
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "list" and expr.args:
                expr = expr.args[0]
            return (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "map"
                    and len(expr.args) >= 2 and isinstance(expr.args[0], ast.Name) and expr.args[0].id == "int"
                    and is_split_read(expr.args[1]))

        def range_var(expr) -> str:
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "range" and expr.args:
                arg = expr.args[-1]
                if isinstance(arg, ast.Name): return arg.id
            return "n"

        def add(kind, node, vars_, count_var="", indent_offset=0):
            fresh = [v for v in vars_ if v and v not in seen]
            if not fresh: return
            events.append({"kind": kind, "vars": fresh, "line": node.lineno - 1,
                           "indent": node.col_offset + indent_offset,
                           **({"count_var": count_var} if count_var else {})})
            seen.update(fresh)

        def assignment(node, indent_offset=0):
            target = node.targets[0] if isinstance(node, ast.Assign) and node.targets else node.target
            value = node.value
            vars_ = names(target)
            if not vars_: return
            if len(vars_) == 1 and (dotted_name(value) in ("sys.stdin.readline", "sys.stdin.buffer.readline")
                                    or (isinstance(value, ast.Name) and value.id in read_aliases)):
                read_aliases.add(vars_[0])
                return
            if isinstance(value, ast.ListComp) and value.generators:
                count = range_var(value.generators[0].iter)
                elt = value.elt
                if is_int_map(elt) or (isinstance(elt, ast.ListComp) and is_int_map(elt.elt)):
                    add("matrix_direct", node, vars_, count, indent_offset); return
                if is_read(strip_read(elt)):
                    add("rows_str_direct", node, vars_, count, indent_offset); return
            if is_int_map(value):
                add("line" if len(vars_) > 1 else "array", node, vars_, indent_offset=indent_offset); return
            if is_split_read(value):
                add("line_str" if len(vars_) > 1 else "array_str", node, vars_, indent_offset=indent_offset); return
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in ("int", "float") and value.args and is_read(strip_read(value.args[0])):
                add("scalar" if value.func.id == "int" else "float", node, vars_, indent_offset=indent_offset); return
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "list" and value.args and is_read(strip_read(value.args[0])):
                add("string", node, vars_, indent_offset=indent_offset); return
            if is_read(strip_read(value)):
                add("string", node, vars_, indent_offset=indent_offset)

        def walk(statements, indent_offset=0):
            for node in statements:
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    assignment(node, indent_offset)
                elif isinstance(node, ast.For):
                    events.append({"kind": "for", "vars": [range_var(node.iter)],
                                   "line": node.lineno - 1, "indent": node.col_offset + indent_offset})
                    walk(node.body, indent_offset)
                    walk(node.orelse, indent_offset)
                elif isinstance(node, ast.While):
                    self.warnings.append("Phát hiện vòng lặp while đọc đến điều kiện dừng; hãy kiểm tra lại dữ liệu sinh.")
                    walk(node.body, indent_offset)
                    walk(node.orelse, indent_offset)
                elif isinstance(node, ast.If):
                    walk(node.body, indent_offset); walk(node.orelse, indent_offset)
                elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                    fn = node.value.func
                    if isinstance(fn, ast.Name) and not node.value.args and fn.id in functions and fn.id not in active_functions:
                        active_functions.add(fn.id)
                        walk(functions[fn.id].body, indent_offset + node.col_offset)
                        active_functions.remove(fn.id)

        walk(tree.body)
        return events


    def _build_nodes(self, root: SchemaNode, reads: List[Dict], schema: InputSchema):


        has_t, t_var, t_body_start = self._detect_t_wrapper(reads)
        if has_t:
            schema.has_T   = True
            schema.T_var   = t_var
            schema.T_range = (1, 10)
            reads = reads[t_body_start:]

        i = 0
        while i < len(reads):
            ev = reads[i]

            if ev['kind'] == 'for':
                loop_var   = ev['vars'][0]
                loop_indent = ev['indent']
                loop_reads  = self._collect_loop_body(reads, i + 1, loop_indent)
                node = self._build_loop_node(loop_var, loop_reads, root)
                if node:
                    root.children.append(node)
                i += 1 + len(loop_reads)
                continue

            if ev['kind'] in ('scalar', 'float'):
                var = ev['vars'][0]
                tt  = TokenType.FLOAT if ev['kind'] == 'float' else self._tok_type(var)
                con = self._constraint(var, tt)
                root.children.append(SchemaNode(kind=NodeKind.SCALAR, name=var,
                                                 tok_type=tt, constraint=con))

            elif ev['kind'] == 'line':
                varlist = ev['vars']
                if len(varlist) == 1:
                    var = varlist[0]
                    tt  = self._tok_type(var)
                    root.children.append(SchemaNode(kind=NodeKind.SCALAR, name=var,
                                                     tok_type=tt,
                                                     constraint=self._constraint(var, tt)))
                else:
                    line_node = SchemaNode(kind=NodeKind.LINE, name="line")
                    for var in varlist:
                        tt  = self._tok_type(var)
                        line_node.children.append(SchemaNode(kind=NodeKind.SCALAR, name=var,
                                                              tok_type=tt,
                                                              constraint=self._constraint(var, tt)))
                    root.children.append(line_node)

            elif ev['kind'] == 'array':
                var   = ev['vars'][0]
                count = self._last_count_var(root)
                root.children.append(SchemaNode(kind=NodeKind.ARRAY, name=var,
                                                 tok_type=TokenType.INT,
                                                 constraint=Constraint(lo="1", hi="1000000000"),
                                                 count_expr=count))

            elif ev['kind'] == 'array_str':
                var   = ev['vars'][0]
                count = self._last_count_var(root)
                root.children.append(SchemaNode(kind=NodeKind.ARRAY, name=var,
                                                 tok_type=TokenType.STRING,
                                                 constraint=Constraint(len_lo="1", len_hi="10",
                                                                        charset="lower"),
                                                 count_expr=count))

            elif ev['kind'] == 'line_str':
                varlist = ev['vars']
                if len(varlist) == 1:
                    var = varlist[0]
                    root.children.append(SchemaNode(kind=NodeKind.STRING, name=var,
                                                     tok_type=TokenType.STRING,
                                                     constraint=Constraint(len_lo="1", len_hi="20",
                                                                            charset="lower")))
                else:
                    line_node = SchemaNode(kind=NodeKind.LINE, name="line")
                    for var in varlist:
                        line_node.children.append(SchemaNode(
                            kind=NodeKind.SCALAR, name=var, tok_type=TokenType.STRING,
                            constraint=Constraint(len_lo="1", len_hi="20", charset="lower")))
                    root.children.append(line_node)

            elif ev['kind'] == 'matrix_direct':
                var       = ev['vars'][0]
                count     = ev.get('count_var') or self._last_count_var(root)
                col_count = self._last_count_var(root, exclude=count)
                name      = "grid" if "grid" in self.code else var
                root.children.append(SchemaNode(kind=NodeKind.MATRIX, name=name,
                                                 tok_type=TokenType.INT,
                                                 constraint=Constraint(lo="0", hi="1000000000"),
                                                 count_expr=count, count_expr2=col_count))

            elif ev['kind'] == 'rows_str_direct':
                var   = ev['vars'][0]
                count = ev.get('count_var') or self._last_count_var(root)
                root.children.append(SchemaNode(kind=NodeKind.ARRAY_NL, name=var,
                                                 tok_type=TokenType.STRING,
                                                 constraint=Constraint(len_lo="1", len_hi="100",
                                                                        charset="lower"),
                                                 count_expr=count))

            elif ev['kind'] == 'string':
                var = ev['vars'][0]
                root.children.append(SchemaNode(kind=NodeKind.STRING, name=var,
                                                 tok_type=TokenType.STRING,
                                                 constraint=Constraint(len_lo="1", len_hi="100",
                                                                        charset="lower")))
            i += 1

    def _collect_loop_body(self, reads: List[Dict], start: int, loop_indent: int) -> List[Dict]:
        body = []
        for ev in reads[start:]:
            if ev['kind'] == 'for': break
            if ev['indent'] <= loop_indent: break
            body.append(ev)
        return body

    def _build_loop_node(self, loop_var: str, body_reads: List[Dict],
                          root: SchemaNode) -> Optional[SchemaNode]:
        count = loop_var
        if not body_reads:
            return None

        if len(body_reads) == 1:
            ev = body_reads[0]

            if ev['kind'] == 'string':
                return SchemaNode(kind=NodeKind.ARRAY_NL, name=ev['vars'][0],
                                  tok_type=TokenType.STRING,
                                  constraint=Constraint(len_lo="1", len_hi="100", charset="lower"),
                                  count_expr=count)

            if ev['kind'] == 'scalar':
                var = ev['vars'][0]
                return SchemaNode(kind=NodeKind.ARRAY_NL, name=var,
                                  tok_type=TokenType.INT,
                                  constraint=Constraint(lo="1", hi="1000000000"),
                                  count_expr=count)

            if ev['kind'] == 'array':
                var = ev['vars'][0]
                col_count = self._last_count_var(root, exclude=loop_var)
                name = "grid" if "grid" in self.code else var
                return SchemaNode(kind=NodeKind.MATRIX, name=name,
                                  tok_type=TokenType.INT,
                                  constraint=Constraint(lo="0", hi="1000000000"),
                                  count_expr=count, count_expr2=col_count)

            if ev['kind'] in ('line', 'line_str'):
                varlist = ev['vars']
                is_str  = ev['kind'] == 'line_str'
                is_query_loop = loop_var.lower() in ("q","t","_") or \
                                not any(loop_var == c.count_expr
                                        for c in root.children
                                        if c.kind in (NodeKind.SCALAR, NodeKind.LINE))
                all_index_like = all(v.lower() in ("u","v","x","y","l","r","a","b","w","c","d","e")
                                     for v in varlist)
                if is_str or is_query_loop or all_index_like:
                    inner = SchemaNode(kind=NodeKind.LINE, name="query_line")
                    for v in varlist:
                        if is_str:
                            tt = TokenType.STRING
                            con = Constraint(len_lo="1", len_hi="20", charset="lower")
                        else:
                            tt = self._tok_type(v)
                            con = self._constraint(v, tt)
                        inner.children.append(SchemaNode(kind=NodeKind.SCALAR, name=v,
                                                          tok_type=tt, constraint=con))
                    return SchemaNode(kind=NodeKind.REPEAT, name="queries",
                                      count_expr=count, children=[inner])
                else:
                    col_count = self._last_count_var(root, exclude=loop_var)
                    return SchemaNode(kind=NodeKind.MATRIX, name="a",
                                      tok_type=TokenType.INT,
                                      constraint=Constraint(lo="0", hi="1000000000"),
                                      count_expr=count, count_expr2=col_count)

            if ev['kind'] == 'array_str':
                var = ev['vars'][0]
                col_count = self._last_count_var(root, exclude=loop_var)
                return SchemaNode(kind=NodeKind.MATRIX, name=var,
                                  tok_type=TokenType.STRING,
                                  constraint=Constraint(len_lo="1", len_hi="10", charset="lower"),
                                  count_expr=count, count_expr2=col_count)

        children = []
        for ev in body_reads:
            if ev['kind'] == 'scalar':
                var = ev['vars'][0]
                tt  = self._tok_type(var)
                children.append(SchemaNode(kind=NodeKind.SCALAR, name=var,
                                            tok_type=tt, constraint=self._constraint(var, tt)))
            elif ev['kind'] in ('line', 'line_str'):
                ln = SchemaNode(kind=NodeKind.LINE, name="query_line")
                is_str = ev['kind'] == 'line_str'
                for v in ev['vars']:
                    if is_str:
                        tt, con = TokenType.STRING, Constraint(len_lo="1", len_hi="20", charset="lower")
                    else:
                        tt = self._tok_type(v)
                        con = self._constraint(v, tt)
                    ln.children.append(SchemaNode(kind=NodeKind.SCALAR, name=v,
                                                   tok_type=tt, constraint=con))
                children.append(ln)
            elif ev['kind'] == 'array':
                var = ev['vars'][0]
                children.append(SchemaNode(kind=NodeKind.ARRAY, name=var,
                                            tok_type=TokenType.INT,
                                            constraint=Constraint(lo="1", hi="1000000000"),
                                            count_expr=loop_var))
        if children:
            name = "queries" if loop_var.lower() in ("q","t","_") else "rows"
            return SchemaNode(kind=NodeKind.REPEAT, name=name,
                              count_expr=count, children=children)
        return None


    def _detect_t_wrapper(self, reads: List[Dict]):

        if len(reads) < 2: return False, "T", 0
        first = reads[0]
        if first['kind'] != 'scalar': return False, "T", 0
        t_var = first['vars'][0]
        if t_var.upper() not in ("T","TC","TESTS","TESTCASE","TESTCASES","Q"):
            return False, "T", 0
        for idx, ev in enumerate(reads[1:], 1):
            if ev['kind'] == 'for' and ev['vars'][0] == t_var:
                return True, t_var, idx + 1
        return False, "T", 0


    def _tok_type(self, var: str) -> TokenType:

        vl = var.lower()
        if vl in ('s', 't', 'str', 'string', 'word', 'name', 'text', 'line',
                  'ans', 'msg', 'key', 'val', 'op', 'cmd', 'tag'):
            return TokenType.STRING
        if any(vl.startswith(p) for p in ('str', 'name', 'word', 'char', 'text', 'line', 'path')):
            return TokenType.STRING
        if vl in ('x', 'y', 'z', 'p', 'eps', 'pi') or any(vl.startswith(p) for p in ('prob', 'frac', 'ratio')):
            pass
        return TokenType.INT

    def _constraint(self, var: str, tt: TokenType) -> Constraint:
        con = Constraint()
        vl  = var.lower()
        if tt == TokenType.INT:
            if vl in ("n","m","k","sz","size","cnt","count"):
                con.lo, con.hi = "1", "100000"
            elif vl in ("q","t"):
                con.lo, con.hi = "1", "100"
            elif vl in ("u","v","l","r","x","y","a","b","c","d","e","from","to"):
                con.lo, con.hi = "1", "n"
            elif vl.startswith("w"):
                con.lo, con.hi = "1", "1000"
            else:
                con.lo, con.hi = "1", "1000000000"
        elif tt == TokenType.STRING:
            con.len_lo, con.len_hi = "1", "100"
        return con

    def _last_count_var(self, root: SchemaNode, exclude: str = "") -> str:

        for node in reversed(root.children):
            candidates = []
            if node.kind == NodeKind.SCALAR:
                candidates = [node.name]
            elif node.kind == NodeKind.LINE:
                candidates = [c.name for c in node.children]
            for v in candidates:
                if v.lower() in ("n","m","k","q","t","p","r","sz","cnt","size") and v != exclude:
                    return v
        return "n"

    def _confidence(self, root: SchemaNode) -> float:
        n = len(root.children)
        if n == 0: return 0.2
        if n == 1: return 0.6
        return min(0.95, 0.7 + n * 0.05)


def _parse_const_num(s: str) -> Optional[float]:



    if s is None: return None
    s = s.strip()
    try:
        return float(s)
    except (ValueError, TypeError):
        pass
    if '^' in s:
        try:
            base, exp = s.split('^', 1)
            return float(base.strip()) ** float(exp.strip())
        except (ValueError, TypeError):
            return None
    return None


def clamp_count_vars(root: SchemaNode) -> None:









    count_vars: Set[str] = set()

    def collect(node: SchemaNode):
        ce = getattr(node, "count_expr", "") or ""
        if re.match(r'^[A-Za-z_]\w*$', ce):
            count_vars.add(ce)
        ce2 = getattr(node, "count_expr2", "") or ""
        if re.match(r'^[A-Za-z_]\w*$', ce2):
            count_vars.add(ce2)
        con = getattr(node, "constraint", None)
        if con is not None:
            for len_field in (getattr(con, "len_lo", ""), getattr(con, "len_hi", "")):
                if len_field and re.match(r'^[A-Za-z_]\w*$', len_field):
                    count_vars.add(len_field)
        for c in node.children:
            collect(c)

    collect(root)
    if not count_vars:
        return

    def clamp(node: SchemaNode):
        if (node.kind == NodeKind.SCALAR and node.name in count_vars
                and node.tok_type == TokenType.INT):
            hi_val = _parse_const_num(node.constraint.hi)
            if hi_val is not None and hi_val > 100_000:
                node.constraint = node.constraint.clone()
                lo_val = _parse_const_num(node.constraint.lo)
                node.constraint.lo = "1" if (lo_val is not None and lo_val > 1000) else node.constraint.lo
                node.constraint.hi = "1000"
        for c in node.children:
            clamp(c)

    clamp(root)


def analyze_code(code: str, lang: Lang = Lang.CPP) -> InputSchema:

    if not code.strip():
        s = InputSchema(source=SchemaSource.AUTO, lang=lang)
        s.confidence = 0.0
        s.warnings = ["Code trống"]
        return s

    if lang == Lang.CPP:
        try:
            from .analyzer_ast import analyze_code_ast, AST_AVAILABLE
            if not AST_AVAILABLE:
                raise RuntimeError("tree-sitter hoặc tree-sitter-cpp chưa được cài")
            return analyze_code_ast(code)
        except Exception as exc:
            schema = InputSchema(source=SchemaSource.AUTO, lang=Lang.CPP)
            schema.confidence = 0.0
            schema.warnings = [f"Không phân tích được bằng C++ AST: {exc}"]
            return schema
    else:
        try:
            from .analyzer_py_ast import analyze_python_ast
            return analyze_python_ast(code)
        except Exception as exc:
            schema = InputSchema(source=SchemaSource.AUTO, lang=Lang.PYTHON)
            schema.confidence = 0.0
            schema.warnings = [f"Không phân tích được bằng Python AST: {exc}"]
            return schema


def get_issues(code: str, lang: Lang = Lang.CPP) -> List[Dict]:

    issues = []
    if re.search(r'freopen', code):
        issues.append({"type":"warning","msg":"freopen() phát hiện - comment để stdin hoạt động"})
    if lang == Lang.CPP and 'main' in code and 'return 0' not in code:
        issues.append({"type":"info","msg":"main() thiếu return 0"})
    if lang == Lang.CPP:
        if re.search(r'\bscanf\b', code) and re.search(r'\bcin\b', code):
            issues.append({"type":"warning","msg":"Mix scanf và cin - cần sync_with_stdio(false)"})
        if not re.search(r'long long', code) and re.search(r'[1-9]\d{8,}', code):
            issues.append({"type":"warning","msg":"Hằng số lớn nhưng không dùng long long"})
    return issues


def build_default_schema(lang: Lang = Lang.CPP) -> InputSchema:

    root = SchemaNode(kind=NodeKind.ROOT)
    n_node = SchemaNode(kind=NodeKind.SCALAR, name="n", tok_type=TokenType.INT,
                         constraint=Constraint(lo="1", hi="1000"), comment="kích thước")
    arr = SchemaNode(kind=NodeKind.ARRAY, name="a", tok_type=TokenType.INT,
                     constraint=Constraint(lo="1", hi="1000000000"), count_expr="n")
    root.children = [n_node, arr]
    return InputSchema(source=SchemaSource.MANUAL, lang=lang, root=root,
                       confidence=1.0)
