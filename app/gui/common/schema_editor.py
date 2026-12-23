from __future__ import annotations
import tkinter as tk
from tkinter import messagebox
from typing import List, Optional

from ...core.models import (
    InputSchema, SchemaNode, NodeKind, TokenType, Constraint, SchemaSource
)
from ..theme import theme
from ..widgets import (
    lbl, Btn, Check, Radio, Card, Dialog, entry, field, choice, popup_menu, scrolled_frame,
    text_box, font, px, icon_char, icon_font,
)
from .templates import QUICK_TEMPLATES, TEMPLATE_HINTS, _TMPLS, _schema_preview_lines
from .numfmt import format_range


def T(): return theme.t


CHARSET_OPTIONS = [
    ("lower", "Chữ thường (a-z)"),
    ("upper", "Chữ HOA (A-Z)"),
    ("mixed", "Chữ thường và chữ HOA"),
    ("digits", "Chữ số (0-9)"),
    ("binary", "Chỉ gồm 0 và 1"),
    ("alpha_num", "Chữ và số"),
    ("brackets", "Dấu ngoặc ( ) [ ] { }"),
    ("printable", "Mọi ký tự in được"),
    ("custom", "Tự nhập các ký tự..."),
]
CHARSET_LABEL = dict(CHARSET_OPTIONS)

KIND_LABELS = {
    NodeKind.SCALAR:   "Một giá trị",
    NodeKind.LINE:     "Nhiều giá trị trên cùng một dòng",
    NodeKind.ARRAY:    "Dãy số trên một dòng",
    NodeKind.ARRAY_NL: "Dãy giá trị, mỗi giá trị một dòng",
    NodeKind.MATRIX:   "Bảng số (n hàng, m cột)",
    NodeKind.GRAPH:    "Đồ thị",
    NodeKind.TREE:     "Cây",
    NodeKind.STRING:   "Chuỗi ký tự",
    NodeKind.REPEAT:   "Nhóm dòng lặp lại nhiều lần",
    NodeKind.QUERY:    "Danh sách câu hỏi (truy vấn)",
    NodeKind.BRANCH:   "Rẽ nhánh theo điều kiện",
}
KIND_HELP = {
    NodeKind.SCALAR:   "Ví dụ: số n ở đầu file.",
    NodeKind.LINE:     "Ví dụ: dòng \"n m\" gồm hai số cách nhau bởi dấu cách.",
    NodeKind.ARRAY:    "Ví dụ: n số viết trên cùng một dòng.",
    NodeKind.ARRAY_NL: "Ví dụ: n dòng, mỗi dòng một giá trị hoặc một xâu.",
    NodeKind.MATRIX:   "Ví dụ: n dòng, mỗi dòng m số.",
    NodeKind.GRAPH:    "Ví dụ: n đỉnh, m cạnh, mỗi cạnh một dòng \"u v\".",
    NodeKind.TREE:     "Ví dụ: n đỉnh, n-1 cạnh, mỗi cạnh một dòng \"u v\".",
    NodeKind.STRING:   "Ví dụ: một xâu ký tự viết trên một dòng.",
    NodeKind.REPEAT:   "Ví dụ: lặp q lần, mỗi lần đọc một dòng.",
    NodeKind.QUERY:    "Ví dụ: q câu hỏi ở cuối file.",
    NodeKind.BRANCH:   "Dạng dữ liệu phụ thuộc vào một giá trị đọc trước đó.",
}
TOK_OPTIONS = [("int", "Số nguyên"), ("float", "Số thực"), ("char", "Một ký tự"), ("string", "Chuỗi ký tự")]


def charset_text(con: Constraint) -> str:
    if con.charset == "custom" and con.charset_custom:
        return f"chỉ gồm các ký tự: {con.charset_custom}"
    label = CHARSET_LABEL.get(con.charset, con.charset)

    return label[:1].lower() + label[1:]


def elem_label(n: SchemaNode) -> str:

    if n.kind in (NodeKind.ARRAY, NodeKind.ARRAY_NL):
        return f"{n.name}[i]"
    if n.kind == NodeKind.MATRIX:
        return f"{n.name}[i][j]"
    return n.name


