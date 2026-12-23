from __future__ import annotations

import copy
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from ...core.compiler_settings import (
    CompilerSettings, OPTIMIZATIONS, STANDARDS, build_compile_command, detect_compilers,
    format_command, load_profile_store, save_profile_store, validate_profile,
)
from ..theme import theme
from ..widgets import Btn, Dialog, Icon, choice, font, icon_char, px


def show_compiler_settings(parent, log=None):

    t = theme.t
    dlg = Dialog(parent, "Cấu hình compiler", subtitle="Thiết lập môi trường biên dịch C++",
                 width=820, height=700, scroll=True, title_icon="cpu")
    profiles, default_id = load_profile_store()
    current_id = tk.StringVar(value=default_id)
    status_v = tk.StringVar()
    selected = [next((p for p in profiles if p.id == default_id), profiles[0])]

    toolbar = tk.Frame(dlg.body, bg=t["bg_panel"])
    toolbar.pack(fill="x", pady=(0, px(8)))
    profile_v = tk.StringVar()


    profile_choice = ttk.Combobox(toolbar, textvariable=profile_v, values=[], width=34,
                                  state="readonly", font=font("body"), style="Testora.TCombobox")
    profile_choice.pack(side="left")
    fields = {}
    loading_profile = [False]
    new_profile_ids = set()
    delete_button = [None]
    verification_override = [None]
    revision = [0]
    validating = [False]
    detecting = [False]

    status_detail_v = tk.StringVar()
    status_block = tk.Frame(dlg.body, bg=t["bg_card"], padx=10, pady=7)
    status_block.pack(fill="x", pady=(0, px(10)))
    status_icon = Icon(status_block, "circle-dashed", size=17, fg="fg_muted", bg=t["bg_card"])
    status_icon.pack(side="left", padx=(0, 8))
    status_text = tk.Frame(status_block, bg=t["bg_card"])
    status_text.pack(side="left", fill="x", expand=True)
    overview = tk.Label(status_text, textvariable=status_v, bg=t["bg_card"], fg=t["fg_bright"],
                        font=font("body_b"), anchor="w", justify="left")
    overview.pack(fill="x")
    status_detail = tk.Label(status_text, textvariable=status_detail_v, bg=t["bg_card"], fg=t["fg_sec"],
                             font=font("small"), anchor="w", justify="left", wraplength=800)
    status_detail.pack(fill="x", pady=(2, 0))
    failure_detail_box = tk.Text(status_text, height=5, wrap="word", bg=t["bg_input"], fg=t["fg_main"],
                                 insertbackground=t["fg_main"], relief="flat", bd=0, font=font("mono_s"),
                                 padx=8, pady=6, state="disabled")
    failure_detail = [""]
    failure_expanded = [False]

    def toggle_failure_detail():
        failure_expanded[0] = not failure_expanded[0]
        if failure_expanded[0]:
            failure_detail_box.configure(state="normal")
            failure_detail_box.delete("1.0", "end")
            failure_detail_box.insert("1.0", failure_detail[0])
            failure_detail_box.configure(state="disabled")
            failure_detail_box.pack(fill="x", pady=(6, 0))
            failure_detail_button.set_text("Ẩn chi tiết")
            failure_detail_button.set_icon("chevron-up")
        else:
            failure_detail_box.pack_forget()
            failure_detail_button.set_text("Chi tiết lỗi")
            failure_detail_button.set_icon("chevron-down")

    failure_detail_button = Btn(status_block, "Chi tiết lỗi", cmd=toggle_failure_detail,
                                style="quiet", size="sm", icon="chevron-down")

    def clear_failure_detail():
        failure_detail[0] = ""
        failure_expanded[0] = False
        failure_detail_box.pack_forget()
        failure_detail_button.pack_forget()

    def set_failure_detail(message):
        failure_detail[0] = message
        failure_expanded[0] = False
        failure_detail_box.pack_forget()
        failure_detail_button.set_text("Chi tiết lỗi")
        failure_detail_button.set_icon("chevron-down")
        failure_detail_button.pack(side="right", padx=(8, 0))
    status_v.trace_add("write", lambda *_: update_status_icon())

    def update_status_icon():
        value = status_v.get().lower()
        if any(word in value for word in ("lỗi", "thất bại", "không tìm thấy", "không thể", "không lưu")):
            name, color = "circle-x", t["fg_error"]
        elif any(word in value for word in ("thành công", "đã kiểm tra", "sẵn sàng", "đã đặt làm", "đã sao chép")):
            name, color = "circle-check", t["fg_success"]
        elif "đang" in value or "nhận diện" in value:
            name, color = "circle-dashed", t["fg_accent"]
        else:
            name, color = "alert-circle", t["fg_warning"]
        status_icon.configure(text=icon_char(name), fg=color)

    form = tk.Frame(dlg.body, bg=t["bg_panel"])
    form.pack(fill="both", expand=True)
    field_entries = {}

    def input_row(parent, label, key, browse=False):
        box = tk.Frame(parent, bg=t["bg_panel"])
        box.pack(fill="x", pady=px(4))
        tk.Label(box, text=label, bg=t["bg_panel"], fg=t["fg_main"], font=font("body")).pack(anchor="w")
        row = tk.Frame(box, bg=t["bg_panel"]); row.pack(fill="x", pady=(3, 0))
        var = tk.StringVar(); fields[key] = var
        ent = tk.Entry(row, textvariable=var, bg=t["bg_input"], fg=t["fg_bright"], insertbackground=t["fg_bright"],
                       relief="flat", font=font("body"))
        ent.pack(side="left", fill="x", expand=True, ipady=5)
        field_entries[key] = ent
        if browse:
            def choose():
                path = filedialog.askopenfilename(title="Chọn tệp compiler",
                    filetypes=[("Compiler executable", "*.exe"), ("All files", "*.*")], parent=dlg)
                if path:
                    var.set(path.strip()); mark_unverified()
            Btn(row, "Chọn tệp", cmd=choose, style="secondary", size="sm", icon="folder-open",
                tooltip="Chọn trực tiếp tệp g++.exe hoặc compiler tương ứng.").pack(side="left", padx=(8, 0))
            if key == "path":
                Btn(row, "Tự tìm", cmd=lambda: auto_detect(), style="secondary", size="sm", icon="search",
                    tooltip="Tìm compiler đã cài trên máy.").pack(side="left", padx=(6, 0))
        return var

    input_row(form, "Tên cấu hình", "name")
    input_row(form, "Đường dẫn compiler", "path", browse=True)
    fields["standard"] = tk.StringVar(); fields["optimization"] = tk.StringVar()
    tk.Label(form, text="Thiết lập cơ bản", bg=t["bg_panel"], fg=t["fg_bright"],
             font=font("body_b")).pack(anchor="w", pady=(px(9), px(3)))
    selector = tk.Frame(form, bg=t["bg_panel"]); selector.pack(fill="x")
    left, right = tk.Frame(selector, bg=t["bg_panel"]), tk.Frame(selector, bg=t["bg_panel"])
    left.pack(side="left", padx=(0, px(22))); right.pack(side="left")
    tk.Label(left, text="Chuẩn C++", bg=t["bg_panel"], fg=t["fg_main"], font=font("body")).pack(anchor="w")
    choice(left, fields["standard"], [(value, value.upper()) for value in STANDARDS], width=16,
           command=lambda: mark_unverified()).pack(anchor="w", pady=(3, 0))
    tk.Label(right, text="Tối ưu hóa", bg=t["bg_panel"], fg=t["fg_main"], font=font("body")).pack(anchor="w")
    optimization_labels = {"O0": "O0 · Không tối ưu", "O1": "O1 · Cơ bản", "O2": "O2 · Thông dụng",
                           "O3": "O3 · Mạnh", "Os": "Os · Kích thước nhỏ"}
    choice(right, fields["optimization"], [(value, optimization_labels[value]) for value in OPTIMIZATIONS], width=22,
           command=lambda: mark_unverified()).pack(anchor="w", pady=(3, 0))

    advanced_expanded = [False]
    advanced_button = Btn(form, "Tùy chọn nâng cao", cmd=lambda: toggle_advanced(), style="quiet", size="sm",
                          icon="adjustments-horizontal", tooltip="Flags và lệnh biên dịch xem trước.")
    advanced_button.pack(anchor="w", pady=(px(9), px(2)))
    advanced_panel = tk.Frame(form, bg=t["bg_panel"])
    input_row(advanced_panel, "Flags bổ sung", "extra_flags")
    tk.Label(advanced_panel, text="Tham số bổ sung; chuẩn C++ và mức tối ưu được thiết lập riêng ở trên.",
             bg=t["bg_panel"], fg=t["fg_sec"], font=font("small"), justify="left").pack(anchor="w")
    preview_row = tk.Frame(advanced_panel, bg=t["bg_panel"])
    preview_row.pack(fill="x", pady=(px(8), 0))
    tk.Label(preview_row, text="Lệnh biên dịch", bg=t["bg_panel"], fg=t["fg_main"],
             font=font("body")).pack(side="left", anchor="w")
    Btn(preview_row, "Sao chép lệnh", cmd=lambda: copy_command(), style="quiet", size="sm", icon="copy").pack(side="right")
    preview_v = tk.StringVar()
    preview = tk.Entry(advanced_panel, textvariable=preview_v, state="readonly", readonlybackground=t["bg_input"],
                       fg=t["fg_sec"], relief="flat", font=font("mono_s"))
    preview.pack(fill="x", pady=(3, 0), ipady=5)
    preview_scroll = ttk.Scrollbar(advanced_panel, orient="horizontal", command=preview.xview)
    preview.configure(xscrollcommand=preview_scroll.set)
    preview_scroll.pack(fill="x", pady=(0, 2))

    def toggle_advanced():
        advanced_expanded[0] = not advanced_expanded[0]
        if advanced_expanded[0]:
            advanced_panel.pack(fill="x", padx=(px(22), 0), pady=(0, px(3)))
            advanced_button.set_text("Ẩn tùy chọn nâng cao")
            advanced_button.set_icon("chevron-up")
        else:
            advanced_panel.pack_forget()
            advanced_button.set_text("Tùy chọn nâng cao")
            advanced_button.set_icon("adjustments-horizontal")

    def profile_from_fields():
        old = selected[0]
        return CompilerSettings(id=old.id, name=fields["name"].get(), path=fields["path"].get(),
                                standard=fields["standard"].get(), optimization=fields["optimization"].get(),
                                extra_flags=fields["extra_flags"].get(), compiler_type=old.compiler_type,
                                version=old.version, verification_status=verification_override[0] or old.verification_status,
                                checked_at=old.checked_at).normalized()

    def update_preview(*_):
        try:
            cfg = profile_from_fields()
            preview_v.set(format_command(build_compile_command(cfg, "<source.cpp>", "<program.exe>")))
        except Exception as exc:
            preview_v.set(f"Cấu hình chưa hoàn chỉnh: {exc}")

    def set_status(cfg):
        clear_failure_detail()
        if cfg.verification_status == "valid":
            label = "Kiểm tra compiler thành công"
        elif cfg.verification_status == "invalid":
            label = "Kiểm tra compiler thất bại"
        elif cfg.path and (cfg.compiler_type or cfg.version):
            label = "Đã nhận diện compiler · chưa kiểm tra"
        else:
            label = "Chưa kiểm tra compiler"
        status_v.set(label)
        compiler = " · ".join(value for value in (cfg.compiler_type.upper() if cfg.compiler_type else "",
                                                    cfg.version or "") if value)
        location = cfg.path or "Chưa chọn tệp compiler"
        status_detail_v.set(f"{compiler + ' · ' if compiler else ''}{location}")

    def mark_unverified(*_):
        clear_failure_detail()
        if not loading_profile[0]:
            revision[0] += 1
        verification_override[0] = "unverified"
        status_v.set("Chưa kiểm tra compiler")
        path = fields["path"].get().strip()
        status_detail_v.set(path or "Chọn tệp compiler hoặc dùng chức năng tự tìm.")
        update_preview()

    def load_profile(profile):
        revision[0] += 1
        loading_profile[0] = True
        selected[0] = profile
        current_id.set(profile.id)
        verification_override[0] = profile.verification_status
        fields["name"].set(profile.name); fields["path"].set(profile.path)
        fields["standard"].set(profile.standard); fields["optimization"].set(profile.optimization)
        fields["extra_flags"].set(profile.extra_flags)
        loading_profile[0] = False
        set_status(profile); update_preview(); update_profile_actions()

    def refresh_profiles(chosen_id=None):
        labels = [(profile.id, profile.name + ("  ·  Mặc định" if profile.id == default_id else "")) for profile in profiles]
        profile_choice["values"] = [label for _, label in labels]
        selected_id = chosen_id or current_id.get() or default_id
        found = next((index for index, (pid, _) in enumerate(labels) if pid == selected_id), 0)
        profile_v.set(labels[found][1])
        load_profile(profiles[found])

    def on_select(*_):
        label = profile_v.get()
        for profile in profiles:
            suffix = profile.name + ("  ·  Mặc định" if profile.id == default_id else "")
            if suffix == label:
                if profile.id != selected[0].id and is_dirty():
                    if not messagebox.askyesno("Bỏ thay đổi?", "Các thay đổi chưa lưu sẽ bị bỏ. Tiếp tục?", parent=dlg):
                        refresh_profiles(selected[0].id)
                        return
                    if selected[0].id in new_profile_ids:
                        profiles[:] = [item for item in profiles if item.id != selected[0].id]
                        new_profile_ids.discard(selected[0].id)
                        refresh_profiles(profile.id)
                        return
                load_profile(profile); break
    profile_choice.bind("<<ComboboxSelected>>", on_select)

    def is_dirty():
        current = selected[0]
        current_values = (fields["name"].get(), fields["path"].get(), fields["standard"].get(),
                          fields["optimization"].get(), fields["extra_flags"].get())
        saved_values = (current.name, current.path, current.standard, current.optimization, current.extra_flags)
        return (current.id in new_profile_ids or current_values != saved_values or
                verification_override[0] != current.verification_status)

    def persist_current(make_default=False):
        nonlocal default_id
        raw_name = fields["name"].get().strip()
        if not raw_name:
            raise ValueError("Tên cấu hình không được để trống.")
        if any(p.id != selected[0].id and p.name.casefold() == raw_name.casefold() for p in profiles):
            raise ValueError("Tên cấu hình đã được sử dụng.")
        cfg = profile_from_fields()
        if cfg.verification_status == "invalid":
            raise ValueError("Cấu hình không hợp lệ. Hãy sửa và kiểm tra lại trước khi lưu.")
        index = next((i for i, profile in enumerate(profiles) if profile.id == cfg.id), None)
        if index is None: profiles.append(cfg)
        else: profiles[index] = cfg
        selected[0] = cfg
        new_profile_ids.discard(cfg.id)
        verification_override[0] = cfg.verification_status
        if make_default: default_id = cfg.id
        save_profile_store(profiles, default_id)
        refresh_profiles(cfg.id)
        if log: log(f"Đã lưu compiler profile '{cfg.name}'.", "success")
        return cfg

    def save():
        try:
            persist_current()
            dlg.close()
        except Exception as exc:
            status_v.set("Không lưu được cấu hình")
            status_detail_v.set(str(exc))

    def make_default():
        try:
            persist_current(make_default=True)
            status_v.set("Đã đặt làm compiler mặc định")
        except Exception as exc:
            status_v.set("Không lưu được cấu hình")
            status_detail_v.set(str(exc))

    def add_profile(copy_current=False):
        if is_dirty() and not messagebox.askyesno("Bỏ thay đổi?", "Tạo cấu hình mới và bỏ các thay đổi hiện tại?", parent=dlg):
            refresh_profiles(selected[0].id)
            return
        if selected[0].id in new_profile_ids:
            profiles[:] = [item for item in profiles if item.id != selected[0].id]
            new_profile_ids.discard(selected[0].id)
        source = (next((p for p in profiles if p.id == selected[0].id), selected[0])
                  if copy_current else CompilerSettings(name="Cấu hình C++ mới"))
        new = copy.deepcopy(source); new.id = CompilerSettings().id
        base_name = f"{source.name} (bản sao)" if copy_current else source.name
        existing_names = {p.name.casefold() for p in profiles}
        new.name = base_name
        index = 2
        while new.name.casefold() in existing_names:
            new.name = f"{base_name} {index}"
            index += 1
        new.verification_status = "unverified"; new.version = ""; new.checked_at = 0
        profiles.append(new); new_profile_ids.add(new.id); refresh_profiles(new.id)

    def delete_profile():
        nonlocal default_id
        if len(profiles) == 1:
            status_v.set("Cần giữ ít nhất một cấu hình compiler."); return
        target = selected[0]
        if target.id == default_id:
            status_v.set("Hãy đặt cấu hình khác làm mặc định trước khi xóa."); return
        if is_dirty() and not messagebox.askyesno("Bỏ thay đổi?", "Tiếp tục xóa và bỏ các thay đổi chưa lưu?", parent=dlg):
            return
        if not messagebox.askyesno("Xóa cấu hình", f"Xóa cấu hình '{target.name}'?", parent=dlg):
            return
        profiles[:] = [profile for profile in profiles if profile.id != target.id]
        new_profile_ids.discard(target.id)
        save_profile_store(profiles, default_id); refresh_profiles(default_id)

    def auto_detect():
        if detecting[0]:
            return
        detecting[0] = True
        status_v.set("Đang tìm compiler trên PATH và các vị trí cài đặt phổ biến…")
        status_detail_v.set("")
        def work():
            detection_error = ""
            try:
                found = detect_compilers(profiles)
            except Exception as exc:
                found = []
                detection_error = str(exc)
            def done():
                detecting[0] = False
                if not found:
                    status_v.set("Không tìm thấy compiler" if not detection_error else "Tự tìm compiler thất bại")
                    status_detail_v.set((f"{detection_error}\n" if detection_error else "") +
                                        "Hãy chọn tệp compiler hoặc kiểm tra môi trường cài đặt.")
                    return
                picker = Dialog(dlg, "Compiler đã phát hiện", subtitle="Chọn compiler theo phiên bản và đường dẫn.",
                                width=960, height=460, scroll=False, modal=False, title_icon="search")
                table_wrap = tk.Frame(picker.body, bg=t["bg_panel"])
                table_wrap.pack(fill="both", expand=True, pady=(4, 8))
                columns = ("kind", "version", "source", "path")
                table = ttk.Treeview(table_wrap, columns=columns, show="headings", selectmode="browse", height=9)
                for col, title, width in (("kind", "Compiler", 100), ("version", "Phiên bản", 240),
                                          ("source", "Nguồn", 100), ("path", "Đường dẫn", 450)):
                    table.heading(col, text=title)
                    table.column(col, width=width, minwidth=80, stretch=(col == "path"))
                ybar = ttk.Scrollbar(table_wrap, orient="vertical", command=table.yview)
                xbar = ttk.Scrollbar(table_wrap, orient="horizontal", command=table.xview)
                table.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
                table.grid(row=0, column=0, sticky="nsew")
                ybar.grid(row=0, column=1, sticky="ns")
                xbar.grid(row=1, column=0, sticky="ew")
                table_wrap.rowconfigure(0, weight=1); table_wrap.columnconfigure(0, weight=1)
                for index, item in enumerate(found):
                    table.insert("", "end", iid=str(index), values=(item["kind"] or "C++", item["version"],
                                                                       item["source"], item["path"]))
                table.selection_set("0"); table.focus("0")
                def use():
                    selected_rows = table.selection()
                    if not selected_rows:
                        return
                    item = found[int(selected_rows[0])]
                    selected[0] = copy.deepcopy(selected[0])
                    fields["path"].set(item["path"].strip()); selected[0].compiler_type = item["kind"]; selected[0].version = item["version"]
                    selected[0].verification_status = "unverified"; picker.close(); mark_unverified()
                picker.add_buttons(primary=("Dùng compiler này", use), secondary=("Đóng", picker.close))
            try:
                dlg.after(0, done)
            except tk.TclError:
                detecting[0] = False
        threading.Thread(target=work, daemon=True).start()

    def restore_defaults():
        if not messagebox.askyesno("Khôi phục cấu hình", "Đặt cấu hình đang mở về giá trị mặc định?", parent=dlg):
            return
        selected[0] = copy.deepcopy(selected[0])
        selected[0].compiler_type = ""
        selected[0].version = ""
        loading_profile[0] = True
        fields["path"].set("")
        fields["standard"].set("c++17")
        fields["optimization"].set("O2")
        fields["extra_flags"].set("")
        loading_profile[0] = False
        mark_unverified()

    def validate():
        if validating[0]:
            return
        try: candidate = profile_from_fields()
        except Exception as exc: status_v.set(f"Cấu hình chưa hợp lệ: {exc}"); return
        validating[0] = True
        checked_revision = revision[0]
        status_v.set("Đang kiểm tra compiler bằng chương trình thử…")
        status_detail_v.set("Đang kiểm tra đường dẫn, phiên bản và khả năng biên dịch.")
        def work():
            try:
                checked, detail = validate_profile(candidate)
            except Exception as exc:
                checked = candidate.normalized()
                checked.verification_status = "invalid"
                detail = f"Lỗi kiểm tra compiler: {exc}"
            def done():
                validating[0] = False
                if revision[0] != checked_revision:
                    status_v.set("Cấu hình đã thay đổi trong lúc kiểm tra")
                    status_detail_v.set("Kết quả kiểm tra cũ đã bị bỏ. Hãy chạy kiểm tra lại.")
                    return
                selected[0] = checked
                verification_override[0] = checked.verification_status
                loading_profile[0] = True
                fields["path"].set(checked.path)
                loading_profile[0] = False
                set_status(checked)
                if checked.verification_status == "valid":
                    try:
                        persist_current()
                    except Exception as exc:
                        status_v.set("Không lưu được cấu hình")
                        status_detail_v.set(f"{exc}\nSửa tên cấu hình hoặc kiểm tra quyền ghi tệp cấu hình.")
                else:
                    if "Không tìm thấy file compiler" in detail:
                        status_v.set("Không tìm thấy compiler")
                    elif "Không có quyền" in detail or "Không thể chạy" in detail:
                        status_v.set("Không thể chạy compiler")
                    elif "không phản hồi" in detail.lower():
                        status_v.set("Compiler không phản hồi")
                    elif "phiên bản" in detail.lower():
                        status_v.set("Không lấy được phiên bản compiler")
                    elif "biên dịch thử" in detail.lower():
                        status_v.set("Compiler chạy được nhưng biên dịch thử thất bại")
                    else:
                        status_v.set("Kiểm tra compiler thất bại")
                    next_step = ("Chọn lại tệp compiler hoặc thử Tự tìm." if "Không tìm thấy file compiler" in detail else
                                 "Kiểm tra quyền truy cập và đường dẫn." if "Không có quyền" in detail or "Không thể chạy" in detail else
                                 "Xem lỗi biên dịch thử bên dưới và điều chỉnh cấu hình." if "biên dịch thử" in detail.lower() else
                                 "Kiểm tra lại đường dẫn, phiên bản và tham số compiler.")
                    status_detail_v.set(next_step)
                    set_failure_detail(detail)
            try:
                dlg.after(0, done)
            except tk.TclError:
                validating[0] = False
        threading.Thread(target=work, daemon=True).start()

    def copy_command():
        dlg.clipboard_clear(); dlg.clipboard_append(preview_v.get()); status_v.set("Đã sao chép lệnh biên dịch")
        status_detail_v.set("")

    def on_field_change(key, *_):
        update_preview()
        if not loading_profile[0]:
            if key == "path":
                selected[0] = copy.deepcopy(selected[0])
                selected[0].compiler_type = ""
                selected[0].version = ""
                selected[0].checked_at = 0
            mark_unverified()

    def normalize_path(_event=None):
        raw = fields["path"].get()
        cleaned = raw.strip()
        if raw != cleaned:
            loading_profile[0] = True
            fields["path"].set(cleaned)
            loading_profile[0] = False

    field_entries["path"].bind("<FocusOut>", normalize_path, add="+")

    def on_name_change(*_):
        update_preview()
        try:
            set_status(profile_from_fields())
        except Exception:
            pass

    for key, var in fields.items():
        var.trace_add("write", on_name_change if key == "name" else lambda *_args, k=key: on_field_change(k))

    def close_dialog():
        if is_dirty() and not messagebox.askyesno("Bỏ thay đổi?", "Đóng cửa sổ và bỏ các thay đổi chưa lưu?", parent=dlg):
            return
        dlg.close()

    dlg.protocol("WM_DELETE_WINDOW", close_dialog)
    dlg.bind("<Escape>", lambda _event: close_dialog())
    Btn(toolbar, "Tạo cấu hình", cmd=lambda: add_profile(), style="secondary", size="sm", icon="plus").pack(side="left", padx=(8, 0))
    Btn(toolbar, "Sao chép", cmd=lambda: add_profile(True), style="secondary", size="sm", icon="copy").pack(side="left", padx=(6, 0))
    delete_button[0] = Btn(toolbar, "Xóa", cmd=delete_profile, style="quiet_danger", size="sm", icon="trash",
                           tooltip="Cấu hình mặc định và cấu hình duy nhất không thể xóa.")
    delete_button[0].pack(side="left", padx=(6, 0))

    def update_profile_actions():
        if delete_button[0] is not None:
            allowed = len(profiles) > 1 and selected[0].id != default_id
            delete_button[0].set_enabled(allowed)
    footer = dlg.footer_inner
    Btn(footer, "Lưu", cmd=save, style="primary", size="lg", icon="device-floppy",
        bg=footer.cget("bg")).pack(side="right")
    Btn(footer, "Kiểm tra", cmd=validate, style="secondary", size="md", icon="zoom-check",
        bg=footer.cget("bg")).pack(side="right", padx=(0, 8))
    Btn(footer, "Đặt làm mặc định", cmd=make_default, style="quiet", size="sm", icon="star",
        bg=footer.cget("bg")).pack(side="left", padx=(0, 6))
    Btn(footer, "Khôi phục", cmd=restore_defaults, style="quiet", size="sm", icon="refresh",
        bg=footer.cget("bg")).pack(side="left", padx=(0, 6))
    refresh_profiles(default_id)
    return dlg
