




from __future__ import annotations
import json
import os
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any, Callable, Dict, List, Optional

from ...core import compile_config as cc
from ...core.judge2 import bulk, checkers
from ...core.judge2.models import CheckerConfig
from ...core.judge2.runtime_env import RuntimeEnv, load_runtime_env, save_runtime_env, HARD_MAX_MEMORY_MB
from ..theme import theme
from ..widgets import Btn, Check, Radio, Segmented, Card, Dialog, field, entry, choice, text_box, font, set_text_safe
from ..kit import DataGrid


def T():
    return theme.t


LANG_LABELS = [("cpp", "C++"), ("c", "C"), ("python", "Python")]
APPLY_LABELS = [("all", "Bài học sinh và lời giải (tất cả)"), ("students", "Chỉ bài học sinh"),
                ("solution", "Chỉ lời giải mẫu / checker")]
PROFILE_LABELS = [("official", "Chấm chính thức"), ("debug", "Gỡ lỗi (debug)")]
OPT_LABELS = [(o, o) for o in ("-O0", "-O1", "-O2", "-O3", "-Os", "-Og")]


def _std_label(value: str) -> str:

    if value.startswith("c++"):
        return "C++" + value[3:]
    if value.startswith("c") and value[1:].isdigit():
        return "C" + value[1:]
    return value


def _compiler_label(compiler_id: str) -> str:
    return {"g++": "G++", "clang++": "Clang++", "gcc": "GCC", "clang": "Clang",
            "python": "Python"}.get(compiler_id, compiler_id)


                                                                              
                    
                                                                              
