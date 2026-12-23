from __future__ import annotations
import base64 as _base64
import os as _os
import re as _re
import sys as _sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .theme import theme, blend, on_color, luminance, hex_to_rgb, rgb_to_hex

P = 28
S = 24
G = 14
LW = 160


def T() -> Dict:
    return theme.t


_FONT_DIR = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                          "assets", "fonts")
_fonts_loaded = False


def load_bundled_fonts() -> None:

    global _fonts_loaded
    if _fonts_loaded:
        return
    _fonts_loaded = True
    if not _os.path.isdir(_FONT_DIR):
        return
    files = [_os.path.join(_FONT_DIR, f) for f in sorted(_os.listdir(_FONT_DIR))
             if f.lower().endswith((".ttf", ".otf"))]
    try:
        if _os.name == "nt":
            import ctypes
            add = ctypes.windll.gdi32.AddFontResourceExW
            for path in files:
                add(path, 0x10, 0)
        elif _sys.platform.startswith("linux"):
            import ctypes
            import ctypes.util
            lib = ctypes.util.find_library("fontconfig")
            if lib:
                fc = ctypes.CDLL(lib)
                fc.FcConfigAppFontAddDir.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
                fc.FcConfigAppFontAddDir.restype = ctypes.c_int
                fc.FcConfigAppFontAddDir(None, _FONT_DIR.encode("utf-8"))
    except Exception:
        pass


load_bundled_fonts()

_avail_cache: Optional[set] = None


def _available_fonts() -> set:
    global _avail_cache
    if _avail_cache:
        return _avail_cache
    try:
        root = tk._default_root
        if root is None:
            return set()
        fams = set(tkfont.families(root))
        if fams:
            _avail_cache = fams
        return fams
    except Exception:
        return set()


def _pick(candidates: Sequence[str], default: str) -> str:
    avail = _available_fonts()
    if not avail:
        return candidates[0] if candidates else default
    for f in candidates:
        if f in avail:
            return f
    return default


def ui_family() -> str:
    return _pick(["Be Vietnam Pro", "Segoe UI", "Noto Sans", "Helvetica Neue",
                  "DejaVu Sans", "Tahoma", "Arial"], "Segoe UI")


def _semibold_family() -> Optional[str]:
    return "Be Vietnam Pro SemiBold" if "Be Vietnam Pro SemiBold" in _available_fonts() else None


def mono_family() -> str:
    return _pick(["JetBrains Mono", "Cascadia Mono", "Cascadia Code", "Consolas",
                  "Menlo", "DejaVu Sans Mono", "Liberation Mono", "Courier New"], "Courier New")


_ROLES: Dict[str, Tuple[int, str, bool]] = {
    "display":    (30, "semi", False),
    "stat_lg":    (40, "semi", False),
    "stat":       (28, "semi", False),
    "stat_md":    (22, "semi", False),
    "row_title":  (14, "semi", False),
    "chip_lg":    (13, "semi", False),
    "title":      (22, "semi", False),
    "heading":    (15, "semi", False),
    "subheading": (13, "semi", False),
    "body":       (12, "normal", False),
    "body_b":     (12, "semi", False),
    "small":      (11, "normal", False),
    "small_b":    (11, "semi", False),
    "caption":    (10, "normal", False),
    "btn":        (12, "semi", False),
    "btn_lg":     (13, "semi", False),
    "btn_hero":   (15, "semi", False),
    "btn_sm":     (11, "semi", False),
    "mono":       (12, "normal", True),
    "mono_s":     (11, "normal", True),
}


def font(role: str = "body", size: Optional[int] = None, weight: Optional[str] = None):

    base_size, base_w, mono = _ROLES.get(role, _ROLES["body"])
    sz = size or base_size
    w = weight or base_w
    if mono:
        return (mono_family(), sz, "bold" if w in ("semi", "bold") else "normal")
    fam = ui_family()
    if w == "normal":
        return (fam, sz)
    if w == "semi":
        sb = _semibold_family()
        return (sb, sz) if sb else (fam, sz, "bold")
    return (fam, sz, "bold")


def ui_scale() -> float:

    try:
        root = tk._default_root
        return max(1.0, float(root.winfo_fpixels("1i")) / 96.0) if root is not None else 1.0
    except Exception:
        return 1.0


def px(n: float) -> int:
    return max(1, int(round(n * ui_scale())))


def reclaim(frame: tk.Misc) -> None:
    try:
        frame.configure(height=2)
    except tk.TclError:
        pass


def text_w(text: str, role: str = "body") -> int:

    try:
        return tkfont.Font(font=font(role)).measure(text)
    except (tk.TclError, RuntimeError):
        return len(text) * 8


def _norm_font(size: int = 11, bold: bool = False, mono: bool = False, italic: bool = False):
    fam = mono_family() if mono else ui_family()
    style = " ".join(x for x in (("bold" if bold else ""), ("italic" if italic else "")) if x) or "normal"
    return (fam, size, style)


def _best_ui() -> str:
    return ui_family()


def _best_mono() -> str:
    return mono_family()


def apply_default_fonts(root: tk.Misc) -> None:

    fam, mono = ui_family(), mono_family()
    for name, size in (("TkDefaultFont", 12), ("TkTextFont", 12), ("TkMenuFont", 12),
                       ("TkHeadingFont", 12), ("TkCaptionFont", 12), ("TkSmallCaptionFont", 11),
                       ("TkIconFont", 12), ("TkTooltipFont", 11)):
        try:
            tkfont.nametofont(name, root=root).configure(family=fam, size=size)
        except tk.TclError:
            pass
    try:
        tkfont.nametofont("TkFixedFont", root=root).configure(family=mono, size=11)
    except tk.TclError:
        pass


def _hex_to_rgb(c: str):
    return hex_to_rgb(c)


def _rgb_to_hex(r, g, b) -> str:
    return rgb_to_hex(r, g, b)


def _blend(c1: str, c2: str, t: float) -> str:
    return blend(c1, c2, t)


def _bgof(widget, default: str = "bg_panel") -> str:
    try:
        return str(widget.cget("bg"))
    except Exception:
        return T()[default]


def _level_color(level: str) -> str:
    t = T()
    return {"info": t["accent"], "success": t["fg_success"],
            "warning": t["fg_warning"], "error": t["fg_error"]}.get(level, t["accent"])


def lbl(parent, text: str = "", role: str = "body", fg: str = "fg_main",
        bg: str = "bg_panel", **kw) -> tk.Label:

    t = T()
    if "size" in kw:
        kw.pop("size")
    if "bold" in kw:
        if kw.pop("bold") and role == "body":
            role = "body_b"
    return tk.Label(parent, text=text, bg=t.get(bg, bg), fg=t.get(fg, fg),
                    font=font(role), **kw)


def hsep(parent, **kw) -> tk.Frame:
    return tk.Frame(parent, bg=T()["border"], height=1, **kw)


def vsep(parent, **kw) -> tk.Frame:
    return tk.Frame(parent, bg=T()["border"], width=1, **kw)