def describe_node(n: SchemaNode) -> str:

    con = n.constraint
    parts: List[str] = []
    el = elem_label(n)

    def val() -> str:
        if n.tok_type == TokenType.CHAR:
            return f"mỗi phần tử là 1 ký tự, {charset_text(con)}"
        if n.tok_type == TokenType.STRING:
            return f"mỗi phần tử là chuỗi, {format_range(con.len_lo, con.len_hi, 'độ dài')}, {charset_text(con)}"
        if n.tok_type == TokenType.FLOAT:
            return f"{format_range(con.lo, con.hi, el)} ({con.decimals} chữ số sau dấu phẩy)"
        return format_range(con.lo, con.hi, el)

    k = n.kind
    if k == NodeKind.SCALAR:
        if n.tok_type == TokenType.CHAR:
            parts.append(f"1 ký tự, {charset_text(con)}")
        elif n.tok_type == TokenType.STRING:
            parts.append(f"chuỗi, {format_range(con.len_lo, con.len_hi, 'độ dài')}, {charset_text(con)}")
        elif n.tok_type == TokenType.FLOAT:
            parts.append(f"{format_range(con.lo, con.hi, n.name)} ({con.decimals} chữ số sau dấu phẩy)")
        else:
            parts.append(format_range(con.lo, con.hi, n.name))
    elif k in (NodeKind.ARRAY, NodeKind.ARRAY_NL):
        parts += [f"{n.count_expr} phần tử", val()]
        for flag, text in [(con.sorted_asc, "tăng dần"), (con.sorted_desc, "giảm dần"),
                           (con.permutation, "là hoán vị"), (con.distinct, "không trùng nhau")]:
            if flag:
                parts.append(text)
    elif k == NodeKind.MATRIX:
        parts += [f"bảng {n.count_expr} hàng x {n.count_expr2} cột", val()]
    elif k in (NodeKind.GRAPH, NodeKind.TREE):
        if k == NodeKind.GRAPH:
            parts.append(f"{n.count_expr} đỉnh, {n.count_expr2} cạnh")
        else:
            parts.append(f"{n.count_expr} đỉnh, {n.count_expr}-1 cạnh")
        if con.connected:
            parts.append("liên thông")
        if con.weighted:
            parts.append(f"có trọng số, {format_range(con.weight_lo, con.weight_hi, 'w')}")
    elif k == NodeKind.STRING:
        parts += [f"chuỗi, {format_range(con.len_lo, con.len_hi, 'độ dài')}", charset_text(con)]
        if con.palindrome:
            parts.append("đối xứng")
    elif k in (NodeKind.REPEAT, NodeKind.QUERY):
        parts.append(f"lặp {n.count_expr} lần, mỗi lần gồm {len(n.children)} mục")
    elif k == NodeKind.BRANCH:
        parts.append(f"phụ thuộc vào {n.branch_var}")
    if n.comment:
        parts.append(f"ghi chú: {n.comment}")
    return "  ·  ".join(parts) if parts else "-"


def describe_child(c: SchemaNode) -> str:


    con = c.constraint
    if c.tok_type == TokenType.CHAR:
        return f"ký tự, {charset_text(con)}"
    if c.tok_type == TokenType.STRING:
        return f"chuỗi, {format_range(con.len_lo, con.len_hi, 'độ dài')}, {charset_text(con)}"
    if c.tok_type == TokenType.FLOAT:
        return f"số thực, {format_range(con.lo, con.hi, c.name)}, {con.decimals} chữ số sau dấu phẩy"
    return f"số nguyên, {format_range(con.lo, con.hi, c.name)}"


