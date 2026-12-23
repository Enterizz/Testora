from __future__ import annotations
import tkinter as tk
import copy
from tkinter import messagebox
from typing import Dict, List, Optional, Tuple

from ...core.models import (
    InputSchema, SchemaNode, NodeKind, TokenType, Constraint, SubtaskConfig
)
from ...core.schema import SchemaGenerator
from ..theme import theme, blend
from ..widgets import (
    lbl, Btn, Check, Radio, Card, Dialog, entry, field, choice, font, tip, HelpDot, px, icon_char, icon_font,
)
from ..kit import chip
from .schema_editor import CHARSET_OPTIONS, charset_text, elem_label
from .numfmt import format_range, format_num


def T(): return theme.t


def duplicate_subtask(subtasks, idx):

    if idx < 0 or idx >= len(subtasks):
        raise IndexError("Subtask không còn tồn tại.")
    duplicate = copy.deepcopy(subtasks[idx])
    base = f"{subtasks[idx].name} (Copy)"
    existing = {s.name.casefold() for s in subtasks}
    name, suffix = base, 2
    while name.casefold() in existing:
        name = f"{base} {suffix}"
        suffix += 1
    duplicate.name = name
    return duplicate


KIND_TITLES = {"int": "Số", "float": "Số", "array": "Dãy số", "string": "Chuỗi ký tự",
               "matrix": "Bảng số", "graph": "Đồ thị", "tree": "Cây", "char": "Ký tự"}


TYPE_LABELS = {"int": "Số nguyên", "float": "Số thực", "char": "Ký tự", "string": "Chuỗi"}


def var_kind_for(node_kind: NodeKind, tok: TokenType) -> str:

    if node_kind == NodeKind.MATRIX:
        return "char" if tok == TokenType.CHAR else "matrix"
    if tok == TokenType.CHAR:
        return "char"
    if tok == TokenType.STRING or node_kind == NodeKind.STRING:
        return "string"
    if node_kind in (NodeKind.ARRAY, NodeKind.ARRAY_NL):
        return "array"
    return "int"


def type_options(node: Optional[SchemaNode]) -> List[Tuple[str, str]]:

    if node is None or node.kind not in (NodeKind.SCALAR, NodeKind.STRING, NodeKind.ARRAY,
                                         NodeKind.ARRAY_NL, NodeKind.MATRIX):
        return []
    keys = ["int", "float", "char"] + ([] if node.kind == NodeKind.MATRIX else ["string"])
    return [(k, TYPE_LABELS[k]) for k in keys]


def set_var_type(schema: Optional[InputSchema], name: str, tok: TokenType) -> None:

    if not schema:
        return

    def walk(node: SchemaNode):
        if node.name == name and node.kind in (NodeKind.SCALAR, NodeKind.STRING, NodeKind.ARRAY,
                                               NodeKind.ARRAY_NL, NodeKind.MATRIX):
            node.tok_type = tok
            if node.kind == NodeKind.STRING and tok != TokenType.STRING:
                node.kind = NodeKind.SCALAR
        for c in node.children:
            walk(c)
        for _cond, branch in node.branches or []:
            for c in branch:
                walk(c)
    walk(schema.root)


def schema_vars(schema: Optional[InputSchema]) -> List[Tuple[str, str, Optional[SchemaNode]]]:


    result: List[Tuple[str, str, Optional[SchemaNode]]] = []
    if not schema:
        return result
    seen = set()
    if schema.has_T:
        seen.add(schema.T_var)
        result.append((schema.T_var, "int", None))

    def add(node: SchemaNode, kind: str):
        if node.name not in seen:
            seen.add(node.name)
            result.append((node.name, kind, node))

    def walk(node: SchemaNode):
        k = node.kind
        if k in (NodeKind.ROOT, NodeKind.LINE, NodeKind.REPEAT, NodeKind.QUERY):
            for c in node.children:
                walk(c)
        elif k in (NodeKind.SCALAR, NodeKind.ARRAY, NodeKind.ARRAY_NL, NodeKind.STRING, NodeKind.MATRIX):
            add(node, var_kind_for(k, node.tok_type))
        elif k in (NodeKind.GRAPH, NodeKind.TREE):
            add(node, "graph" if k == NodeKind.GRAPH else "tree")
        elif k == NodeKind.BRANCH:
            for _, children in (node.branches or []):
                for c in children:
                    walk(c)
    walk(schema.root)
    return result


