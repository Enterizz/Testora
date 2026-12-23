from __future__ import annotations
import tkinter as tk
from tkinter import messagebox
from .theme import theme, THEME_LABELS, blend
from .widgets import Btn, setup_ttk, set_app_icon, load_launcher_logo, font, popup_menu, px, icon_char, icon_font
from ..branding import APP_NAME, APP_TITLE, APP_ABOUT
from ..core.license_manager import license_status
from ..core.license_watchdog import LicenseWatchdog
from .common.license_labels import license_summary


def T(): return theme.t


class Launcher:


    def __init__(self):
        self.choice: str = ""
        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        set_app_icon(self.root)
        self.root.geometry("1340x780")
        self.root.minsize(1100, 700)
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        self.root.configure(bg=T()["bg_root"])
        setup_ttk(self.root)
        self._build()
        self._license_watchdog = LicenseWatchdog(self.root, self._license_revoked)

    def _license_revoked(self, reason: str):
        try:
            messagebox.showwarning("License không còn hiệu lực", "License đã bị suspend hoặc thu hồi. Testora sẽ đóng.\n\n" + reason,
                                   parent=self.root)
        finally:
            try:
                self.root.destroy()
            except tk.TclError:
                pass

    def _build(self):
        t = T()
        for w in self.root.winfo_children():
            w.destroy()
        self.root.configure(bg=t["bg_root"])
        top = tk.Frame(self.root, bg=t["bg_root"])
        top.pack(fill="x", padx=px(28), pady=px(16))
        self._gear = Btn(top, icon="settings", cmd=self._menu, style="quiet", size="md", tooltip="Settings", bg=t["bg_root"])
        self._gear.pack(side="right")
        licensed, _, claims = license_status()
        if licensed and claims:
            detail = license_summary(claims)
            license_badge = tk.Frame(top, bg=t["bg_panel"], highlightthickness=1,
                                     highlightbackground=t["border"], padx=10, pady=5)
            license_badge.pack(side="right", padx=(0, px(10)))
            tk.Label(license_badge, text=icon_char("circle-check"), bg=t["bg_panel"], fg=t["fg_success"],
                     font=icon_font(15)).pack(side="left", padx=(0, 6))
            tk.Label(license_badge, text=detail, bg=t["bg_panel"], fg=t["fg_sec"],
                     font=font("small_b")).pack(side="left")

        center = tk.Frame(self.root, bg=t["bg_root"])
        center.place(relx=0.5, rely=0.48, anchor="center")
        self._logo_src = load_launcher_logo(self.root)
        if self._logo_src is not None:
            try:
                self._logo = self._logo_src.zoom(6, 6).subsample(10, 10)
                tk.Label(center, image=self._logo, bg=t["bg_root"], bd=0).pack(pady=(0, px(8)))
            except tk.TclError:
                pass
        else:
            tk.Label(center, text=APP_NAME, bg=t["bg_root"], fg=t["fg_bright"], font=font("display")).pack()
        cards = tk.Frame(center, bg=t["bg_root"])
        cards.pack()

        self._card(cards, 0, "flask", "Tạo test & chấm bài", "Giáo viên", "Bắt đầu", "player-play",
                   lambda: self._select("teacher"))
        self._card(cards, 1, "bug", "Tìm lỗi bài làm", "Học sinh & GV", "Bắt đầu", "player-play",
                   lambda: self._select("student"))

    def _menu(self):
        themes = [(THEME_LABELS.get(n, n), lambda n=n: self._set_theme(n), n == theme.name) for n in theme.available()]
        popup_menu(self._gear, [("Giao diện màu", themes),
                                ("Giới thiệu", lambda: messagebox.showinfo(APP_TITLE, APP_ABOUT, parent=self.root))])

    def _set_theme(self, name):
        theme.set(name)
        setup_ttk(self.root)
        self._build()

    def _card(self, parent, col, ic, title, who, btn, btn_icon, on_click):
        t = T()
        card = tk.Frame(parent, bg=t["bg_panel"], highlightthickness=2, highlightbackground=t["border"], cursor="hand2")
        card.grid(row=0, column=col, padx=px(14), sticky="nsew")
        inner = tk.Frame(card, bg=t["bg_panel"], cursor="hand2")
        inner.pack(padx=px(40), pady=px(34))
        tile = tk.Frame(inner, bg=blend(t["bg_panel"], t["accent"], 0.12), width=px(92), height=px(92), cursor="hand2")
        tile.pack(anchor="w")
        tile.pack_propagate(False)
        il = tk.Label(tile, text=icon_char(ic), font=icon_font(46), fg=t["fg_accent"], bg=tile.cget("bg"), cursor="hand2")
        il.place(relx=.5, rely=.5, anchor="center")
        parts = [tile, il]
        w1 = tk.Label(inner, text=who, bg=t["bg_panel"], fg=t["fg_muted"], font=font("small_b"), anchor="w", cursor="hand2")
        w1.pack(anchor="w", pady=(px(22), 0))
        w2 = tk.Label(inner, text=title, bg=t["bg_panel"], fg=t["fg_bright"], font=font("title"), anchor="w", cursor="hand2")
        w2.pack(anchor="w", pady=(px(2), px(26)))
        parts += [w1, w2]
        Btn(inner, btn, cmd=on_click, style="primary", size="lg", icon=btn_icon, bg=t["bg_panel"]).pack(anchor="w")

        def hover(on):
            card.configure(highlightbackground=t["accent"] if on else t["border"])
        for w in [card, inner] + parts:
            w.bind("<Enter>", lambda e: hover(True))
            w.bind("<Leave>", lambda e: hover(False))
            w.bind("<Button-1>", lambda e: on_click())

    def _select(self, mode: str):
        self.choice = mode
        self.root.destroy()

    def run(self) -> str:
        self.root.update_idletasks()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() - w) // 2
        y = (self.root.winfo_screenheight() - h) // 2
        self.root.geometry(f"+{x}+{y}")
        self.root.mainloop()
        return self.choice
