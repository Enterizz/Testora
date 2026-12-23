from __future__ import annotations
import random, string, math, functools, gc
from typing import Any, Dict, List, Optional, Tuple
from .models import (
    InputSchema, SchemaNode, NodeKind, TokenType, Constraint,
    SubtaskConfig, TestCase
)


_CHUNK      = 100_000
_LINE_CHUNK = 50_000

class GenerationCancelled(Exception):
    pass


_inst = getattr(random, "_inst", None)
_RANDBELOW = getattr(_inst, "_randbelow", None)

try:
    import psutil as _psutil
except Exception:
    _psutil = None

_HARD_TEXT_CAP = 4_000_000_000


def _ensure_capacity(est_bytes: int) -> None:







    if est_bytes < 64_000_000:
        return
    if est_bytes > _HARD_TEXT_CAP:
        raise MemoryError(f"Dữ liệu quá lớn: ước tính {est_bytes/1e9:.1f} GB văn bản cho một mảng. "
                          f"Hãy thu nhỏ ràng buộc (n, m, q...) trong subtask.")
    if _psutil is not None:
        try:
            avail = _psutil.virtual_memory().available
        except Exception:
            return
        if est_bytes * 2.5 > avail * 0.85:
            raise MemoryError(f"Không đủ RAM: cần khoảng {est_bytes*2.5/1e6:.0f} MB để sinh mảng "
                              f"(còn trống {avail/1e6:.0f} MB). Hãy thu nhỏ ràng buộc trong subtask.")


def _randint_fast(lo: int, hi: int) -> int:


    if _RANDBELOW is not None:
        return lo + _RANDBELOW(hi - lo + 1)
    return random.randint(lo, hi)


def _rand_ints(lo: int, hi: int, n: int) -> List[int]:
    rb = _RANDBELOW
    if rb is None:
        return [random.randint(lo, hi) for _ in range(n)]
    w = hi - lo + 1
    return [lo + rb(w) for _ in range(n)]


def _rand_int_text(lo: int, hi: int, n: int, sep: str, stop=None) -> str:


    if n <= _CHUNK:
        return sep.join(map(str, _rand_ints(lo, hi, n)))
    _ensure_capacity(n * (max(len(str(lo)), len(str(hi))) + len(sep)))
    parts = []
    left = n
    while left > 0:
        if stop is not None and stop():
            raise GenerationCancelled()
        k = _CHUNK if left > _CHUNK else left
        parts.append(sep.join(map(str, _rand_ints(lo, hi, k))))
        left -= k
    return sep.join(parts)


def _join_chunked(sep: str, items, n: Optional[int] = None) -> str:

    if not isinstance(items, list):
        items = list(items)
    if len(items) <= _LINE_CHUNK:
        return sep.join(items)
    parts = [sep.join(items[i:i + _LINE_CHUNK]) for i in range(0, len(items), _LINE_CHUNK)]
    return sep.join(parts)


def _int_list_text(arr: List[int], sep: str) -> str:

    if len(arr) <= _CHUNK:
        return sep.join(map(str, arr))
    parts = [sep.join(map(str, arr[i:i + _CHUNK])) for i in range(0, len(arr), _CHUNK)]
    return sep.join(parts)


def _free_list(lst: List) -> None:



    n = len(lst)
    if n <= _CHUNK:
        lst.clear()
        return
    while lst:
        del lst[-_CHUNK:]


def _rand_chars(cs: str, n: int) -> List[str]:


    if n <= _CHUNK:
        return random.choices(cs, k=n)
    out: List[str] = []
    left = n
    while left > 0:
        k = _CHUNK if left > _CHUNK else left
        out.extend(random.choices(cs, k=k))
        left -= k
    return out


def _rand_char_text(cs: str, n: int, sep: str, stop=None) -> str:

    if n <= _CHUNK:
        return sep.join(random.choices(cs, k=n))
    _ensure_capacity(n * (1 + len(sep)))
    parts = []
    left = n
    while left > 0:
        if stop is not None and stop():
            raise GenerationCancelled()
        k = _CHUNK if left > _CHUNK else left
        parts.append(sep.join(random.choices(cs, k=k)))
        left -= k
    return sep.join(parts)


_EVAL_GLOBALS = {"__builtins__": {}, "min": min, "max": max,
                  "sqrt": math.sqrt, "log": math.log, "ceil": math.ceil,
                  "floor": math.floor}

@functools.lru_cache(maxsize=1024)
def _compile_expr(s: str):
    return compile(s, "<constraint>", "eval")

_NOT_CONST = object()

@functools.lru_cache(maxsize=4096)
def _const_value(s: str):


    try:
        return float(s)
    except (ValueError, TypeError):
        return _NOT_CONST

GEN_ERR_PREFIX = "Không sinh được test"