def _var_defaults(kind: str, node: Optional[SchemaNode], schema: InputSchema) -> dict:

    if node is None:
        return {"lo": str(schema.T_range[0]), "hi": str(schema.T_range[1]), "tok": "int"}
    con = node.constraint
    k = node.kind
    if kind == "char":
        d = {"charset": con.charset, "custom": con.charset_custom}
        if k == NodeKind.MATRIX:
            d.update(rows=node.count_expr, cols=node.count_expr2)
        elif k in (NodeKind.ARRAY, NodeKind.ARRAY_NL):
            d["count"] = node.count_expr
        return d
    if kind == "string":
        d = {"len_lo": con.len_lo, "len_hi": con.len_hi, "charset": con.charset,
             "custom": con.charset_custom, "palindrome": con.palindrome}
        if k in (NodeKind.ARRAY, NodeKind.ARRAY_NL):
            d["count"] = node.count_expr
        return d
    if kind == "array":
        return {"lo": con.lo, "hi": con.hi, "count": node.count_expr, "tok": node.tok_type.value,
                "sorted_asc": con.sorted_asc, "sorted_desc": con.sorted_desc,
                "distinct": con.distinct, "permutation": con.permutation}
    if kind == "matrix":
        return {"lo": con.lo, "hi": con.hi, "tok": node.tok_type.value,
                "rows": node.count_expr, "cols": node.count_expr2}
    if kind in ("graph", "tree"):
        return {"n": node.count_expr, "m": node.count_expr2,
                "weighted": con.weighted, "connected": con.connected}
    return {"lo": con.lo, "hi": con.hi, "decimals": str(con.decimals), "tok": node.tok_type.value}


def var_kinds(schema: Optional[InputSchema]) -> Dict[str, str]:
    return {name: kind for name, kind, _ in schema_vars(schema)}


def subtask_preview_parts(sk: SubtaskConfig, schema: Optional[InputSchema]) -> List[str]:



    if not schema:
        return [format_range(c.lo, c.hi, k) for k, c in sk.constraints.items()]
    gen = SchemaGenerator()
    entries: List[dict] = []
    for name, kind, node in schema_vars(schema):
        if node is None:
            con = sk.constraints.get(name)
            lo, hi = (con.lo, con.hi) if con else schema.T_range
            entries.append(_range_entry(name, str(lo), str(hi), var=name))
            continue
        con = gen._effective_con(node, sk)
        label = elem_label(node)
        if kind == "char":
            text = charset_text(con)
            entries.append({"names": [label], "key": ("char", text), "render": lambda ns, t=text: f"{', '.join(ns)}: {t}"})
        elif kind == "string":
            suffix = f", {charset_text(con)}" + (", đối xứng" if con.palindrome else "")
            entries.append(_range_entry(f"|{label}|", con.len_lo, con.len_hi, suffix=suffix, tag="str"))
        elif kind in ("graph", "tree"):
            flags = [t for f, t in ((con.connected and kind == "graph", "liên thông"),
                                    (con.weighted, "có trọng số")) if f]
            if flags:
                entries.append({"names": [name], "key": None, "render": lambda ns, f=flags: f"{ns[0]}: {', '.join(f)}"})
        else:
            suffix = ""
            if kind == "array":
                flags = [t for f, t in ((con.sorted_asc, "tăng dần"), (con.sorted_desc, "giảm dần"),
                                        (con.distinct, "khác nhau"), (con.permutation, "hoán vị")) if f]
                if flags:
                    suffix = f" ({', '.join(flags)})"
            entries.append(_range_entry(label, con.lo, con.hi, suffix=suffix,
                                        var=name if node.kind == NodeKind.SCALAR else None))
    return compress_preview(entries)


def _range_entry(label: str, lo, hi, suffix: str = "", var: Optional[str] = None, tag: str = "range") -> dict:
    lo, hi = str(lo).strip(), str(hi).strip()
    return {"names": [label], "key": (tag, lo, hi, suffix), "lo": lo, "hi": hi, "var": var,
            "render": lambda ns: format_range(lo, hi, ", ".join(ns)) + suffix}


