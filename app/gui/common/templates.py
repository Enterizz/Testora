from __future__ import annotations
from typing import List

from ...core.models import (
    InputSchema, SchemaNode, NodeKind, TokenType, Constraint, SchemaSource
)
from .numfmt import format_num

QUICK_TEMPLATES = [
    ("Một số n, rồi dãy n số",       "_tmpl_n_array"),
    ("n số và q câu hỏi",            "_tmpl_nq_queries"),
    ("Bảng số n hàng, m cột",        "_tmpl_matrix"),
    ("Cây",                          "_tmpl_tree"),
    ("Đồ thị",                       "_tmpl_graph"),
    ("Nhiều bộ test, mỗi bộ có dãy", "_tmpl_t_n_array"),
    ("Nhiều bộ test, có câu hỏi",    "_tmpl_t_nq"),
    ("n xâu ký tự",                  "_tmpl_n_strings"),
]

TEMPLATE_HINTS = {
    "Một số n, rồi dãy n số":       "Dòng 1: n.  Dòng 2: n số.",
    "n số và q câu hỏi":            "Dòng 1: n q.  Dòng 2: n số.  Sau đó q dòng, mỗi dòng 1 câu hỏi (l r).",
    "Bảng số n hàng, m cột":        "Dòng 1: n m.  Sau đó n dòng, mỗi dòng m số.",
    "Cây":                          "Dòng 1: n.  Sau đó n-1 dòng, mỗi dòng là một cạnh (u v).",
    "Đồ thị":                       "Dòng 1: n m.  Sau đó m dòng, mỗi dòng là một cạnh (u v).",
    "Nhiều bộ test, mỗi bộ có dãy": "Dòng 1: T (số bộ test).  Mỗi bộ: một dòng n, một dòng n số.",
    "Nhiều bộ test, có câu hỏi":    "Dòng 1: T.  Mỗi bộ: n q, dãy n số, rồi q câu hỏi.",
    "n xâu ký tự":                  "Dòng 1: n.  Sau đó n dòng, mỗi dòng một xâu.",
}

def _mk(kind, name, lo="1", hi="1e9", count="n", count2="m", tok=TokenType.INT, **kw):
    con = Constraint(lo=lo, hi=hi, **kw)
    return SchemaNode(kind=kind, name=name, tok_type=tok,
                      constraint=con, count_expr=count, count_expr2=count2)

def _scalar(name, lo="1", hi="1e9"): return _mk(NodeKind.SCALAR, name, lo, hi)
def _line(*names):
    node = SchemaNode(kind=NodeKind.LINE, name="line")
    node.children = [_scalar(n) for n in names]; return node

def _tmpl_n_array():
    s = InputSchema(source=SchemaSource.MANUAL)
    s.root.children = [_scalar("n","1","100000"), _mk(NodeKind.ARRAY,"a","1","1e9",count="n")]
    return s

def _tmpl_nq_queries():
    s = InputSchema(source=SchemaSource.MANUAL)
    qc = SchemaNode(kind=NodeKind.LINE, name="query_line")
    qc.children = [_scalar("l","1","n"), _scalar("r","1","n")]
    s.root.children = [_line("n","q"), _mk(NodeKind.ARRAY,"a","1","1e9",count="n"),
                       SchemaNode(kind=NodeKind.REPEAT, name="queries", count_expr="q", children=[qc])]
    return s

def _tmpl_matrix():
    s = InputSchema(source=SchemaSource.MANUAL)
    s.root.children = [_line("n","m"), _mk(NodeKind.MATRIX,"a","0","1",count="n",count2="m")]
    return s

def _tmpl_tree():
    s = InputSchema(source=SchemaSource.MANUAL)
    s.root.children = [_scalar("n","2","100000"), _mk(NodeKind.TREE,"tree",count="n")]
    return s

def _tmpl_graph():
    s = InputSchema(source=SchemaSource.MANUAL)
    s.root.children = [_mk(NodeKind.GRAPH,"graph","1","n",count="n",count2="m")]
    return s

def _tmpl_t_n_array():
    s = InputSchema(source=SchemaSource.MANUAL, has_T=True, T_range=(1,10))
    s.root.children = [_scalar("n","1","1000"), _mk(NodeKind.ARRAY,"a","1","1e9",count="n")]
    return s

def _tmpl_t_nq():
    s = InputSchema(source=SchemaSource.MANUAL, has_T=True, T_range=(1,10))
    qc = SchemaNode(kind=NodeKind.LINE, name="query_line")
    qc.children = [_scalar("l","1","n"), _scalar("r","1","n")]
    s.root.children = [_line("n","q"), _mk(NodeKind.ARRAY,"a","1","1e9",count="n"),
                       SchemaNode(kind=NodeKind.REPEAT, name="queries", count_expr="q", children=[qc])]
    return s

def _tmpl_n_strings():
    s = InputSchema(source=SchemaSource.MANUAL)
    s.root.children = [_scalar("n","1","100"),
                       SchemaNode(kind=NodeKind.ARRAY_NL, name="s", tok_type=TokenType.STRING,
                                  constraint=Constraint(len_lo="1",len_hi="100",charset="lower"),
                                  count_expr="n")]
    return s

_TMPLS = {name: globals()[fn] for name, fn in QUICK_TEMPLATES}

def _schema_preview_lines(schema: InputSchema) -> List[str]:
    out = []
    if schema.has_T:
        out.append(f"{schema.T_var}   (số bộ test trong file)")
        out.append("--- lặp lại cho từng bộ test ---")

    def _nl(node: SchemaNode, depth=0) -> List[str]:
        pad = "  " * depth; k = node.kind
        if k == NodeKind.ROOT:
            r = []
            for c in node.children: r += _nl(c, depth)
            return r
        if k == NodeKind.SCALAR:  return [f"{pad}{node.name}"]
        if k == NodeKind.LINE:    return [f"{pad}" + "  ".join(c.name for c in node.children)]
        if k == NodeKind.ARRAY:   return [f"{pad}{node.name}[1..{node.count_expr}]"]
        if k == NodeKind.ARRAY_NL:return [f"{pad}{node.name}[1]", f"{pad}···", f"{pad}{node.name}[{node.count_expr}]"]
        if k == NodeKind.MATRIX:  return [f"{pad}{node.name}[{node.count_expr}×{node.count_expr2}]"]
        if k == NodeKind.GRAPH:   return [f"{pad}N={node.count_expr}  M={node.count_expr2}", f"{pad}u  v  [w]   (lặp M lần)"]
        if k == NodeKind.TREE:    return [f"{pad}N={node.count_expr}", f"{pad}u  v  [w]   (lặp N-1 lần)"]
        if k == NodeKind.STRING:
            return [f"{pad}{node.name}  (chuỗi, dài {format_num(node.constraint.len_lo)}..{format_num(node.constraint.len_hi)})"]
        if k == NodeKind.REPEAT:
            r = [f"{pad}lặp {node.count_expr} lần:"]
            for c in node.children: r += _nl(c, depth+1)
            return r
        if k == NodeKind.BRANCH:
            r = [f"{pad}tùy theo {node.branch_var[:20]}:"]
            for i,(cond,children) in enumerate(node.branches):
                r.append(f"{pad}  nếu {cond[:30]}:")
                for c in children: r += _nl(c, depth+2)
            return r
        return [f"{pad}{node.kind.value}:{node.name}"]

    out += _nl(schema.root)
    return out