def center_window(win: tk.Misc, width: int, height: int, parent: Optional[tk.Misc] = None) -> None:
    win.update_idletasks()
    if parent is not None:
        try:
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            if pw > 200 and ph > 200:
                x = px + (pw - width) // 2
                y = py + (ph - height) // 3
                win.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
                return
        except tk.TclError:
            pass
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{width}x{height}+{max(0, (sw - width) // 2)}+{max(0, (sh - height) // 3)}")


ICON_CODEPOINTS = {
    "adjustments": 0xEA03, "adjustments-horizontal": 0xEC38, "alert-circle": 0xEA05, "alert-triangle": 0xEA06,
    "align-left": 0xEA09, "arrow-down": 0xEA16, "arrow-left": 0xEA19, "arrow-right": 0xEA1F,
    "arrow-up": 0xEA25, "arrows-diff": 0xF296, "arrows-sort": 0xEB5A, "award": 0xEA2C,
    "binary": 0xEE08, "bolt": 0xEA38, "box": 0xEA45, "braces": 0xEBCC,
    "brackets": 0xEBCD, "brackets-contain": 0xF1E5, "brand-c-sharp": 0xF003, "brand-cpp": 0xF5FE,
    "brand-python": 0xED01, "bug": 0xEA48, "bulb": 0xEA51, "chart-bar": 0xEA59,
    "check": 0xEA5E, "checkbox": 0xEBA6, "checklist": 0xF074, "chevron-down": 0xEA5F,
    "chevron-right": 0xEA61, "chevron-up": 0xEA62, "chevrons-right": 0xEA65, "circle-check": 0xEA67,
    "circle-dashed": 0xED27, "circle-x": 0xEA6A, "clipboard": 0xEA6F, "clipboard-check": 0xEA6C,
    "clipboard-data": 0xF563, "clipboard-list": 0xEA6D, "clock": 0xEA70, "cloud-download": 0xEA71,
    "code": 0xEA77, "code-circle": 0xF4FF, "code-dots": 0xF61A, "copy": 0xEA7A,
    "cpu": 0xEF8E, "cpu-2": 0xF075, "database": 0xEA88, "device-floppy": 0xEB62,
    "dice": 0xEB66, "dice-5": 0xF08F, "dots": 0xEA95, "download": 0xEA96,
    "external-link": 0xEA99, "eye": 0xEA9A, "file-analytics": 0xEDE7, "file-code": 0xEBD0,
    "file-download": 0xEA9D, "file-import": 0xEDEA, "file-plus": 0xEAA0, "file-spreadsheet": 0xF03E,
    "file-text": 0xEAA2, "file-upload": 0xEC91, "file-zip": 0xED4E, "filter": 0xEAA5,
    "flask": 0xEBD2, "folder": 0xEAAD, "folder-open": 0xFAF7, "folder-plus": 0xEAAB,
    "folder-search": 0xF918, "gavel": 0xEF90, "git-compare": 0xEAB4, "graph": 0xF288,
    "hash": 0xEABC, "help": 0xEABF, "history": 0xEBEA, "home": 0xEAC1, "key": 0xEAC7,
    "hourglass": 0xEF93, "info-circle": 0xEAC5, "keyboard": 0xEBD6, "layers-intersect": 0xEAC9,
    "layers-subtract": 0xEACA, "layout-sidebar": 0xEADA, "link": 0xEADE, "list-check": 0xEB6A,
    "list-details": 0xEF40, "list-numbers": 0xEF11, "math-function": 0xEEB2, "medal": 0xEC78,
    "microscope": 0xEF64, "notes": 0xEB6E, "number": 0xF1FE, "package-export": 0xF07A,
    "palette": 0xEB01, "pencil": 0xEB04, "player-pause": 0xED45, "player-play": 0xED46,
    "player-skip-forward": 0xED49, "player-stop": 0xED4A, "player-track-next": 0xED4B, "plus": 0xEB0B,
    "refresh": 0xEB13, "regex": 0xF31F, "replace": 0xEBC7, "report-analytics": 0xEECB,
    "rocket": 0xEC45, "rotate": 0xEB16, "ruler-2": 0xEED2, "school": 0xECF7,
    "search": 0xEB1C, "settings": 0xEB20, "sitemap": 0xEB9D, "sort-ascending": 0xEB26,
    "sort-descending": 0xEB27, "sparkles": 0xF6D7, "square": 0xEB2C, "square-check": 0xEB28,
    "star": 0xEB2E, "stopwatch": 0xFF9B, "sum": 0xEB73, "table": 0xEBA1,
    "table-export": 0xEEF8, "target": 0xEB35, "terminal": 0xEBDC, "terminal-2": 0xEBEF,
    "test-pipe": 0xEB3A, "trash": 0xEB41, "tree": 0xEF01, "trophy": 0xEB45,
    "typography": 0xEBC5, "unlink": 0xEB46, "upload": 0xEB47, "user": 0xEB4D,
    "users": 0xEBF2, "variable": 0xEF05, "versions": 0xED52, "wand": 0xEBCB,
    "writing-sign": 0xEF07, "x": 0xEB55, "zoom-check": 0xEF09,
}


def icon_family() -> Optional[str]:
    return "tabler-icons" if "tabler-icons" in _available_fonts() else None


def icon_char(name: str) -> str:
    cp = ICON_CODEPOINTS.get(name)
    return chr(cp) if cp and icon_family() else ""


def icon_font(size: int = 16):
    return (icon_family() or "TkDefaultFont", size)


class Icon(tk.Label):


    def __init__(self, parent, name: str, size: int = 18, fg: str = "fg_sec", bg: Optional[str] = None):
        t = T()
        super().__init__(parent, text=icon_char(name), font=icon_font(size), fg=t.get(fg, fg),
                         bg=bg or _bgof(parent), bd=0, padx=0, pady=0)


class Tooltip:


    def __init__(self, widget: tk.Misc, text: str, delay: int = 400, wrap: int = 320):
        self.widget, self.text, self.delay, self.wrap = widget, text, delay, wrap
        self._job = None
        self._tip: Optional[tk.Toplevel] = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    def _schedule(self, _e=None):
        self._cancel()
        self._job = self.widget.after(self.delay, self.show)

    def _cancel(self):
        if self._job:
            try:
                self.widget.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def show(self, _e=None):
        if self._tip is not None or not self.text:
            return
        t = T()
        try:
            x = self.widget.winfo_rootx() + 10
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            tip = tk.Toplevel(self.widget)
            tip.wm_overrideredirect(True)
            tip.attributes("-topmost", True)
            bg = t["fg_bright"]
            frame = tk.Frame(tip, bg=bg, padx=1, pady=1)
            frame.pack()
            tk.Label(frame, text=self.text, bg=bg, fg=on_color(bg), font=font("small"),
                     justify="left", wraplength=self.wrap, padx=10, pady=7).pack()
            tip.update_idletasks()
            sw = tip.winfo_screenwidth()
            w = tip.winfo_reqwidth()
            if x + w > sw - 8:
                x = max(8, sw - w - 8)
            tip.wm_geometry(f"+{x}+{y}")
            self._tip = tip
        except tk.TclError:
            self._tip = None

    def _hide(self, _e=None):
        self._cancel()
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None


def tip(widget: tk.Misc, text: str) -> tk.Misc:
    Tooltip(widget, text)
    return widget


class HelpDot(tk.Canvas):


    def __init__(self, parent, text: str, bg: Optional[str] = None):
        t = T()
        pbg = bg or _bgof(parent)
        super().__init__(parent, width=20, height=20, bg=pbg, highlightthickness=0, cursor="question_arrow")
        self._t = t
        self.create_oval(2, 2, 18, 18, outline=t["fg_muted"], width=1.5, tags="c")
        self.create_text(10, 10, text="?", fill=t["fg_sec"], font=font("small_b"), tags="q")
        self._tooltip = Tooltip(self, text, delay=150)
        self.bind("<Button-1>", lambda e: (self._tooltip.show(), None)[1])
        self.bind("<Enter>", lambda e: self.itemconfigure("c", outline=self._t["accent"]), add="+")
        self.bind("<Leave>", lambda e: self.itemconfigure("c", outline=self._t["fg_muted"]), add="+")


def _round_rect(cv: tk.Canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y1 + r,
           x2, y2 - r, x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


EXCEL_GREEN = "#217346"


class Btn(tk.Canvas):
    _H = {"sm": 32, "md": 40, "lg": 48, "hero": 60}
    _PADX = {"sm": 12, "md": 16, "lg": 22, "hero": 30}
    _FONT = {"sm": "btn_sm", "md": "btn", "lg": "btn_lg", "hero": "btn_hero"}
    _ICON = {"sm": 15, "md": 17, "lg": 19, "hero": 23}
    _ALIAS = {"success": "primary", "ghost": "secondary", "flat": "secondary",
              "outline": "secondary", "toolbar": "secondary"}

    def __init__(self, parent, text: str = "", cmd: Optional[Callable] = None,
                 style: str = "secondary", size: str = "md", icon: str = "", tooltip: str = "",
                 bg: Optional[str] = None, **_legacy):
        self._pbg = bg or _bgof(parent)
        super().__init__(parent, bg=self._pbg, highlightthickness=0, bd=0, takefocus=1)
        self._style = self._ALIAS.get(style, style)
        self._size = size if size in self._H else "md"
        self._cmd = cmd
        self._text = text
        self._icon = icon
        self._enabled = True
        self._hover = self._down = self._focus = False
        self._layout()
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, down=False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", lambda e: self._set(focus=True))
        self.bind("<FocusOut>", lambda e: self._set(focus=False))
        self.bind("<space>", self._on_key)
        self.bind("<Return>", self._on_key)
        if tooltip:
            Tooltip(self, tooltip)

    def _layout(self):
        s = self._size
        h = px(self._H[s])
        f = tkfont.Font(root=self, font=font(self._FONT[s]))
        ifont = tkfont.Font(root=self, font=icon_font(self._ICON[s])) if self._icon and icon_family() else None
        tw = f.measure(self._text) if self._text else 0
        iw = ifont.measure(icon_char(self._icon)) if ifont else 0
        gap = px(9) if (tw and iw) else 0
        padx = px(self._PADX[s]) if self._text else (h - iw) // 2
        w = max(h, padx * 2 + iw + gap + tw) if self._text else h
        self._geo = (w, h, padx, tw, iw, gap)
        self.configure(width=w + 4, height=h + 4)
        self._draw()

    def _palette(self):
        t = T()
        s, pbg = self._style, self._pbg
        if not self._enabled:
            return (blend(pbg, t["fg_muted"], 0.13), blend(pbg, t["fg_muted"], 0.13),
                    blend(t["fg_muted"], pbg, 0.10))
        if s in ("primary", "danger", "excel"):
            base = t["bg_btn_primary"] if s == "primary" else t["bg_btn_danger"] if s == "danger" else EXCEL_GREEN
            bg = blend(base, "#000000", 0.28) if self._down else blend(base, "#000000", 0.13) if self._hover else base
            return bg, bg, on_color(base)
        if s == "soft":
            base = blend(t["bg_panel"], t["accent"], 0.13)
            bg = blend(base, t["accent"], 0.20) if self._down else blend(base, t["accent"], 0.10) if self._hover else base
            return bg, bg, t["fg_accent"]
        if s in ("quiet", "quiet_danger"):
            col = t["fg_accent"] if s == "quiet" else t["fg_error"]
            bg = blend(pbg, col, 0.20) if self._down else blend(pbg, col, 0.10) if self._hover else pbg
            return bg, bg, col
        edge = blend(t["fg_muted"], pbg, 0.40)
        bg = t["bg_panel"]
        if self._down:
            return blend(bg, t["accent"], 0.18), t["accent"], t["fg_bright"]
        if self._hover:
            return blend(bg, t["accent"], 0.07), t["accent"], t["fg_bright"]
        return bg, edge, t["fg_bright"]

    def _draw(self):
        self.delete("all")
        w, h, padx, tw, iw, gap = self._geo
        fill, edge, fg = self._palette()
        r = min(px(10), h // 2)
        ox = oy = 2
        if self._focus and self._enabled:
            _round_rect(self, ox - 2, oy - 2, ox + w + 2, oy + h + 2, r + 2, fill="", outline=T()["border_focus"], width=2)
        _round_rect(self, ox, oy, ox + w, oy + h, r, fill=fill, outline=edge, width=1)
        total = iw + gap + tw
        x = ox + (w - total) / 2
        cy = oy + h / 2
        if iw:
            self.create_text(x, cy, text=icon_char(self._icon), font=icon_font(self._ICON[self._size]),
                             fill=fg, anchor="w")
            x += iw + gap
        if tw:
            self.create_text(x, cy, text=self._text, font=font(self._FONT[self._size]), fill=fg, anchor="w")
        self.configure(cursor="hand2" if self._enabled else "arrow")

    def _set(self, **kw):
        for k, v in kw.items():
            setattr(self, "_" + k, v)
        self._draw()

    def _on_press(self, _e=None):
        if self._enabled:
            self._set(down=True)

    def _on_release(self, e=None):
        was = self._down
        self._set(down=False)
        if not (self._enabled and was):
            return
        if e is not None and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self.invoke()

    def _on_key(self, _e=None):
        self.invoke()
        return "break"

    def invoke(self):
        if self._enabled and self._cmd:
            self._cmd()

    def set_text(self, text: str):
        self._text = text
        self._layout()

    def set_icon(self, icon: str):
        self._icon = icon
        self._layout()

    def set_enabled(self, enabled: bool):
        self._enabled = bool(enabled)
        self._down = False
        self.configure(takefocus=1 if enabled else 0)
        self._draw()

    def set_style(self, style: str):
        self._style = self._ALIAS.get(style, style)
        self._draw()

    def set_command(self, cmd: Optional[Callable]):
        self._cmd = cmd

    def update_theme(self):
        self._draw()


class _ChoiceBase(tk.Frame):
    KIND = "check"

    def __init__(self, parent, text: str, hint: str = "", bg: Optional[str] = None,
                 command: Optional[Callable] = None, wrap: int = 0):
        pbg = bg or _bgof(parent)
        super().__init__(parent, bg=pbg, takefocus=1, highlightthickness=0, bd=0)
        self._pbg = pbg
        self._command = command
        self._hover = False
        self._focus = False
        self._enabled = True
        self._cv = tk.Canvas(self, width=px(24), height=px(24), bg=pbg, highlightthickness=0, bd=0)
        self._cv.grid(row=0, column=0, sticky="n", padx=(0, 10), pady=(1, 0))
        self._txt = tk.Label(self, text=text, bg=pbg, fg=T()["fg_main"], font=font("body"),
                             justify="left", anchor="w", wraplength=wrap or 0)
        self._txt.grid(row=0, column=1, sticky="w")
        self._hint = None
        if hint:
            self._hint = tk.Label(self, text=hint, bg=pbg, fg=T()["fg_sec"], font=font("small"),
                                  justify="left", anchor="w", wraplength=wrap or 0)
            self._hint.grid(row=1, column=1, sticky="w", pady=(2, 0))
        self.columnconfigure(1, weight=1)
        for w in (self, self._cv, self._txt) + ((self._hint,) if self._hint else ()):
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)
            w.bind("<Button-1>", self._on_click)
            w.configure(cursor="hand2")
        self.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.bind("<FocusOut>", lambda e: self._set_focus(False))
        self.bind("<space>", self._on_key)

    def _set_focus(self, v):
        self._focus = v
        self._draw()

    def _on_enter(self, _e=None):
        self._hover = True
        self._draw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._draw()

    def _on_key(self, _e=None):
        self._toggle()
        return "break"

    def _on_click(self, _e=None):
        if self._enabled:
            self._toggle()

    def set_enabled(self, enabled: bool):
        self._enabled = bool(enabled)
        t = T()
        fg = t["fg_main"] if enabled else t["fg_muted"]
        self._txt.configure(fg=fg)
        for w in [self._cv, self._txt] + ([self._hint] if self._hint else []):
            w.configure(cursor="hand2" if enabled else "arrow")
        self.configure(takefocus=1 if enabled else 0)
        self._draw()

    def set_text(self, text: str):
        self._txt.configure(text=text)

    def _toggle(self):
        raise NotImplementedError

    def _draw(self):
        self._draw_raw()
        k = ui_scale()
        if k > 1.01:
            self._cv.scale("all", 0, 0, k, k)

    def _draw_raw(self):
        raise NotImplementedError

    def _ring(self):
        if self._focus:
            self._cv.create_rectangle(1, 1, 23, 23, outline=T()["border_focus"], width=2) \
                if self.KIND == "check" else \
                self._cv.create_oval(1, 1, 23, 23, outline=T()["border_focus"], width=2)


class Check(_ChoiceBase):

    KIND = "check"

    def __init__(self, parent, text: str, variable: Optional[tk.BooleanVar] = None,
                 command: Optional[Callable] = None, hint: str = "", bg: Optional[str] = None,
                 wrap: int = 0):
        super().__init__(parent, text, hint, bg, command, wrap)
        self.var = variable if variable is not None else tk.BooleanVar(value=False)
        self._trace = self.var.trace_add("write", lambda *_: self._safe_draw())
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._draw()

    def _on_destroy(self, e=None):
        if e is not None and e.widget is not self:
            return
        try:
            self.var.trace_remove("write", self._trace)
        except Exception:
            pass

    def _safe_draw(self):
        try:
            self._draw()
        except tk.TclError:
            pass

    def _toggle(self):
        self.var.set(not self.var.get())
        if self._command:
            self._command()

    def _draw_raw(self):
        t = T()
        cv = self._cv
        cv.delete("all")
        on = bool(self.var.get())
        self._ring()
        if not self._enabled:
            fill = blend(self._pbg, t["fg_muted"], 0.12)
            outline = blend(self._pbg, t["fg_muted"], 0.35)
            cv.create_rectangle(4, 4, 20, 20, fill=fill, outline=outline, width=1.5)
            if on:
                cv.create_line(8, 12, 11, 16, 17, 8, fill=t["fg_muted"], width=2.5,
                               capstyle="round", joinstyle="round")
            return
        acc = t["bg_btn_primary"]
        if on:
            fill = blend(acc, "#000000", 0.14) if self._hover else acc
            cv.create_rectangle(4, 4, 20, 20, fill=fill, outline=fill, width=1.5)
            cv.create_line(8, 12, 11, 16, 17, 8, fill=on_color(acc), width=2.5,
                           capstyle="round", joinstyle="round")
        else:
            outline = t["accent"] if self._hover else blend(t["fg_muted"], self._pbg, 0.10)
            fill = blend(t["bg_input"], t["accent"], 0.06) if self._hover else t["bg_input"]
            cv.create_rectangle(4, 4, 20, 20, fill=fill, outline=outline, width=1.5)


class Radio(_ChoiceBase):

    KIND = "radio"

    def __init__(self, parent, text: str, variable: tk.Variable, value,
                 command: Optional[Callable] = None, hint: str = "", bg: Optional[str] = None,
                 wrap: int = 0):
        super().__init__(parent, text, hint, bg, command, wrap)
        self.var, self.value = variable, value
        self._trace = self.var.trace_add("write", lambda *_: self._safe_draw())
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._draw()

    def _on_destroy(self, e=None):
        if e is not None and e.widget is not self:
            return
        try:
            self.var.trace_remove("write", self._trace)
        except Exception:
            pass

    def _safe_draw(self):
        try:
            self._draw()
        except tk.TclError:
            pass

    def _toggle(self):
        if self.var.get() != self.value:
            self.var.set(self.value)
        if self._command:
            self._command()

    def _draw_raw(self):
        t = T()
        cv = self._cv
        cv.delete("all")
        on = self.var.get() == self.value
        self._ring()
        acc = t["bg_btn_primary"]
        if not self._enabled:
            cv.create_oval(4, 4, 20, 20, fill=blend(self._pbg, t["fg_muted"], 0.12),
                           outline=blend(self._pbg, t["fg_muted"], 0.35), width=1.5)
            if on:
                cv.create_oval(9, 9, 15, 15, fill=t["fg_muted"], outline=t["fg_muted"])
            return
        if on:
            cv.create_oval(4, 4, 20, 20, fill=t["bg_input"], outline=acc, width=2)
            cv.create_oval(8, 8, 16, 16, fill=acc, outline=acc)
        else:
            outline = t["accent"] if self._hover else blend(t["fg_muted"], self._pbg, 0.10)
            cv.create_oval(4, 4, 20, 20, fill=t["bg_input"], outline=outline, width=1.5)


class Segmented(tk.Frame):


    def __init__(self, parent, options: Sequence[Tuple[str, str]], variable: tk.StringVar,
                 command: Optional[Callable] = None, bg: Optional[str] = None, size: str = "md"):
        t = T()
        pbg = bg or _bgof(parent)
        super().__init__(parent, bg=t["fg_muted"], bd=0)
        self._pbg = pbg
        self.var = variable
        self._command = command
        self._btns: Dict[str, tk.Label] = {}
        self._hover: Optional[str] = None
        py = 8 if size == "md" else 5
        for i, (value, label) in enumerate(options):
            b = tk.Label(self, text=label, font=font("btn_sm" if size == "sm" else "btn"), padx=16, pady=py,
                         cursor="hand2", takefocus=1, highlightthickness=2)
            b.pack(side="left", padx=(1 if i == 0 else 0, 1), pady=1)
            b.bind("<Button-1>", lambda e, v=value: self._select(v))
            b.bind("<Enter>", lambda e, v=value: self._set_hover(v))
            b.bind("<Leave>", lambda e: self._set_hover(None))
            b.bind("<space>", lambda e, v=value: (self._select(v), "break")[1])
            b.bind("<Return>", lambda e, v=value: (self._select(v), "break")[1])
            self._btns[value] = b
        self._trace = self.var.trace_add("write", lambda *_: self._safe_paint())
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._paint()

    def _on_destroy(self, e=None):
        if e is not None and e.widget is not self:
            return
        try:
            self.var.trace_remove("write", self._trace)
        except Exception:
            pass

    def _safe_paint(self):
        try:
            self._paint()
        except tk.TclError:
            pass

    def _set_hover(self, v):
        self._hover = v
        self._paint()

    def _select(self, value):
        if self.var.get() != value:
            self.var.set(value)
            if self._command:
                self._command()

    def _paint(self):
        t = T()
        acc = t["bg_btn_primary"]
        for value, b in self._btns.items():
            if self.var.get() == value:
                bg, fg = acc, on_color(acc)
            elif self._hover == value:
                bg, fg = blend(t["bg_panel"], t["accent"], 0.10), t["fg_bright"]
            else:
                bg, fg = t["bg_panel"], t["fg_main"]
            b.configure(bg=bg, fg=fg, highlightbackground=bg, highlightcolor=t["border_focus"])


class Notice(tk.Frame):

    _ICON = {"info": "info-circle", "success": "circle-check", "warning": "alert-triangle", "error": "alert-circle"}

    def __init__(self, parent, bg: Optional[str] = None):
        pbg = bg or _bgof(parent, "bg_root")
        super().__init__(parent, bg=pbg, bd=0, highlightthickness=0)
        self._pbg = pbg
        self._box: Optional[tk.Frame] = None
        self._msg: Optional[tk.Label] = None
        self._det: Optional[tk.Label] = None
        self._job = None

    def clear(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if self._box is not None:
            try:
                self._box.destroy()
            except tk.TclError:
                pass
            self._box = None
        reclaim(self)

    def show(self, message: str, level: str = "info", detail: str = "",
             action: Optional[Tuple[str, Callable]] = None, timeout: int = 0):
        self.clear()
        timeout = 3000 if not timeout else min(3000, max(1, int(timeout)))
        t = T()
        color = _level_color(level)
        bg = blend(t["bg_panel"], color, 0.12 if not theme.is_dark else 0.20)
        box = tk.Frame(self, bg=bg, bd=0, highlightthickness=1, highlightbackground=blend(bg, color, 0.45))
        box.pack(fill="x", pady=(0, 12))
        tk.Label(box, text=icon_char(self._ICON.get(level, "info-circle")), font=icon_font(22), fg=color,
                 bg=bg).pack(side="left", padx=(16, 4), pady=12, anchor="n")
        inner = tk.Frame(box, bg=bg)
        inner.pack(side="left", fill="x", expand=True, padx=(8, 14), pady=12)
        self._msg = tk.Label(inner, text=message, bg=bg, fg=t["fg_bright"], font=font("body_b"),
                             justify="left", anchor="w")
        self._msg.pack(anchor="w", fill="x")
        self._det = None
        if detail:
            self._det = tk.Label(inner, text=detail, bg=bg, fg=t["fg_main"], font=font("small"),
                                 justify="left", anchor="w")
            self._det.pack(anchor="w", fill="x", pady=(2, 0))
        right = tk.Frame(box, bg=bg)
        right.pack(side="right", padx=(0, 10), pady=8)
        if action:
            Btn(right, action[0], cmd=lambda: (self.clear(), action[1]()), style="secondary",
                size="sm", bg=bg).pack(side="left", padx=(0, 4))
        Btn(right, icon="x", cmd=self.clear, style="quiet", size="sm", bg=bg).pack(side="left")
        self._box = box

        def _wrap(_e=None):
            try:
                wrap = max(240, inner.winfo_width() - 4)
                self._msg.configure(wraplength=wrap)
                if self._det is not None:
                    self._det.configure(wraplength=wrap)
            except tk.TclError:
                pass
        inner.bind("<Configure>", _wrap)
        self._job = self.after(timeout, self.clear)


class Card(tk.Frame):


    def __init__(self, parent, title: str = "", hint: str = "", pad: int = 20,
                 bg: str = "bg_panel", border: bool = True):
        t = T()
        bgc = t.get(bg, bg)
        super().__init__(parent, bg=bgc, bd=0,
                         highlightthickness=1 if border else 0, highlightbackground=t["border"])
        self.body = tk.Frame(self, bg=bgc)
        self.body.pack(fill="both", expand=True, padx=pad, pady=pad)
        self._bg = bgc
        if title:
            heading(self.body, title, hint, bg=bgc).pack(anchor="w", fill="x", pady=(0, 12))


def heading(parent, text: str, hint: str = "", bg: str = "bg_panel", role: str = "heading",
            wrap: int = 0) -> tk.Frame:
    t = T()
    bgc = t.get(bg, bg)
    f = tk.Frame(parent, bg=bgc)
    tk.Label(f, text=text, bg=bgc, fg=t["fg_bright"], font=font(role), anchor="w",
             justify="left").pack(anchor="w")
    if hint:
        h = tk.Label(f, text=hint, bg=bgc, fg=t["fg_sec"], font=font("body"), anchor="w",
                     justify="left", wraplength=wrap or 0)
        h.pack(anchor="w", pady=(3, 0), fill="x")
        if not wrap:
            f.bind("<Configure>", lambda e, h=h: h.configure(wraplength=max(200, e.width - 4)))
    return f


def field(parent, label: str, hint: str = "", bg: str = "bg_panel",
          help: str = "") -> Tuple[tk.Frame, tk.Frame]:
    t = T()
    bgc = t.get(bg, bg)
    f = tk.Frame(parent, bg=bgc)
    top = tk.Frame(f, bg=bgc)
    top.pack(anchor="w", fill="x")
    tk.Label(top, text=label, bg=bgc, fg=t["fg_bright"], font=font("body_b"), anchor="w").pack(side="left")
    if help:
        HelpDot(top, help, bg=bgc).pack(side="left", padx=(6, 0))
    slot = tk.Frame(f, bg=bgc)
    slot.pack(anchor="w", fill="x", pady=(5, 0))
    if hint:
        h = tk.Label(f, text=hint, bg=bgc, fg=t["fg_sec"], font=font("small"), anchor="w", justify="left")
        h.pack(anchor="w", fill="x", pady=(4, 0))
        f.bind("<Configure>", lambda e, h=h: h.configure(wraplength=max(200, e.width - 4)))
    return f, slot


class EntryBox(tk.Frame):


    def __init__(self, parent, textvariable: Optional[tk.Variable] = None, width: int = 0,
                 mono: bool = False, justify: str = "left", show: str = "", bg: Optional[str] = None,
                 dense: bool = False):
        t = T()
        super().__init__(parent, bg=t["bg_input"], bd=0, highlightthickness=1,
                         highlightbackground=blend(t["fg_muted"], t["bg_panel"], 0.30),
                         highlightcolor=t["border_focus"])
        self._t = t
        self._dense = dense
        kw = dict(textvariable=textvariable, bg=t["bg_input"], fg=t["fg_bright"], relief="flat", bd=0,
                  highlightthickness=0, font=font("small" if dense else ("mono" if mono else "body")),
                  insertbackground=t["fg_bright"], justify=justify,
                  disabledbackground=t["bg_card"], disabledforeground=t["fg_muted"],
                  selectbackground=t["bg_selected"], selectforeground=on_color(t["bg_selected"]))
        if show:
            kw["show"] = show
        if width:
            kw["width"] = width
        self.entry = tk.Entry(self, **kw)
        self._pad = (7, 4) if dense else (10, 8)
        self.entry.pack(fill="x", expand=not width, padx=self._pad[0], pady=self._pad[1])
        self.entry.bind("<FocusIn>", lambda e: self._focus(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._focus(False), add="+")
        self.bind("<Button-1>", lambda e: self.entry.focus_set())

    def _focus(self, on: bool):
        try:
            self.configure(highlightthickness=2 if on else 1)
            px_, py_ = self._pad
            self.entry.pack_configure(padx=(px_ - 1 if on else px_), pady=(py_ - 1 if on else py_))
        except tk.TclError:
            pass

    def get(self) -> str:
        return self.entry.get()

    def set(self, value: str):
        self.entry.delete(0, "end")
        self.entry.insert(0, value)

    def set_enabled(self, enabled: bool):
        self.entry.configure(state="normal" if enabled else "disabled")
        self.configure(bg=self._t["bg_input"] if enabled else self._t["bg_card"])

    def focus_set(self):
        self.entry.focus_set()

    def select_all(self):
        self.entry.select_range(0, "end")
        self.entry.icursor("end")

    def bind_entry(self, sequence, func, add="+"):
        return self.entry.bind(sequence, func, add=add)


def entry(parent, variable: Optional[tk.Variable] = None, width: int = 0, mono: bool = False,
          justify: str = "left", dense: bool = False) -> EntryBox:
    return EntryBox(parent, variable, width=width, mono=mono, justify=justify, dense=dense)


def choice(parent, variable: tk.Variable, options: Sequence[Tuple[str, str]], width: int = 24,
           command: Optional[Callable] = None, dense: bool = False) -> ttk.Combobox:
    values = [v for v, _ in options]
    labels = [l for _, l in options]

    def lab(v):
        try:
            return labels[values.index(str(v))]
        except ValueError:
            return str(v)

    disp = tk.StringVar(value=lab(variable.get()))
    cb = ttk.Combobox(parent, textvariable=disp, values=labels, width=width, state="readonly",
                      font=font("small" if dense else "body"),
                      style="Testora.Dense.TCombobox" if dense else "Testora.TCombobox")

    def on_select(_e=None):
        try:
            variable.set(values[labels.index(disp.get())])
        except ValueError:
            return
        cb.selection_clear()
        if command:
            command()

    def on_var(*_):
        try:
            disp.set(lab(variable.get()))
        except tk.TclError:
            pass

    cb.bind("<<ComboboxSelected>>", on_select)
    tid = variable.trace_add("write", on_var)

    def _cleanup(e=None):
        if e is not None and e.widget is not cb:
            return
        try:
            variable.trace_remove("write", tid)
        except Exception:
            pass
    cb.bind("<Destroy>", _cleanup, add="+")
    return cb


def popup_menu(anchor: tk.Misc, items) -> None:
    t = T()
    m = tk.Menu(anchor, tearoff=0, font=font("body"), bg=t["bg_panel"], fg=t["fg_main"],
                activebackground=t["bg_selected"], activeforeground=on_color(t["bg_selected"]),
                bd=0, relief="flat")

    def build(menu, entries):
        for it in entries:
            if it is None:
                menu.add_separator()
            elif isinstance(it[1], (list, tuple)):
                sub = tk.Menu(menu, tearoff=0, font=font("body"), bg=t["bg_panel"], fg=t["fg_main"],
                              activebackground=t["bg_selected"], activeforeground=on_color(t["bg_selected"]))
                build(sub, it[1])
                menu.add_cascade(label=it[0], menu=sub)
            else:
                label = it[0]
                if len(it) > 2:
                    label = ("\u2022  " if it[2] else "     ") + label
                menu.add_command(label=label, command=it[1])
    build(m, items)
    x = anchor.winfo_rootx()
    y = anchor.winfo_rooty() + anchor.winfo_height()
    try:
        m.tk_popup(x, y)
    finally:
        m.grab_release()


_SCROLLABLES: Dict[str, tk.Canvas] = {}
_wheel_state = {"installed": False}


def _wheel_handler(event):
    node = event.widget
    hops = 0
    while node is not None and not isinstance(node, str) and hops < 60:
        if isinstance(node, (tk.Text, tk.Listbox, ttk.Treeview, ttk.Combobox)):
            return
        cv = _SCROLLABLES.get(str(node))
        if cv is not None:
            try:
                lo, hi = cv.yview()
                if lo <= 0.0 and hi >= 1.0:
                    return
                if getattr(event, "num", 0) == 4:
                    step = -2
                elif getattr(event, "num", 0) == 5:
                    step = 2
                else:
                    d = event.delta
                    step = -2 if d > 0 else 2
                    if abs(d) < 120 and abs(d) >= 1:
                        step = -int(d) or (-1 if d > 0 else 1)
                cv.yview_scroll(step, "units")
            except tk.TclError:
                pass
            return
        node = getattr(node, "master", None)
        hops += 1


def _install_wheel(widget: tk.Misc):
    if _wheel_state["installed"]:
        return
    _wheel_state["installed"] = True
    widget.bind_all("<MouseWheel>", _wheel_handler, add="+")
    widget.bind_all("<Button-4>", _wheel_handler, add="+")
    widget.bind_all("<Button-5>", _wheel_handler, add="+")


def scrolled_frame(parent, bg_key: str = "bg_panel") -> tuple:

    t = T()
    bg = t.get(bg_key, bg_key)
    host = tk.Frame(parent, bg=bg)
    host.pack(fill="both", expand=True)
    host.rowconfigure(0, weight=1)
    host.columnconfigure(0, weight=1)
    cv = tk.Canvas(host, bg=bg, highlightthickness=0, bd=0, width=2, height=2)
    sb = ttk.Scrollbar(host, orient="vertical", command=cv.yview)
    inner = tk.Frame(cv, bg=bg)
    win = cv.create_window((0, 0), window=inner, anchor="nw")
    cv.configure(yscrollcommand=sb.set)
    cv.grid(row=0, column=0, sticky="nsew")
    sb.grid(row=0, column=1, sticky="ns")

    def _sync(_e=None):
        try:
            cv.configure(scrollregion=cv.bbox("all"))
            need = inner.winfo_reqheight() > cv.winfo_height() + 1
            if need and not sb.winfo_ismapped():
                sb.grid()
            elif not need and sb.winfo_ismapped():
                sb.grid_remove()
                cv.yview_moveto(0)
        except tk.TclError:
            pass

    inner.bind("<Configure>", _sync)
    cv.bind("<Configure>", lambda e: (cv.itemconfigure(win, width=e.width), _sync()))
    _SCROLLABLES[str(cv)] = cv
    cv.bind("<Destroy>", lambda e: _SCROLLABLES.pop(str(cv), None), add="+")
    _install_wheel(cv)
    cv._sb = sb
    cv._host = host
    return cv, inner


def centered(parent, max_width: int = 900, bg: Optional[str] = None) -> tk.Frame:

    bgc = bg or _bgof(parent)
    outer = tk.Frame(parent, bg=bgc)
    outer.pack(fill="both", expand=True)
    inner = tk.Frame(outer, bg=bgc)
    inner.pack(fill="both", expand=True)

    def _fit(e):
        inner.pack_configure(padx=(0, max(0, e.width - max_width)))
    outer.bind("<Configure>", _fit)
    return inner


def text_box(parent, height: int = 8, mono: bool = True, wrap: str = "none",
             fg: str = "fg_code", bg: str = "bg_code", hscroll: bool = True,
             readonly: bool = True) -> Tuple[tk.Frame, tk.Text]:

    t = T()
    frame = tk.Frame(parent, bg=t.get(bg, bg), highlightthickness=1, highlightbackground=t["border"])
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    txt = tk.Text(frame, height=height, bg=t.get(bg, bg), fg=t.get(fg, fg),
                  font=font("mono" if mono else "body"), relief="flat", bd=0, wrap=wrap,
                  padx=12, pady=8, insertbackground=t["fg_bright"],
                  selectbackground=t["bg_selected"], selectforeground=on_color(t["bg_selected"]),
                  highlightthickness=0)
    vsb = ttk.Scrollbar(frame, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=vsb.set)
    txt.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    if hscroll and wrap == "none":
        hsb = ttk.Scrollbar(frame, orient="horizontal", command=txt.xview)
        txt.configure(xscrollcommand=hsb.set)
        hsb.grid(row=1, column=0, sticky="ew")
    if readonly:
        txt.configure(state="disabled")
    return frame, txt


class Dialog(tk.Toplevel):


    def __init__(self, parent, title: str, subtitle: str = "", width: int = 760, height: int = 620,
                 scroll: bool = True, modal: bool = True, title_icon: str = ""):
        super().__init__(parent)
        t = T()
        self.configure(bg=t["bg_panel"])
        self.title(title)
        try:
            set_app_icon(self)
        except Exception:
            pass
        self.minsize(min(px(width), 560), min(px(height), 420))
        try:
            self.transient(parent.winfo_toplevel())
        except tk.TclError:
            pass
        head = tk.Frame(self, bg=t["bg_panel"])
        head.pack(fill="x", padx=24, pady=(20, 14))
        title_row = tk.Frame(head, bg=t["bg_panel"])
        title_row.pack(anchor="w", fill="x")
        if title_icon:
            Icon(title_row, title_icon, size=22, fg="fg_accent", bg=t["bg_panel"]).pack(side="left", padx=(0, 9))
        tk.Label(title_row, text=title, bg=t["bg_panel"], fg=t["fg_bright"], font=font("title"),
                 anchor="w").pack(side="left")
        if subtitle:
            s = tk.Label(head, text=subtitle, bg=t["bg_panel"], fg=t["fg_sec"], font=font("body"),
                         anchor="w", justify="left")
            s.pack(anchor="w", fill="x", pady=(4, 0))
            head.bind("<Configure>", lambda e, s=s: s.configure(wraplength=max(300, e.width - 8)))
        tk.Frame(self, bg=t["border"], height=1).pack(fill="x")

        tk.Frame(self, bg=t["border"], height=1).pack(fill="x", side="bottom")
        self.footer = tk.Frame(self, bg=t["bg_root"])
        self.footer.pack(fill="x", side="bottom")
        self.footer_inner = tk.Frame(self.footer, bg=t["bg_root"])
        self.footer_inner.pack(fill="x", padx=24, pady=12)

        self.notice_host = tk.Frame(self, bg=t["bg_panel"])
        self.notice_host.pack(fill="x", padx=24)
        self.notice = Notice(self.notice_host, bg=t["bg_panel"])
        self.notice.pack(fill="x", pady=(10, 0))

        if scroll:
            _, inner = scrolled_frame(self, "bg_panel")
            self.body = tk.Frame(inner, bg=t["bg_panel"])
            self.body.pack(fill="both", expand=True, padx=24, pady=(14, 22))
        else:
            self.body = tk.Frame(self, bg=t["bg_panel"])
            self.body.pack(fill="both", expand=True, padx=24, pady=(14, 14))
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        width, height = min(px(width), sw - 60), min(px(height), sh - 100)
        center_window(self, width, height, parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else None)
        if modal:
            try:
                self.wait_visibility()
                self.grab_set()
            except tk.TclError:
                pass

    def add_buttons(self, primary: Optional[Tuple[str, Callable]] = None,
                    secondary: Optional[Tuple[str, Callable]] = None,
                    extra: Optional[List[Tuple[str, Callable]]] = None):
        if primary:
            Btn(self.footer_inner, primary[0], cmd=primary[1], style="primary", size="lg",
                bg=self.footer_inner.cget("bg")).pack(side="right")
        if secondary:
            Btn(self.footer_inner, secondary[0], cmd=secondary[1], style="secondary",
                bg=self.footer_inner.cget("bg")).pack(side="right", padx=(0, 10))
        for text, cmd in (extra or []):
            Btn(self.footer_inner, text, cmd=cmd, style="quiet",
                bg=self.footer_inner.cget("bg")).pack(side="left", padx=(0, 6))

    def close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class ProgressBar(tk.Frame):
    def __init__(self, parent, bg: Optional[str] = None, **kw):
        t = T()
        pbg = kw.pop("bg", None) or bg or _bgof(parent)
        super().__init__(parent, bg=pbg)
        self._v = tk.DoubleVar(value=0)
        self._bar = ttk.Progressbar(self, variable=self._v, maximum=100, mode="determinate",
                                    style="Testora.Horizontal.TProgressbar")
        self._lbl = tk.Label(self, text="", bg=pbg, fg=t["fg_sec"], font=font("small"), anchor="w")
        self._bar.pack(fill="x")
        self._lbl.pack(anchor="w", pady=(4, 0))

    def set(self, done, total, unit: str = ""):
        pct = done / total * 100 if total else 0
        self._v.set(pct)
        self._lbl.configure(text=f"{done}/{total}{(' ' + unit) if unit else ''}  ({pct:.0f}%)")

    def set_text(self, text: str):
        self._lbl.configure(text=text)

    def reset(self):
        self._v.set(0)
        self._lbl.configure(text="")


class LogPanel(tk.Frame):
    LVLS = {"info": "fg_sec", "success": "fg_success", "error": "fg_error",
            "warning": "fg_warning", "accent": "fg_accent"}

    def __init__(self, parent, **kw):
        t = T()
        kw.setdefault("bg", t["bg_code"])
        super().__init__(parent, **kw)
        self._txt = tk.Text(self, bg=t["bg_code"], fg=t["fg_sec"], font=font("mono_s"), relief="flat",
                            bd=0, state="disabled", wrap="word", padx=12, pady=8, highlightthickness=0,
                            selectbackground=t["bg_selected"], selectforeground=on_color(t["bg_selected"]))
        sb = ttk.Scrollbar(self, orient="vertical", command=self._txt.yview)
        self._txt.configure(yscrollcommand=sb.set)
        for tag, fk in self.LVLS.items():
            self._txt.tag_configure(tag, foreground=t.get(fk, "#888"))
        sb.pack(side="right", fill="y")
        self._txt.pack(fill="both", expand=True)

    def log(self, msg, level="info"):
        import time
        self._txt.configure(state="normal")
        self._txt.insert(tk.END, f"[{time.strftime('%H:%M:%S')}] {msg}\n", level)
        self._txt.see(tk.END)
        self._txt.configure(state="disabled")

    def clear(self):
        self._txt.configure(state="normal")
        self._txt.delete("1.0", tk.END)
        self._txt.configure(state="disabled")


_img_cache: Dict[tuple, Dict[str, tk.PhotoImage]] = {}


def _seg_pixels(x0, y0, x1, y1, thick=1):
    pts = set()
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx - dy
    x, y = x0, y0
    while True:
        for ox in range(thick):
            for oy in range(thick):
                pts.add((x + ox, y + oy))
        if (x, y) == (x1, y1):
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy
    return pts


def check_images(master: tk.Misc) -> Dict[str, tk.PhotoImage]:

    root = master.winfo_toplevel()
    key = (theme.name, str(root))
    if key in _img_cache:
        return _img_cache[key]
    t = T()
    size = 20
    bg = t["bg_panel"]
    border = blend(t["fg_muted"], bg, 0.05)
    acc = t["bg_btn_primary"]
    tick = on_color(acc)
    out: Dict[str, tk.PhotoImage] = {}
    for name in ("off", "on"):
        img = tk.PhotoImage(master=root, width=size, height=size)
        tick_px = set()
        if name == "on":
            tick_px = _seg_pixels(5, 10, 8, 13, 2) | _seg_pixels(8, 13, 14, 6, 2)
        rows = []
        for y in range(size):
            row = []
            for x in range(size):
                inside = 2 <= x <= size - 3 and 2 <= y <= size - 3
                corner = (x in (2, size - 3)) and (y in (2, size - 3))
                edge = inside and (x in (2, size - 3) or y in (2, size - 3))
                if not inside or corner:
                    c = bg
                elif name == "on":
                    c = tick if (x, y) in tick_px else acc
                else:
                    c = border if edge else t["bg_input"]
                row.append(c)
            rows.append("{" + " ".join(row) + "}")
        img.put(" ".join(rows))
        out[name] = img
    _img_cache[key] = out
    return out


_GIL_SWITCH_INTERVAL = 0.001


def tune_gil_for_ui() -> None:





    try:
        if _sys.getswitchinterval() > _GIL_SWITCH_INTERVAL:
            _sys.setswitchinterval(_GIL_SWITCH_INTERVAL)
    except Exception:
        pass


def setup_ttk(root: tk.Misc):
    t = T()
    tune_gil_for_ui()
    apply_default_fonts(root)
    s = ttk.Style(root)
    try:
        s.theme_use("clam")
    except tk.TclError:
        pass
    body = tkfont.Font(root=root, font=font("body"))
    row_h = int(body.metrics("linespace")) + 16
    sel = t["bg_selected"]

    s.configure("Treeview", background=t["bg_panel"], foreground=t["fg_main"],
                fieldbackground=t["bg_panel"], rowheight=row_h, font=font("body"),
                borderwidth=0, relief="flat")
    s.configure("Treeview.Heading", background=t["bg_card"], foreground=t["fg_bright"],
                relief="flat", font=font("small_b"), padding=(10, 9), borderwidth=0)
    s.map("Treeview.Heading", background=[("active", t["bg_card2"])])
    s.map("Treeview", background=[("selected", sel)],
          foreground=[("selected", on_color(sel))])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    s.configure("Testora.Horizontal.TProgressbar", troughcolor=t["bg_card2"], background=t["bg_btn_primary"],
                thickness=10, borderwidth=0, lightcolor=t["bg_btn_primary"], darkcolor=t["bg_btn_primary"])
    s.configure("TGA.Horizontal.TProgressbar", troughcolor=t["bg_card2"], background=t["bg_btn_primary"],
                thickness=10, borderwidth=0)

    edge = blend(t["fg_muted"], t["bg_panel"], 0.30)
    s.configure("Testora.TCombobox", fieldbackground=t["bg_input"], background=t["bg_input"],
                foreground=t["fg_bright"], selectbackground=t["bg_input"],
                selectforeground=t["fg_bright"], arrowcolor=t["fg_main"], bordercolor=edge,
                lightcolor=edge, darkcolor=edge, padding=(8, 6), arrowsize=16, relief="flat")
    s.map("Testora.TCombobox",
          fieldbackground=[("readonly", t["bg_input"]), ("disabled", t["bg_card"])],
          foreground=[("readonly", t["fg_bright"]), ("disabled", t["fg_muted"])],
          bordercolor=[("focus", t["border_focus"]), ("hover", t["accent"])],
          lightcolor=[("focus", t["border_focus"])], darkcolor=[("focus", t["border_focus"])],
          arrowcolor=[("hover", t["accent"])])
    s.configure("TCombobox", fieldbackground=t["bg_input"], background=t["bg_input"],
                foreground=t["fg_bright"], arrowcolor=t["fg_main"], bordercolor=edge,
                lightcolor=edge, darkcolor=edge, padding=(8, 6))
    s.map("TCombobox", fieldbackground=[("readonly", t["bg_input"])],
          foreground=[("readonly", t["fg_bright"])])
    s.configure("Testora.Dense.TCombobox", fieldbackground=t["bg_input"], background=t["bg_input"],
                foreground=t["fg_bright"], selectbackground=t["bg_input"],
                selectforeground=t["fg_bright"], arrowcolor=t["fg_main"], bordercolor=edge,
                lightcolor=edge, darkcolor=edge, padding=(6, 2), arrowsize=13, relief="flat")
    s.map("Testora.Dense.TCombobox",
          fieldbackground=[("readonly", t["bg_input"]), ("disabled", t["bg_card"])],
          foreground=[("readonly", t["fg_bright"]), ("disabled", t["fg_muted"])],
          bordercolor=[("focus", t["border_focus"]), ("hover", t["accent"])],
          lightcolor=[("focus", t["border_focus"])], darkcolor=[("focus", t["border_focus"])],
          arrowcolor=[("hover", t["accent"])])
    root.option_add("*TCombobox*Listbox.background", t["bg_input"])
    root.option_add("*TCombobox*Listbox.foreground", t["fg_bright"])
    root.option_add("*TCombobox*Listbox.selectBackground", sel)
    root.option_add("*TCombobox*Listbox.selectForeground", on_color(sel))
    root.option_add("*TCombobox*Listbox.font", font("body"))

    for orient in ("Vertical", "Horizontal"):
        name = f"{orient}.TScrollbar"
        try:
            s.layout(name, [(f"{orient}.Scrollbar.trough", {
                "children": [(f"{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
                "sticky": "ns" if orient == "Vertical" else "we"})])
        except tk.TclError:
            pass
        s.configure(name, background=blend(t["fg_muted"], t["bg_panel"], 0.45),
                    troughcolor=t["bg_root"], bordercolor=t["bg_root"], lightcolor=t["bg_root"],
                    darkcolor=t["bg_root"], gripcount=0, width=12, arrowsize=12)
        s.map(name, background=[("active", t["fg_muted"]), ("pressed", t["fg_sec"])])

    s.configure("TNotebook", background=t["bg_root"], borderwidth=0)
    s.configure("TNotebook.Tab", background=t["bg_card"], foreground=t["fg_sec"],
                padding=[18, 9], font=font("body_b"))
    s.map("TNotebook.Tab", background=[("selected", t["bg_panel"])],
          foreground=[("selected", t["fg_bright"])])


def load_app_logo() -> Optional[tk.PhotoImage]:
    try:
        import os as _os
        here = _os.path.abspath(__file__)
        icon_path = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(here))), "icon.ico")
        with open(icon_path, "rb") as icon_file:
            data = icon_file.read()
        if len(data) < 22 or data[:4] != b"\x00\x00\x01\x00":
            return None
        count = int.from_bytes(data[4:6], "little")
        png_frames = []
        for index in range(count):
            entry = 6 + index * 16
            if entry + 16 > len(data):
                break
            size = int.from_bytes(data[entry + 8:entry + 12], "little")
            offset = int.from_bytes(data[entry + 12:entry + 16], "little")
            frame = data[offset:offset + size]
            if frame.startswith(b"\x89PNG\r\n\x1a\n"):
                png_frames.append(frame)
        if not png_frames:
            return None
        return tk.PhotoImage(data=_base64.b64encode(png_frames[-1]).decode("ascii"))
    except Exception:
        return None


def load_launcher_logo(master: Optional[tk.Misc] = None) -> Optional[tk.PhotoImage]:
    try:
        import os as _os
        here = _os.path.abspath(__file__)
        path = _os.path.join(_os.path.dirname(_os.path.dirname(here)), "assets", "launchericon.ico")
        with open(path, "rb") as icon_file:
            ico = icon_file.read()
        if len(ico) < 62 or ico[:4] != b"\x00\x00\x01\x00":
            return None
        offset = int.from_bytes(ico[18:22], "little")
        if offset + 40 > len(ico) or ico[offset:offset + 4] != b"\x28\x00\x00\x00":
            return None
        width = int.from_bytes(ico[offset + 4:offset + 8], "little", signed=True)
        full_height = int.from_bytes(ico[offset + 8:offset + 12], "little", signed=True)
        bits = int.from_bytes(ico[offset + 14:offset + 16], "little")
        height = abs(full_height) // 2
        if width <= 0 or height <= 0 or bits != 32:
            return None
        pixel_start = offset + 40
        stride = width * 4
        if pixel_start + stride * height > len(ico):
            return None
        bg_hex = T().get("bg_root", "#ffffff").lstrip("#")
        bg_rgb = tuple(int(bg_hex[i:i + 2], 16) for i in (0, 2, 4))
        pixels = bytearray()

        for y in range(height - 1, -1, -1):
            row = pixel_start + y * stride
            for x in range(width):
                pixel = ico[row + x * 4:row + x * 4 + 4]
                b = pixel[0]
                g = pixel[1]
                r = pixel[2]
                alpha = pixel[3]
                if alpha < 255:
                    r = (r * alpha + bg_rgb[0] * (255 - alpha)) // 255
                    g = (g * alpha + bg_rgb[1] * (255 - alpha)) // 255
                    b = (b * alpha + bg_rgb[2] * (255 - alpha)) // 255
                pixels.extend((r, g, b))
        ppm = f"P6\n{width} {height}\n255\n".encode("ascii") + bytes(pixels)

        return tk.PhotoImage(master=master, data=ppm, format="PPM")
    except Exception:
        return None

MAX_DISPLAY_CHARS  = 300_000
MAX_DISPLAY_LINES  = 400
MAX_LINE_CHARS     = 2_000
_LINE_SCAN_LIMIT   = 4_000_000
MAX_LABEL_CHARS    = 4_000


def preview_text(text: str, max_chars: int = MAX_DISPLAY_CHARS, max_lines: int = MAX_DISPLAY_LINES,
                 max_line_chars: int = MAX_LINE_CHARS) -> Tuple[str, bool]:



    if text is None:
        return "", False
    n = len(text)
    if n <= max_line_chars:
        return text, False
    out = []
    pos = 0
    used = 0
    lines = 0
    cut = False
    while pos < n and lines < max_lines and used < max_chars:
        nl = text.find("\n", pos, pos + max_line_chars + 1)
        if nl < 0:
            if pos + max_line_chars < n:
                seg_end = pos + max_line_chars
                sp = text.rfind(" ", pos, seg_end)
                if sp > pos + max_line_chars * 0.7:
                    seg_end = sp


                end = text.find("\n", seg_end, seg_end + _LINE_SCAN_LIMIT)
                line_len = (end if end >= 0 else n) - pos
                out.append(text[pos:seg_end] + f" … [+{line_len - (seg_end - pos):,} ký tự]")
                pos = end + 1 if end >= 0 else n
                cut = True
            else:
                out.append(text[pos:n])
                pos = n
        else:
            out.append(text[pos:nl])
            pos = nl + 1
        used += len(out[-1]) + 1
        lines += 1
    if pos < n:
        cut = True
    return "\n".join(out), cut

def truncate_for_display(text: str, max_chars: int = MAX_LABEL_CHARS) -> tuple:
    if text is None: return "", False
    if len(text) <= max_chars:
        return text, False
    head = text[:max_chars]
    sp = head.rfind(" ")
    if sp > max_chars * 0.7: head = head[:sp]
    return head + f" … [cắt bớt, còn {len(text)-len(head):,} ký tự nữa]", True

def set_text_safe(widget: "tk.Text", text: str, max_chars: int = MAX_DISPLAY_CHARS) -> bool:



    if text is None: text = ""
    head, cut = preview_text(text, max_chars=max_chars)
    widget.configure(state="normal")
    widget.delete("1.0", tk.END)
    if not cut:
        widget.insert("1.0", head)
        widget.configure(state="disabled")
        return False
    n = len(text)
    if n >= 1_000_000:
        size = f"{n / 1_000_000:.1f} MB"
    else:
        size = f"{n / 1000:.0f} KB"
    shown_lines = head.count("\n") + 1
    banner = (f"[Dữ liệu lớn: {n:,} ký tự ({size}) - chỉ hiện {shown_lines} dòng đầu, "
              f"dòng dài được cắt bớt. Dùng Copy để lấy đủ.]\n" + "-" * 40 + "\n")
    widget.insert("1.0", banner + head + "\n\n[... đã cắt bớt ...]")
    widget.configure(state="disabled")
    return True


_CPP_RULES = [
    ("preproc",  r'^\s*#[^\n]*'),
    ("comment",  r'//[^\n]*|/\*[\s\S]*?\*/'),
    ("string",   r'"(?:[^"\\]|\\.)*"|L"(?:[^"\\]|\\.)*"'),
    ("char_lit", r"'(?:[^'\\]|\\.)*'"),
    ("number",   r'\b0[xX][0-9a-fA-F]+[uUlL]*\b|\b\d+\.\d*[fFdD]?\b|\b\d+[uUlLfF]*\b'),
    ("func_call",r'\b[a-zA-Z_]\w*\b(?=\s*\()'),
    ("type",     r'\b(?:vector|map|set|pair|string|queue|stack|deque|array|tuple|bitset|'
                 r'priority_queue|unordered_map|unordered_set|multiset|multimap|'
                 r'size_t|int8_t|int16_t|int32_t|int64_t|uint8_t|uint16_t|uint32_t|uint64_t)\b'),
    ("kw_const", r'\b(?:INT_MAX|INT_MIN|LLONG_MAX|LLONG_MIN|LONG_MAX|LONG_MIN|UINT_MAX|'
                 r'ULLONG_MAX|EPS|PI|nullptr|true|false|NULL)\b'),
    ("keyword",  r'\b(?:int|long|double|float|char|bool|void|auto|const|static|'
                 r'return|if|else|for|while|do|break|continue|switch|case|default|'
                 r'struct|class|template|typename|namespace|using|new|delete|'
                 r'sizeof|typedef|enum|union|public|private|protected|'
                 r'virtual|override|inline|explicit|extern|register|volatile|'
                 r'goto|this|throw|try|catch|friend|mutable|operator|constexpr|decltype)\b'),
    ("builtin",  r'\b(?:std|cin|cout|cerr|endl|sort|min|max|abs|swap|reverse|unique|'
                 r'accumulate|count|find|next_permutation|prev_permutation|gcd|lcm|pow|sqrt|'
                 r'ceil|floor|round|fabs|log|log2|exp|main|'
                 r'printf|scanf|puts|getchar|putchar|gets|malloc|calloc|realloc|free|'
                 r'memset|memcpy|strlen|strcpy|strcmp|push_back|pop_back|push_front|pop_front|'
                 r'emplace_back|emplace|insert|erase|clear|resize|reserve|assign|'
                 r'begin|end|rbegin|rend|front|back|top|empty|size|make_pair|make_tuple|'
                 r'lower_bound|upper_bound|binary_search|to_string|stoi|stol|stoll|stod)\b'),
]
_PY_RULES = [
    ("docstring", r'"""[\s\S]*?"""|\'\'\' [\s\S]*?\'\'\''),
    ("comment",   r'#[^\n]*'),
    ("fstring",   r'f"(?:[^"\\]|\\.)*"|f\'(?:[^\'\\]|\\.)*\''),
    ("string",    r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\''),
    ("decorator", r'^\s*@[\w.]+'),
    ("keyword",   r'\b(?:def|class|import|from|as|return|if|elif|else|for|while|break|'
                  r'continue|pass|try|except|finally|raise|with|yield|await|async|'
                  r'and|or|not|in|is|lambda|global|nonlocal|del|assert)\b'),
    ("kw_const",  r'\b(?:True|False|None)\b'),
    ("func_call", r'\b[a-zA-Z_]\w*\b(?=\s*\()'),
    ("builtin",   r'\b(?:print|input|len|range|int|str|float|list|dict|set|tuple|bool|'
                  r'map|filter|sorted|reversed|enumerate|zip|sum|min|max|abs|round|'
                  r'open|type|isinstance|hasattr|getattr|setattr|repr|format|'
                  r'super|property|staticmethod|classmethod|object)\b'),
    ("number",    r'\b(?:0[xX][0-9a-fA-F]+|0[oO][0-7]+|0[bB][01]+|\d+\.\d*(?:[eE][+-]?\d+)?[jJ]?|\d+[jJ]?)\b'),
    ("self_cls",  r'\b(?:self|cls)\b'),
    ("func_def",  r'(?<=def\s)\w+'),
    ("class_def", r'(?<=class\s)\w+'),
]

_CPP_TAG_ORDER = ["func_call", "type", "kw_const", "keyword", "builtin",
                  "number", "char_lit", "string", "preproc", "comment"]
_PY_TAG_ORDER  = ["func_call", "keyword", "kw_const", "builtin", "number", "self_cls",
                  "func_def", "class_def", "decorator", "fstring", "string", "docstring", "comment"]

_CPP_HL = {
    "keyword":  "#569cd6",
    "kw_const": "#4fc1ff",
    "type":     "#4ec9b0",
    "func_call":"#dcdcaa",
    "builtin":  "#4ec9b0",
    "number":   "#b5cea8",
    "char_lit": "#ce9178",
    "string":   "#ce9178",
    "preproc":  "#c586c0",
    "comment":  "#6a9955",
}
_PY_HL = {
    "keyword":  "#cc99cd",
    "kw_const": "#4fc1ff",
    "func_call":"#dcdcaa",
    "builtin":  "#4ec9b0",
    "number":   "#b5cea8",
    "self_cls": "#9cdcfe",
    "func_def": "#dcdcaa",
    "class_def":"#4ec9b0",
    "decorator":"#c586c0",
    "fstring":  "#ce9178",
    "string":   "#ce9178",
    "docstring":"#608b4e",
    "comment":  "#6a9955",
}


_CPP_HL_LIGHT = {
    "keyword":  "#cf222e", "kw_const": "#0550ae", "type": "#953800", "func_call": "#8250df",
    "builtin":  "#0550ae", "number": "#0550ae", "char_lit": "#0a3069", "string": "#0a3069",
    "preproc":  "#8250df", "comment": "#57606a",
}
_PY_HL_LIGHT = {
    "keyword":  "#cf222e", "kw_const": "#0550ae", "func_call": "#8250df", "builtin": "#0550ae",
    "number":   "#0550ae", "self_cls": "#953800", "func_def": "#8250df", "class_def": "#953800",
    "decorator": "#8250df", "fstring": "#0a3069", "string": "#0a3069", "docstring": "#57606a",
    "comment":  "#57606a",
}

_OP_RULE = ("operator", r"->|::|<<|>>|[+\-*/%=<>!&|^~?]+")
_CPP_RULES.append(_OP_RULE)
_PY_RULES.append(("operator", r"\*\*|//|->|[+\-*/%=<>!&|^~@]+"))
_CPP_TAG_ORDER.insert(0, "operator")
_PY_TAG_ORDER.insert(0, "operator")

_SYN = {
    "one_dark": dict(fg="#d7dae0", keyword="#c678dd", kw_const="#d19a66", type="#e5c07b", func_call="#61afef",
                     func_def="#61afef", class_def="#e5c07b", builtin="#56b6c2", number="#d19a66",
                     string="#98c379", char_lit="#98c379", fstring="#98c379", docstring="#8aa677",
                     preproc="#e06c75", comment="#7f8a9c", operator="#5ec4d4", self_cls="#e06c75",
                     decorator="#d19a66"),
    "one_light": dict(fg="#2f3542", keyword="#a626a4", kw_const="#8a5a00", type="#9a6700", func_call="#2456c7",
                      func_def="#2456c7", class_def="#9a6700", builtin="#0b7285", number="#a35200",
                      string="#2f7d32", char_lit="#2f7d32", fstring="#2f7d32", docstring="#557a4f",
                      preproc="#c0392b", comment="#7a8194", operator="#0b7285", self_cls="#c0392b",
                      decorator="#8a5a00"),
    "dracula": dict(fg="#f8f8f2", keyword="#ff79c6", kw_const="#bd93f9", type="#8be9fd", func_call="#50fa7b",
                    func_def="#50fa7b", class_def="#8be9fd", builtin="#8be9fd", number="#bd93f9",
                    string="#f1fa8c", char_lit="#f1fa8c", fstring="#f1fa8c", docstring="#c8d18a",
                    preproc="#ffb86c", comment="#7f8fc4", operator="#ff79c6", self_cls="#ffb86c",
                    decorator="#ffb86c"),
    "nord": dict(fg="#d8dee9", keyword="#81a1c1", kw_const="#b48ead", type="#8fbcbb", func_call="#88c0d0",
                 func_def="#88c0d0", class_def="#8fbcbb", builtin="#8fbcbb", number="#b48ead",
                 string="#a3be8c", char_lit="#a3be8c", fstring="#a3be8c", docstring="#8fae86",
                 preproc="#d08770", comment="#7b88a1", operator="#81a1c1", self_cls="#d08770",
                 decorator="#ebcb8b"),
    "tokyo": dict(fg="#c0caf5", keyword="#bb9af7", kw_const="#ff9e64", type="#2ac3de", func_call="#7aa2f7",
                  func_def="#7aa2f7", class_def="#2ac3de", builtin="#7dcfff", number="#ff9e64",
                  string="#9ece6a", char_lit="#9ece6a", fstring="#9ece6a", docstring="#8ab762",
                  preproc="#f7768e", comment="#7982b3", operator="#89ddff", self_cls="#f7768e",
                  decorator="#e0af68"),
    "catppuccin": dict(fg="#cdd6f4", keyword="#cba6f7", kw_const="#fab387", type="#f9e2af", func_call="#89b4fa",
                       func_def="#89b4fa", class_def="#f9e2af", builtin="#94e2d5", number="#fab387",
                       string="#a6e3a1", char_lit="#a6e3a1", fstring="#a6e3a1", docstring="#8fcf95",
                       preproc="#f38ba8", comment="#8087a2", operator="#89dceb", self_cls="#f38ba8",
                       decorator="#f5c2e7"),
    "monokai": dict(fg="#f8f8f2", keyword="#f92672", kw_const="#ae81ff", type="#66d9ef", func_call="#a6e22e",
                    func_def="#a6e22e", class_def="#a6e22e", builtin="#66d9ef", number="#ae81ff",
                    string="#e6db74", char_lit="#e6db74", fstring="#e6db74", docstring="#c4bb62",
                    preproc="#fd971f", comment="#9a9b92", operator="#f92672", self_cls="#fd971f",
                    decorator="#a6e22e"),
    "solarized": dict(fg="#a0b0b0", keyword="#859900", kw_const="#d33682", type="#b58900", func_call="#268bd2",
                      func_def="#268bd2", class_def="#b58900", builtin="#2aa198", number="#d33682",
                      string="#2aa198", char_lit="#2aa198", fstring="#2aa198", docstring="#4fa7a0",
                      preproc="#cb4b16", comment="#7c9199", operator="#93a1a1", self_cls="#cb4b16",
                      decorator="#b58900"),
}
_SYN_FOR_THEME = {"dark": "one_dark", "light": "one_light", "sky_light": "one_light", "warm_latte": "one_light",
                  "nord": "nord", "dracula": "dracula", "tokyo_night": "tokyo", "catppuccin": "catppuccin",
                  "monokai": "monokai", "solarized": "solarized"}


def syntax_palette() -> Dict[str, str]:

    from .theme import ensure_contrast
    base = _SYN[_SYN_FOR_THEME.get(theme.name, "one_dark")]
    bg = T()["bg_code"]
    return {k: ensure_contrast(v, [bg], 4.6) for k, v in base.items()}


class CodeEditor(tk.Frame):


    def __init__(self, parent, lang="cpp", on_change=None, placeholder="", **kw):
        t = T()
        kw.setdefault("bg", t["bg_code"])
        kw.setdefault("highlightthickness", 1)
        kw.setdefault("highlightbackground", t["border"])
        super().__init__(parent, **kw)
        self._on_change = on_change
        self._lang = lang
        self._job = None
        self._gjob = None
        self._font_size = 12
        self._pal = syntax_palette()
        gutter_bg = blend(t["bg_code"], t["fg_muted"], 0.07)
        self._gutter_bg = gutter_bg
        self.rowconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)

        self._gut = tk.Canvas(self, width=px(56), height=2, bg=gutter_bg, highlightthickness=0, bd=0)
        self._gut.grid(row=0, column=0, sticky="ns")
        self.text = tk.Text(self, bg=t["bg_code"], fg=self._pal["fg"], font=font("mono", self._font_size),
                            relief="flat", bd=0, insertbackground=t["fg_bright"], insertwidth=2,
                            wrap="none", undo=True, maxundo=200, padx=14, pady=10, tabs="4c",
                            spacing1=1, spacing3=1, highlightthickness=0,
                            selectbackground=blend(t["bg_code"], t["accent"], 0.38),
                            selectforeground=self._pal["fg"], inactiveselectbackground=blend(t["bg_code"], t["accent"], 0.25))
        self._sy = ttk.Scrollbar(self, command=self.text.yview)
        sx = ttk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=self._yset, xscrollcommand=sx.set)
        self.text.grid(row=0, column=1, sticky="nsew")
        self._sy.grid(row=0, column=2, sticky="ns")
        sx.grid(row=1, column=1, columnspan=2, sticky="ew")
        self.text.tag_configure("curline", background=blend(t["bg_code"], t["accent"], 0.07))

        self.text.bind("<KeyRelease>", self._key)
        self.text.bind("<ButtonRelease>", self._key)
        self.text.bind("<Tab>", self._on_tab)
        self.text.bind("<Shift-Tab>", self._on_shift_tab)
        self.text.bind("<Return>", self._on_return)
        self.text.bind("<Control-a>", self._select_all)
        self.text.bind("<Control-A>", self._select_all)
        self.text.bind("<Control-slash>", self._toggle_comment)
        self.text.bind("<Control-MouseWheel>", self._on_zoom)
        for ch in ("(", "[", "{", '"', "'"):
            self.text.bind(ch, self._make_autopair(ch))
        for close_ch in (")", "]", "}"):
            self.text.bind(close_ch, self._make_skip_close(close_ch))
        self.text.bind("<BackSpace>", self._on_backspace)
        self.text.bind("<Configure>", lambda e: self._schedule_gutter())
        self.text.bind("<MouseWheel>", lambda e: self._schedule_gutter(), add="+")
        self._gut.bind("<MouseWheel>", lambda e: (self.text.event_generate("<MouseWheel>", delta=e.delta), "break")[1])
        self._gut.bind("<Button-1>", lambda e: self.text.focus_set())

        self._placeholder = None
        if placeholder:
            self._placeholder = tk.Label(self.text, text=placeholder, bg=t["bg_code"], fg=t["fg_muted"],
                                         font=font("mono", self._font_size), justify="left", anchor="nw", cursor="xterm")
            self._placeholder.place(x=16, y=10)
            self._placeholder.bind("<Button-1>", lambda e: self.text.focus_set())
        self.text.bind("<FocusIn>", lambda e: self.configure(highlightbackground=T()["border_focus"]), add="+")
        self.text.bind("<FocusOut>", lambda e: self.configure(highlightbackground=T()["border"]), add="+")
        self._hl()
        self._schedule_gutter()
        self._sync_placeholder()

    def _sync_placeholder(self):
        if self._placeholder is None:
            return
        try:
            if not self.text.get("1.0", "end-1c").strip():
                self._placeholder.place(x=16, y=10)
            else:
                self._placeholder.place_forget()
        except tk.TclError:
            pass

    _PAIR_MAP = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}

    def _select_all(self, event=None):
        self.text.tag_add("sel", "1.0", "end")
        return "break"

    def _toggle_comment(self, event=None):
        self.text.edit_separator()
        sel = self.text.tag_ranges("sel")
        start = self.text.index(f"{sel[0] if sel else tk.INSERT} linestart")
        end   = self.text.index(f"{sel[1] if sel else tk.INSERT} linestart")
        line = start
        cmt = "#" if self._lang == "python" else "//"
        while self.text.compare(line, "<=", end):
            text = self.text.get(line, f"{line} lineend")
            if text.lstrip().startswith(cmt):
                idx = text.find(cmt)
                self.text.delete(f"{line}+{idx}c", f"{line}+{idx+len(cmt)}c")
                if self.text.get(f"{line}+{idx}c") == " ":
                    self.text.delete(f"{line}+{idx}c")
            else:
                indent = len(text) - len(text.lstrip())
                self.text.insert(f"{line}+{indent}c", f"{cmt} ")
            line = self.text.index(f"{line}+1line")
        self.text.edit_separator()
        self._hl()
        return "break"

    def _on_zoom(self, event):
        delta = 1 if event.delta > 0 else -1
        self._font_size = max(9, min(30, self._font_size + delta))
        self.text.configure(font=font("mono", self._font_size))
        self._hl()
        self._schedule_gutter()
        return "break"

    def _make_autopair(self, ch):
        close = self._PAIR_MAP[ch]
        def handler(event):
            self.text.edit_separator()
            sel = self.text.tag_ranges("sel")
            if sel:
                selected = self.text.get(*sel)
                self.text.delete(*sel)
                self.text.insert(tk.INSERT, ch + selected + close)
            else:
                self.text.insert(tk.INSERT, ch + close)
                self.text.mark_set(tk.INSERT, f"{tk.INSERT}-1c")
            self.text.edit_separator()
            return "break"
        return handler

    def _make_skip_close(self, close_ch):
        def handler(event):
            pos = self.text.index(tk.INSERT)
            nxt = self.text.get(pos)
            if nxt == close_ch:
                self.text.mark_set(tk.INSERT, f"{pos}+1c")
                return "break"
        return handler

    def _on_backspace(self, event):
        pos = self.text.index(tk.INSERT)
        if pos == "1.0":
            return
        prev = self.text.get(f"{pos}-1c")
        nxt  = self.text.get(pos)
        pairs = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}
        if prev in pairs and nxt == pairs[prev]:
            self.text.delete(pos)
            return

        col = int(pos.split('.')[1])
        if col > 0:
            line_text = self.text.get(f"{pos} linestart", pos)
            if line_text == " " * col:
                del_chars = col % 4
                if del_chars == 0:
                    del_chars = 4
                self.text.delete(f"{pos}-{del_chars}c", pos)
                return "break"

        return

    def _on_tab(self, event):
        self.text.edit_separator()
        sel = self.text.tag_ranges("sel")
        if sel:
            start = self.text.index(f"{sel[0]} linestart")
            end   = self.text.index(f"{sel[1]} linestart")
            line  = start
            while self.text.compare(line, "<=", end):
                self.text.insert(f"{line}", "    ")
                line = self.text.index(f"{line}+1line")
        else:
            self.text.insert(tk.INSERT, "    ")
        self.text.edit_separator()
        return "break"

    def _on_shift_tab(self, event):
        self.text.edit_separator()
        sel = self.text.tag_ranges("sel")
        start = self.text.index(f"{sel[0] if sel else tk.INSERT} linestart")
        end   = self.text.index(f"{sel[1] if sel else tk.INSERT} linestart")
        line  = start
        while self.text.compare(line, "<=", end):
            for _ in range(4):
                if self.text.get(line) == " ":
                    self.text.delete(line)
                else:
                    break
            line = self.text.index(f"{line}+1line")
        self.text.edit_separator()
        return "break"

    def _on_return(self, event):
        self.text.edit_separator()
        pos  = self.text.index(tk.INSERT)
        line_text = self.text.get(f"{pos} linestart", pos)
        nxt_char = self.text.get(pos)

        indent_str = ""
        for c in line_text:
            if c in (" ", "\t"):
                indent_str += c
            else:
                break

        prev_char = line_text.rstrip()[-1:] if line_text.strip() else ""
        extra = "    " if prev_char in ("{", "[", "(", ":") else ""

        self.text.insert(tk.INSERT, "\n" + indent_str + extra)

        if extra and prev_char == "{" and nxt_char == "}":
            self.text.insert(tk.INSERT, "\n" + indent_str)
            self.text.mark_set(tk.INSERT, f"{tk.INSERT}-{len(indent_str) + 1}c")

        self.text.edit_separator()
        self._update_lnum()
        return "break"

    def _yset(self, *a):
        self._sy.set(*a)
        self._schedule_gutter()

    def _schedule_gutter(self, *_):
        if self._gjob is None:
            try:
                self._gjob = self.after_idle(self._draw_gutter)
            except tk.TclError:
                self._gjob = None

    def _update_lnum(self):
        self._schedule_gutter()

    def _draw_gutter(self):
        self._gjob = None
        try:
            t = T()
            cv = self._gut
            cv.delete("all")
            total = int(self.text.index("end-1c").split(".")[0])
            gf = font("mono_s", max(9, self._font_size - 1))
            need = max(px(44), tkfont.Font(root=self, font=gf).measure("9" * max(3, len(str(total)))) + px(28))
            if int(cv.cget("width")) != need:
                cv.configure(width=need)
            cur = int(self.text.index("insert").split(".")[0])
            idx = self.text.index("@0,0")
            last = None
            while True:
                info = self.text.dlineinfo(idx)
                if info is None:
                    break
                line = int(idx.split(".")[0])
                if line == last:
                    break
                last = line
                y, h = info[1], info[3]
                active = line == cur
                cv.create_text(need - px(12), y + h / 2, anchor="e", text=str(line), font=gf,
                               fill=t["fg_bright"] if active else t["fg_muted"])
                idx = self.text.index(f"{idx}+1line")
            cv.create_line(need - 1, 0, need - 1, cv.winfo_height(), fill=t["border"])
        except tk.TclError:
            pass

    def _mark_current_line(self):
        try:
            self.text.tag_remove("curline", "1.0", "end")
            if not self.text.tag_ranges("sel"):
                self.text.tag_add("curline", "insert linestart", "insert lineend+1c")
            self.text.tag_lower("curline")
        except tk.TclError:
            pass

    def _key(self, e=None):
        self._sync_placeholder()
        self._mark_current_line()
        self._schedule_gutter()
        if self._on_change:
            self._on_change()
        if self._job:
            try:
                self.text.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.text.after(150, self._hl)

    def _hl(self):
        try:
            is_py = self._lang == "python"
            rules = _PY_RULES if is_py else _CPP_RULES
            tag_order = _PY_TAG_ORDER if is_py else _CPP_TAG_ORDER
            pal = self._pal
            code = self.text.get("1.0", tk.END)
            all_tags = set(t for t, _ in rules)
            base = font("mono", self._font_size)
            for tag in all_tags:
                self.text.tag_configure(tag, foreground=pal.get(tag, pal["fg"]))
                self.text.tag_remove(tag, "1.0", tk.END)
            for tag in tag_order:
                pat = next((p for t, p in rules if t == tag), None)
                if pat is None:
                    continue
                flags = _re.MULTILINE
                if tag == "docstring":
                    flags |= _re.DOTALL
                for m in _re.finditer(pat, code, flags):
                    self.text.tag_add(tag, f"1.0+{m.start()}c", f"1.0+{m.end()}c")
            for tag in tag_order:
                self.text.tag_raise(tag)
            self.text.tag_raise("sel")
            self._mark_current_line()
        except Exception:
            pass

    def set_lang(self, lang):
        self._lang = lang
        self._hl()

    def get(self) -> str:
        return self.text.get("1.0", tk.END)

    def set(self, code: str):
        self.text.delete("1.0", tk.END)
        self.text.insert("1.0", code)
        self._hl()
        self._sync_placeholder()
        self._schedule_gutter()

    def clear(self):
        self.set("")


