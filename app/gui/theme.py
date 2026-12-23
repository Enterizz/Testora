from __future__ import annotations
from typing import Callable, Dict, List
import os

THEMES: Dict[str, Dict] = {
    "dark": {
        "bg_root":        "#111827",
        "bg_panel":       "#1f2937",
        "bg_card":        "#374151",
        "bg_card2":       "#4b5563",
        "bg_header":      "#1f2937",
        "bg_input":       "#111827",
        "bg_code":        "#0d1117",
        "bg_hover":       "#374151",
        "bg_selected":    "#3b82f6",
        "bg_active":      "#4b5563",
        "bg_btn_primary": "#2563eb",
        "bg_btn_danger":  "#dc2626",
        "bg_btn_success": "#059669",
        "bg_btn_warn":    "#d97706",
        "bg_btn_ghost":   "#1f2937",
        "bg_btn_toolbar": "#1f2937",
        "fg_bright":      "#ffffff",
        "fg_main":        "#f3f4f6",
        "fg_sec":         "#d1d5db",
        "fg_muted":       "#9ca3af",
        "fg_accent":      "#38bdf8",
        "fg_accent2":     "#a5b4fc",
        "fg_success":     "#34d399",
        "fg_error":       "#f87171",
        "fg_warning":     "#fbbf24",
        "fg_code":        "#e2e8f0",
        "border":         "#374151",
        "border_focus":   "#3b82f6",
        "accent":         "#3b82f6",
        "accent2":        "#38bdf8",
        "verdict_ac":     "#34d399",
        "verdict_wa":     "#f87171",
        "verdict_tle":    "#fbbf24",
        "verdict_mle":    "#c084fc",
        "verdict_re":     "#f87171",
        "verdict_ce":     "#fdba74",
        "verdict_sk":     "#9ca3af",
    },
    "light": {
        "bg_root":        "#f8fafc",
        "bg_panel":       "#ffffff",
        "bg_card":        "#f1f5f9",
        "bg_card2":       "#e2e8f0",
        "bg_header":      "#ffffff",
        "bg_input":       "#f8fafc",
        "bg_code":        "#ffffff",
        "bg_hover":       "#e2e8f0",
        "bg_selected":    "#bfdbfe",
        "bg_active":      "#cbd5e1",
        "bg_btn_primary": "#2563eb",
        "bg_btn_danger":  "#ef4444",
        "bg_btn_success": "#10b981",
        "bg_btn_warn":    "#f59e0b",
        "bg_btn_ghost":   "#ffffff",
        "bg_btn_toolbar": "#f1f5f9",
        "fg_bright":      "#0f172a",
        "fg_main":        "#334155",
        "fg_sec":         "#64748b",
        "fg_muted":       "#94a3b8",
        "fg_accent":      "#0284c7",
        "fg_accent2":     "#4f46e5",
        "fg_success":     "#059669",
        "fg_error":       "#dc2626",
        "fg_warning":     "#d97706",
        "fg_code":        "#1e293b",
        "border":         "#e2e8f0",
        "border_focus":   "#3b82f6",
        "accent":         "#2563eb",
        "accent2":        "#0ea5e9",
        "verdict_ac":     "#059669",
        "verdict_wa":     "#dc2626",
        "verdict_tle":    "#d97706",
        "verdict_mle":    "#9333ea",
        "verdict_re":     "#dc2626",
        "verdict_ce":     "#ea580c",
        "verdict_sk":     "#94a3b8",
    },
    "monokai": {
        "bg_root":        "#181818",
        "bg_panel":       "#272822",
        "bg_card":        "#303129",
        "bg_card2":       "#3e3f35",
        "bg_header":      "#272822",
        "bg_input":       "#1f201b",
        "bg_code":        "#1e1f1c",
        "bg_hover":       "#3e3f35",
        "bg_selected":    "#49483e",
        "bg_active":      "#3e3f35",
        "bg_btn_primary": "#a6e22e",
        "bg_btn_danger":  "#f92672",
        "bg_btn_success": "#a6e22e",
        "bg_btn_warn":    "#e6db74",
        "bg_btn_ghost":   "#272822",
        "bg_btn_toolbar": "#303129",
        "fg_bright":      "#ffffff",
        "fg_main":        "#f8f8f2",
        "fg_sec":         "#908f8a",
        "fg_muted":       "#5c5b56",
        "fg_accent":      "#66d9e8",
        "fg_accent2":     "#ae81ff",
        "fg_success":     "#a6e22e",
        "fg_error":       "#f92672",
        "fg_warning":     "#e6db74",
        "fg_code":        "#f8f8f2",
        "border":         "#3e3f35",
        "border_focus":   "#a6e22e",
        "accent":         "#a6e22e",
        "accent2":        "#66d9e8",
        "verdict_ac":     "#a6e22e",
        "verdict_wa":     "#f92672",
        "verdict_tle":    "#e6db74",
        "verdict_mle":    "#ae81ff",
        "verdict_re":     "#f92672",
        "verdict_ce":     "#fd971f",
        "verdict_sk":     "#5c5b56",
    },
    "nord": {
        "bg_root":        "#242933",
        "bg_panel":       "#2e3440",
        "bg_card":        "#3b4252",
        "bg_card2":       "#434c5e",
        "bg_header":      "#2e3440",
        "bg_input":       "#242933",
        "bg_code":        "#1e222a",
        "bg_hover":       "#3b4252",
        "bg_selected":    "#5e81ac",
        "bg_active":      "#434c5e",
        "bg_btn_primary": "#5e81ac",
        "bg_btn_danger":  "#bf616a",
        "bg_btn_success": "#a3be8c",
        "bg_btn_warn":    "#ebcb8b",
        "bg_btn_ghost":   "#2e3440",
        "bg_btn_toolbar": "#3b4252",
        "fg_bright":      "#eceff4",
        "fg_main":        "#e5e9f0",
        "fg_sec":         "#d8dee9",
        "fg_muted":       "#8fa1b3",
        "fg_accent":      "#88c0d0",
        "fg_accent2":     "#81a1c1",
        "fg_success":     "#a3be8c",
        "fg_error":       "#bf616a",
        "fg_warning":     "#ebcb8b",
        "fg_code":        "#e5e9f0",
        "border":         "#3b4252",
        "border_focus":   "#88c0d0",
        "accent":         "#88c0d0",
        "accent2":        "#81a1c1",
        "verdict_ac":     "#a3be8c",
        "verdict_wa":     "#bf616a",
        "verdict_tle":    "#ebcb8b",
        "verdict_mle":    "#b48ead",
        "verdict_re":     "#d08770",
        "verdict_ce":     "#d08770",
        "verdict_sk":     "#8fa1b3",
    },
    "dracula": {
        "bg_root":        "#1a1b26",
        "bg_panel":       "#282a36",
        "bg_card":        "#313341",
        "bg_card2":       "#44475a",
        "bg_header":      "#282a36",
        "bg_input":       "#1a1b26",
        "bg_code":        "#191a24",
        "bg_hover":       "#44475a",
        "bg_selected":    "#6272a4",
        "bg_active":      "#44475a",
        "bg_btn_primary": "#6272a4",
        "bg_btn_danger":  "#ff5555",
        "bg_btn_success": "#50fa7b",
        "bg_btn_warn":    "#f1fa8c",
        "bg_btn_ghost":   "#282a36",
        "bg_btn_toolbar": "#313341",
        "fg_bright":      "#ffffff",
        "fg_main":        "#f8f8f2",
        "fg_sec":         "#cdd6f4",
        "fg_muted":       "#6272a4",
        "fg_accent":      "#bd93f9",
        "fg_accent2":     "#ff79c6",
        "fg_success":     "#50fa7b",
        "fg_error":       "#ff5555",
        "fg_warning":     "#f1fa8c",
        "fg_code":        "#f8f8f2",
        "border":         "#44475a",
        "border_focus":   "#bd93f9",
        "accent":         "#bd93f9",
        "accent2":        "#ff79c6",
        "verdict_ac":     "#50fa7b",
        "verdict_wa":     "#ff5555",
        "verdict_tle":    "#f1fa8c",
        "verdict_mle":    "#ff79c6",
        "verdict_re":     "#ffb86c",
        "verdict_ce":     "#ffb86c",
        "verdict_sk":     "#6272a4",
    },
    "tokyo_night": {
        "bg_root":        "#13141e",
        "bg_panel":       "#1a1b26",
        "bg_card":        "#24283b",
        "bg_card2":       "#292e42",
        "bg_header":      "#1a1b26",
        "bg_input":       "#13141e",
        "bg_code":        "#0d0e17",
        "bg_hover":       "#2f3549",
        "bg_selected":    "#364a82",
        "bg_active":      "#292e42",
        "bg_btn_primary": "#7aa2f7",
        "bg_btn_danger":  "#f7768e",
        "bg_btn_success": "#9ece6a",
        "bg_btn_warn":    "#e0af68",
        "bg_btn_ghost":   "#1a1b26",
        "bg_btn_toolbar": "#24283b",
        "fg_bright":      "#ffffff",
        "fg_main":        "#c0caf5",
        "fg_sec":         "#a9b1d6",
        "fg_muted":       "#565f89",
        "fg_accent":      "#7aa2f7",
        "fg_accent2":     "#bb9af7",
        "fg_success":     "#9ece6a",
        "fg_error":       "#f7768e",
        "fg_warning":     "#e0af68",
        "fg_code":        "#c0caf5",
        "border":         "#292e42",
        "border_focus":   "#7aa2f7",
        "accent":         "#7aa2f7",
        "accent2":        "#bb9af7",
        "verdict_ac":     "#9ece6a",
        "verdict_wa":     "#f7768e",
        "verdict_tle":    "#e0af68",
        "verdict_mle":    "#bb9af7",
        "verdict_re":     "#f7768e",
        "verdict_ce":     "#ff9e64",
        "verdict_sk":     "#565f89",
    },
    "catppuccin": {
        "bg_root":        "#11111b",
        "bg_panel":       "#1e1e2e",
        "bg_card":        "#313244",
        "bg_card2":       "#45475a",
        "bg_header":      "#1e1e2e",
        "bg_input":       "#11111b",
        "bg_code":        "#0a0a14",
        "bg_hover":       "#313244",
        "bg_selected":    "#89b4fa",
        "bg_active":      "#45475a",
        "bg_btn_primary": "#89b4fa",
        "bg_btn_danger":  "#f38ba8",
        "bg_btn_success": "#a6e3a1",
        "bg_btn_warn":    "#f9e2af",
        "bg_btn_ghost":   "#1e1e2e",
        "bg_btn_toolbar": "#313244",
        "fg_bright":      "#ffffff",
        "fg_main":        "#cdd6f4",
        "fg_sec":         "#bac2de",
        "fg_muted":       "#6c7086",
        "fg_accent":      "#89b4fa",
        "fg_accent2":     "#cba6f7",
        "fg_success":     "#a6e3a1",
        "fg_error":       "#f38ba8",
        "fg_warning":     "#f9e2af",
        "fg_code":        "#cdd6f4",
        "border":         "#313244",
        "border_focus":   "#89b4fa",
        "accent":         "#89b4fa",
        "accent2":        "#cba6f7",
        "verdict_ac":     "#a6e3a1",
        "verdict_wa":     "#f38ba8",
        "verdict_tle":    "#f9e2af",
        "verdict_mle":    "#cba6f7",
        "verdict_re":     "#f38ba8",
        "verdict_ce":     "#fab387",
        "verdict_sk":     "#6c7086",
    },
    "solarized": {
        "bg_root":        "#001a20",
        "bg_panel":       "#002b36",
        "bg_card":        "#073642",
        "bg_card2":       "#094652",
        "bg_header":      "#002b36",
        "bg_input":       "#001a20",
        "bg_code":        "#00151c",
        "bg_hover":       "#073642",
        "bg_selected":    "#268bd2",
        "bg_active":      "#094652",
        "bg_btn_primary": "#268bd2",
        "bg_btn_danger":  "#dc322f",
        "bg_btn_success": "#859900",
        "bg_btn_warn":    "#b58900",
        "bg_btn_ghost":   "#002b36",
        "bg_btn_toolbar": "#073642",
        "fg_bright":      "#eee8d5",
        "fg_main":        "#e0dbcb",
        "fg_sec":         "#93a1a1",
        "fg_muted":       "#657b83",
        "fg_accent":      "#2aa198",
        "fg_accent2":     "#268bd2",
        "fg_success":     "#859900",
        "fg_error":       "#dc322f",
        "fg_warning":     "#b58900",
        "fg_code":        "#e0dbcb",
        "border":         "#073642",
        "border_focus":   "#268bd2",
        "accent":         "#268bd2",
        "accent2":        "#2aa198",
        "verdict_ac":     "#859900",
        "verdict_wa":     "#dc322f",
        "verdict_tle":    "#b58900",
        "verdict_mle":    "#6c71c4",
        "verdict_re":     "#cb4b16",
        "verdict_ce":     "#cb4b16",
        "verdict_sk":     "#657b83",
    },
    "sky_light": {
        "bg_root":        "#eef4fb", "bg_panel": "#ffffff", "bg_card": "#e6eef9", "bg_card2": "#d7e4f5",
        "bg_header":      "#ffffff", "bg_input": "#ffffff", "bg_code": "#f7faff", "bg_hover": "#e1ecfa",
        "bg_selected":    "#cfe0fb", "bg_active": "#c4d6f0", "bg_btn_primary": "#2563eb", "bg_btn_danger": "#e11d48",
        "bg_btn_success": "#059669", "bg_btn_warn": "#d97706", "bg_btn_ghost": "#ffffff", "bg_btn_toolbar": "#e6eef9",
        "fg_bright":      "#0f2a43", "fg_main": "#1f3a57", "fg_sec": "#48627f", "fg_muted": "#5b7391",
        "fg_accent":      "#1769d1", "fg_accent2": "#4f46e5", "fg_success": "#047857", "fg_error": "#be123c",
        "fg_warning":      "#b45309", "fg_code": "#17324d", "border": "#cfdcec", "border_focus": "#2563eb",
        "accent":         "#2563eb", "accent2": "#0284c7", "verdict_ac": "#047857", "verdict_wa": "#be123c",
        "verdict_tle":    "#b45309", "verdict_mle": "#7c3aed", "verdict_re": "#be123c", "verdict_ce": "#c2410c",
        "verdict_sk":     "#7893b2",
    },
    "warm_latte": {
        "bg_root":        "#fff8ee", "bg_panel": "#fffdf9", "bg_card": "#f5e7d5", "bg_card2": "#ead7c0",
        "bg_header":      "#fffdf9", "bg_input": "#fffaf3", "bg_code": "#fffaf4", "bg_hover": "#f5e7d5",
        "bg_selected":    "#f3d1a5", "bg_active": "#ead7c0", "bg_btn_primary": "#b45309", "bg_btn_danger": "#dc2626",
        "bg_btn_success": "#15803d", "bg_btn_warn": "#ca8a04", "bg_btn_ghost": "#fffdf9", "bg_btn_toolbar": "#f8eddf",
        "fg_bright":      "#3d2a1e", "fg_main": "#513c2e", "fg_sec": "#806552", "fg_muted": "#a58d7b",
        "fg_accent":      "#a14c10", "fg_accent2": "#9a5b13", "fg_success": "#15803d", "fg_error": "#b91c1c",
        "fg_warning":      "#a16207", "fg_code": "#3d2a1e", "border": "#e5cfb8", "border_focus": "#b45309",
        "accent":         "#b45309", "accent2": "#d97706", "verdict_ac": "#15803d", "verdict_wa": "#b91c1c",
        "verdict_tle":    "#a16207", "verdict_mle": "#7c3aed", "verdict_re": "#b91c1c", "verdict_ce": "#c2410c",
        "verdict_sk":     "#a58d7b",
    },
}