class ConstraintError(ValueError):
    pass




def _expr_names(s: str) -> Tuple[str, ...]:

    try:
        code = _compile_expr(str(s).strip().replace('^', '**'))
    except Exception:
        return ()
    return tuple(nm for nm in code.co_names if nm not in _EVAL_GLOBALS)


def _lookup_ci(name: str, ctx: Dict[str, Any]):

    low = name.lower()
    hits = [v for k, v in ctx.items() if k.lower() == low and isinstance(v, (int, float))]
    return hits[0] if len(hits) == 1 else None


def _eval(expr: str, ctx: Dict[str, Any], strict: bool = False) -> float:


    if isinstance(expr, (int, float)): return float(expr)
    s = str(expr).strip()
    v = _const_value(s)
    if v is not _NOT_CONST:
        return v

    if s in ctx:
        v = ctx[s]
        if isinstance(v, (int, float)):
            return float(v)

    if '^' in s:
        s = s.replace('^', '**')
    try:
        code = _compile_expr(s)
    except Exception:
        if strict:
            raise ConstraintError(f"biểu thức '{expr}' không hợp lệ")
        return 1.0
    safe = {k: v for k, v in ctx.items() if isinstance(v, (int, float))}
    for nm in code.co_names:
        if nm in safe or nm in _EVAL_GLOBALS:
            continue
        alt = _lookup_ci(nm, ctx)
        if alt is not None:
            safe[nm] = alt
            continue
        if strict:
            where = f" (trong '{expr}')" if str(expr).strip() != nm else ""
            raise ConstraintError(f"biến '{nm}'{where} không có giá trị - "
                                  f"Input không có biến này hoặc nó được đọc sau")
        return 1.0
    try:
        return float(eval(code, _EVAL_GLOBALS, safe))
    except Exception as e:
        if strict:
            raise ConstraintError(f"không tính được '{expr}': {e}")
        return 1.0


def _check_order(l, h, lo, hi, name: str):




    if l <= h:
        return l, h
    if not _expr_names(lo) and not _expr_names(hi):
        return h, l
    who = f"{name}: " if name else ""
    raise ConstraintError(f"{who}khoảng giá trị rỗng ({lo} = {format_value(l)} > {hi} = {format_value(h)})")


def format_value(v) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def _bound(expr, ctx: Dict, name: str) -> float:
    try:
        return _eval(expr, ctx, True)
    except ConstraintError as e:
        raise ConstraintError(f"{name}: {e}" if name else str(e)) from None


def _int_bounds(lo: str, hi: str, ctx: Dict, name: str = "") -> Tuple[int, int]:
    l = max(-10**18, int(_bound(lo, ctx, name)))
    h = min( 10**18, int(_bound(hi, ctx, name)))
    return _check_order(l, h, lo, hi, name)

def _float_bounds(lo: str, hi: str, ctx: Dict, name: str = "") -> Tuple[float, float]:
    return _check_order(_bound(lo, ctx, name), _bound(hi, ctx, name), lo, hi, name)

def _rint(lo: str, hi: str, ctx: Dict, name: str = "") -> int:
    l, h = _int_bounds(lo, hi, ctx, name)
    return _randint_fast(l, h)

def _rfloat(lo: str, hi: str, ctx: Dict, dec: int = 6, name: str = "") -> float:
    l, h = _float_bounds(lo, hi, ctx, name)
    return round(random.uniform(l, h), dec)


def _charset(name: str, custom: str = "") -> str:
    if name == "custom":
        return custom if custom.strip() else string.ascii_lowercase
    return {
        "lower":     string.ascii_lowercase,
        "upper":     string.ascii_uppercase,
        "mixed":     string.ascii_letters,
        "digits":    string.digits,
        "alpha_num": string.ascii_letters + string.digits,
        "binary":    "01",
        "printable": "".join(c for c in string.printable if c.strip()),
        "brackets":  "()",
    }.get(name, string.ascii_lowercase)

def _gen_str(con: Constraint, ctx: Dict, force_min=False, force_max=False) -> str:
    len_lo = con.len_lo if con.len_lo else con.lo
    len_hi = con.len_hi if con.len_hi else con.hi
    try: lo = int(_eval(len_lo, ctx))
    except: lo = 1
    try: hi = int(_eval(len_hi, ctx))
    except: hi = lo
    if lo > hi: lo, hi = hi, lo
    n = lo if force_min else (hi if force_max else random.randint(lo, hi))
    n = max(1, n)
    cs = _charset(con.charset, con.charset_custom)
    if con.charset == "brackets":
        return _gen_brackets(n)
    if con.palindrome:
        h = n // 2; left = _rand_char_text(cs, h, "")
        mid = random.choice(cs) if n % 2 else ""
        return left + mid + left[::-1]
    return _rand_char_text(cs, n, "")