class SchemaEditorPanel(tk.Frame):
    KIND_LABELS = KIND_LABELS

    def __init__(self, parent, schema: InputSchema, on_change=None, **kw):
        t = T()
        kw.setdefault("bg", t["bg_root"])
        super().__init__(parent, **kw)
        self._bg = kw["bg"]
        self.schema = schema
        self.on_change = on_change
        self._node_cards = []
        self._build()

    def _build(self):
        t = T()
        bg = self._bg

        bar = tk.Frame(self, bg=bg)
        bar.pack(fill="x", pady=(0, 12))
        self._btn_tpl = Btn(bar, "Mẫu có sẵn", cmd=self._template_menu, style="secondary", icon="layout-sidebar")
        self._btn_tpl.pack(side="left")
        Btn(bar, "Thêm biến", cmd=self._add_node, style="primary", icon="plus").pack(side="left", padx=(8, 0))
        self._btn_more = Btn(bar, icon="dots", cmd=self._more_menu, style="quiet", tooltip="Khác")
        self._btn_more.pack(side="left", padx=(8, 0))
        self._conf_lbl = tk.Label(bar, text="", bg=bg, font=font("small_b"))
        self._conf_lbl.pack(side="right")

        card = Card(self, title="Format Input", pad=18)
        card.pack(fill="x", pady=(0, 12))
        body = card.body
        pf, self._preview_txt = text_box(body, height=4, wrap="none", hscroll=False)
        pf.pack(fill="x")

        mt = tk.Frame(body, bg=t["bg_panel"])
        mt.pack(fill="x", pady=(12, 0))
        self._has_t = tk.BooleanVar(value=self.schema.has_T)
        Check(mt, "Nhiều test trong một file (T)", self._has_t,
              command=self._on_t_toggle, bg=t["bg_panel"]).pack(side="left")
        self._t_rng = tk.Frame(mt, bg=t["bg_panel"])
        self._t_lo = tk.StringVar(value=str(self.schema.T_range[0]))
        self._t_hi = tk.StringVar(value=str(self.schema.T_range[1]))
        for sv in (self._t_lo, self._t_hi):
            sv.trace_add("write", lambda *_: self._on_t_change())
        lbl(self._t_rng, "T từ", bg=t["bg_panel"]).pack(side="left", padx=(20, 6))
        entry(self._t_rng, self._t_lo, width=6, mono=True).pack(side="left")
        lbl(self._t_rng, "đến", bg=t["bg_panel"]).pack(side="left", padx=6)
        entry(self._t_rng, self._t_hi, width=8, mono=True).pack(side="left")
        if self.schema.has_T:
            self._t_rng.pack(side="left")

        head = tk.Frame(self, bg=bg)
        head.pack(fill="x", pady=(4, 8))
        tk.Label(head, text="Biến", bg=bg, fg=t["fg_bright"],
                 font=font("heading")).pack(side="left")
        self._filter_row = tk.Frame(head, bg=bg)
        self._node_filter = tk.StringVar()
        lbl(self._filter_row, "Tìm biến:", bg=bg, fg="fg_sec").pack(side="left", padx=(0, 6))
        entry(self._filter_row, self._node_filter, width=16, mono=True).pack(side="left")
        self._node_filter.trace_add("write", lambda *_: self._apply_node_filter())

        _, self._nodes_frame = scrolled_frame(self, "bg_root")
        self._rebuild()

    def _template_menu(self):
        items = []
        for name, _ in QUICK_TEMPLATES:
            fn = _TMPLS[name]
            items.append((f"{name}  -  {TEMPLATE_HINTS.get(name, '')}", lambda f=fn: self._apply_template(f())))
        popup_menu(self._btn_tpl, items)

    def _more_menu(self):
        popup_menu(self._btn_more, [
            ("Xóa ghi chú của tất cả biến", self._clear_node_comments),
            None,
            ("Xóa tất cả biến (làm lại từ đầu)", self._reset),
        ])

    def _rebuild(self):
        self._update_preview()
        pct = int(self.schema.confidence * 100)
        if self.schema.source == SchemaSource.AUTO and self.schema.confidence < 1.0:
            t = T()
            if pct >= 80:
                self._conf_lbl.configure(text=f"Tự nhận dạng: {pct}%", fg=t["fg_success"])
            else:
                self._conf_lbl.configure(text=f"Tự nhận dạng: {pct}% - cần kiểm tra",
                                         fg=t["fg_warning"])
        else:
            self._conf_lbl.configure(text="")
        for w in self._nodes_frame.winfo_children():
            w.destroy()
        self._node_cards = []
        for i, node in enumerate(self.schema.root.children):
            self._make_node_card(node, i)
        if len(self.schema.root.children) > 8:
            self._filter_row.pack(side="right")
        else:
            self._filter_row.pack_forget()
        self._apply_node_filter()
        if not self.schema.root.children:
            t = T()
            box = tk.Frame(self._nodes_frame, bg=self._bg)
            box.pack(fill="x", pady=24)
            tk.Label(box, text="Chưa có biến", bg=self._bg, fg=t["fg_bright"], font=font("subheading")).pack()
            tk.Label(box, text="Chọn mẫu hoặc thêm biến.", bg=self._bg,
                     fg=t["fg_sec"], font=font("body")).pack(pady=(4, 0))

    def _update_preview(self):
        lines = _schema_preview_lines(self.schema)
        self._preview_txt.configure(state="normal")
        self._preview_txt.delete("1.0", tk.END)
        self._preview_txt.insert("1.0", "\n".join(lines) if lines else "(chưa có biến nào)")
        self._preview_txt.configure(state="disabled", height=max(3, min(9, len(lines) or 1)))

    def _make_node_card(self, node: SchemaNode, idx: int):
        t = T()
        card = tk.Frame(self._nodes_frame, bg=t["bg_panel"], highlightthickness=1,
                        highlightbackground=t["border"])
        card.pack(fill="x", pady=4)
        names = " ".join(c.name for c in node.children) if node.kind == NodeKind.LINE else node.name
        self._node_cards.append((f"{names} {node.kind.value} {KIND_LABELS.get(node.kind, '')}".lower(), card))

        inner = tk.Frame(card, bg=t["bg_panel"])
        inner.pack(fill="x", padx=16, pady=12)
        top = tk.Frame(inner, bg=t["bg_panel"])
        top.pack(fill="x")
        title = tk.Frame(top, bg=t["bg_panel"])
        title.pack(side="left", fill="x", expand=True)
        tk.Label(title, text=KIND_LABELS.get(node.kind, node.kind.value), bg=t["bg_panel"],
                 fg=t["fg_sec"], font=font("small_b")).pack(anchor="w")
        tk.Label(title, text=self._node_name(node), bg=t["bg_panel"], fg=t["fg_bright"],
                 font=font("mono", 13, "bold")).pack(anchor="w", pady=(2, 0))

        ctrl = tk.Frame(top, bg=t["bg_panel"])
        ctrl.pack(side="right")
        if idx < len(self.schema.root.children) - 1:
            Btn(ctrl, icon="arrow-down", cmd=lambda i=idx: self._move(i, 1), style="quiet", size="sm", tooltip="Xuống", bg=t["bg_panel"]).pack(side="left")
        if idx > 0:
            Btn(ctrl, icon="arrow-up", cmd=lambda i=idx: self._move(i, -1), style="quiet", size="sm", tooltip="Lên", bg=t["bg_panel"]).pack(side="left")
        if node.kind != NodeKind.LINE:
            Btn(ctrl, icon="pencil", cmd=lambda n=node: self._edit_node(n), style="secondary", size="sm", tooltip="Sửa", bg=t["bg_panel"]).pack(side="left", padx=(4, 0))
        Btn(ctrl, icon="trash", cmd=lambda i=idx: self._del_node(i), style="quiet_danger", size="sm", tooltip="Xóa", bg=t["bg_panel"]).pack(side="left", padx=(4, 0))

        if node.kind == NodeKind.LINE:
            self._render_line_children(inner, node, 0)
        else:
            d = tk.Label(inner, text=describe_node(node), bg=t["bg_panel"], fg=t["fg_main"], font=font("body"),
                         anchor="w", justify="left")
            d.pack(anchor="w", fill="x", pady=(8, 0))
            inner.bind("<Configure>", lambda e, d=d: d.configure(wraplength=max(240, e.width - 4)))
            if node.kind in (NodeKind.REPEAT, NodeKind.QUERY, NodeKind.BRANCH):
                self._render_group_children(inner, node, 1)

    def _child_row(self, parent, name: str, desc: str, edit_cmd, indent: int):
        t = T()
        bg = t["bg_panel"]
        cf = tk.Frame(parent, bg=bg)
        cf.pack(fill="x", pady=(8, 0), padx=(indent * px(22), 0))
        tk.Label(cf, text=name, bg=bg, fg=t["fg_bright"], font=font("mono", 11, "bold"),
                 width=max(8, len(name) + 1), anchor="w").pack(side="left")
        tk.Label(cf, text=desc, bg=bg, fg=t["fg_main"], font=font("body"), anchor="w",
                 justify="left").pack(side="left", padx=4)
        Btn(cf, icon="pencil", cmd=edit_cmd, style="secondary", size="sm", tooltip="Sửa", bg=bg).pack(side="right")

    def _render_line_children(self, parent, line: SchemaNode, indent: int):
        for child in line.children:
            self._child_row(parent, child.name, describe_child(child),
                            lambda c=child: self._edit_node(c, scalar_only=True), indent)

    def _render_group_children(self, parent, node: SchemaNode, indent: int):


        t = T()
        groups = node.branches if node.kind == NodeKind.BRANCH else [(None, node.children)]
        for cond, kids in groups:
            ind = indent
            if cond is not None:
                tk.Label(parent, text=f"{cond}:", bg=t["bg_panel"], fg=t["fg_sec"], font=font("small_b"),
                         anchor="w").pack(fill="x", pady=(8, 0), padx=(indent * px(22), 0))
                ind += 1
            for ch in kids:
                if ch.kind == NodeKind.LINE:
                    self._render_line_children(parent, ch, ind)
                    continue
                desc = describe_child(ch) if ch.kind == NodeKind.SCALAR else describe_node(ch)
                self._child_row(parent, self._node_name(ch), desc,
                                lambda c=ch: self._edit_node(c, scalar_only=c.kind == NodeKind.SCALAR), ind)
                if ch.kind in (NodeKind.REPEAT, NodeKind.QUERY, NodeKind.BRANCH):
                    self._render_group_children(parent, ch, ind + 1)

    @staticmethod
    def _node_name(n: SchemaNode) -> str:
        k = n.kind
        if k == NodeKind.SCALAR:   return n.name
        if k == NodeKind.LINE:     return "  ".join(c.name for c in n.children)
        if k == NodeKind.ARRAY:    return f"{n.name}[1..{n.count_expr}]"
        if k == NodeKind.ARRAY_NL: return f"{n.name}[1..{n.count_expr}]"
        if k == NodeKind.MATRIX:   return f"{n.name}  ({n.count_expr} x {n.count_expr2})"
        if k == NodeKind.GRAPH:    return f"{n.name}  (n={n.count_expr}, m={n.count_expr2})"
        if k == NodeKind.TREE:     return f"{n.name}  (n={n.count_expr})"
        if k == NodeKind.STRING:   return n.name
        if k == NodeKind.REPEAT:   return f"{n.name}  (lặp {n.count_expr} lần)"
        if k == NodeKind.QUERY:    return f"{n.name}  ({n.count_expr} câu hỏi)"
        return n.name or n.kind.value

    def _apply_template(self, schema: InputSchema):
        if self.schema.root.children:
            if not messagebox.askyesno("Dùng mẫu này?",
                                       "Các biến hiện tại sẽ được thay bằng mẫu bạn vừa chọn.\nBạn muốn tiếp tục?",
                                       parent=self):
                return
        self.schema.root = schema.root
        self.schema.has_T = schema.has_T
        self.schema.T_range = schema.T_range
        self.schema.source = SchemaSource.MANUAL
        self._has_t.set(schema.has_T)
        self._t_lo.set(str(schema.T_range[0]))
        self._t_hi.set(str(schema.T_range[1]))
        if schema.has_T:
            self._t_rng.pack(side="left")
        else:
            self._t_rng.pack_forget()
        self._rebuild()
        self._notify()

    def _on_t_toggle(self):
        self.schema.has_T = self._has_t.get()
        if self.schema.has_T:
            self._t_rng.pack(side="left")
        else:
            self._t_rng.pack_forget()
        self._rebuild()
        self._notify()

    def _on_t_change(self):
        from ...core.analyzer import _parse_const_num
        try:
            lo = _parse_const_num(self._t_lo.get())
            hi = _parse_const_num(self._t_hi.get())
            if lo is not None and hi is not None:
                self.schema.T_range = (int(lo), int(hi))
                self._notify()
        except Exception:
            pass

    def _add_node(self):
        NodeDialog(self, None, self._on_node_saved)

    def _edit_node(self, n, scalar_only: bool = False):
        NodeDialog(self, n, lambda nn: self._on_node_edited(n, nn), scalar_only=scalar_only)

    def _on_node_saved(self, n):
        self.schema.root.children.append(n)
        self._rebuild()
        self._notify()

    def _on_node_edited(self, old, new):
        def replace(nodes):
            for i, c in enumerate(nodes):
                if c.id == old.id:
                    nodes[i] = new
                    return True
                if replace(c.children):
                    return True
                if any(replace(branch) for _cond, branch in (c.branches or [])):
                    return True
            return False
        replace(self.schema.root.children)
        self._rebuild()
        self._notify()

    def _del_node(self, idx):
        if messagebox.askyesno("Xóa biến", "Bạn muốn xóa biến này khỏi dữ liệu vào?", parent=self):
            self.schema.root.children.pop(idx)
            self._rebuild()
            self._notify()

    def _move(self, idx, d):
        lst = self.schema.root.children
        j = idx + d
        if 0 <= j < len(lst):
            lst[idx], lst[j] = lst[j], lst[idx]
        self._rebuild()
        self._notify()

    def _reset(self):
        if messagebox.askyesno("Làm lại từ đầu", "Xóa tất cả biến hiện có?", parent=self):
            self.schema.root.children = []
            self._rebuild()
            self._notify()

    def _notify(self):
        if self.on_change:
            self.on_change(self.schema)

    def _apply_node_filter(self):
        q = self._node_filter.get().strip().lower() if hasattr(self, "_node_filter") else ""
        for name, card in self._node_cards:
            if not q or q in name:
                card.pack_configure(fill="x", pady=4)
            else:
                card.pack_forget()

    def _clear_node_comments(self):
        if not self.schema.root.children:
            return
        if messagebox.askyesno("Xóa ghi chú", "Xóa ghi chú của tất cả biến?", parent=self):
            for node in self.schema.root.children:
                node.comment = ""
            self._rebuild()
            self._notify()