THEME_LABELS: Dict[str, str] = {
    "sky_light":   "Sky Light (Mặc định)",
    "light":       "Light",
    "warm_latte":  "Warm Latte",
    "dark":        "Dark",
    "nord":        "Nord",
    "dracula":     "Dracula",
    "tokyo_night": "Tokyo Night",
    "catppuccin":  "Catppuccin",
    "monokai":     "Monokai",
    "solarized":   "Solarized",
}
THEME_ORDER = ["sky_light", "light", "warm_latte", "dark", "nord", "dracula",
               "tokyo_night", "catppuccin", "monokai", "solarized"]


def hex_to_rgb(c: str):
    c = c.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0, 0, 0)
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(r, g, b) -> str:
    return "#%02x%02x%02x" % (max(0, min(255, int(r))), max(0, min(255, int(g))),
                               max(0, min(255, int(b))))


def blend(c1: str, c2: str, t: float) -> str:

    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    return rgb_to_hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def luminance(c: str) -> float:
    def lin(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = hex_to_rgb(c)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def on_color(bg: str, light: str = "#ffffff", dark: str = "#0b1220") -> str:

    return light if contrast(light, bg) >= contrast(dark, bg) else dark


def ensure_contrast(fg: str, bgs, min_ratio: float = 4.5) -> str:
    bgs = [b for b in bgs if b]
    if not bgs:
        return fg

    def worst(c):
        return min(contrast(c, b) for b in bgs)

    if worst(fg) >= min_ratio:
        return fg
    avg_lum = sum(luminance(b) for b in bgs) / len(bgs)
    target = "#000000" if avg_lum > 0.4 else "#ffffff"
    for i in range(1, 21):
        cand = blend(fg, target, i / 20.0)
        if worst(cand) >= min_ratio:
            return cand
    return target


def _fix_palette_contrast(p: Dict) -> None:
    surfaces = [p["bg_panel"], p["bg_root"], p["bg_card"]]
    for key in ("fg_bright", "fg_main"):
        p[key] = ensure_contrast(p[key], surfaces, 7.0 if key == "fg_bright" else 5.5)
    for key in ("fg_sec", "fg_muted"):
        p[key] = ensure_contrast(p[key], surfaces, 4.6)
    text_bgs = surfaces + [p["bg_code"], p["bg_input"]]
    for key in ("fg_accent", "fg_accent2", "fg_success", "fg_error", "fg_warning", "fg_code"):
        p[key] = ensure_contrast(p[key], text_bgs, 4.5)
    for key in [k for k in p if k.startswith("verdict_")]:
        p[key] = ensure_contrast(p[key], [p["bg_panel"], p["bg_code"]], 3.2)
    p["accent"] = ensure_contrast(p["accent"], [p["bg_panel"]], 3.0)


for _p in THEMES.values():
    _fix_palette_contrast(_p)


class ThemeManager:
    def __init__(self):
        self.name = "sky_light"
        try:
            theme_file = os.path.expanduser("~/.testgenx_theme")
            if os.path.exists(theme_file):
                with open(theme_file, encoding="utf-8") as fh:
                    saved = fh.read().strip()
                if saved in THEMES:
                    self.name = saved
        except Exception:
            pass
        self._listeners: List[Callable[..., None]] = []

    @property
    def t(self) -> Dict:
        return THEMES.get(self.name, THEMES["sky_light"])

    @property
    def is_dark(self) -> bool:
        return luminance(self.t["bg_panel"]) < 0.25

    def set(self, name: str):
        if name not in THEMES or name == self.name:
            return
        old_palette = self.t.copy()
        self.name = name
        try:
            with open(os.path.expanduser("~/.testgenx_theme"), "w", encoding="utf-8") as fh:
                fh.write(name)
        except Exception:
            pass
        for listener in self._listeners.copy():
            try:
                listener(name, old_palette)
            except Exception:
                pass

    def subscribe(self, listener: Callable[[str], None]) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def unsubscribe(self, listener: Callable[[str], None]) -> None:
        try:
            self._listeners.remove(listener)
        except ValueError:
            pass

    def available(self) -> list:
        return [n for n in THEME_ORDER if n in THEMES]


theme = ThemeManager()