def _gen_brackets(n: int) -> str:
    n = max(2, (n // 2) * 2)
    stk = 0; res = []
    for i in range(n):
        rem = n - i
        can_open  = stk < rem
        can_close = stk > 0
        if can_open and can_close:
            if random.random() < 0.5: res.append("("); stk += 1
            else: res.append(")"); stk -= 1
        elif can_open:  res.append("("); stk += 1
        elif can_close: res.append(")"); stk -= 1
        else: break
    while stk > 0: res.append(")"); stk -= 1
    return "".join(res)


def _gen_char_array(con: Constraint, n: int, force_min=False, force_max=False) -> List[str]:
    cs = _charset(con.charset, con.charset_custom)
    if force_min: return [cs[0]] * n
    if force_max: return [cs[-1]] * n
    return _rand_chars(cs, n)


_SORT_CHUNK = 300_000
_MERGE_BLOCK = 100_000

def _sorted_list(arr: List[int], reverse: bool) -> List[int]:



    n = len(arr)
    if n <= _SORT_CHUNK:
        arr.sort(reverse=reverse)
        return arr
    runs = []
    for i in range(0, n, _SORT_CHUNK):
        part = arr[i:i + _SORT_CHUNK]
        part.sort(reverse=reverse)
        runs.append(part)
    while len(runs) > 1:
        merged = []
        for j in range(0, len(runs), 2):
            if j + 1 < len(runs):
                merged.append(_merge_sorted_runs(runs[j], runs[j + 1], reverse))
            else:
                merged.append(runs[j])
        runs = merged
    return runs[0]


def _merge_sorted_runs(a: List[int], b: List[int], reverse: bool) -> List[int]:




    from bisect import bisect_right
    if reverse:
        a = a[::-1]; b = b[::-1]
    res: List[int] = []
    ia = ib = 0
    na, nb = len(a), len(b)
    B = _MERGE_BLOCK
    while ia < na and ib < nb:
        ea = min(ia + B, na)
        eb = min(ib + B, nb)
        lim = min(a[ea - 1], b[eb - 1])
        ja = bisect_right(a, lim, ia, ea)
        jb = bisect_right(b, lim, ib, eb)
        if ja == ia and jb == ib:
            ja, jb = ea, eb
        piece = a[ia:ja] + b[ib:jb]
        piece.sort()
        res.extend(piece)
        ia, ib = ja, jb
    if ia < na:
        res.extend(a[ia:])
    if ib < nb:
        res.extend(b[ib:])
    if reverse:
        res.reverse()
    return res


def _gen_array(con: Constraint, n: int, ctx: Dict,
               force_min=False, force_max=False, name: str = "") -> List[int]:
    lo, hi = _int_bounds(con.lo, con.hi, ctx, name)

    if con.permutation:
        arr = list(range(1, n + 1))
        if not force_min: random.shuffle(arr)
        return arr

    if con.distinct:
        pool_size = hi - lo + 1
        if pool_size >= n:
            arr = random.sample(range(lo, hi + 1), n)
        else:
            arr = [lo + i % pool_size for i in range(n)]
    else:
        if force_min: arr = [lo] * n
        elif force_max: arr = [hi] * n
        else: arr = _rand_ints(lo, hi, n)

    if con.sorted_asc:  arr = _sorted_list(arr, False)
    if con.sorted_desc: arr = _sorted_list(arr, True)
    return arr


def _gen_graph(N: int, M: int, con: Constraint,
               w_con: Constraint, ctx: Dict) -> List[Tuple]:

    max_edges = N * (N - 1) // 2
    M = min(M, max_edges)
    edges: set = set()
    attempts = 0

    if con.connected and M >= N - 1:
        perm = list(range(1, N + 1)); random.shuffle(perm)
        for i in range(1, N):
            u, v = perm[i], perm[random.randint(0, i - 1)]
            if u > v: u, v = v, u
            edges.add((u, v))

    while len(edges) < M and attempts < M * 20:
        u = random.randint(1, N); v = random.randint(1, N)
        if u == v and not con.self_loop: attempts += 1; continue
        if u > v: u, v = v, u
        if (u, v) in edges and not con.multi_edge: attempts += 1; continue
        edges.add((u, v)); attempts += 1

    result = []
    for (u, v) in list(edges)[:M]:
        if con.weighted:
            w = _rint(w_con.lo, w_con.hi, ctx)
            result.append((u, v, w))
        else:
            result.append((u, v))
    random.shuffle(result)
    return result

def _gen_tree(N: int, con: Constraint, w_con: Constraint, ctx: Dict) -> List[Tuple]:

    edges = []
    for i in range(2, N + 1):
        parent = random.randint(1, i - 1)
        u, v = (i, parent) if random.random() < 0.5 else (parent, i)
        if con.weighted:
            w = _rint(w_con.lo, w_con.hi, ctx)
            edges.append((u, v, w))
        else:
            edges.append((u, v))
    return edges


class _NoGC:




    def __enter__(self):
        self._was = gc.isenabled()
        if self._was:
            gc.disable()
        return self

    def __exit__(self, *exc):
        if self._was:
            gc.enable()
        return False


class SchemaGenerator:


    def generate_tests(
        self,
        schema: InputSchema,
        subtask: SubtaskConfig,
        stop_flag=None,
        progress_cb=None,
    ) -> List[TestCase]:

        tests: List[TestCase] = []
        tid = 1
        total = subtask.total_tests()

        def _make(edge_kind=""):
            return self._gen_one(schema, subtask, edge_kind=edge_kind)

        self._stop_flag = stop_flag
        try:
            with _NoGC():
                return self._generate_tests_body(schema, subtask, stop_flag, progress_cb, tests, tid, total, _make)
        except GenerationCancelled:
            return tests
        finally:
            self._stop_flag = None

    def _generate_tests_body(self, schema, subtask, stop_flag, progress_cb, tests, tid, total, _make):

        for _ in range(subtask.edge_min):
            if stop_flag and stop_flag(): break
            inp, err = _make("min")
            tc = TestCase(tid, subtask_id=0, subtask_name=subtask.name,
                          input_data=inp, is_edge=True, edge_kind="min", error=err)
            tests.append(tc); tid += 1
            if progress_cb: progress_cb(len(tests), total)

        for _ in range(subtask.edge_max):
            if stop_flag and stop_flag(): break
            inp, err = _make("max")
            tc = TestCase(tid, 0, subtask.name, inp, is_edge=True, edge_kind="max", error=err)
            tests.append(tc); tid += 1
            if progress_cb: progress_cb(len(tests), total)

        for i in range(subtask.edge_special):
            if stop_flag and stop_flag(): break
            kinds = ["sorted","perm","palindrome","single","boundary"]
            kind = kinds[i % len(kinds)]
            inp, err = _make(f"special:{kind}")
            tc = TestCase(tid, 0, subtask.name, inp, is_edge=True, edge_kind=kind, error=err)
            tests.append(tc); tid += 1
            if progress_cb: progress_cb(len(tests), total)

        for _ in range(subtask.num_tests):
            if stop_flag and stop_flag(): break
            inp, err = _make("")
            tc = TestCase(tid, 0, subtask.name, inp, error=err)
            tests.append(tc); tid += 1
            if progress_cb: progress_cb(len(tests), total)

        return tests

    def _gen_one(self, schema: InputSchema, subtask: SubtaskConfig,
                  edge_kind: str = "") -> Tuple[str, str]:
        with _NoGC():
            return self._gen_one_body(schema, subtask, edge_kind)

    def _gen_one_body(self, schema: InputSchema, subtask: SubtaskConfig,
                      edge_kind: str = "") -> Tuple[str, str]:

        ctx: Dict[str, Any] = {}
        lines: List[str] = []
        force_min = (edge_kind == "min")
        force_max = (edge_kind == "max")


        self._con_cache: Dict[int, Constraint] = {}

        try:
            if schema.has_T:
                if schema.T_var in subtask.constraints:
                    t_con = subtask.constraints[schema.T_var]
                    try: T_lo = int(_eval(t_con.lo, ctx))
                    except: T_lo = schema.T_range[0]
                    try: T_hi = int(_eval(t_con.hi, ctx))
                    except: T_hi = schema.T_range[1]
                else:
                    T_lo, T_hi = schema.T_range
                T = T_lo if force_min else (T_hi if force_max else random.randint(T_lo, T_hi))
                lines.append(str(T))
                ctx[schema.T_var] = T
                for _ in range(T):
                    self._gen_node(schema.root, subtask, ctx, lines, force_min, force_max, edge_kind)
            else:
                self._gen_node(schema.root, subtask, ctx, lines, force_min, force_max, edge_kind)
        except GenerationCancelled:
            raise
        except ConstraintError as e:
            lines.append("")
            return _join_chunked("\n", lines), f"{GEN_ERR_PREFIX}: {e}"
        except Exception as e:
            lines.append("")
            return _join_chunked("\n", lines), str(e)

        lines.append("")
        return _join_chunked("\n", lines), ""

    def _gen_node(self, node: SchemaNode, subtask: SubtaskConfig,
                   ctx: Dict, lines: List[str],
                   force_min: bool, force_max: bool, edge_kind: str):

        kind = node.kind
        con = (self._effective_con(node, subtask)
               if kind in (NodeKind.SCALAR, NodeKind.ARRAY, NodeKind.ARRAY_NL,
                           NodeKind.MATRIX, NodeKind.GRAPH, NodeKind.TREE, NodeKind.STRING)
               else None)

        if kind == NodeKind.ROOT:
            for child in node.children:
                self._gen_node(child, subtask, ctx, lines, force_min, force_max, edge_kind)

        elif kind == NodeKind.SCALAR:
            val = self._gen_scalar(node, con, ctx, force_min, force_max, edge_kind)
            ctx[node.name] = val
            lines.append(str(val))

        elif kind == NodeKind.LINE:
            toks = []
            for child in node.children:
                val = self._gen_scalar(child, self._effective_con(child, subtask),
                                       ctx, force_min, force_max, edge_kind)
                ctx[child.name] = val
                toks.append(str(val))
            lines.append(" ".join(toks))

        elif kind == NodeKind.ARRAY:
            N = max(1, int(_eval(node.count_expr, ctx)))
            if force_min: N = max(1, int(_eval(con.lo if con.lo.isdigit() else "1", ctx)))
            if force_max: N = max(N, int(_eval(node.count_expr, ctx)))
            if node.tok_type == TokenType.STRING:
                words = [_gen_str(con, ctx) for _ in range(N)]
                ctx[node.name + "_n"] = N
                lines.append(_join_chunked(" ", words))
                _free_list(words)
            elif node.tok_type == TokenType.CHAR:
                ctx[node.name + "_n"] = N
                lines.append(self._char_array_text(con, N, force_min, force_max, " "))
            else:
                ctx[node.name + "_n"] = N
                lines.append(self._num_array_text(node, con, N, ctx, force_min, force_max, " "))

        elif kind == NodeKind.ARRAY_NL:
            N = max(1, int(_eval(node.count_expr, ctx)))


            if node.tok_type == TokenType.STRING:
                for _ in range(N): lines.append(_gen_str(con, ctx))
            elif node.tok_type == TokenType.CHAR:
                lines.append(self._char_array_text(con, N, force_min, force_max, "\n"))
            else:
                lines.append(self._num_array_text(node, con, N, ctx, force_min, force_max, "\n"))

        elif kind == NodeKind.MATRIX:
            N = max(1, int(_eval(node.count_expr, ctx)))
            M = max(1, int(_eval(node.count_expr2, ctx)))
            for _ in range(N):
                if node.tok_type == TokenType.STRING:
                    row = [_gen_str(con, ctx) for _ in range(M)]
                    lines.append(" ".join(row))
                elif node.tok_type == TokenType.CHAR:
                    row = _gen_char_array(con, M, force_min, force_max)
                    lines.append(" ".join(row))
                else:
                    lines.append(self._num_array_text(node, con, M, ctx, force_min, force_max, " "))

        elif kind == NodeKind.GRAPH:
            N = max(1, int(_eval(node.count_expr, ctx)))
            M = max(0, int(_eval(node.count_expr2, ctx)))
            lines.append(f"{N} {M}")
            ctx["n"] = N; ctx["m"] = M
            w_con = Constraint(lo=con.weight_lo, hi=con.weight_hi)
            edges = _gen_graph(N, M, con, w_con, ctx)
            if edges:
                lines.append(_join_chunked("\n", [" ".join(map(str, e)) for e in edges]))

        elif kind == NodeKind.TREE:
            N = max(2, int(_eval(node.count_expr, ctx)))
            lines.append(str(N))
            ctx["n"] = N
            w_con = Constraint(lo=con.weight_lo, hi=con.weight_hi)
            edges = _gen_tree(N, con, w_con, ctx)
            if edges:
                lines.append(_join_chunked("\n", [" ".join(map(str, e)) for e in edges]))

        elif kind == NodeKind.STRING:
            s = _gen_str(con, ctx, force_min, force_max)
            ctx[node.name] = s
            lines.append(s)

        elif kind == NodeKind.REPEAT:
            N = max(1, int(_eval(node.count_expr, ctx)))
            stop = getattr(self, "_stop_flag", None)
            for it in range(N):
                if stop is not None and it & 0x3FFF == 0x3FFF and stop():
                    raise GenerationCancelled()
                iter_ctx = ctx.copy()
                for child in node.children:
                    self._gen_node(child, subtask, iter_ctx, lines,
                                   force_min, force_max, edge_kind)

        elif kind == NodeKind.QUERY:
            Q = max(1, int(_eval(node.count_expr, ctx)))
            if force_min: Q = 1
            if force_max: Q = int(_eval(node.count_expr, ctx))
            lines.append(str(Q))
            ctx[node.name + "_q"] = Q
            stop = getattr(self, "_stop_flag", None)
            for it in range(Q):
                if stop is not None and it & 0x3FFF == 0x3FFF and stop():
                    raise GenerationCancelled()
                iter_ctx = ctx.copy()
                for child in node.children:
                    self._gen_node(child, subtask, iter_ctx, lines,
                                   force_min, force_max, edge_kind)

        elif kind == NodeKind.BRANCH:
            if not node.branches: return
            if edge_kind == "min":   idx = 0
            elif edge_kind == "max": idx = len(node.branches) - 1
            else:                    idx = random.randrange(len(node.branches))
            cond, branch_nodes = node.branches[idx]
            ctx[node.branch_var] = idx + 1
            for child in branch_nodes:
                self._gen_node(child, subtask, ctx, lines, force_min, force_max, edge_kind)

    def _gen_scalar(self, node: SchemaNode, con: Constraint, ctx: Dict,
                     force_min: bool, force_max: bool, edge_kind: str) -> Any:
        tt = node.tok_type
        if tt == TokenType.INT:
            if force_min or force_max:
                lo, hi = _int_bounds(con.lo, con.hi, ctx, node.name)
                return lo if force_min else hi
            return _rint(con.lo, con.hi, ctx, node.name)
        elif tt == TokenType.FLOAT:
            if force_min or force_max:
                lo, hi = _float_bounds(con.lo, con.hi, ctx, node.name)
                return lo if force_min else hi
            return _rfloat(con.lo, con.hi, ctx, con.decimals, node.name)
        elif tt == TokenType.CHAR:
            cs = _charset(con.charset, con.charset_custom if hasattr(con,'charset_custom') else "")
            idx = 0 if force_min else (len(cs)-1 if force_max else random.randrange(len(cs)))
            return cs[idx]
        else:
            return _gen_str(con, ctx, force_min, force_max)

    def _int_array_text(self, con: Constraint, n: int, ctx: Dict,
                        force_min: bool, force_max: bool, sep: str, name: str = "") -> str:



        if not (con.permutation or con.distinct or con.sorted_asc or con.sorted_desc
                or force_min or force_max):
            lo, hi = _int_bounds(con.lo, con.hi, ctx, name)
            return _rand_int_text(lo, hi, n, sep, getattr(self, "_stop_flag", None))
        if n > _CHUNK:
            _ensure_capacity(n * 16)
        arr = _gen_array(con, n, ctx, force_min, force_max, name)
        text = _int_list_text(arr, sep)
        _free_list(arr)
        return text

    def _num_array_text(self, node: SchemaNode, con: Constraint, n: int, ctx: Dict,
                        force_min: bool, force_max: bool, sep: str) -> str:
        if node.tok_type != TokenType.FLOAT:
            return self._int_array_text(con, n, ctx, force_min, force_max, sep, node.name)

        lo, hi = _float_bounds(con.lo, con.hi, ctx, node.name)
        dec = max(0, int(con.decimals))
        if force_min or force_max:
            v = lo if force_min else hi
            vals = [v] * n
        else:
            vals = [random.uniform(lo, hi) for _ in range(n)]
        if con.sorted_asc or con.sorted_desc:
            vals.sort(reverse=con.sorted_desc)
        return _join_chunked(sep, [f"{v:.{dec}f}" for v in vals])

    def _char_array_text(self, con: Constraint, n: int, force_min: bool, force_max: bool, sep: str) -> str:
        if force_min or force_max:
            return sep.join(_gen_char_array(con, n, force_min, force_max))
        cs = _charset(con.charset, con.charset_custom)
        return _rand_char_text(cs, n, sep, getattr(self, "_stop_flag", None))

    def _effective_con(self, node: SchemaNode, subtask: SubtaskConfig) -> Constraint:
        if node.name not in subtask.constraints:
            return node.constraint
        cache = getattr(self, "_con_cache", None)
        if cache is not None:
            hit = cache.get(id(node))
            if hit is not None:
                return hit
        base = node.constraint.clone()
        over = subtask.constraints[node.name]
        if over.lo: base.lo = over.lo
        if over.hi: base.hi = over.hi
        if over.len_lo: base.len_lo = over.len_lo
        if over.len_hi: base.len_hi = over.len_hi
        textual = node.tok_type in (TokenType.CHAR, TokenType.STRING) or node.kind == NodeKind.STRING


        if over.charset and (textual or over.charset != "lower"): base.charset = over.charset
        if over.charset_custom: base.charset_custom = over.charset_custom
        if over.palindrome: base.palindrome = over.palindrome
        if over.sorted_asc:  base.sorted_asc  = True
        if over.sorted_desc: base.sorted_desc = True
        if over.distinct:    base.distinct    = True
        if over.permutation: base.permutation = True
        if over.weighted:    base.weighted    = True
        if over.connected:   base.connected   = True
        if cache is not None:
            cache[id(node)] = base
        return base


def find_constraint_problems(schema: InputSchema,
                             subtasks: Optional[List[SubtaskConfig]] = None) -> List[Dict[str, Any]]:




    if not schema or not schema.root:
        return []
    all_names = set()

    def _collect(node: SchemaNode):
        if node.name:
            all_names.add(node.name)
        for c in node.children:
            _collect(c)
        for _cond, branch in node.branches or []:
            for c in branch:
                _collect(c)
    _collect(schema.root)
    if schema.has_T:
        all_names.add(schema.T_var)

    gen = SchemaGenerator()
    problems: List[Dict[str, Any]] = []
    seen_msgs = set()
    sks = subtasks or [SubtaskConfig(name="", constraints={})]

    for sk in sks:
        def need(expr, owner: str, what: str, defined: set):
            for nm in _expr_names(expr):
                if nm in defined:
                    continue
                low = nm.lower()
                if sum(1 for d in defined if d.lower() == low) == 1:
                    continue
                if nm in all_names or any(a.lower() == low for a in all_names):
                    msg = f"{owner}: {what} dùng '{nm}' nhưng {nm} được đọc sau {owner}"
                else:
                    msg = f"{owner}: {what} dùng '{nm}' nhưng Input không có biến {nm}"
                from_sk = bool(sk.name) and owner in sk.constraints
                key = (msg, sk.name if from_sk else None)
                if key in seen_msgs:
                    continue
                seen_msgs.add(key)
                problems.append({"msg": (f"[{sk.name}] " if from_sk and len(sks) > 1 else "") + msg,
                                 "var": owner, "subtask": sk.name if from_sk else None})

        def value_bounds(node: SchemaNode, con: Constraint, owner: str, defined: set):
            if node.tok_type in (TokenType.INT, TokenType.FLOAT):
                need(con.lo, owner, "giới hạn dưới", defined)
                need(con.hi, owner, "giới hạn trên", defined)
            elif node.tok_type == TokenType.STRING:
                need(con.len_lo, owner, "độ dài nhỏ nhất", defined)
                need(con.len_hi, owner, "độ dài lớn nhất", defined)

        def walk(node: SchemaNode, defined: set):
            k = node.kind
            if k == NodeKind.ROOT:
                for c in node.children:
                    walk(c, defined)
            elif k == NodeKind.SCALAR:
                value_bounds(node, gen._effective_con(node, sk), node.name, defined)
                defined.add(node.name)
            elif k == NodeKind.LINE:
                for c in node.children:
                    walk(c, defined)
            elif k in (NodeKind.ARRAY, NodeKind.ARRAY_NL):
                need(node.count_expr, node.name, "số phần tử", defined)
                value_bounds(node, gen._effective_con(node, sk), node.name, defined)
                defined.add(node.name + "_n")
            elif k == NodeKind.MATRIX:
                need(node.count_expr, node.name, "số hàng", defined)
                need(node.count_expr2, node.name, "số cột", defined)
                value_bounds(node, gen._effective_con(node, sk), node.name, defined)
            elif k == NodeKind.STRING:
                con = gen._effective_con(node, sk)
                need(con.len_lo, node.name, "độ dài nhỏ nhất", defined)
                need(con.len_hi, node.name, "độ dài lớn nhất", defined)
                defined.add(node.name)
            elif k == NodeKind.GRAPH:
                defined.update(("n", "m"))
            elif k == NodeKind.TREE:
                defined.add("n")
            elif k in (NodeKind.REPEAT, NodeKind.QUERY):
                need(node.count_expr, node.name or "nhóm lặp", "số lần lặp", defined)
                if k == NodeKind.QUERY:
                    defined.add(node.name + "_q")
                inner = set(defined)
                for c in node.children:
                    walk(c, inner)
            elif k == NodeKind.BRANCH:
                defined.add(node.branch_var)
                for _cond, branch in node.branches or []:
                    for c in branch:
                        walk(c, defined)

        start = {schema.T_var} if schema.has_T else set()
        walk(schema.root, start)
    return problems


def schema_to_text(schema: InputSchema) -> str:

    lines = []
    if schema.file_in:  lines.append(f"# Input file:  {schema.file_in}")
    if schema.file_out: lines.append(f"# Output file: {schema.file_out}")
    if schema.has_T:
        lines.append(f"{schema.T_var}: int[{schema.T_range[0]}, {schema.T_range[1]}]  # số test case")
        lines.append(f"--- mỗi test case: ---")
    lines += _node_to_lines(schema.root, indent=0)
    if schema.confidence < 0.8:
        lines.append(f"\n# ⚠ Độ tin cậy phân tích: {schema.confidence*100:.0f}% - nên kiểm tra lại")
    for w in schema.warnings:
        lines.append(f"# ⚠ {w}")
    return "\n".join(lines)

def _node_to_lines(node: SchemaNode, indent: int) -> List[str]:
    pad = "  " * indent
    lines = []
    kind = node.kind

    if kind == NodeKind.ROOT:
        for c in node.children:
            lines += _node_to_lines(c, indent)

    elif kind == NodeKind.SCALAR:
        con = node.constraint
        lines.append(f"{pad}{node.name}: {node.tok_type.value}[{con.lo}, {con.hi}]"
                     + (f"  # {node.comment}" if node.comment else ""))

    elif kind == NodeKind.LINE:
        parts = []
        for c in node.children:
            con = c.constraint
            if c.tok_type == TokenType.INT:
                parts.append(f"{c.name}:int[{con.lo},{con.hi}]")
            elif c.tok_type == TokenType.FLOAT:
                parts.append(f"{c.name}:float[{con.lo},{con.hi}]")
            elif c.tok_type == TokenType.STRING:
                parts.append(f"{c.name}:str[len={con.len_lo}..{con.len_hi},cs={con.charset}]")
            else:
                parts.append(f"{c.name}:char[{con.charset}]")
        lines.append(f"{pad}{' '.join(parts)}" + (f"  # {node.comment}" if node.comment else ""))

    elif kind in (NodeKind.ARRAY, NodeKind.ARRAY_NL):
        con = node.constraint
        flags = []
        if con.sorted_asc:  flags.append("sorted↑")
        if con.sorted_desc: flags.append("sorted↓")
        if con.permutation: flags.append("perm")
        if con.distinct:    flags.append("distinct")
        nl = " (mỗi phần tử 1 dòng)" if kind == NodeKind.ARRAY_NL else ""
        if node.tok_type == TokenType.STRING:
            type_desc = f"str[len={con.len_lo}..{con.len_hi},cs={con.charset}]"
        elif node.tok_type == TokenType.FLOAT:
            type_desc = f"float[{con.lo},{con.hi}]"
        elif node.tok_type == TokenType.CHAR:
            type_desc = f"char[cs={con.charset}]"
        else:
            type_desc = f"int[{con.lo},{con.hi}]"
        lines.append(f"{pad}{node.name}: {type_desc} × {node.count_expr}{nl}"
                     + (f"  [{','.join(flags)}]" if flags else "")
                     + (f"  # {node.comment}" if node.comment else ""))

    elif kind == NodeKind.MATRIX:
        con = node.constraint
        if node.tok_type == TokenType.STRING:
            type_desc = f"str[len={con.len_lo}..{con.len_hi},cs={con.charset}]"
        elif node.tok_type == TokenType.FLOAT:
            type_desc = f"float[{con.lo},{con.hi}]"
        elif node.tok_type == TokenType.CHAR:
            type_desc = f"char[cs={con.charset}]"
        else:
            type_desc = f"int[{con.lo},{con.hi}]"
        lines.append(f"{pad}{node.name}: {type_desc} × {node.count_expr}×{node.count_expr2}"
                     + (f"  # {node.comment}" if node.comment else ""))

    elif kind == NodeKind.GRAPH:
        con = node.constraint
        flags = []
        if con.connected: flags.append("connected")
        if con.weighted:  flags.append(f"weighted[{con.weight_lo},{con.weight_hi}]")
        if con.dag:       flags.append("DAG")
        lines.append(f"{pad}graph: N={node.count_expr} M={node.count_expr2}"
                     + (f" [{','.join(flags)}]" if flags else ""))

    elif kind == NodeKind.TREE:
        con = node.constraint
        flag = " weighted" if con.weighted else ""
        lines.append(f"{pad}tree: N={node.count_expr}{flag}")

    elif kind == NodeKind.STRING:
        con = node.constraint
        flags = []
        if con.palindrome: flags.append("palindrome")
        lines.append(f"{pad}{node.name}: string[len={con.len_lo}..{con.len_hi}, cs={con.charset}]"
                     + (f" [{','.join(flags)}]" if flags else ""))

    elif kind == NodeKind.REPEAT:
        lines.append(f"{pad}repeat {node.count_expr} lần:")
        for c in node.children:
            lines += _node_to_lines(c, indent + 1)

    elif kind == NodeKind.QUERY:
        lines.append(f"{pad}{node.name}: int[1, {node.count_expr}]  # số query")
        lines.append(f"{pad}mỗi query:")
        for c in node.children:
            lines += _node_to_lines(c, indent + 1)

    elif kind == NodeKind.BRANCH:
        lines.append(f"{pad}🔀 Branch: {node.branch_var[:40]}")
        for i, (cond, children) in enumerate(node.branches):
            label = f"{pad}  [{i+1}] {cond}:"
            lines.append(label)
            for c in children:
                lines += _node_to_lines(c, indent + 2)

    return lines