def compress_preview(entries: List[dict]) -> List[str]:





    used = [False] * len(entries)
    out: List[Tuple[int, str]] = []


    for i, e in enumerate(entries):
        if used[i] or not e.get("var") or e["lo"] == e["hi"]:
            continue
        chain, cur = [i], i
        while True:
            nxt = next((j for j in range(cur + 1, len(entries))
                        if not used[j] and j not in chain and entries[j].get("var")
                        and entries[j]["lo"] == entries[cur]["var"] and entries[j]["hi"] == e["hi"]
                        and not entries[j]["key"][3]), None)
            if nxt is None:
                break
            chain.append(nxt)
            cur = nxt
        if len(chain) > 1 and not e["key"][3]:
            for j in chain:
                used[j] = True
            names = " ≤ ".join(entries[j]["names"][0] for j in chain)
            out.append((i, f"{format_num(e['lo'])} ≤ {names} ≤ {format_num(e['hi'])}"))


    groups: Dict[tuple, List[int]] = {}
    for i, e in enumerate(entries):
        if used[i]:
            continue
        key = e["key"] if e["key"] is not None else ("solo", i)
        groups.setdefault(key, []).append(i)
    for idxs in groups.values():
        names = [n for j in idxs for n in entries[j]["names"]]
        out.append((idxs[0], entries[idxs[0]]["render"](names)))
    out.sort(key=lambda p: p[0])
    return [text for _, text in out]