def set_app_icon(root: tk.Misc) -> None:
    try:
        import os as _os
        _here = _os.path.abspath(__file__)
        icon_path = _os.path.join(_os.path.dirname(_os.path.dirname(_here)), "assets", "icon.ico")
        if not _os.path.isfile(icon_path):
            icon_path = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_here))), "icon.ico")
        if not _os.path.isfile(icon_path):
            return
    except Exception:
        return

    try:
        root.iconbitmap(default=icon_path)
    except Exception:
        try:
            root.iconbitmap(icon_path)
        except Exception:
            pass
    if _os.name != "nt":
        return

    def _apply_win32_icon():
        try:
            import ctypes
            user32 = ctypes.windll.user32

            hwnd = int(root.wm_frame(), 16)
            if not hwnd:
                return

            LR_LOADFROMFILE = 0x0010
            IMAGE_ICON = 1
            ICON_SMALL = 0
            ICON_BIG   = 1

            hicon_big = user32.LoadImageW(0, icon_path, IMAGE_ICON, 256, 256, LR_LOADFROMFILE)
            if hicon_big:
                user32.SendMessageW(hwnd, 0x0080, ICON_BIG, hicon_big)

            hicon_small = user32.LoadImageW(0, icon_path, IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
            if hicon_small:
                user32.SendMessageW(hwnd, 0x0080, ICON_SMALL, hicon_small)
        except Exception:
            pass

    try:
        root.after_idle(_apply_win32_icon)
        root.after(120, _apply_win32_icon)
        root.after(450, _apply_win32_icon)
    except Exception:
        pass