class CompileConfigPanel(tk.Frame):


    def __init__(self, parent, cfg: Optional[cc.CompileConfig] = None, bg: str = "bg_panel"):
        t = T()
        super().__init__(parent, bg=t[bg])
        self._bg = t[bg]
        cfg = (cfg or cc.default_config()).copy()
        self._flags: List[str] = list(cfg.extra_flags)
        self.v_lang = tk.StringVar(value=cfg.language)
        self.v_compiler = tk.StringVar(value=cfg.compiler)
        self.v_std = tk.StringVar(value=cfg.std)
        self.v_opt = tk.StringVar(value=cfg.opt)
        self.v_static = tk.BooleanVar(value=cfg.static_link)
        self.v_profile = tk.StringVar(value=cfg.profile)
        self.v_apply = tk.StringVar(value=cfg.apply_to)
        self.v_pycheck = tk.BooleanVar(value=cfg.python_check_syntax)
        self.v_warn = {w: tk.BooleanVar(value=w in cfg.warnings) for w in cc.COMMON_WARNINGS}
        self._san_names = dict(cc.SANITIZERS)
        self.v_san = {s: tk.BooleanVar(value=s in cfg.sanitizers) for s in self._san_names}
        self.v_newflag = tk.StringVar()
        self._extra_warnings = [w for w in cfg.warnings if w not in cc.COMMON_WARNINGS]
        self._build()
        self.v_lang.trace_add("write", lambda *_: self._on_lang())
        self._on_lang(first=True)
        if cfg.warnings or cfg.sanitizers or cfg.extra_flags or not cfg.static_link:
            self._toggle_adv(True)

                                                                               
    def _build(self):
        t, bg = T(), self._bg
                                                                         
        row = tk.Frame(self, bg=bg)
        row.pack(fill="x")
        row.columnconfigure(0, weight=0)
        row.columnconfigure(1, weight=1)
        f, s = field(row, "Ngôn ngữ", "")
        f.grid(row=0, column=0, sticky="nw", padx=(0, 18))
        choice(s, self.v_lang, LANG_LABELS, width=11).pack(anchor="w")
        f, s = field(row, "Compiler", "Phiên bản thật của compiler đã cài trên máy này.")
        f.grid(row=0, column=1, sticky="new")
        self._compiler_slot = s
        self._compiler_box = None
        f, s = field(row, "Chuẩn ngôn ngữ", "")
        f.grid(row=1, column=0, sticky="nw", padx=(0, 18), pady=(12, 0))
        self._std_slot = s
        self._std_box = None
        f, s = field(row, "Tối ưu", "")
        f.grid(row=1, column=1, sticky="nw", pady=(12, 0))
        self._opt_slot = s
        self._opt_box = choice(s, self.v_opt, OPT_LABELS, width=8)
        self._opt_box.pack(anchor="w")

        self._adv_btn = Btn(self, "Mở tùy chọn nâng cao", cmd=self._toggle_adv, style="quiet", bg=bg)
        self._adv_btn.pack(anchor="w", pady=(10, 0))
        self._adv = tk.Frame(self, bg=bg)
        self._adv_open = False
        self._warn_frame = tk.Frame(self._adv, bg=bg)
        self._warn_frame.pack(fill="x", pady=(14, 0))
        tk.Label(self._warn_frame, text="Cảnh báo", bg=bg, fg=t["fg_bright"], font=font("body_b")).pack(anchor="w")
        wr = tk.Frame(self._warn_frame, bg=bg)
        wr.pack(anchor="w", fill="x")
        for i, w in enumerate(cc.COMMON_WARNINGS):
            Check(wr, w, self.v_warn[w], bg=bg).grid(row=i // 4, column=i % 4, sticky="w", padx=(0, 14), pady=2)

        self._san_frame = tk.Frame(self._adv, bg=bg)
        self._san_frame.pack(fill="x", pady=(10, 0))
        tk.Label(self._san_frame, text="Sanitizer (chỉ dùng để gỡ lỗi, chậm hơn nhiều)", bg=bg,
                 fg=t["fg_bright"], font=font("body_b")).pack(anchor="w")
        sr = tk.Frame(self._san_frame, bg=bg)
        sr.pack(anchor="w")
        for s_, label_ in self._san_names.items():
            Check(sr, label_, self.v_san[s_], bg=bg).pack(side="left", padx=(0, 14))

        self._flags_label = tk.Label(self._adv, text="Flag tùy chỉnh", bg=bg, fg=t["fg_bright"], font=font("body_b"))
        self._flags_label.pack(anchor="w", pady=(14, 4))
        self._chips = tk.Frame(self._adv, bg=bg)
        self._chips.pack(fill="x")
        ar = tk.Frame(self._adv, bg=bg)
        ar.pack(fill="x", pady=(6, 0))
        e = entry(ar, self.v_newflag, width=28, mono=True)
        e.pack(side="left")
        Btn(ar, "Thêm flag", cmd=self._add_flag, style="secondary", bg=bg).pack(side="left", padx=8)
        self._flag_msg = tk.Label(self._adv, text="", bg=bg, fg=t["fg_error"], font=font("small"), anchor="w", justify="left")
        self._flag_msg.pack(fill="x")

        self._opts_frame = tk.Frame(self._adv, bg=bg)
        self._opts_frame.pack(fill="x", pady=(10, 0))
        self._chk_static = Check(self._opts_frame, "Liên kết tĩnh (-static)", self.v_static, bg=bg)
        self._chk_static.pack(anchor="w")
        self._chk_py = Check(self._opts_frame, "Kiểm tra cú pháp Python trước khi chấm", self.v_pycheck, bg=bg)

        row2 = tk.Frame(self, bg=bg)
        self._row2 = row2
        row2.pack(fill="x", pady=(10, 0))
        row2.columnconfigure(0, weight=1)
        f, s = field(row2, "Chế độ", "")
        f.grid(row=0, column=0, sticky="nw")
        choice(s, self.v_profile, PROFILE_LABELS, width=20).pack(anchor="w")
        f, s = field(row2, "Áp dụng cho", "Biên dịch và chạy là hai bước riêng; giới hạn sandbox luôn giữ nguyên.")
        f.grid(row=1, column=0, sticky="new", pady=(12, 0))
        choice(s, self.v_apply, APPLY_LABELS, width=38).pack(anchor="w")

        tk.Label(self, text="Lệnh biên dịch cuối cùng", bg=bg, fg=t["fg_bright"], font=font("body_b")).pack(anchor="w", pady=(14, 4))
        fr, self._cmd_box = text_box(self, height=3, wrap="word", fg="fg_main", bg="bg_code")
        fr.pack(fill="x")
        self._msg_box_frame = tk.Frame(self, bg=bg)
        self._msg_box_frame.pack(fill="x", pady=(6, 0))
        self._msg = tk.Label(self._msg_box_frame, text="", bg=bg, fg=t["fg_sec"], font=font("small"),
                             anchor="w", justify="left", wraplength=640)
        self._msg.pack(fill="x")
        br = tk.Frame(self, bg=bg)
        br.pack(fill="x", pady=(8, 0))
        Btn(br, "Kiểm tra cấu hình", cmd=self.check, style="secondary", bg=bg).pack(side="left")
        Btn(br, "Khôi phục mặc định", cmd=lambda: self.load(cc.default_config()), style="quiet", bg=bg).pack(side="left", padx=6)
        Btn(br, "Gợi ý gỡ lỗi", cmd=lambda: self.load(cc.debug_config()),
            style="quiet", bg=bg).pack(side="left")

    def _toggle_adv(self, force: Optional[bool] = None):
        self._adv_open = (not self._adv_open) if force is None else force
        if self._adv_open:
            self._adv.pack(fill="x", before=self._row2)
        else:
            self._adv.pack_forget()
        self._adv_btn.set_text("Ẩn tùy chọn nâng cao" if self._adv_open else "Mở tùy chọn nâng cao")

                                                                               
    def _rebuild_compilers(self, keep: str = ""):
        lang = self.v_lang.get()
        infos = cc.installed_compilers(lang)
        opts = [("auto", "Tự chọn (khuyến nghị)")] + [
            (info.id, f"{_compiler_label(info.id)} - {info.version}") for info in infos
        ]
        if self._compiler_box is not None:
            self._compiler_box.destroy()
        if keep and keep not in dict(opts):
            keep = "auto"
        self.v_compiler.set(keep or "auto")
        self._compiler_box = choice(self._compiler_slot, self.v_compiler, opts, width=27)
        self._compiler_box.pack(anchor="w", fill="x")
        self._infos = {i.id: i for i in infos}

    def _rebuild_std(self, keep: str = ""):
        lang = self.v_lang.get()
        if self._std_box is not None:
            self._std_box.destroy()
            self._std_box = None
        if lang == "python":
            return
        base = cc.CPP_STDS if lang == "cpp" else cc.C_STDS
        opts = [(standard, _std_label(standard)) for standard in base]
        self._std_box = choice(self._std_slot, self.v_std, opts, width=12)
        self._std_box.pack(anchor="w")
        if self.v_std.get() not in base:
            self.v_std.set(keep if keep in base else ("c++17" if lang == "cpp" else "c11"))

    def _on_lang(self, first: bool = False):
        lang = self.v_lang.get()
        keep_c = self.v_compiler.get() if first else ""
        self._rebuild_compilers(keep_c)
        self._rebuild_std(self.v_std.get())
        native = lang in ("cpp", "c")
        for w in (self._warn_frame, self._san_frame):
            w.pack_forget()
        if native:
            self._warn_frame.pack(fill="x", pady=(14, 0), before=self._flags_label)
            self._san_frame.pack(fill="x", pady=(10, 0), before=self._flags_label)
        try:
            self._opt_box.set_enabled(native)
        except Exception:
            pass
        self._chk_static.pack_forget()
        self._chk_py.pack_forget()
        if native:
            self._chk_static.pack(anchor="w")
        else:
            self._chk_py.pack(anchor="w")
        self._refresh_chips()
        self._update_command()

    def _refresh_chips(self):
        t, bg = T(), self._bg
        for w in self._chips.winfo_children():
            w.destroy()
        if not self._flags:
            tk.Label(self._chips, text="(chưa có)", bg=bg, fg=t["fg_muted"], font=font("small")).pack(anchor="w")
        for i, fl in enumerate(self._flags):
            c = tk.Frame(self._chips, bg=t["bg_card"], highlightthickness=1, highlightbackground=t["border"])
            c.grid(row=i // 5, column=i % 5, padx=(0, 6), pady=3, sticky="w")
            lbl = tk.Label(c, text=fl, bg=t["bg_card"], fg=t["fg_main"], font=font("mono_s") if _has_font("mono_s") else font("small"), padx=6)
            lbl.pack(side="left")
            lbl.bind("<Double-Button-1>", lambda _e, k=i: self._edit_flag(k))
            x = tk.Label(c, text="Xóa", bg=t["bg_card"], fg=t["fg_muted"], cursor="hand2", padx=4,
                         font=font("small"))
            x.pack(side="left")
            x.bind("<Button-1>", lambda _e, k=i: self._remove_flag(k))

    def _add_flag(self):
        fl = self.v_newflag.get().strip()
        err = cc.validate_flag(fl)
        if err:
            self._flag_msg.configure(text=err)
            return
        if fl in self._flags:
            self._flag_msg.configure(text="Flag đã có")
            return
        self._flag_msg.configure(text="")
        self._flags.append(fl)
        self.v_newflag.set("")
        self._refresh_chips()
        self._update_command()

    def _edit_flag(self, i: int):
        self.v_newflag.set(self._flags[i])
        self._remove_flag(i)

    def _remove_flag(self, i: int):
        if 0 <= i < len(self._flags):
            del self._flags[i]
        self._refresh_chips()
        self._update_command()

    def load(self, cfg: cc.CompileConfig):
        self._flags = list(cfg.extra_flags)
        self.v_lang.set(cfg.language)
        self.v_compiler.set(cfg.compiler)
        self.v_std.set(cfg.std)
        self.v_opt.set(cfg.opt)
        self.v_static.set(cfg.static_link)
        self.v_profile.set(cfg.profile)
        self.v_apply.set(cfg.apply_to)
        self.v_pycheck.set(cfg.python_check_syntax)
        for w, v in self.v_warn.items():
            v.set(w in cfg.warnings)
        for s, v in self.v_san.items():
            v.set(s in cfg.sanitizers)
        self._extra_warnings = [w for w in cfg.warnings if w not in cc.COMMON_WARNINGS]
        self._on_lang()

    def get_config(self) -> cc.CompileConfig:
        cfg = cc.CompileConfig(
            language=self.v_lang.get(), compiler=self.v_compiler.get() or "auto", std=self.v_std.get(),
            opt=self.v_opt.get(), warnings=[w for w, v in self.v_warn.items() if v.get()] + self._extra_warnings,
            sanitizers=[s for s, v in self.v_san.items() if v.get()], extra_flags=list(self._flags),
            static_link=bool(self.v_static.get()), profile=self.v_profile.get(), apply_to=self.v_apply.get(),
            python_check_syntax=bool(self.v_pycheck.get()))
        return cfg

    def _update_command(self):
        try:
            rep = cc.validate_config(self.get_config(), probe=False)
            set_text_safe(self._cmd_box, rep.command_text() or "(chưa xác định được compiler)")
        except Exception as e:            
            set_text_safe(self._cmd_box, f"({e})")

    def check(self) -> cc.ConfigReport:
        rep = cc.validate_config(self.get_config(), probe=True)
        set_text_safe(self._cmd_box, rep.command_text() or "(không có lệnh)")
        t = T()
        if rep.errors:
            self._msg.configure(text="Lỗi: " + "\n".join(rep.errors), fg=t["fg_error"])
        elif rep.warnings:
            self._msg.configure(text="Hợp lệ. " + " | ".join(rep.warnings), fg=t["fg_warning"])
        else:
            ver = rep.compiler.version if rep.compiler else ""
            self._msg.configure(text=f"Cấu hình hợp lệ ({ver})", fg=t["fg_success"] if "fg_success" in t else t["fg_main"])
        return rep


def _takes_arg(fn) -> bool:
    import inspect
    try:
        return len(inspect.signature(fn).parameters) > 0
    except (TypeError, ValueError):
        return False


def _has_font(name: str) -> bool:
    try:
        font(name)
        return True
    except Exception:
        return False


def open_compile_config_dialog(parent, cfg: Optional[cc.CompileConfig], on_save: Callable[[Optional[cc.CompileConfig]], None],
                               title: str = "Cấu hình biên dịch", subtitle: str = "",
                               allow_inherit: bool = False, scope_note: str = "",
                               on_apply_all: Optional[Callable[[cc.CompileConfig], None]] = None):

    dlg = Dialog(parent, title, subtitle=subtitle or scope_note, width=820, height=820)
    panel = CompileConfigPanel(dlg.body, cfg)
    panel.pack(fill="both", expand=True)

    def save():
        rep = panel.check()
        if rep.errors:
            dlg.notice.show("Cấu hình chưa hợp lệ", "error", detail="\n".join(rep.errors))
            return
        dlg.close()
        on_save(panel.get_config())
    extra = []
    if on_apply_all:
        def apply_all():
            rep = panel.check()
            if rep.errors:
                dlg.notice.show("Cấu hình chưa hợp lệ", "error", detail="\n".join(rep.errors))
                return
            config = panel.get_config()
            dlg.close()
            on_apply_all(config)
        extra.append(("Áp dụng cho nhiều bài", apply_all))
    if allow_inherit:
        extra.append(("Bỏ cấu hình riêng (dùng chung)", lambda: (dlg.close(), on_save(None))))
    dlg.add_buttons(primary=("Lưu", save), secondary=("Hủy", dlg.close), extra=extra)
    return dlg


                                                                              
         
                                                                              
class CheckerPanel(tk.Frame):


    def __init__(self, parent, cfg: Optional[CheckerConfig] = None, bg: str = "bg_panel"):
        t = T()
        super().__init__(parent, bg=t[bg])
        self._bg = t[bg]
        self._cfg = CheckerConfig.from_dict((cfg or CheckerConfig()).to_dict())
        self._specs = {s.id: s for s in checkers.describe_all()}
        kind = checkers.normalize_kind(self._cfg.kind)
        self.v_kind = tk.StringVar(value=kind if kind in self._specs else "exact")
        self._vars: Dict[str, tk.Variable] = {}
        self._source = self._cfg.custom_source
        self._path = self._cfg.custom_path
        tk.Label(self, text="Cách so sánh / chấm kết quả", bg=self._bg, fg=t["fg_bright"], font=font("body_b")).pack(anchor="w")
        choice(self, self.v_kind, [(s.id, s.label) for s in self._specs.values()], width=46).pack(anchor="w", pady=(4, 0))
        self._desc = tk.Label(self, text="", bg=self._bg, fg=t["fg_sec"], font=font("small"), justify="left", anchor="w", wraplength=680)
        self._desc.pack(fill="x", pady=(6, 8))
        self._form = tk.Frame(self, bg=self._bg)
        self._form.pack(fill="x")
        self._msg = tk.Label(self, text="", bg=self._bg, fg=t["fg_sec"], font=font("small"), justify="left", anchor="w", wraplength=680)
        self._msg.pack(fill="x", pady=(8, 0))
        Btn(self, "Kiểm tra checker", cmd=self.check, style="secondary", bg=self._bg).pack(anchor="w", pady=(6, 0))
        self.v_kind.trace_add("write", lambda *_: self._render())
        self._render()

    def _render(self):
        t, bg = T(), self._bg
        for w in self._form.winfo_children():
            w.destroy()
        self._vars.clear()
        spec = self._specs.get(self.v_kind.get())
        if spec is None:
            return
        self._desc.configure(text=spec.description)
        for opt in spec.options:
            name, typ = opt["name"], opt["type"]
            cur = getattr(self._cfg, name, opt.get("default"))
            if name == "partial_steps":
                cur = json.dumps(cur if cur else []) if not isinstance(cur, str) else cur
            if name == "adapter_command":
                cur = " ".join(cur or [])
            if typ == "bool":
                v = tk.BooleanVar(value=bool(cur))
                Check(self._form, opt["label"], v, bg=bg).pack(anchor="w", pady=2)
            else:
                v = tk.StringVar(value="" if cur is None else str(cur))
                f, s = field(self._form, opt["label"], opt.get("help", ""))
                f.pack(fill="x", pady=(4, 0))
                if typ == "choice":
                    ch = [(c, c) for c in opt.get("choices", [])]
                    choice(s, v, ch, width=22).pack(anchor="w")
                else:
                    entry(s, v, width=40 if typ in ("str", "list") else 12, mono=True).pack(anchor="w")
            self._vars[name] = v
        if spec.needs_source:
            f, s = field(self._form, "Mã nguồn checker (.cpp / .py)",
                         "Nạp từ file; nội dung được lưu vào phiên để chấm lại được."
                         if not self._source.strip() else f"Đã nạp {len(self._source.splitlines())} dòng.")
            f.pack(fill="x", pady=(8, 0))
            r = tk.Frame(s, bg=bg)
            r.pack(fill="x")
            self._v_path = tk.StringVar(value=self._path)
            entry(r, self._v_path, mono=True).pack(side="left", fill="x", expand=True)
            Btn(r, "Chọn file", cmd=self._pick, style="secondary", bg=bg).pack(side="left", padx=(8, 0))

    def _pick(self):
        p = filedialog.askopenfilename(title="Chọn file checker", filetypes=[("C++ / Python", "*.cpp *.py")], parent=self)
        if p:
            self._v_path.set(p)

    def get_config(self) -> CheckerConfig:
        cfg = CheckerConfig.from_dict(self._cfg.to_dict())
        cfg.kind = self.v_kind.get()
        spec = self._specs[cfg.kind]
        for opt in spec.options:
            name, typ = opt["name"], opt["type"]
            v = self._vars.get(name)
            if v is None:
                continue
            raw = v.get()
            try:
                if typ == "bool":
                    val = bool(raw)
                elif typ == "float":
                    val = float(raw)
                elif typ == "int":
                    val = int(float(raw))
                elif name == "partial_steps":
                    val = json.loads(raw or "[]")
                elif name == "adapter_command":
                    val = str(raw).split()
                else:
                    val = str(raw)
            except (ValueError, TypeError):
                raise ValueError(f"Giá trị không hợp lệ cho '{opt['label']}'")
            setattr(cfg, name, val)
        if spec.needs_source:
            path = self._v_path.get().strip()
            if path:
                if not os.path.isfile(path):
                    raise ValueError(f"Không tìm thấy file checker: {path}")
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    cfg.custom_source = f.read()
                cfg.custom_path = path
                cfg.custom_lang = "cpp" if path.lower().endswith(".cpp") else ("python" if path.lower().endswith(".py") else cfg.custom_lang)
            else:
                cfg.custom_source, cfg.custom_path = self._source, self._path
        return cfg

    def check(self) -> bool:
        t = T()
        try:
            cfg = self.get_config()
        except (ValueError, OSError) as e:
            self._msg.configure(text="Lỗi: " + str(e), fg=t["fg_error"])
            return False
        errs, warns = checkers.validate_checker(cfg, check_files=False)
        if errs:
            self._msg.configure(text="Lỗi: " + "\n".join(errs), fg=t["fg_error"])
            return False
        self._msg.configure(text="Checker hợp lệ" + (("\n" + "\n".join(warns)) if warns else ""),
                            fg=t["fg_warning"] if warns else t["fg_main"])
        return True


def open_checker_dialog(parent, cfg: Optional[CheckerConfig], on_save: Callable[[Optional[CheckerConfig]], None],
                        title: str = "Checker", subtitle: str = "", allow_inherit: bool = False):
    dlg = Dialog(parent, title, subtitle=subtitle, width=780, height=720)
    panel = CheckerPanel(dlg.body, cfg)
    panel.pack(fill="both", expand=True)

    def save():
        if not panel.check():
            dlg.notice.show("Checker chưa hợp lệ", "error")
            return
        c = panel.get_config()
        dlg.close()
        on_save(c)
    extra = [("Theo bài (bỏ riêng)", lambda: (dlg.close(), on_save(None)))] if allow_inherit else []
    dlg.add_buttons(primary=("Lưu", save), secondary=("Hủy", dlg.close), extra=extra)
    return dlg


                                                                              
                   
                                                                              
def _fmt(v: Any) -> str:
    if isinstance(v, dict):
        if "kind" in v:
            return checkers.checker_label(v.get("kind", ""))
        if "language" in v:
            return f"{v.get('language')} {v.get('std', '')} {v.get('opt', '')} {' '.join(v.get('extra_flags', []))}".strip()
        return json.dumps(v, ensure_ascii=False)[:60]
    if v is None:
        return "(theo bài / chung)"
    if isinstance(v, bool):
        return "Bật" if v else "Tắt"
    return str(v)


_BULK_GROUPS = {
    "problem": [
        ("compiler", "Biên dịch", ("compile_config",)),
        ("checker", "Checker", ("checker", "group_rules")),
        ("limits", "Giới hạn", ("time_limit", "memory_limit", "max_score")),
        ("io", "Input / Output", ("use_stdin", "use_stdout", "input_filename", "output_filename")),
        ("status", "Trạng thái", ("enabled",)),
    ],
    "test": [
        ("limits", "Điểm & giới hạn", ("score", "time_limit", "memory_limit")),
        ("checker", "Checker", ("checker",)),
        ("group", "Nhóm test", ("subtask",)),
        ("status", "Trạng thái", ("enabled",)),
    ],
    "student": [("status", "Trạng thái", ("enabled",))],
    "defaults": [
        ("compiler", "Biên dịch", ("compile_config",)),
        ("checker", "Checker", ("checker", "group_rules")),
        ("limits", "Giới hạn", ("time_limit", "memory_limit", "max_score")),
        ("io", "Input / Output", ("use_stdin", "use_stdout", "input_filename", "output_filename")),
    ],
}

_BULK_LABELS = {
    "compile_config": "compiler", "checker": "checker", "group_rules": "quy tắc nhóm test",
    "time_limit": "giới hạn thời gian", "memory_limit": "giới hạn bộ nhớ", "max_score": "điểm tối đa",
    "score": "điểm test", "use_stdin": "cách đọc input", "use_stdout": "cách ghi output",
    "input_filename": "tên file input", "output_filename": "tên file output", "subtask": "nhóm test",
    "enabled": "trạng thái chấm",
}

_BULK_NOUNS = {"problem": "bài", "test": "test", "student": "học sinh"}


def open_bulk_dialog(parent, session, entity: str, targets: List[Any], scope_text: str,
                     scope_all_targets: Optional[List[Any]] = None, on_done: Optional[Callable] = None,
                     backup: Optional[Callable[[], Any]] = None, title: str = "",
                     log: Optional[Callable[[str, str], None]] = None,
                     initial_changes: Optional[Dict[str, Any]] = None, initial_group: str = ""):

    t = T()
    initial_changes = dict(initial_changes or {})
    fields_by_key = {spec.key: spec for spec in bulk.FIELDS[entity]}
    groups = [(key, label, tuple(k for k in keys if k in fields_by_key))
              for key, label, keys in _BULK_GROUPS[entity]]
    groups = [group for group in groups if group[2]]
    group_ids = [group[0] for group in groups]
    v_group = tk.StringVar(value=initial_group if initial_group in group_ids else groups[0][0])
    all_t = list(scope_all_targets if scope_all_targets is not None else targets)
    selected_is_useful = len(targets) > 1 and len(targets) < len(all_t)
    v_scope = tk.StringVar(value="selected" if selected_is_useful else "all")
    noun = _BULK_NOUNS.get(entity, "mục")
    dlg = Dialog(parent, title or "Áp dụng hàng loạt",
                 subtitle="Chỉ cấu hình bạn chọn được cập nhật; các thiết lập khác được giữ nguyên.",
                 width=760, height=590)
    body = dlg.body
    rows: Dict[str, dict] = {}

    tk.Label(body, text="Cấu hình cần áp dụng", bg=t["bg_panel"], fg=t["fg_bright"],
             font=font("body_b")).pack(anchor="w")
    if len(groups) > 1:
        Segmented(body, [(key, label) for key, label, _ in groups], v_group,
                  command=lambda: build_fields(), bg=t["bg_panel"], size="sm").pack(anchor="w", pady=(6, 10))
    form = tk.Frame(body, bg=t["bg_panel"])
    form.pack(fill="x")

    tk.Label(body, text="Phạm vi áp dụng", bg=t["bg_panel"], fg=t["fg_bright"],
             font=font("body_b")).pack(anchor="w", pady=(18, 4))
    scope_host = tk.Frame(body, bg=t["bg_panel"])
    scope_host.pack(fill="x")
    if entity != "defaults":
        if selected_is_useful:
            Radio(scope_host, f"{len(targets)} {noun} đã chọn", v_scope, "selected", bg=t["bg_panel"],
                  command=lambda: update_summary()).pack(side="left", padx=(0, 18))
            Radio(scope_host, f"Tất cả {len(all_t)} {noun}", v_scope, "all", bg=t["bg_panel"],
                  command=lambda: update_summary()).pack(side="left")
        else:
            tk.Label(scope_host, text=f"Tất cả {len(all_t)} {noun}", bg=t["bg_panel"], fg=t["fg_main"],
                     font=font("body")).pack(side="left")
    else:
        tk.Label(scope_host, text="Dùng cho các bài mới được nạp", bg=t["bg_panel"], fg=t["fg_main"],
                 font=font("body")).pack(side="left")

    summary = tk.Label(body, text="Chọn giá trị cần dùng rồi áp dụng.", bg=t["bg_panel"], fg=t["fg_sec"],
                       font=font("small"), anchor="w", justify="left")
    summary.pack(fill="x", pady=(16, 0))

    def active_targets():
        return list(targets) if v_scope.get() == "selected" else list(all_t)

    def update_summary():
        keys = [key for key, rec in rows.items() if rec["on"].get()]
        if not keys:
            summary.configure(text="Đánh dấu cấu hình cần thay đổi; các cấu hình khác sẽ được giữ nguyên.")
            return
        labels = ", ".join(_BULK_LABELS.get(key, fields_by_key[key].label) for key in keys)
        if entity == "defaults":
            text = f"Sẽ dùng {labels} cho các bài mới."
        else:
            text = f"Sẽ cập nhật {labels} cho {len(active_targets())} {noun}."
        summary.configure(text=text + " Các cấu hình khác được giữ nguyên.")

    def build_fields():
        for child in form.winfo_children():
            child.destroy()
        rows.clear()
        group = next(group for group in groups if group[0] == v_group.get())
        tk.Label(form, text=group[1], bg=t["bg_panel"], fg=t["fg_sec"],
                 font=font("small_b")).pack(anchor="w", pady=(0, 4))
        for key in group[2]:
            spec = fields_by_key[key]
            row = tk.Frame(form, bg=t["bg_panel"])
            row.pack(fill="x", pady=3)
            slot = tk.Frame(row, bg=t["bg_panel"])
            slot.pack(side="right")
            default_set = key in initial_changes
            default_value = initial_changes.get(key)
            if spec.kind == "compile" and not default_set:
                cfg = getattr(session, "compile_config", None) or cc.load_app_config()
                default_value, default_set = cfg.to_dict(), True
            on = tk.BooleanVar(value=default_set)
            rec = {"on": on, "spec": spec, "value": default_value, "set": default_set}
            Check(row, spec.label, on, command=update_summary, bg=t["bg_panel"]).pack(side="left")
            if spec.kind in ("float", "int", "text"):
                var = tk.StringVar(value="" if default_value is None else str(default_value))
                var.trace_add("write", lambda *_: update_summary())
                entry(slot, var, width=16, mono=True).pack()
                rec["var"] = var
            elif spec.kind == "bool":
                var = tk.BooleanVar(value=True if default_value is None else bool(default_value))
                var.trace_add("write", lambda *_: update_summary())
                Check(slot, "Bật", var, bg=t["bg_panel"], command=update_summary).pack()
                rec["var"] = var
            else:
                label = tk.Label(slot, text=_fmt(default_value) if default_set else "Chưa chọn", bg=t["bg_panel"],
                                 fg=t["fg_sec"], font=font("small"), anchor="e", justify="right", wraplength=280)
                label.pack(side="left", padx=(0, 8))
                rec["label"] = label

                def setup(rec=rec, label=label, spec=spec):
                    def got(value):
                        rec["value"] = value.to_dict() if hasattr(value, "to_dict") else value
                        rec["set"] = True
                        rec["on"].set(True)
                        label.configure(text=_fmt(rec["value"]))
                        update_summary()
                    if spec.kind == "checker":
                        cur = CheckerConfig.from_dict(rec["value"]) if rec.get("value") else None
                        open_checker_dialog(dlg, cur, got, title="Chọn checker", allow_inherit=(entity == "test"))
                    elif spec.kind == "compile":
                        cur = cc.CompileConfig.from_dict(rec["value"]) if rec.get("value") else cc.load_app_config()
                        open_compile_config_dialog(dlg, cur, got, title="Chọn compiler", allow_inherit=True)
                    else:
                        answer = _ask_group_rules(dlg, rec.get("value") or {})
                        if answer is not None:
                            got(answer)
                Btn(slot, "Đổi..." if default_set else "Chọn...", cmd=setup, style="secondary", size="sm",
                    bg=t["bg_panel"]).pack(side="left")
            rows[key] = rec
        update_summary()

    def collect() -> Optional[bulk.BulkOp]:
        changes = {}
        for key, rec in rows.items():
            if not rec["on"].get():
                continue
            spec = rec["spec"]
            if spec.kind in ("checker", "compile", "group_rules"):
                if not rec.get("set"):
                    dlg.notice.show(f"Chọn giá trị cho {spec.label}", "warning")
                    return None
                changes[key] = rec["value"]
            else:
                raw = rec["var"].get()
                if spec.kind != "bool" and str(raw).strip() == "":
                    dlg.notice.show(f"Nhập giá trị cho {spec.label}", "warning")
                    return None
                changes[key] = raw
        if not changes:
            dlg.notice.show("Chọn ít nhất một cấu hình để áp dụng", "warning")
            return None
        selected = active_targets()
        if entity != "defaults" and not selected:
            dlg.notice.show("Chưa có mục nào để áp dụng", "warning")
            return None
        from ...core.judge2.bulk import _coerce
        for key in list(changes):
            try:
                changes[key] = _coerce(entity, key, changes[key])
            except (TypeError, ValueError):
                dlg.notice.show(f"Giá trị không hợp lệ: {fields_by_key[key].label}", "error")
                return None
        labels = ", ".join(_BULK_LABELS.get(key, fields_by_key[key].label) for key in changes)
        scope = f"{len(selected)} {noun} đã chọn" if v_scope.get() == "selected" else f"Tất cả {len(selected)} {noun}"
        return bulk.BulkOp(entity=entity, targets=selected, changes=changes,
                           label=f"{labels} · {scope}", scope_text=scope if entity != "defaults" else scope_text)

    def apply():
        op = collect()
        if op is None:
            return
        preview = bulk.build_preview(session, op)
        if not preview.can_apply:
            detail = preview.running_warning or "Giá trị đã giống hiện tại hoặc không hợp lệ."
            dlg.notice.show("Không có thay đổi để áp dụng", "warning", detail=detail)
            return
        rep = bulk.apply_op(session, op, backup=backup)
        labels = ", ".join(_BULK_LABELS.get(key, fields_by_key[key].label) for key in op.changes)
        total = len(op.targets) if entity != "defaults" else 1
        if entity == "defaults":
            rep.ui_message = f"Đã cập nhật {labels} cho bài mới."
        elif not rep.ok:
            rep.ui_message = f"Chưa cập nhật {labels} cho {total} {noun}."
        elif rep.failed:
            rep.ui_message = f"Đã cập nhật {labels} cho {rep.ok}/{total} {noun}."
        else:
            rep.ui_message = f"Đã cập nhật {labels} cho {rep.ok} {noun}."
        rep.ui_detail = "\n".join(rep.failures[:4])
        dlg.close()
        if log:
            log(f"{op.label}: {rep.summary()}", "success" if not rep.failed else "warning")
            for failure in rep.failures:
                log(failure, "warning")
        if on_done:
            on_done(rep)

    build_fields()
    dlg.add_buttons(primary=("Áp dụng", apply), secondary=("Hủy", dlg.close))
    return dlg


def _ask_group_rules(parent, current: dict) -> Optional[dict]:
    from tkinter import simpledialog
    s = simpledialog.askstring("Quy tắc nhóm test",
                               "Nhập tên nhóm=sum|all, ngăn cách bởi dấu phẩy (all = phải đúng hết mới có điểm).\n"
                               "Ví dụ: 1=all,2=sum", initialvalue=",".join(f"{k}={v}" for k, v in (current or {}).items()),
                               parent=parent)
    if s is None:
        return None
    out = {}
    for part in s.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


                                                                              
                             
                                                                              
def open_change_history_dialog(parent, session, on_change: Optional[Callable] = None):
    import time as _t
    dlg = Dialog(parent, "Lịch sử thay đổi hàng loạt", subtitle="Hoàn tác chỉ thực hiện được khi chưa chấm và giá trị chưa bị sửa sau đó.",
                 width=860, height=560, scroll=False)

    def rows():
        out = []
        for e in reversed(session.change_log):
            n = len(e.get("records", []))
            out.append(dict(id=e["id"], muted=bool(e.get("undone")), cells=dict(
                time=_t.strftime("%d/%m %H:%M:%S", _t.localtime(e.get("time", 0))), label=e.get("label", ""),
                scope=e.get("scope", ""), n=str(n),
                status={"text": "Đã hoàn tác" if e.get("undone") else "Đã áp dụng", "chip": "info" if e.get("undone") else "ok"})))
        return out
    g = DataGrid(dlg.body, [dict(id="time", title="Thời gian", min=120), dict(id="label", title="Thay đổi", flex=2, min=200),
                            dict(id="scope", title="Phạm vi", flex=2, min=160), dict(id="n", title="Số giá trị", align="center", min=90),
                            dict(id="status", title="Trạng thái", kind="chip", align="center", min=110)],
                 row_h=40, header_h=40, empty=("history", "Chưa có thay đổi hàng loạt"))
    g.pack(fill="both", expand=True)
    g.set_rows(rows())

    def undo():
        sel = g.selection()
        if not sel:
            dlg.notice.show("Chọn một dòng để hoàn tác", "info")
            return
        rep = bulk.undo_entry(session, sel[0])
        g.set_rows(rows())
        if rep.failed:
            dlg.notice.show("Hoàn tác chưa đầy đủ", "warning", detail="\n".join(rep.failures[:8]))
        else:
            dlg.notice.show(f"Đã hoàn tác {rep.ok} giá trị", "success")
        if on_change:
            on_change()
    dlg.add_buttons(primary=("Đóng", dlg.close), extra=[("Hoàn tác dòng đã chọn", undo)])
    return dlg


                                                                              
                 
                                                                              
def open_runtime_env_dialog(parent, on_saved: Optional[Callable] = None):
    env = load_runtime_env(force=True)
    t = T()
    dlg = Dialog(parent, "Môi trường chấm", width=700, height=560,
                 subtitle="Trần bộ nhớ và cách thực thi sandbox. Memory limit của từng bài/test do giáo viên đặt và không được vượt trần này.")
    v_max = tk.StringVar(value=str(env.max_memory_mb))
    v_enf = tk.BooleanVar(value=env.enforce_os_limit)
    v_slack = tk.StringVar(value=str(env.os_limit_slack_mb))
    v_stack = tk.StringVar(value=str(env.stack_limit_mb))
    v_static = tk.BooleanVar(value=env.count_static_memory)
    v_out = tk.StringVar(value=str(env.max_output_mb))
    f, s = field(dlg.body, "Trần memory limit (MB)", f"Từ 4 đến {HARD_MAX_MEMORY_MB}. Test/bài đặt cao hơn sẽ bị từ chối.")
    f.pack(fill="x", pady=4)
    entry(s, v_max, width=10, mono=True).pack(anchor="w")
    Check(dlg.body, "Giới hạn bộ nhớ ở cấp hệ điều hành (RLIMIT_AS / Job Object)", v_enf, bg=t["bg_panel"]).pack(anchor="w", pady=4)
    Check(dlg.body, "Tính cả bộ nhớ tĩnh (mảng toàn cục) vào memory limit → báo MLE thay vì RE", v_static, bg=t["bg_panel"]).pack(anchor="w", pady=4)
    for label, var, hint in [("Phần dư giới hạn OS (MB)", v_slack, "Cho runtime/loader; không làm thay đổi memory limit được chấm."),
                             ("Stack tối đa (MB, 0 = mặc định hệ thống)", v_stack, ""),
                             ("Output tối đa (MB)", v_out, "Tránh chương trình in vô hạn.")]:
        f, s = field(dlg.body, label, hint)
        f.pack(fill="x", pady=4)
        entry(s, var, width=10, mono=True).pack(anchor="w")

    def save():
        try:
            new = RuntimeEnv(max_memory_mb=int(float(v_max.get())), enforce_os_limit=v_enf.get(),
                             os_limit_slack_mb=int(float(v_slack.get())), stack_limit_mb=int(float(v_stack.get())),
                             count_static_memory=v_static.get(), max_output_mb=int(float(v_out.get())))
        except ValueError:
            dlg.notice.show("Giá trị phải là số", "error")
            return
        save_runtime_env(new)
        dlg.close()
        if on_saved:
            on_saved()
    dlg.add_buttons(primary=("Lưu", save), secondary=("Hủy", dlg.close),
                    extra=[("Mặc định", lambda: (save_runtime_env(RuntimeEnv()), dlg.close(), on_saved and on_saved()))])
    return dlg