class SubtaskDialog(Dialog):


    def __init__(self, parent, sk, schema, on_save, on_cancel=None):
        super().__init__(parent, "Subtask", width=840, height=800)
        self._sk = sk
        self._schema = schema
        self._on_save = on_save
        self._on_cancel = on_cancel
        self._saved = False
        self._var_cfg: Dict = {}
        self._var_cards = []
        self.type_changes: Dict[str, str] = {}
        self._build()
        self.add_buttons(primary=("Lưu", self._save), secondary=("Hủy", self.close))

    def close(self):
        if not self._saved and self._on_cancel:
            try:
                self._on_cancel()
            except Exception:
                pass
        super().close()

    def _build(self):
        t = T()
        b = self.body
        bg = t["bg_panel"]
        sk = self._sk
        self._name_v = tk.StringVar(value=sk.name)
        self._score = tk.StringVar(value=str(sk.score))
        self._ntests = tk.StringVar(value=str(sk.num_tests))
        self._emin = tk.StringVar(value=str(sk.edge_min))
        self._emax = tk.StringVar(value=str(sk.edge_max))
        self._espec = tk.StringVar(value=str(sk.edge_special))
        self._tl = tk.StringVar(value=str(sk.time_limit))
        self._ml = tk.StringVar(value=str(sk.memory_limit))

        def grid_field(row, col, label, var, width, hint="", help=""):
            f, s = field(row, label, hint, help=help)
            f.grid(row=0, column=col, sticky="nw", padx=(0, 24))
            entry(s, var, width=width, mono=True).pack(anchor="w")
            return f

        tk.Label(b, text="Thông tin chung", bg=bg, fg=t["fg_bright"], font=font("heading")).pack(anchor="w")
        r = tk.Frame(b, bg=bg)
        r.pack(fill="x", pady=(10, 0))
        grid_field(r, 0, "Tên", self._name_v, 24)
        grid_field(r, 1, "Điểm", self._score, 8)

        tk.Label(b, text="Số test", bg=bg, fg=t["fg_bright"], font=font("heading")).pack(anchor="w", pady=(22, 0))
        r = tk.Frame(b, bg=bg)
        r.pack(fill="x", pady=(10, 0))
        grid_field(r, 0, "Test ngẫu nhiên", self._ntests, 7)
        grid_field(r, 1, "Min", self._emin, 7)
        grid_field(r, 2, "Max", self._emax, 7)
        grid_field(r, 3, "Đặc biệt", self._espec, 7, "",
                   help="Các dạng dữ liệu hay gây lỗi: dãy đã sắp xếp, hoán vị, xâu đối xứng, chỉ 1 phần tử, sát biên.")

        tk.Label(b, text="Giới hạn", bg=bg, fg=t["fg_bright"], font=font("heading")).pack(anchor="w", pady=(22, 0))
        r = tk.Frame(b, bg=bg)
        r.pack(fill="x", pady=(10, 0))
        grid_field(r, 0, "Time limit (s)", self._tl, 8)
        grid_field(r, 1, "Memory limit (MB)", self._ml, 8)

        tk.Frame(b, bg=t["border"], height=1).pack(fill="x", pady=(22, 16))
        top = tk.Frame(b, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text="Giới hạn từng biến", bg=bg, fg=t["fg_bright"],
                 font=font("heading")).pack(side="left")
        tk.Frame(b, bg=bg, height=8).pack()

        var_list = self._collect_vars()
        if not var_list:
            box = tk.Frame(b, bg=t["bg_card"], highlightthickness=1, highlightbackground=t["border"])
            box.pack(fill="x")
            tk.Label(box, text="Chưa có Input. Hãy phân tích Input trước.",
                     bg=t["bg_card"], fg=t["fg_main"], font=font("body"), padx=16, pady=14).pack(anchor="w")
        else:
            tools = tk.Frame(b, bg=bg)
            tools.pack(fill="x", pady=(0, 10))
            self._var_filter = tk.StringVar()
            if len(var_list) > 5:
                lbl(tools, "Tìm biến:", fg="fg_sec").pack(side="left", padx=(0, 6))
                entry(tools, self._var_filter, width=16, mono=True).pack(side="left", padx=(0, 12))
            Btn(tools, "Đặt lại tất cả", cmd=self._reset_all_vars, style="quiet", size="sm").pack(side="left")
            self._var_filter.trace_add("write", lambda *_: self._apply_var_filter())
            self._cards_host = tk.Frame(b, bg=bg)
            self._cards_host.pack(fill="x")
            for var_name, node_kind, node, defaults in var_list:
                self._build_var_section(self._cards_host, var_name, node_kind, node, defaults)
            self._apply_var_filter()

    def _collect_vars(self):
        return [(name, kind, node, _var_defaults(kind, node, self._schema))
                for name, kind, node in schema_vars(self._schema)]

    def _build_var_section(self, parent, name: str, kind: str, node: Optional[SchemaNode], defaults: dict):
        t = T()
        card = tk.Frame(parent, bg=t["bg_panel"], highlightthickness=1, highlightbackground=t["border"])
        card.pack(fill="x", pady=5)
        self._var_cards.append((name.lower(), card))
        tok = node.tok_type.value if node is not None else "int"
        self._fill_var_card(card, name, node, tok, kind, defaults)

    def _retype_var(self, card, name: str, node: SchemaNode, tok: str):

        if tok == node.tok_type.value:
            kind = var_kind_for(node.kind, node.tok_type)
            defaults = _var_defaults(kind, node, self._schema)
        else:
            tmp = node.clone()
            tmp.tok_type = TokenType(tok)
            kind = var_kind_for(tmp.kind, tmp.tok_type)
            defaults = _var_defaults(kind, tmp, self._schema)
        self._fill_var_card(card, name, node, tok, kind, defaults)

    def _fill_var_card(self, card, name: str, node: Optional[SchemaNode], tok: str, kind: str, defaults: dict):
        t = T()
        for w in card.winfo_children():
            w.destroy()

        same_type = node is None or tok == node.tok_type.value
        ex_con = self._sk.constraints.get(name) if same_type else None
        cfg = {}
        bg = t["bg_card"]

        ch = tk.Frame(card, bg=bg)
        ch.pack(fill="x")
        if kind == "matrix" or "rows" in defaults:
            shown = f"{name}[i][j]"
        elif kind == "array" or "count" in defaults:
            shown = f"{name}[i]"
        else:
            shown = name
        tk.Label(ch, text=shown, bg=bg, fg=t["fg_bright"], font=font("mono", 12, "bold"),
                 padx=16, pady=8).pack(side="left")
        tok_v = tk.StringVar(value=tok)
        opts = type_options(node)
        if opts:
            choice(ch, tok_v, opts, width=12, dense=True,
                   command=lambda: self.after_idle(
                       lambda: self._retype_var(card, name, node, tok_v.get()))).pack(side="left", padx=(4, 0))
            if not same_type:
                tk.Label(ch, text="đổi kiểu cho cả Input", bg=bg, fg=t["fg_warning"],
                         font=font("small")).pack(side="left", padx=(10, 0))
        else:
            tk.Label(ch, text=KIND_TITLES.get(kind, kind), bg=bg, fg=t["fg_sec"], font=font("small")).pack(side="left")
        Btn(ch, "Đặt lại", cmd=lambda n=name: self._reset_var_to_defaults(n, self._var_cfg[n]["_defaults"]),
            style="quiet", size="sm", bg=bg).pack(side="right", padx=8, pady=4)

        body = tk.Frame(card, bg=t["bg_panel"])
        body.pack(fill="x", padx=16, pady=(12, 14))
        pbg = t["bg_panel"]

        def row():
            r = tk.Frame(body, bg=pbg)
            r.pack(fill="x", pady=5)
            return r

        def pair(r, label, var, width=14):
            f = tk.Frame(r, bg=pbg)
            f.pack(side="left", padx=(0, 18))
            tk.Label(f, text=label, bg=pbg, fg=t["fg_main"], font=font("body")).pack(anchor="w")
            entry(f, var, width=width, mono=True).pack(anchor="w", pady=(4, 0))

        def note(text):
            tk.Label(body, text=text, bg=pbg, fg=t["fg_sec"], font=font("small"), justify="left",
                     anchor="w", wraplength=680).pack(anchor="w", pady=(2, 0))

        def charset_row():
            cs_v = tk.StringVar(value=ex_con.charset if ex_con else defaults.get("charset", "lower"))
            custom_v = tk.StringVar(value=ex_con.charset_custom if ex_con else defaults.get("custom", ""))
            r = row()
            f = tk.Frame(r, bg=pbg)
            f.pack(side="left", padx=(0, 18))
            tk.Label(f, text="Ký tự được dùng", bg=pbg, fg=t["fg_main"], font=font("body")).pack(anchor="w")
            choice(f, cs_v, CHARSET_OPTIONS, width=26).pack(anchor="w", pady=(4, 0))
            cust_holder = tk.Frame(r, bg=pbg)
            pair(cust_holder, "Các ký tự (viết liền nhau)", custom_v, 18)

            def _tg(*_):
                if cs_v.get() == "custom":
                    cust_holder.pack(side="left")
                else:
                    cust_holder.pack_forget()
            cs_v.trace_add("write", _tg)
            _tg()
            return cs_v, custom_v

        def decimals_row():
            dec_v = tk.StringVar(value=(str(ex_con.decimals) if ex_con else defaults.get("decimals", "6")))
            pair(row(), "Số chữ số sau dấu phẩy", dec_v, 6)
            return dec_v

        if kind in ("int", "float"):
            lo_v = tk.StringVar(value=ex_con.lo if ex_con else defaults.get("lo", "1"))
            hi_v = tk.StringVar(value=ex_con.hi if ex_con else defaults.get("hi", "1000000000"))
            r = row()
            pair(r, "Giá trị từ", lo_v)
            pair(r, "đến", hi_v)
            cfg.update({"lo": lo_v, "hi": hi_v})
            if tok == "float":
                cfg["decimals"] = decimals_row()

        elif kind == "char":
            cs_v, custom_v = charset_row()
            if "rows" in defaults:
                note(f"Bảng ký tự {defaults.get('rows', 'n')} x {defaults.get('cols', 'm')}")
            elif "count" in defaults:
                note(f"Số ký tự: {defaults.get('count', 'n')}")
            cfg.update({"charset": cs_v, "custom": custom_v})

        elif kind == "array":
            lo_v = tk.StringVar(value=ex_con.lo if ex_con else defaults.get("lo", "1"))
            hi_v = tk.StringVar(value=ex_con.hi if ex_con else defaults.get("hi", "1000000000"))

            def flag(key, dkey=None):
                return tk.BooleanVar(value=bool(getattr(ex_con, key)) if ex_con else defaults.get(dkey or key, False))
            sa, sd, di, pe = flag("sorted_asc"), flag("sorted_desc"), flag("distinct"), flag("permutation")
            r = row()
            pair(r, "Mỗi phần tử từ", lo_v)
            pair(r, "đến", hi_v)
            if tok == "float":
                cfg["decimals"] = decimals_row()
            r = row()
            tk.Label(r, text="Tính chất", bg=pbg, fg=t["fg_main"], font=font("body")).pack(side="left", padx=(0, 16))
            for text, var in [("Tăng dần", sa), ("Giảm dần", sd), ("Không trùng nhau", di), ("Là hoán vị", pe)]:
                Check(r, text, var, bg=pbg).pack(side="left", padx=(0, 18))
            cfg.update({"lo": lo_v, "hi": hi_v, "sorted_asc": sa, "sorted_desc": sd,
                        "distinct": di, "perm": pe})

        elif kind == "string":
            len_lo_v = tk.StringVar(value=ex_con.len_lo if ex_con else defaults.get("len_lo", "1"))
            len_hi_v = tk.StringVar(value=ex_con.len_hi if ex_con else defaults.get("len_hi", "100"))
            palin_v = tk.BooleanVar(value=ex_con.palindrome if ex_con else defaults.get("palindrome", False))
            r = row()
            pair(r, "Độ dài từ", len_lo_v, 8)
            pair(r, "đến", len_hi_v, 10)
            cs_v, custom_v = charset_row()
            r = row()
            Check(r, "Palindrome", palin_v, bg=pbg).pack(anchor="w")
            if "count" in defaults:
                note(f"Số chuỗi: {defaults.get('count', 'n')}")
            cfg.update({"len_lo": len_lo_v, "len_hi": len_hi_v, "charset": cs_v, "custom": custom_v,
                        "palindrome": palin_v})

        elif kind == "matrix":
            lo_v = tk.StringVar(value=ex_con.lo if ex_con else defaults.get("lo", "0"))
            hi_v = tk.StringVar(value=ex_con.hi if ex_con else defaults.get("hi", "1000000000"))
            r = row()
            pair(r, "Mỗi ô từ", lo_v)
            pair(r, "đến", hi_v)
            if tok == "float":
                cfg["decimals"] = decimals_row()
            note(f"Kích thước bảng: {defaults.get('rows', 'n')} x {defaults.get('cols', 'm')}")
            cfg.update({"lo": lo_v, "hi": hi_v})

        elif kind in ("graph", "tree"):
            weighted_v = tk.BooleanVar(value=ex_con.weighted if ex_con else defaults.get("weighted", False))
            connected_v = tk.BooleanVar(value=ex_con.connected if ex_con else defaults.get("connected", False))
            r = row()
            Check(r, "Có trọng số trên cạnh", weighted_v, bg=pbg).pack(side="left", padx=(0, 22))
            if kind == "graph":
                Check(r, "Đồ thị liên thông", connected_v, bg=pbg).pack(side="left")
            cfg.update({"weighted": weighted_v, "connected": connected_v})

        self._var_cfg[name] = {"kind": kind, "_defaults": defaults, "_node": node, "_card": card,
                               "tok": tok_v, **cfg}

    def _reset_var_to_defaults(self, name: str, defaults: dict):
        cfg = self._var_cfg.get(name)
        if not cfg:
            return
        node = cfg.get("_node")
        if node is not None and cfg["tok"].get() != node.tok_type.value:

            self._retype_var(cfg["_card"], name, node, node.tok_type.value)
            cfg = self._var_cfg[name]
            defaults = cfg["_defaults"]
        if "lo" in cfg: cfg["lo"].set(defaults.get("lo", "1"))
        if "hi" in cfg: cfg["hi"].set(defaults.get("hi", "1e9"))
        if "decimals" in cfg: cfg["decimals"].set(defaults.get("decimals", "6"))
        if "len_lo" in cfg: cfg["len_lo"].set(defaults.get("len_lo", "1"))
        if "len_hi" in cfg: cfg["len_hi"].set(defaults.get("len_hi", "100"))
        if "charset" in cfg: cfg["charset"].set(defaults.get("charset", "lower"))
        if "custom" in cfg: cfg["custom"].set(defaults.get("custom", ""))
        for k in ("sorted_asc", "sorted_desc", "distinct", "perm", "palindrome", "weighted", "connected"):
            if k in cfg:
                cfg[k].set(bool(defaults.get(k if k != "perm" else "permutation", False)))

    def _reset_all_vars(self):
        for var_name, cfg in list(self._var_cfg.items()):
            self._reset_var_to_defaults(var_name, cfg.get("_defaults", {}))

    def _apply_var_filter(self):
        q = self._var_filter.get().strip().lower() if hasattr(self, "_var_filter") else ""
        for name, card in self._var_cards:
            if not q or q in name:
                card.pack_configure(fill="x", pady=5)
            else:
                card.pack_forget()

    def _save(self):
        sk = self._sk
        try:
            new_name = self._name_v.get().strip()
            if not new_name:
                raise ValueError("Hãy đặt tên cho nhóm test.")
            values = dict(
                name=new_name,
                score=int(self._score.get() or 0),
                num_tests=max(0, int(self._ntests.get() or 5)),
                edge_min=max(0, int(self._emin.get() or 1)),
                edge_max=max(0, int(self._emax.get() or 1)),
                edge_special=max(0, int(self._espec.get() or 0)),
                time_limit=float(self._tl.get() or 1.0),
                memory_limit=int(self._ml.get() or 256),
            )
        except ValueError as e:
            msg = str(e)
            if msg.startswith("invalid literal") or msg.startswith("could not convert"):
                msg = "Điểm, số test, thời gian và bộ nhớ phải là số. Hãy kiểm tra lại các ô đã nhập."
            self.notice.show("Chưa lưu được", "error", detail=msg)
            return
        try:
            constraints = {}
            type_changes: Dict[str, str] = {}
            for var_name, cfg in self._var_cfg.items():
                kind = cfg["kind"]
                node = cfg.get("_node")
                if node is not None and cfg["tok"].get() != node.tok_type.value:
                    type_changes[var_name] = cfg["tok"].get()
                con = Constraint()
                if kind in ("int", "float", "array", "matrix"):
                    con.lo = cfg.get("lo", tk.StringVar(value="1")).get().strip() or "1"
                    con.hi = cfg.get("hi", tk.StringVar(value="1e9")).get().strip() or "1e9"
                    if "decimals" in cfg:
                        try: con.decimals = max(0, int(cfg["decimals"].get().strip() or 6))
                        except (ValueError, TypeError): pass
                    if kind == "array":
                        con.sorted_asc = cfg.get("sorted_asc", tk.BooleanVar()).get()
                        con.sorted_desc = cfg.get("sorted_desc", tk.BooleanVar()).get()
                        con.distinct = cfg.get("distinct", tk.BooleanVar()).get()
                        con.permutation = cfg.get("perm", tk.BooleanVar()).get()
                elif kind == "char":
                    con.charset = cfg.get("charset", tk.StringVar(value="lower")).get()
                    con.charset_custom = cfg.get("custom", tk.StringVar()).get().strip()
                elif kind == "string":
                    con.len_lo = cfg.get("len_lo", tk.StringVar(value="1")).get().strip() or "1"
                    con.len_hi = cfg.get("len_hi", tk.StringVar(value="100")).get().strip() or "100"
                    con.charset = cfg.get("charset", tk.StringVar(value="lower")).get()
                    con.charset_custom = cfg.get("custom", tk.StringVar()).get().strip()
                    con.palindrome = cfg.get("palindrome", tk.BooleanVar()).get()
                    con.lo = con.len_lo
                    con.hi = con.len_hi
                elif kind in ("graph", "tree"):
                    con.weighted = cfg.get("weighted", tk.BooleanVar()).get()
                    con.connected = cfg.get("connected", tk.BooleanVar()).get()
                constraints[var_name] = con
        except Exception as e:
            self.notice.show("Chưa lưu được", "error", detail=str(e))
            return
        for k, v in values.items():
            setattr(sk, k, v)
        sk.constraints = constraints
        for var_name, tok in type_changes.items():
            set_var_type(self._schema, var_name, TokenType(tok))
        self.type_changes = type_changes
        self._saved = True
        self._on_save(sk)
        self.close()


