from __future__ import annotations
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .theme import theme, blend, on_color, luminance
from .widgets import (
    T, font, px, text_w, icon_char, icon_font, icon_family, Btn, Notice, Icon, Tooltip, scrolled_frame,
    centered, load_app_logo, _bgof, _SCROLLABLES, _install_wheel, reclaim,
)

TONE_KEY = {"ok": "fg_success", "bad": "fg_error", "warn": "fg_warning", "info": "fg_accent", "muted": "fg_muted"}


def tone_color(tone: str) -> str:


    t = T()
    return t.get(TONE_KEY.get(tone, tone)) or t["fg_muted"]


def chip(parent, text: str, tone: str = "muted", icon: str = "", bg: Optional[str] = None) -> tk.Frame:

    t = T()
    pbg = bg or _bgof(parent)
    col = tone_color(tone)
    cbg = blend(pbg, col, 0.16)
    f = tk.Frame(parent, bg=cbg)
    if icon:
        tk.Label(f, text=icon_char(icon), font=icon_font(14), fg=col, bg=cbg).pack(side="left", padx=(10, 0), pady=4)
    tk.Label(f, text=text, font=font("small_b"), fg=col, bg=cbg).pack(side="left", padx=(6 if icon else 12, 12), pady=4)
    return f


class Tile(tk.Frame):


    def __init__(self, parent, label: str, value: str = "-", icon: str = "", tone: str = "", big: bool = False,
                 bg: Optional[str] = None, compact: bool = False):
        t = T()
        bgc = bg or t["bg_panel"]
        super().__init__(parent, bg=bgc, highlightthickness=1, highlightbackground=t["border"])
        inner = tk.Frame(self, bg=bgc)
        inner.pack(fill="both", expand=True, padx=px(16 if compact else 18), pady=px(8 if compact else 14))
        top = tk.Frame(inner, bg=bgc)
        vfont = font("stat_md" if compact else ("stat_lg" if big else "stat"))
        if compact:
            top.pack(side="left")
            self._val = tk.Label(inner, text=value, font=vfont, fg=tone_color(tone) if tone else t["fg_bright"], bg=bgc)
            self._val.pack(side="right", padx=(px(14), 0))
        else:
            top.pack(fill="x")
            self._val = None
        if icon:
            tk.Label(top, text=icon_char(icon), font=icon_font(18), fg=t["fg_muted"], bg=bgc).pack(side="left", padx=(0, 8))
        tk.Label(top, text=label, font=font("small_b"), fg=t["fg_sec"], bg=bgc).pack(side="left")
        if self._val is None:
            self._val = tk.Label(inner, text=value, font=vfont, fg=tone_color(tone) if tone else t["fg_bright"], bg=bgc, anchor="w")
            self._val.pack(anchor="w", pady=(6, 0))

    def set(self, value: str, tone: str = ""):
        t = T()
        self._val.configure(text=value, fg=tone_color(tone) if tone else t["fg_bright"])


class Stat(tk.Frame):


    def __init__(self, parent, label: str, value: str = "-", tone: str = "", bg: Optional[str] = None,
                 value_role: str = "heading", label_role: str = "small"):
        t = T()
        bgc = bg or _bgof(parent)
        super().__init__(parent, bg=bgc)
        self._val = tk.Label(self, text=value, font=font(value_role), fg=tone_color(tone) if tone else t["fg_bright"], bg=bgc)
        self._val.pack(side="left")
        tk.Label(self, text=label, font=font(label_role), fg=t["fg_sec"], bg=bgc).pack(side="left", padx=(6, 0), pady=(3, 0))

    def set(self, value: str, tone: str = ""):
        t = T()
        self._val.configure(text=value, fg=tone_color(tone) if tone else t["fg_bright"])