class NodeDialog(Dialog):


    def __init__(self, parent, node: Optional[SchemaNode], on_save, scalar_only: bool = False):
        super().__init__(parent, "Thêm biến" if node is None else "Sửa biến",
                         width=780, height=780)
        self._node = node or SchemaNode()
        self._on_save = on_save

        self._scalar_only = scalar_only
        self._init_vars()
        self._build()
        self.add_buttons(primary=("Lưu", self._save), secondary=("Hủy", self.close))

    def _init_vars(self):
        con = self._node.constraint
        self._kind = tk.StringVar(value=self._node.kind.value)
        self._name_v = tk.StringVar(value=self._node.name)
        self._tok = tk.StringVar(value=self._node.tok_type.value)
        self._lo = tk.StringVar(value=con.lo)
        self._hi = tk.StringVar(value=con.hi)
        self._decimals = tk.StringVar(value=str(con.decimals))
        self._len_lo = tk.StringVar(value=con.len_lo)
        self._len_hi = tk.StringVar(value=con.len_hi)
        self._charset = tk.StringVar(value=con.charset)
        self._charset_custom = tk.StringVar(value=con.charset_custom)
        self._count = tk.StringVar(value=self._node.count_expr)
        self._count2 = tk.StringVar(value=self._node.count_expr2)
        self._w_lo = tk.StringVar(value=con.weight_lo)
        self._w_hi = tk.StringVar(value=con.weight_hi)
        self._comment = tk.StringVar(value=self._node.comment)
        self._sorted_asc = tk.BooleanVar(value=con.sorted_asc)
        self._sorted_desc = tk.BooleanVar(value=con.sorted_desc)
        self._distinct = tk.BooleanVar(value=con.distinct)
        self._perm = tk.BooleanVar(value=con.permutation)
        self._palindrome = tk.BooleanVar(value=con.palindrome)
        self._weighted = tk.BooleanVar(value=con.weighted)
        self._connected = tk.BooleanVar(value=con.connected)
        self._dag = tk.BooleanVar(value=con.dag)
        self._self_loop = tk.BooleanVar(value=con.self_loop)
        for v in (self._name_v, self._lo, self._hi, self._decimals, self._len_lo, self._len_hi,
                  self._charset_custom, self._count, self._count2, self._w_lo, self._w_hi):
            v.trace_add("write", lambda *_: self._refresh_preview())
        for v in (self._sorted_asc, self._sorted_desc, self._distinct, self._perm, self._palindrome,
                  self._connected, self._dag, self._self_loop, self._comment):
            v.trace_add("write", lambda *_: self._refresh_preview())
        self._weighted.trace_add("write", lambda *_: self._refresh_fields())

    def _build(self):
        t = T()
        b = self.body
        bg = t["bg_panel"]

        if not self._scalar_only:
            f, s = field(b, "Loại")
            f.pack(fill="x", pady=(0, 4))
            opts = [(k.value, KIND_LABELS[k]) for k in KIND_LABELS if k != NodeKind.ROOT]
            choice(s, self._kind, opts, width=40, command=self._refresh_fields).pack(anchor="w")
        self._kind_help = tk.Label(b, text="", bg=bg, fg=t["fg_sec"], font=font("small"), anchor="w",
                                   justify="left")
        self._kind_help.pack(anchor="w", pady=(0, 14))

        f, s = field(b, "Tên biến")
        f.pack(fill="x", pady=(0, 14))
        entry(s, self._name_v, width=22, mono=True).pack(anchor="w")

        self._tok_holder = tk.Frame(b, bg=bg)
        self._tok_holder.pack(fill="x")
        self._dyn = tk.Frame(b, bg=bg)
        self._dyn.pack(fill="x")

        tk.Frame(b, bg=t["border"], height=1).pack(fill="x", pady=(16, 12))
        tk.Label(b, text="Xem trước", bg=bg, fg=t["fg_bright"], font=font("body_b")).pack(anchor="w")
        pf, self._preview = text_box(b, height=4, wrap="none", hscroll=False)
        pf.pack(fill="x", pady=(6, 0))
        self._build_dyn()
        self._refresh_preview()

    def _section(self, title, hint=""):
        t = T()
        bg = t["bg_panel"]
        tk.Frame(self._dyn, bg=t["border"], height=1).pack(fill="x", pady=(14, 12))
        tk.Label(self._dyn, text=title, bg=bg, fg=t["fg_bright"], font=font("subheading")).pack(anchor="w")
        if hint:
            tk.Label(self._dyn, text=hint, bg=bg, fg=t["fg_sec"], font=font("small"), justify="left",
                     anchor="w").pack(anchor="w", pady=(2, 0))

    def _row(self):
        r = tk.Frame(self._dyn, bg=T()["bg_panel"])
        r.pack(fill="x", pady=6)
        return r

    def _pair(self, row, label, var, width=14, mono=True):
        bg = T()["bg_panel"]
        f = tk.Frame(row, bg=bg)
        f.pack(side="left", padx=(0, 18))
        tk.Label(f, text=label, bg=bg, fg=T()["fg_main"], font=font("body")).pack(anchor="w")
        entry(f, var, width=width, mono=mono).pack(anchor="w", pady=(4, 0))

    def _charset_picker(self, show_palindrome: bool):
        bg = T()["bg_panel"]
        r = self._row()
        f = tk.Frame(r, bg=bg)
        f.pack(side="left", padx=(0, 18))
        tk.Label(f, text="Ký tự được dùng", bg=bg, fg=T()["fg_main"], font=font("body")).pack(anchor="w")
        choice(f, self._charset, CHARSET_OPTIONS, width=26, command=self._refresh_fields).pack(anchor="w", pady=(4, 0))
        if self._charset.get() == "custom":
            self._pair(r, "Các ký tự (viết liền nhau)", self._charset_custom, 18)
        if show_palindrome:
            r2 = self._row()
            Check(r2, "Palindrome", self._palindrome, bg=bg).pack(anchor="w")

    def _build_dyn(self):
        for w in self._tok_holder.winfo_children():
            w.destroy()
        for w in self._dyn.winfo_children():
            w.destroy()
        t = T()
        bg = t["bg_panel"]
        kind = NodeKind(self._kind.get())
        tok = self._tok.get()
        self._kind_help.configure(text=KIND_HELP.get(kind, ""))

        no_tok = (NodeKind.GRAPH, NodeKind.TREE, NodeKind.REPEAT, NodeKind.QUERY, NodeKind.BRANCH)
        if kind not in no_tok:
            tk.Label(self._tok_holder, text="Kiểu giá trị", bg=bg, fg=t["fg_bright"], font=font("body_b")).pack(anchor="w")
            r = tk.Frame(self._tok_holder, bg=bg)
            r.pack(anchor="w", pady=(6, 0))
            for v, l in TOK_OPTIONS:
                Radio(r, l, self._tok, v, command=self._refresh_fields, bg=bg).pack(side="left", padx=(0, 22))

        if tok in ("int", "float") and kind not in no_tok and kind != NodeKind.STRING:
            self._section("Khoảng giá trị", "Nhập số, tên biến (n) hoặc 1e9, 10^9.")
            r = self._row()
            self._pair(r, "Từ", self._lo, 14)
            self._pair(r, "Đến", self._hi, 14)
            if tok == "float":
                r = self._row()
                self._pair(r, "Số chữ số sau dấu phẩy", self._decimals, 6)

        if tok == "string" or kind == NodeKind.STRING:
            self._section("Chuỗi ký tự")
            r = self._row()
            self._pair(r, "Độ dài từ", self._len_lo, 8)
            self._pair(r, "đến", self._len_hi, 10)
            self._charset_picker(True)
        elif tok == "char" and kind not in no_tok:
            self._section("Ký tự")
            self._charset_picker(False)

        size_labels = {
            NodeKind.ARRAY: ("Số phần tử", ""), NodeKind.ARRAY_NL: ("Số dòng", ""),
            NodeKind.MATRIX: ("Số hàng", "Số cột"), NodeKind.GRAPH: ("Số đỉnh", "Số cạnh"),
            NodeKind.TREE: ("Số đỉnh", ""), NodeKind.REPEAT: ("Số lần lặp", ""),
            NodeKind.QUERY: ("Số câu hỏi", ""),
        }
        if kind in size_labels:
            self._section("Kích thước")
            r = self._row()
            l1, l2 = size_labels[kind]
            self._pair(r, l1, self._count, 14)
            if kind in (NodeKind.MATRIX, NodeKind.GRAPH):
                self._pair(r, l2, self._count2, 14)

        if kind in (NodeKind.ARRAY, NodeKind.ARRAY_NL):
            self._section("Tính chất")
            r = self._row()
            for txt, var in [("Tăng dần", self._sorted_asc), ("Giảm dần", self._sorted_desc),
                             ("Không trùng nhau", self._distinct), ("Là hoán vị", self._perm)]:
                Check(r, txt, var, bg=bg).pack(side="left", padx=(0, 22))

        if kind in (NodeKind.GRAPH, NodeKind.TREE):
            self._section("Tính chất")
            r = self._row()
            for txt, var in [("Liên thông", self._connected), ("Có trọng số", self._weighted),
                             ("DAG", self._dag)]:
                Check(r, txt, var, bg=bg).pack(side="left", padx=(0, 22))
            if kind == NodeKind.GRAPH:
                r = self._row()
                Check(r, "Cho phép khuyên (self-loop)", self._self_loop, bg=bg).pack(anchor="w")
            if self._weighted.get():
                r = self._row()
                self._pair(r, "Trọng số từ", self._w_lo, 10)
                self._pair(r, "đến", self._w_hi, 12)

        self._section("Ghi chú")
        r = self._row()
        entry(r, self._comment).pack(fill="x")

    def _refresh_fields(self, *_):
        try:
            self._build_dyn()
            self._refresh_preview()
        except tk.TclError:
            pass

    def _refresh_preview(self, *_):
        try:
            n = self._make_node()
            tmp = InputSchema(source=SchemaSource.MANUAL, root=SchemaNode(kind=NodeKind.ROOT))
            tmp.root.children = [n]
            text = "\n".join(_schema_preview_lines(tmp)) or "(trống)"
        except Exception:
            text = "(chưa xem trước được)"
        try:
            self._preview.configure(state="normal")
            self._preview.delete("1.0", tk.END)
            self._preview.insert("1.0", text)
            self._preview.configure(state="disabled", height=max(2, min(6, text.count("\n") + 1)))
        except tk.TclError:
            pass

    def _make_node(self) -> SchemaNode:
        n = self._node.clone()
        n.kind = NodeKind(self._kind.get())
        n.name = self._name_v.get().strip() or "var"
        n.tok_type = TokenType(self._tok.get())
        n.count_expr = self._count.get().strip() or "n"
        n.count_expr2 = self._count2.get().strip() or "m"
        n.comment = self._comment.get().strip()
        con = n.constraint
        for attr, sv in [("lo", self._lo), ("hi", self._hi), ("len_lo", self._len_lo),
                         ("len_hi", self._len_hi), ("weight_lo", self._w_lo), ("weight_hi", self._w_hi)]:
            try: setattr(con, attr, sv.get())
            except Exception: pass
        for attr, bv in [("sorted_asc", self._sorted_asc), ("sorted_desc", self._sorted_desc),
                         ("distinct", self._distinct), ("permutation", self._perm),
                         ("palindrome", self._palindrome), ("weighted", self._weighted),
                         ("connected", self._connected), ("dag", self._dag),
                         ("self_loop", self._self_loop)]:
            try: setattr(con, attr, bv.get())
            except Exception: pass
        try: con.charset = self._charset.get()
        except Exception: pass
        try: con.charset_custom = self._charset_custom.get()
        except Exception: pass
        try: con.decimals = max(0, int(self._decimals.get().strip() or 6))
        except Exception: pass
        return n

    def _save(self):
        try:
            node = self._make_node()
        except Exception as e:
            self.notice.show("Chưa lưu được", "error", detail=str(e))
            return
        self._on_save(node)
        self.close()
