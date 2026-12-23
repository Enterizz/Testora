from __future__ import annotations

import tkinter as tk

from ...core.license_manager import (activate_online as request_online_activation,
                                    configured_server_url, license_status,
                                    synchronize_online_status)
from ..theme import theme, blend, on_color
from ..widgets import font, set_app_icon, icon_char, icon_font
from .license_labels import license_type_label


def ensure_license() -> bool:
    active, _, _ = license_status()
    if active:
        synchronize_online_status(timeout=3.0)
        active, _, _ = license_status()
        if active:
            return True

    t = theme.t
    root = tk.Tk()
    root.title("Kích hoạt Testora")
    set_app_icon(root)
    root.configure(bg=t["bg_root"])
    root.resizable(False, False)

    width, height = 650, 480
    screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
    result = {"active": False}

    card = tk.Frame(root, bg=t["bg_panel"], highlightthickness=1,
                    highlightbackground=t["border"], padx=26, pady=22)
    card.pack(fill="both", expand=True, padx=14, pady=14)

    title_row = tk.Frame(card, bg=t["bg_panel"])
    title_row.pack(fill="x", pady=(0, 4))
    icon_bg = blend(t["bg_panel"], t["accent"], 0.12)
    icon_tile = tk.Frame(title_row, bg=icon_bg, width=42, height=42)
    icon_tile.pack(side="left", padx=(0, 12))
    icon_tile.pack_propagate(False)
    tk.Label(icon_tile, text=icon_char("award"), bg=icon_bg, fg=t["fg_accent"],
             font=icon_font(23)).place(relx=0.5, rely=0.5, anchor="center")
    tk.Label(title_row, text="Kích hoạt bản quyền", bg=t["bg_panel"], fg=t["fg_bright"],
             font=font("title", 20)).pack(side="left", anchor="center")
    tk.Label(card, text="Nhập mã bản quyền để bắt đầu dùng Testora.",
             bg=t["bg_panel"], fg=t["fg_sec"], font=font("body"), anchor="w",
             wraplength=560, justify="left").pack(anchor="w", pady=(0, 2))

    key_label = tk.Frame(card, bg=t["bg_panel"])
    key_label.pack(anchor="w", pady=(19, 7))
    tk.Label(key_label, text=icon_char("hash"), bg=t["bg_panel"], fg=t["fg_accent"],
             font=icon_font(15)).pack(side="left", padx=(0, 7))
    tk.Label(key_label, text="MÃ BẢN QUYỀN", bg=t["bg_panel"], fg=t["fg_main"],
             font=font("small_b")).pack(side="left")
    key_var = tk.StringVar()
    key_entry = tk.Entry(card, textvariable=key_var, bg=t["bg_input"], fg=t["fg_main"],
                         insertbackground=t["fg_bright"], relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=t["border"],
                         highlightcolor=t["border_focus"], font=font("body"))
    key_entry.pack(fill="x", ipady=8)

    tk.Label(card, text="Cần kết nối Internet để kích hoạt.",
             bg=t["bg_panel"], fg=t["fg_muted"], font=font("small"),
             wraplength=560, justify="left", anchor="w").pack(anchor="w", pady=(8, 0))

    status_var = tk.StringVar(value="")
    status_row = tk.Frame(card, bg=t["bg_panel"])
    status_row.pack(fill="x", pady=(8, 0))
    status_icon = tk.Label(status_row, text="", bg=t["bg_panel"], fg=t["fg_error"],
                           font=icon_font(16))
    status_icon.pack(side="left", anchor="n", padx=(0, 7))
    status = tk.Label(status_row, textvariable=status_var, bg=t["bg_panel"], fg=t["fg_error"],
                      font=font("small"), wraplength=540, justify="left", anchor="w")
    status.pack(side="left", fill="x", expand=True)

    actions = tk.Frame(card, bg=t["bg_panel"])
    actions.pack(fill="x", side="bottom", pady=(12, 0))

    def close():
        root.destroy()

    def activate():
        key = key_var.get().strip()
        server_url = configured_server_url().strip()
        if not key:
            status_icon.configure(text=icon_char("alert-circle"))
            status_var.set("Nhập mã bản quyền để tiếp tục.")
            key_entry.focus_set()
            return
        if not server_url:
            status_icon.configure(text=icon_char("alert-circle"))
            status_var.set("Chưa thiết lập máy chủ kích hoạt. Vui lòng liên hệ nhà phát hành.")
            return
        status_icon.configure(text="")
        status_var.set("")
        activate_button.configure(state="disabled", text="Đang xác minh...", cursor="arrow")
        root.update_idletasks()
        try:
            claims = request_online_activation(server_url, key, timeout=12.0)
            result["active"] = True
            status.configure(fg=t["fg_success"])
            status_icon.configure(text=icon_char("circle-check"), fg=t["fg_success"])
            status_var.set(f"Đã kích hoạt · {license_type_label(claims.get('license_type'))}")
            root.after(700, close)
        except Exception as exc:
            activate_button.configure(state="normal", text="Kích hoạt", cursor="hand2")
            status.configure(fg=t["fg_error"])
            status_icon.configure(text=icon_char("alert-circle"), fg=t["fg_error"])
            message = str(exc)
            if "certificate is not active yet" in message.lower():
                message = "Giờ trên máy đang chậm hơn máy chủ. Vào Cài đặt Windows → Thời gian & ngôn ngữ → Ngày & giờ, bật tự động đặt giờ, chọn Đồng bộ ngay rồi thử lại."
            elif "403" in message or "Invalid license key" in message:
                message = "Mã bản quyền không đúng hoặc không còn hiệu lực."
            elif "Connect" in message or "Timeout" in message or "network" in message.lower():
                message = "Không kết nối được. Kiểm tra Internet rồi thử lại."
            status_var.set(message)

    def make_button(parent, text, command, primary=False):
        return tk.Button(parent, text=text, command=command,
            bg=t["bg_btn_primary"] if primary else t["bg_panel"],
            fg=on_color(t["bg_btn_primary"]) if primary else t["fg_main"],
            activebackground=t["bg_hover"], activeforeground=t["fg_bright"],
            disabledforeground=on_color(t["bg_btn_primary"]) if primary else t["fg_muted"],
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=t["bg_btn_primary"] if primary else t["border"],
            font=font("btn"), padx=18, pady=7, cursor="hand2")

    make_button(actions, "Đóng", close).pack(side="left")
    activate_button = make_button(actions, "Kích hoạt", activate, primary=True)
    activate_button.pack(side="right")

    root.bind("<Return>", lambda _event: activate_button.invoke())
    root.protocol("WM_DELETE_WINDOW", close)
    key_entry.focus_set()

    root.update_idletasks()
    max_width = max(400, screen_w - 40)
    max_height = max(360, screen_h - 80)
    final_width = min(max(width, root.winfo_reqwidth()), max_width)
    final_height = min(max(height, root.winfo_reqheight()), max_height)
    root.minsize(min(480, max_width), min(380, max_height))
    root.geometry(f"{final_width}x{final_height}+{max(0, (screen_w-final_width)//2)}+{max(0, (screen_h-final_height)//2)}")
    root.mainloop()
    return result["active"]