class EmptyState(tk.Frame):


    def __init__(self, parent, icon: str, title: str, sub: str = "",
                 action: Optional[Tuple[str, Callable]] = None, action_icon: str = "", bg: Optional[str] = None):
        t = T()
        bgc = bg or _bgof(parent)
        super().__init__(parent, bg=bgc)
        disc = tk.Frame(self, bg=blend(bgc, t["accent"], 0.10), width=px(84), height=px(84))
        disc.pack(pady=(0, 16))
        disc.pack_propagate(False)
        tk.Label(disc, text=icon_char(icon), font=icon_font(38), fg=t["fg_accent"], bg=disc.cget("bg")).place(relx=.5, rely=.5, anchor="center")
        tk.Label(self, text=title, font=font("heading"), fg=t["fg_bright"], bg=bgc).pack()
        if sub:
            tk.Label(self, text=sub, font=font("body"), fg=t["fg_sec"], bg=bgc).pack(pady=(4, 0))
        if action:
            Btn(self, action[0], cmd=action[1], style="primary", size="lg", icon=action_icon, bg=bgc).pack(pady=(20, 0))


class DataGrid(tk.Frame):
    def __init__(self, parent, columns: List[dict], row_h: int = 50, header_h: int = 46, multi: bool = False,
                 zebra: bool = True, empty: Tuple[str, str] = ("table", "Chưa có dữ liệu"),
                 on_click: Optional[Callable] = None, on_dclick: Optional[Callable] = None,
                 on_rclick: Optional[Callable] = None, on_header: Optional[Callable] = None,
                 on_select: Optional[Callable] = None, bg: Optional[str] = None, min_h: int = 0):
        t = T()
        self._bg = bg or t["bg_panel"]
        super().__init__(parent, bg=self._bg, highlightthickness=1, highlightbackground=t["border"])
        self.columns = columns
        self.rows: List[dict] = []
        self._by_id: Dict[str, dict] = {}
        self._sel: List[str] = []
        self._hover: Optional[int] = None
        self._multi, self._zebra = multi, zebra
        self._empty = empty
        self._on_click, self._on_dclick, self._on_rclick = on_click, on_dclick, on_rclick
        self._on_header, self._on_select = on_header, on_select
        self._rh, self._hh = px(row_h), px(header_h)
        self._widths: List[int] = []
        self._xs: List[int] = []
        self._total_w = 0
        self._sort: Tuple[Optional[str], bool] = (None, True)
        self._tip: Optional[tk.Toplevel] = None
        self._tip_job = None
        self._hits: Dict[Tuple[int, int], str] = {}
        self._redraw_job = None

        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)
        self._hbg = blend(self._bg, t["fg_muted"], 0.10)
        self.hdr = tk.Canvas(self, width=2, height=self._hh, bg=self._hbg, highlightthickness=0, bd=0)
        self.cv = tk.Canvas(self, bg=self._bg, highlightthickness=0, bd=0, width=2, height=2,
                            yscrollincrement=max(8, self._rh // 2))
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.hsb = ttk.Scrollbar(self, orient="horizontal", command=self._xview)
        if min_h:
            self.cv.configure(height=px(min_h))
        self.hdr.grid(row=0, column=0, sticky="ew")
        self.cv.grid(row=1, column=0, sticky="nsew")
        self.vsb.grid(row=1, column=1, sticky="ns")
        self.hsb.grid(row=2, column=0, sticky="ew")
        self.cv.configure(yscrollcommand=self._yset, xscrollcommand=self._xset)
        _SCROLLABLES[str(self.cv)] = self.cv
        self.cv.bind("<Destroy>", lambda e: _SCROLLABLES.pop(str(self.cv), None), add="+")
        _install_wheel(self.cv)
        self.cv.bind("<Configure>", lambda e: self._on_resize())
        self.cv.bind("<Motion>", self._motion)
        self.cv.bind("<Leave>", self._leave)
        self.cv.bind("<Button-1>", self._click)
        self.cv.bind("<Double-1>", self._dclick)
        self.cv.bind("<Button-3>", self._rclick)
        self.hdr.bind("<Button-1>", self._hclick)
        self.hdr.bind("<Motion>", lambda e: self.hdr.configure(cursor="hand2" if self._hcol(e.x) is not None and self._on_header else ""))

    def set_columns(self, columns: List[dict]):
        self.columns = columns
        self.refresh()

    def set_rows(self, rows: List[dict], keep_selection: bool = True):
        self.rows = rows
        self._by_id = {r["id"]: r for r in rows}
        if keep_selection:
            self._sel = [i for i in self._sel if i in self._by_id]
        else:
            self._sel = []
        self.refresh()

    def set_sort(self, col_id: Optional[str], asc: bool = True):
        self._sort = (col_id, asc)
        self._draw_header()

    def selection(self) -> List[str]:
        return list(self._sel)

    def select(self, ids: Sequence[str]):
        self._sel = [i for i in ids if i in self._by_id]
        self._schedule()
        if self._on_select:
            self._on_select(self.selection())

    def row(self, rid: str) -> Optional[dict]:
        return self._by_id.get(rid)

    def refresh(self):
        self._layout()
        self._draw_header()
        self._schedule()

    def set_cell(self, rid: str, cid: str, value):
        r = self._by_id.get(rid)
        if r is not None:
            r["cells"][cid] = value
            self._schedule()

    def cell_bbox(self, rid: str, cid: str):

        try:
            ri = next(i for i, r in enumerate(self.rows) if r["id"] == rid)
            ci = next(i for i, c in enumerate(self.columns) if c["id"] == cid)
        except StopIteration:
            return None
        return (self._xs[ci] - self.cv.canvasx(0), ri * self._rh - self.cv.canvasy(0), self._widths[ci], self._rh)

    @staticmethod
    def _norm(v) -> dict:
        if isinstance(v, dict):
            return v
        return {"text": "" if v is None else str(v)}

    def _role(self, col: dict, cell: dict) -> str:
        kind = cell.get("kind", col.get("kind", "text"))
        if kind == "big":
            return "heading"
        if kind == "score":
            return "stat_md"
        if kind == "title":
            return "row_title"
        if kind == "mono":
            return "mono_s"
        if kind == "bold" or cell.get("bold"):
            return "body_b"
        return "body"

    def _cell_w(self, col: dict, v) -> int:
        cell = self._norm(v)
        kind = "chip" if cell.get("chip") else cell.get("kind", col.get("kind", "text"))
        if kind == "check":
            return px(28)
        text = cell.get("text", "")
        extra = px(26) if cell.get("icon") else 0
        if kind == "chip":
            return text_w(text, "chip_lg" if cell.get("big") else "small_b") + px(52 if cell.get("big") else 30) + extra
        return text_w(text, self._role(col, cell)) + extra

    def _layout(self):
        avail = max(px(300), self.cv.winfo_width() or px(600))
        pad = px(18)
        widths = []
        for c in self.columns:
            hw = text_w(c.get("title", ""), "small_b") + pad * 2 + (px(20) if c.get("sortable") else 0)
            cw = 0
            for r in self.rows[:500]:
                cw = max(cw, self._cell_w(c, r["cells"].get(c["id"], "")))
            need = max(hw, cw + pad * 2, px(c.get("min", 0)))
            need = max(hw, min(need, px(c.get("max", 420))))
            widths.append(need)
        total = sum(widths)
        if self.columns and total < avail:
            flex = [i for i, c in enumerate(self.columns) if c.get("flex")] or [0]
            wsum = sum(self.columns[i].get("flex", 1) or 1 for i in flex)
            extra = avail - total
            for i in flex:
                widths[i] += int(extra * (self.columns[i].get("flex", 1) or 1) / wsum)
        self._widths = widths
        xs, x = [], 0
        for w in widths:
            xs.append(x)
            x += w
        self._xs = xs
        self._total_w = x
        n = len(self.rows)
        self.cv.configure(scrollregion=(0, 0, max(x, avail), max(n * self._rh, 1)))
        self.hdr.configure(scrollregion=(0, 0, max(x, avail), self._hh))
        need_h = x > avail + 2
        if need_h:
            self.hsb.grid()
        else:
            self.hsb.grid_remove()

    def _on_resize(self):
        self._layout()
        self._draw_header()
        self._schedule()

    def _yset(self, lo, hi):
        self.vsb.set(lo, hi)
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            if self.vsb.winfo_ismapped():
                self.vsb.grid_remove()
        elif not self.vsb.winfo_ismapped():
            self.vsb.grid()
        self._schedule()

    def _xset(self, lo, hi):
        self.hsb.set(lo, hi)
        self.hdr.xview_moveto(lo)

    def _xview(self, *a):
        self.cv.xview(*a)
        self.hdr.xview_moveto(self.cv.xview()[0])

    def _schedule(self):
        if self._redraw_job is None:
            try:
                self._redraw_job = self.after_idle(self._redraw)
            except tk.TclError:
                self._redraw_job = None

    def _fit(self, text: str, role: str, maxw: int) -> Tuple[str, bool]:
        if maxw <= 8:
            return "", bool(text)
        f = tkfont.Font(font=font(role))
        if f.measure(text) <= maxw:
            return text, False
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.measure(text[:mid] + "...") <= maxw:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "...", True

    def _draw_header(self):
        t = T()
        h = self.hdr
        h.delete("all")
        h.configure(bg=self._hbg)
        pad = px(18)
        for i, c in enumerate(self.columns):
            x0 = self._xs[i] if i < len(self._xs) else 0
            w = self._widths[i] if i < len(self._widths) else 0
            title = c.get("title", "")
            align = c.get("align", "w")
            fg = t["fg_sec"]
            ax = {"w": x0 + pad, "center": x0 + w / 2, "e": x0 + w - pad}[align]
            anchor = {"w": "w", "center": "center", "e": "e"}[align]
            arrow = ""
            if c.get("sortable") and self._sort[0] == c["id"]:
                arrow = icon_char("arrow-up" if self._sort[1] else "arrow-down")
                fg = t["fg_bright"]
            if arrow and align == "w":
                h.create_text(ax, self._hh / 2, text=title, anchor="w", fill=fg, font=font("small_b"))
                h.create_text(ax + text_w(title, "small_b") + px(8), self._hh / 2, text=arrow, anchor="w", fill=t["fg_accent"], font=icon_font(15))
            else:
                h.create_text(ax, self._hh / 2, text=title, anchor=anchor, fill=fg, font=font("small_b"))
        h.create_line(0, self._hh - 1, max(self._total_w, 2000), self._hh - 1, fill=t["border"])

    def _redraw(self):
        self._redraw_job = None
        try:
            t = T()
            cv = self.cv
            cv.delete("all")
            self._hits = {}
            n = len(self.rows)
            H = cv.winfo_height()
            W = max(self._total_w, cv.winfo_width())
            if n == 0:
                ic, msg = self._empty
                x = cv.canvasx(cv.winfo_width() / 2)
                cv.create_text(x, H / 2 - px(22), text=icon_char(ic), font=icon_font(34), fill=t["fg_muted"])
                cv.create_text(x, H / 2 + px(22), text=msg, font=font("body"), fill=t["fg_sec"])
                return
            top = cv.canvasy(0)
            first = max(0, int(top // self._rh))
            last = min(n, int((top + H) // self._rh) + 2)
            pad = px(18)
            for ri in range(first, last):
                r = self.rows[ri]
                y0, y1 = ri * self._rh, (ri + 1) * self._rh
                sel = r["id"] in self._sel
                if sel:
                    bg = blend(self._bg, t["accent"], 0.16)
                elif ri == self._hover:
                    bg = blend(self._bg, t["accent"], 0.07)
                elif self._zebra and ri % 2 == 1:
                    bg = blend(self._bg, t["fg_muted"], 0.05)
                else:
                    bg = self._bg
                cv.create_rectangle(0, y0, W, y1, fill=bg, outline="")
                if sel:
                    cv.create_rectangle(0, y0, px(4), y1, fill=t["accent"], outline="")
                cv.create_line(0, y1 - 1, W, y1 - 1, fill=blend(self._bg, t["border"], 0.6))
                row_fg = t["fg_muted"] if r.get("muted") else t["fg_main"]
                for ci, c in enumerate(self.columns):
                    x0, w = self._xs[ci], self._widths[ci]
                    self._draw_cell(ri, ci, c, r["cells"].get(c["id"], ""), x0, x0 + w, y0, y1, row_fg, pad)
        except tk.TclError:
            pass

    def _draw_cell(self, ri, ci, c, v, x0, x1, y0, y1, row_fg, pad):
        t = T()
        cv = self.cv
        cell = self._norm(v)
        kind = "chip" if cell.get("chip") else cell.get("kind", c.get("kind", "text"))
        align = c.get("align", "w")
        cy = (y0 + y1) / 2
        text = cell.get("text", "")
        if kind == "check":
            s = px(20)
            cx = (x0 + x1) / 2
            on = bool(cell.get("on", text in ("1", "True", "true", "Có")))
            acc = t["bg_btn_primary"]
            if on:
                self._rrect(cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2, px(5), fill=acc, outline=acc)
                cv.create_line(cx - s * .24, cy, cx - s * .06, cy + s * .2, cx + s * .26, cy - s * .2,
                               fill=on_color(acc), width=max(2, px(2.4)), capstyle="round", joinstyle="round")
            else:
                self._rrect(cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2, px(5), fill=t["bg_input"],
                            outline=blend(t["fg_muted"], self._bg, 0.15), width=max(1, px(1.6)))
            return
        avail = x1 - x0 - pad * 2
        icon = cell.get("icon", "")
        icon_w = px(26) if icon else 0
        if kind == "chip":
            tone = cell.get("chip", "muted")
            col = tone_color(tone)
            crole = "chip_lg" if cell.get("big") else "small_b"
            cpad = px(52) if cell.get("big") else px(30)
            fit, cut = self._fit(text, crole, avail - cpad - icon_w)
            tw = text_w(fit, crole) + cpad + icon_w
            if align == "center":
                sx = (x0 + x1) / 2 - tw / 2
            elif align == "e":
                sx = x1 - pad - tw
            else:
                sx = x0 + pad
            hh = min(px(44) if cell.get("big") else px(30), self._rh - px(10))
            base = self._bg
            self._rrect(sx, cy - hh / 2, sx + tw, cy + hh / 2, hh / 2, fill=blend(base, col, 0.18), outline="")
            tx = sx + cpad / 2
            if icon:
                cv.create_text(tx, cy, text=icon_char(icon), font=icon_font(15), fill=col, anchor="w")
                tx += icon_w
            cv.create_text(tx, cy, text=fit, font=font(crole), fill=col, anchor="w")
            if cut:
                self._hits[(ri, ci)] = text
            return
        role = self._role(c, cell)
        fg = cell.get("fg") and t.get(cell["fg"], cell["fg"]) or (t["fg_bright"] if kind in ("big", "bold") or cell.get("bold") else row_fg)
        if cell.get("tone"):
            fg = tone_color(cell["tone"])
        fit, cut = self._fit(text, role, avail - icon_w)
        if align == "center":
            tw = text_w(fit, role) + icon_w
            sx = (x0 + x1) / 2 - tw / 2
            anchor = "w"
        elif align == "e":
            sx = x1 - pad
            anchor = "e"
        else:
            sx = x0 + pad
            anchor = "w"
        if icon and anchor == "w":
            cv.create_text(sx, cy, text=icon_char(icon), font=icon_font(17), fill=fg, anchor="w")
            sx += icon_w
        cv.create_text(sx, cy, text=fit, font=font(role), fill=fg, anchor=anchor)
        if cut:
            self._hits[(ri, ci)] = text

    def _rrect(self, x1, y1, x2, y2, r, **kw):
        cv = self.cv
        pts = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y1 + r, x2, y2 - r, x2, y2 - r,
               x2, y2, x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r,
               x1, y1 + r, x1, y1]
        return cv.create_polygon(pts, smooth=True, **kw)

    def _cell_at(self, e) -> Tuple[Optional[int], Optional[int]]:
        x, y = self.cv.canvasx(e.x), self.cv.canvasy(e.y)
        ri = int(y // self._rh)
        if ri < 0 or ri >= len(self.rows):
            return None, None
        ci = None
        for i, x0 in enumerate(self._xs):
            if x0 <= x < x0 + self._widths[i]:
                ci = i
                break
        return ri, ci

    def _hcol(self, ex) -> Optional[int]:
        x = self.hdr.canvasx(ex)
        for i, x0 in enumerate(self._xs):
            if x0 <= x < x0 + self._widths[i]:
                return i
        return None

    def _hclick(self, e):
        ci = self._hcol(e.x)
        if ci is not None and self._on_header:
            self._on_header(self.columns[ci]["id"])

    def _click(self, e):
        ri, ci = self._cell_at(e)
        if ri is None:
            return
        rid = self.rows[ri]["id"]
        cid = self.columns[ci]["id"] if ci is not None else None
        if self._on_click and self._on_click(rid, cid, e):
            return
        if self._multi and (e.state & 0x4):
            self._sel = [i for i in self._sel if i != rid] if rid in self._sel else self._sel + [rid]
        else:
            self._sel = [rid]
        self._schedule()
        if self._on_select:
            self._on_select(self.selection())

    def _dclick(self, e):
        ri, ci = self._cell_at(e)
        if ri is not None and self._on_dclick:
            self._on_dclick(self.rows[ri]["id"], self.columns[ci]["id"] if ci is not None else None, e)

    def _rclick(self, e):
        ri, ci = self._cell_at(e)
        if ri is None:
            return
        rid = self.rows[ri]["id"]
        if rid not in self._sel:
            self._sel = [rid]
            self._schedule()
        if self._on_rclick:
            self._on_rclick(rid, self.columns[ci]["id"] if ci is not None else None, e)

    def _motion(self, e):
        ri, ci = self._cell_at(e)
        if ri != self._hover:
            self._hover = ri
            self._schedule()
        self._hide_tip()
        txt = self._hits.get((ri, ci)) if ri is not None else None
        if txt:
            self._tip_job = self.after(450, lambda: self._show_tip(txt, e.x_root, e.y_root))
        self.cv.configure(cursor="hand2" if (ri is not None and ci is not None and
                                              self.columns[ci].get("kind") == "check") else "")

    def _leave(self, _e=None):
        self._hover = None
        self._hide_tip()
        self._schedule()

    def _show_tip(self, text, x, y):
        self._hide_tip(cancel=False)
        t = T()
        tip = tk.Toplevel(self)
        tip.wm_overrideredirect(True)
        tip.attributes("-topmost", True)
        bg = t["fg_bright"]
        tk.Label(tip, text=text, bg=bg, fg=on_color(bg), font=font("small"), padx=10, pady=6,
                 wraplength=520, justify="left").pack()
        tip.wm_geometry(f"+{x + 14}+{y + 18}")
        self._tip = tip

    def _hide_tip(self, cancel: bool = True):
        if cancel and self._tip_job:
            try:
                self.after_cancel(self._tip_job)
            except Exception:
                pass
            self._tip_job = None
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None


def _side_palette() -> Dict[str, str]:
    t = T()
    if theme.name == "sky_light":
        bg = blend(t["accent"], "#ffffff", 0.30)
        return dict(bg=bg, fg="#ffffff", dim=blend(bg, "#ffffff", 0.88), hover=blend(bg, "#ffffff", 0.14),
                    active=blend(bg, "#ffffff", 0.24), accent="#ffffff", line=blend(bg, "#ffffff", 0.30),
                    ok="#bbf7d0")
    if theme.is_dark:
        bg = blend(t["bg_root"], "#000000", 0.32)
    else:
        bg = blend(t["fg_bright"], "#000000", 0.18)
    return dict(bg=bg, fg="#eef3ff", dim=blend(bg, "#ffffff", 0.58), hover=blend(bg, "#ffffff", 0.07),
                active=blend(bg, "#ffffff", 0.13), accent=blend(t["accent"], "#ffffff", 0.30),
                line=blend(bg, "#ffffff", 0.10), ok=blend(t["fg_success"], "#ffffff", 0.30))


class AppShell(tk.Frame):


    def __init__(self, parent, subtitle: str, sections: Sequence[Tuple[str, str, str]],
                 on_select: Optional[Callable[[str], None]] = None, home_cmd: Optional[Callable] = None,
                 settings_cmd: Optional[Callable] = None, log_cmd: Optional[Callable] = None,
                 tools: Sequence[Tuple[str, str, Callable]] = ()):
        t = T()
        super().__init__(parent, bg=t["bg_root"])
        self.sections = list(sections)
        self.keys = [k for k, _, _ in self.sections]
        self.current: Optional[str] = None
        self._on_select = on_select
        self._home, self._settings, self._log = home_cmd, settings_cmd, log_cmd
        self._items: Dict[str, dict] = {}
        self._pages: Dict[str, tk.Frame] = {}
        self._notices: Dict[str, Notice] = {}
        self._titles: Dict[str, tk.Label] = {}
        self._subs: Dict[str, tk.Label] = {}
        self._side = _side_palette()
        self.sp = self._side
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self._build_sidebar(subtitle, tools)

        right = tk.Frame(self, bg=t["bg_root"])
        right.grid(row=0, column=1, sticky="nsew")
        self.drawer_host = tk.Frame(right, bg=t["bg_root"])
        self.drawer_host.pack(side="bottom", fill="x")
        self.body = tk.Frame(right, bg=t["bg_root"])
        self.body.pack(fill="both", expand=True)
        self.menu_btn: Optional[Btn] = None

    def _build_sidebar(self, subtitle, tools):
        sp = self._side
        side = tk.Frame(self, bg=sp["bg"], width=px(250))
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.pack_propagate(False)
        brand = tk.Frame(side, bg=sp["bg"])
        brand.pack(fill="x", padx=px(22), pady=(px(26), px(22)))
        self._logo = None
        try:
            lg = load_app_logo()
            if lg is not None:
                k = max(1, lg.width() // px(40))
                self._logo = lg.subsample(k, k) if k > 1 else lg
        except Exception:
            self._logo = None
        if self._logo is not None:
            tk.Label(brand, image=self._logo, bg=sp["bg"], bd=0).pack(side="left", padx=(0, px(12)))
        col = tk.Frame(brand, bg=sp["bg"])
        col.pack(side="left")
        tk.Label(col, text="Testora", font=font("heading"), fg=sp["fg"], bg=sp["bg"]).pack(anchor="w")
        tk.Label(col, text=subtitle, font=font("caption"), fg=sp["dim"], bg=sp["bg"]).pack(anchor="w")

        for key, label, ic in self.sections:
            self._items[key] = self._nav_item(side, label, ic, lambda k=key: self.select(k))
        tk.Frame(side, bg=sp["bg"]).pack(fill="both", expand=True)
        self.side_footer = tk.Frame(side, bg=sp["bg"])
        self.side_footer.pack(fill="x", padx=px(22), pady=(0, px(10)))
        tk.Frame(side, bg=sp["line"], height=1).pack(fill="x", padx=px(18), pady=(0, px(8)))
        for ic, label, cmd in tools:
            self._nav_item(side, label, ic, cmd, small=True)
        if self._home:
            self._nav_item(side, "Màn hình chính", "home", self._home, small=True)
        tk.Frame(side, bg=sp["bg"], height=px(14)).pack()

    def _nav_item(self, parent, label, ic, cmd, small=False) -> dict:
        sp = self._side
        row = tk.Frame(parent, bg=sp["bg"], cursor="hand2")
        row.pack(fill="x", padx=px(12), pady=px(2))
        bar = tk.Frame(row, bg=sp["bg"], width=px(4))
        bar.pack(side="left", fill="y")
        inner = tk.Frame(row, bg=sp["bg"])
        inner.pack(side="left", fill="x", expand=True, padx=(px(12), px(10)), pady=px(9 if small else 12))
        icl = tk.Label(inner, text=icon_char(ic), font=icon_font(20 if not small else 18), fg=sp["dim"], bg=sp["bg"])
        icl.pack(side="left")
        txt = tk.Label(inner, text=label, font=font("body_b" if not small else "body"), fg=sp["dim"], bg=sp["bg"])
        txt.pack(side="left", padx=(px(14), 0))
        badge = tk.Label(inner, text="", font=font("small_b"), fg=sp["fg"], bg=sp["bg"], anchor="e")
        badge.pack(side="right", padx=(px(6), 0))
        item = dict(row=row, bar=bar, inner=inner, icon=icl, text=txt, badge=badge, active=False, done=False)
        widgets = [row, bar, inner, icl, txt, badge]

        def paint(hover=False):
            bg = sp["active"] if item["active"] else (sp["hover"] if hover else sp["bg"])
            fg = sp["fg"] if item["active"] else sp["dim"]
            for w in (row, inner, icl, txt, badge):
                w.configure(bg=bg)
            bar.configure(bg=sp["accent"] if item["active"] else bg)
            icl.configure(fg=sp["accent"] if item["active"] else (sp["fg"] if hover else sp["dim"]))
            txt.configure(fg=fg if not hover else sp["fg"])
            badge.configure(fg=sp["accent"] if item["done"] else sp["dim"])
        item["paint"] = paint
        for w in widgets:
            w.bind("<Enter>", lambda e: paint(True))
            w.bind("<Leave>", lambda e: paint(False))
            w.bind("<Button-1>", lambda e: cmd())
        return item

    def add_page(self, key: str, title: str, subtitle: str = "", scroll: bool = False,
                 max_width: int = 0) -> Tuple[tk.Frame, tk.Frame]:
        t = T()
        page = tk.Frame(self.body, bg=t["bg_root"])
        self._pages[key] = page
        head = tk.Frame(page, bg=t["bg_root"])
        head.pack(fill="x", padx=px(32), pady=(px(26), px(6)))
        left = tk.Frame(head, bg=t["bg_root"])
        left.pack(side="left", fill="x", expand=True)
        tl = tk.Label(left, text=title, font=font("title"), fg=t["fg_bright"], bg=t["bg_root"], anchor="w")
        tl.pack(anchor="w")
        self._titles[key] = tl
        sl = tk.Label(left, text=subtitle, font=font("body"), fg=t["fg_sec"], bg=t["bg_root"], anchor="w")
        self._subs[key] = sl
        if subtitle:
            sl.pack(anchor="w", pady=(2, 0))
        tools = tk.Frame(head, bg=t["bg_root"])
        tools.pack(side="right")
        if self._log:
            Btn(tools, icon="terminal-2", cmd=self._log, style="quiet", size="md", tooltip="Log", bg=t["bg_root"]).pack(side="left")
        if self._settings:
            b = Btn(tools, icon="settings", cmd=lambda: self._settings(b), style="quiet", size="md",
                    tooltip="Settings", bg=t["bg_root"])
            b.pack(side="left")
            if self.menu_btn is None:
                self.menu_btn = b
        actions = tk.Frame(head, bg=t["bg_root"])
        actions.pack(side="right", padx=(0, px(8)))
        nh = tk.Frame(page, bg=t["bg_root"])
        nh.pack(fill="x", padx=px(32))
        self._notices[key] = Notice(nh, bg=t["bg_root"])
        self._notices[key].pack(fill="x", pady=(px(6), 0))
        if scroll:
            _, inner = scrolled_frame(page, "bg_root")
            holder = tk.Frame(inner, bg=t["bg_root"])
            holder.pack(fill="both", expand=True, padx=px(32), pady=(px(8), px(28)))
            content = centered(holder, max_width, t["bg_root"]) if max_width else holder
        else:
            content = tk.Frame(page, bg=t["bg_root"])
            content.pack(fill="both", expand=True, padx=px(32), pady=(px(8), px(24)))
        return content, actions

    def toggle_drawer(self, drawer: tk.Frame) -> bool:

        if drawer.winfo_manager():
            drawer.pack_forget()
            reclaim(self.drawer_host)
            return False
        drawer.pack(fill="x")
        return True

    @property
    def notice(self) -> Notice:
        return self._notices[self.current or self.keys[0]]

    def select(self, key: str):
        if key not in self._pages or key == self.current:
            return
        if self.current:
            self._pages[self.current].pack_forget()
            it = self._items.get(self.current)
            if it:
                it["active"] = False
                it["paint"]()
        self.current = key
        self._pages[key].pack(fill="both", expand=True)
        it = self._items.get(key)
        if it:
            it["active"] = True
            it["paint"]()
        for n in self._notices.values():
            n.clear()
        if self._on_select:
            self._on_select(key)

    def set_badge(self, key: str, text: str = ""):
        it = self._items.get(key)
        if it:
            it["badge"].configure(text=text, font=font("small_b"))
            it["done"] = False
            it["paint"]()

    def mark_done(self, key: str, done: bool = True):
        it = self._items.get(key)
        if not it:
            return
        it["done"] = bool(done)
        it["badge"].configure(text=icon_char("circle-check") if done else "", font=icon_font(18) if done else font("small_b"))
        it["paint"]()

    def set_subtitle(self, key: str, text: str):
        lb = self._subs.get(key)
        if lb is not None:
            lb.configure(text=text)
            if text and not lb.winfo_ismapped():
                lb.pack(anchor="w", pady=(2, 0))

    def set_title(self, key: str, title: str):
        if key in self._titles:
            self._titles[key].configure(text=title)