class SubtaskPanel(tk.Frame):


    def __init__(self, parent, subtasks, schema, on_change=None, **kw):
        t = T()
        kw.setdefault("bg", t["bg_root"])
        super().__init__(parent, **kw)
        self._bg = kw["bg"]
        self.subtasks = subtasks
        self.schema = schema
        self.on_change = on_change
        self._build()

    def _build(self):
        self._sf = tk.Frame(self, bg=self._bg)
        self._sf.pack(fill="x")
        self._rebuild()

    def set_schema(self, schema, subtasks=None):

        self.schema = schema
        if subtasks is not None:
            self.subtasks = subtasks
        self._rebuild()

    def _rebuild(self):
        t = T()
        for w in self._sf.winfo_children():
            w.destroy()
        for i, sk in enumerate(self.subtasks):
            self._make_card(sk, i)
        if not self.subtasks:
            box = tk.Frame(self._sf, bg=t["bg_panel"], highlightthickness=1, highlightbackground=t["border"])
            box.pack(fill="x", pady=4)
            tk.Label(box, text="Chưa có subtask", bg=t["bg_panel"], fg=t["fg_bright"], font=font("subheading")).pack(pady=(px(24), px(4)))
            tk.Label(box, text="Mỗi bài cần ít nhất một subtask.", bg=t["bg_panel"], fg=t["fg_sec"], font=font("body")).pack(pady=(0, px(24)))

    def _make_card(self, sk: SubtaskConfig, idx: int):
        t = T()
        card = tk.Frame(self._sf, bg=t["bg_panel"], highlightthickness=1, highlightbackground=t["border"])
        card.pack(fill="x", pady=5)
        inner = tk.Frame(card, bg=t["bg_panel"])
        inner.pack(fill="x", padx=px(20), pady=px(16))
        badge = tk.Frame(inner, bg=blend(t["bg_panel"], t["accent"], 0.12))
        badge.pack(side="left")
        bbg = badge.cget("bg")
        tk.Label(badge, text=f"{sk.score:g}", bg=bbg, fg=t["fg_accent"], font=font("stat"), padx=px(22)).pack(pady=(px(8), 0))
        tk.Label(badge, text="điểm", bg=bbg, fg=t["fg_sec"], font=font("small"), padx=px(22)).pack(pady=(0, px(8)))
        mid = tk.Frame(inner, bg=t["bg_panel"])
        mid.pack(side="left", fill="x", expand=True, padx=(px(18), 0))
        tk.Label(mid, text=sk.name, bg=t["bg_panel"], fg=t["fg_bright"], font=font("heading"), anchor="w").pack(anchor="w")
        meta = tk.Frame(mid, bg=t["bg_panel"])
        meta.pack(anchor="w", pady=(6, 0))
        for text, ic in [(f"{sk.total_tests()} test", "flask"), (f"{sk.time_limit:g}s", "clock"), (f"{sk.memory_limit} MB", "cpu")]:
            chip(meta, text, "muted", icon=ic, bg=t["bg_panel"]).pack(side="left", padx=(0, 8))
        parts = subtask_preview_parts(sk, self.schema)
        if parts:
            d = tk.Label(mid, text="   ".join(parts), bg=t["bg_panel"], fg=t["fg_sec"], font=font("mono_s"), anchor="w", justify="left")
            d.pack(anchor="w", fill="x", pady=(8, 0))
            mid.bind("<Configure>", lambda e, d=d: d.configure(wraplength=max(240, e.width - 4)))
        ctrl = tk.Frame(inner, bg=t["bg_panel"])
        ctrl.pack(side="right")
        Btn(ctrl, icon="pencil", cmd=lambda s=sk, i=idx: self._edit(s, i), style="secondary", tooltip="Sửa", bg=t["bg_panel"]).pack(side="left")
        Btn(ctrl, icon="copy", cmd=lambda i=idx: self._duplicate(i), style="quiet", tooltip="Duplicate Subtask", bg=t["bg_panel"]).pack(side="left", padx=(6, 0))
        Btn(ctrl, icon="trash", cmd=lambda i=idx: self._del(i), style="quiet_danger", tooltip="Xóa", bg=t["bg_panel"]).pack(side="left", padx=(6, 0))

    def _duplicate(self, idx):
        if idx < 0 or idx >= len(self.subtasks):
            return
        try:
            duplicate = duplicate_subtask(self.subtasks, idx)
        except Exception as exc:
            messagebox.showerror("Không thể nhân bản subtask", str(exc), parent=self)
            return
        self.subtasks.insert(idx + 1, duplicate)
        self._rebuild()
        if self.on_change:
            self.on_change(self.subtasks)

    def _add(self):
        sk = SubtaskConfig(name=f"Subtask {len(self.subtasks)+1}",
                           score=max(0, 100 - sum(s.score for s in self.subtasks)))
        self.subtasks.append(sk)
        idx = len(self.subtasks) - 1

        def cancel():
            if sk in self.subtasks:
                self.subtasks.remove(sk)
                self._rebuild()
        dlg = SubtaskDialog(self, sk, self.schema, lambda s: self._on_saved(s, idx, dlg), on_cancel=cancel)

    def _edit(self, sk, idx):
        dlg = SubtaskDialog(self, sk, self.schema, lambda s: self._on_saved(s, idx, dlg))

    def _on_saved(self, sk, idx, dlg=None):
        self.subtasks[idx] = sk


        changed = getattr(dlg, "type_changes", {}) or {}
        for other in self.subtasks:
            if other is not sk:
                for name in changed:
                    other.constraints.pop(name, None)
        self._rebuild()
        if self.on_change:
            self.on_change(self.subtasks)

    def _del(self, idx):
        if messagebox.askyesno("Xóa subtask", f"Xóa \"{self.subtasks[idx].name}\"?", parent=self):
            self.subtasks.pop(idx)
            self._rebuild()
            if self.on_change:
                self.on_change(self.subtasks)
