from __future__ import annotations
import tkinter as tk
from tkinter import filedialog, messagebox
import threading, os, re, json, time
from typing import List, Optional

from ...core.models import Lang, InputSchema, SubtaskConfig, SchemaSource
from ...core.analyzer import analyze_code, get_issues
from ...core.judge    import find_compiler, get_compiler_version
from ...core.stress   import StressTester, StressResult
from ...core.license_watchdog import LicenseWatchdog
from ...core.schema   import find_constraint_problems
from ...branding import APP_NAME, APP_TITLE, APP_ABOUT
from ..theme   import theme, THEME_LABELS, blend
from ..widgets import (
    Btn, Card, Segmented, LogPanel, ProgressBar, CodeEditor, field, entry, popup_menu, text_box, font, blend, px,
    icon_char, icon_font, scrolled_frame, setup_ttk, set_app_icon, set_text_safe, truncate_for_display,
)
from ..kit import AppShell, EmptyState, chip
from ..common.templates     import _tmpl_n_array
from ..common.schema_editor import SchemaEditorPanel

def T(): return theme.t

SECTIONS = [("code", "Code", "code"), ("schema", "Input", "braces"), ("result", "Kết quả", "bug")]


class StudentApp:
    SESSION_FILE = os.path.expanduser("~/.testgenx_student.json")

    def __init__(self):
        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("1360x860")
        self.root.minsize(1100, 700)
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        set_app_icon(self.root)

        self.schema: Optional[InputSchema] = None
        self.subtask = SubtaskConfig(name="Stress test", num_tests=10)
        self._tester = StressTester()
        self._running = False
        self._counterexamples: List[StressResult] = []
        self._last_res: Optional[StressResult] = None
        self._fixed_seed = None
        self._log_history: List[tuple] = []
        self._comp_state = ("checking", None, None)
        self._log_open = False

        self._brute_lang = tk.StringVar(value="python")
        self._cand_lang = tk.StringVar(value="cpp")
        self._max_rounds_v = tk.IntVar(value=200)
        self._tl_v = tk.DoubleVar(value=2.0)
        self._status_v = tk.StringVar(value="Sẵn sàng")
        self._brute_cache = "import sys\ninput = sys.stdin.readline\n\n"
        self._cand_cache = ""

        t = T()
        self.root.configure(bg=t["bg_root"])
        setup_ttk(self.root)
        self._build()
        self._load_session()
        theme.subscribe(self._on_theme_changed)
        self._license_watchdog = LicenseWatchdog(self.root, self._license_revoked)
        self._update_comp_status()
        self._log("Sẵn sàng.", "success")

    def _build(self):
        t = T()
        self.shell = AppShell(
            self.root, "Tìm lỗi", SECTIONS, on_select=lambda k: None, home_cmd=self._switch_mode,
            settings_cmd=self._settings_menu, log_cmd=self._toggle_log)
        self.shell.pack(fill="both", expand=True)
        self._log_drawer = tk.Frame(self.shell.drawer_host, bg=t["bg_code"], height=px(220))
        self._log_drawer.pack_propagate(False)
        tk.Frame(self._log_drawer, bg=t["border"], height=1).pack(fill="x", side="top")
        self._log_panel = LogPanel(self._log_drawer)
        self._log_panel.pack(fill="both", expand=True)
        for msg, level in self._log_history[-300:]:
            self._log_panel.log(msg, level)
        self._run_btns = []
        self._page_code()
        self._page_result()
        self._page_schema()
        self._build_status()
        self.shell.select("code")
        self.root.bind("<Control-s>", lambda e: self._save_session_notify())
        self.root.bind("<F5>", lambda e: self._toggle_stress())

    def _settings_menu(self, anchor):
        themes = [(THEME_LABELS.get(n, n), lambda n=n: self._apply_theme(n), n == theme.name)
                  for n in theme.available()]
        popup_menu(anchor, [
            ("Mở lời giải đúng từ file...", lambda: self._open_into(self._brute_ed)),
            ("Mở bài cần kiểm tra từ file...", lambda: self._open_into(self._cand_ed)),
            ("Lưu công việc", self._save_session_notify),
            ("Bỏ freopen trong cả hai code", self._comment_freopen_both),
            ("Compiler Settings...", self._compiler_settings_dialog),
            None,
            ("Giao diện màu", themes),
            ("Giới thiệu " + APP_NAME, lambda: messagebox.showinfo(APP_TITLE, APP_ABOUT, parent=self.root)),
            None,
            ("Màn hình chính", self._switch_mode),
            ("Thoát", self._on_close),
        ])

    def _compiler_settings_dialog(self):
        from ..common.compiler_settings_dialog import show_compiler_settings
        show_compiler_settings(self.root, log=self._log)

    def _build_status(self):
        sp = self.shell.sp
        ft = self.shell.side_footer
        self._comp_icon = tk.Label(ft, text="", bg=sp["bg"], font=icon_font(16))
        self._comp_icon.pack(side="left")
        self._comp_lbl = tk.Label(ft, text="", bg=sp["bg"], fg=sp["dim"], font=font("small"))
        self._comp_lbl.pack(side="left", padx=(8, 0))
        self._render_comp_status()

    def _toggle_log(self):
        self._log_open = self.shell.toggle_drawer(self._log_drawer)

    def _make_run_btn(self, act):
        b = Btn(act, "Dừng" if self._running else "Bắt đầu", cmd=self._toggle_stress,
                style="danger" if self._running else "primary", size="lg",
                icon="player-stop" if self._running else "player-play", tooltip="F5")
        b.pack(side="right")
        self._run_btns.append(b)
        return b

    def _sync_run_btns(self):
        for b in self._run_btns:
            try:
                b.set_text("Dừng" if self._running else "Bắt đầu")
                b.set_icon("player-stop" if self._running else "player-play")
                b.set_style("danger" if self._running else "primary")
            except tk.TclError:
                pass

    def _page_code(self):
        t = T()
        c, act = self.shell.add_page("code", "Code")
        self._make_run_btn(act)
        Btn(act, "Phân tích Input", cmd=self._analyze, style="primary", size="lg", icon="wand",
            tooltip="Ctrl+Enter").pack(side="right", padx=(0, 8))
        row = tk.Frame(c, bg=t["bg_root"])
        row.pack(fill="x", pady=(0, 12))
        f, s_ = field(row, "Số lần thử", bg="bg_root")
        f.pack(side="left", padx=(0, 20))
        entry(s_, self._max_rounds_v, width=7, mono=True).pack(anchor="w")
        f, s_ = field(row, "Time limit (s)", bg="bg_root")
        f.pack(side="left")
        entry(s_, self._tl_v, width=6, mono=True).pack(anchor="w")
        self._update_input_chip()

        self._freopen_bar = tk.Frame(c, bg=blend(t["bg_root"], t["fg_warning"], 0.16))
        fbg = self._freopen_bar.cget("bg")
        tk.Label(self._freopen_bar, text=icon_char("alert-triangle"), font=icon_font(18), fg=t["fg_warning"], bg=fbg).pack(side="left", padx=(16, 8), pady=8)
        tk.Label(self._freopen_bar, text="Code dùng freopen", bg=fbg, fg=t["fg_bright"], font=font("body_b")).pack(side="left")
        Btn(self._freopen_bar, "Bỏ freopen", cmd=self._comment_freopen_both, style="secondary", size="sm", bg=fbg).pack(side="right", padx=12, pady=6)

        self._editors_host = tk.Frame(c, bg=t["bg_root"])
        self._editors_host.pack(fill="both", expand=True)
        top = self._editors_host
        top.columnconfigure(0, weight=1, uniform="ed")
        top.columnconfigure(1, weight=1, uniform="ed")
        top.rowconfigure(0, weight=1)
        self._brute_ed = self._editor_card(top, 0, "Lời giải đúng", "Chạy chậm cũng được", self._brute_lang, "Dán lời giải đúng...")
        self._cand_ed = self._editor_card(top, 1, "Bài cần kiểm tra", "Bài của bạn", self._cand_lang, "Dán bài của bạn...")
        self._brute_ed.set(self._brute_cache)
        if self._cand_cache:
            self._cand_ed.set(self._cand_cache)
        self._brute_ed.text.bind("<Control-Return>", lambda e: (self._analyze(), "break")[1])
        self._cand_ed.text.bind("<Control-Return>", lambda e: (self._toggle_stress(), "break")[1])

    def _page_result(self):
        t = T()
        c, act = self.shell.add_page("result", "Kết quả")
        self._make_run_btn(act)
        hero = Card(c, pad=0)
        hero.pack(fill="x", pady=(0, 14))
        hb = tk.Frame(hero.body, bg=t["bg_panel"])
        hb.pack(fill="x", padx=px(24), pady=px(18))
        self._hero_lbl = tk.Label(hb, text=self._status_v.get(), bg=t["bg_panel"], fg=t["fg_bright"],
                                  font=font("heading"), anchor="w")
        self._hero_lbl.pack(anchor="w")
        self._run_prog = ProgressBar(hb, bg=t["bg_panel"])
        self._run_prog.pack(fill="x", pady=(10, 0))
        self._result_host = tk.Frame(c, bg=t["bg_root"])
        self._result_host.pack(fill="both", expand=True)
        if self._running:
            self._show_live()
        elif self._last_res is not None:
            self._show_result(self._last_res)
        else:
            self._show_no_result()

    def _editor_card(self, parent, col, title, hint, lang_var, placeholder):
        t = T()
        card = Card(parent, pad=0)
        card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 7, 7 if col == 0 else 0))
        b = card.body
        bar = tk.Frame(b, bg=t["bg_panel"])
        bar.pack(fill="x", padx=px(18), pady=(px(14), px(10)))
        tl = tk.Frame(bar, bg=t["bg_panel"])
        tl.pack(side="left")
        tk.Label(tl, text=title, bg=t["bg_panel"], fg=t["fg_bright"], font=font("heading")).pack(anchor="w")
        if hint:
            tk.Label(tl, text=hint, bg=t["bg_panel"], fg=t["fg_muted"], font=font("small")).pack(anchor="w")
        ed = CodeEditor(b, lang=lang_var.get(), on_change=self._on_code_change, placeholder=placeholder)
        ed.text.configure(height=16)
        Btn(bar, icon="folder-open", cmd=lambda: self._open_into(ed), style="quiet", size="sm", tooltip="Mở file").pack(side="right")
        Btn(bar, icon="clipboard", cmd=lambda: self._paste_into(ed), style="quiet", size="sm", tooltip="Dán").pack(side="right", padx=2)
        Segmented(bar, [("cpp", "C++"), ("python", "Python")], lang_var, size="sm", bg=t["bg_panel"],
                  command=lambda: self._on_lang_change(ed, lang_var)).pack(side="right", padx=10)
        ed.pack(fill="both", expand=True, padx=px(18), pady=(0, px(18)))
        return ed

    def _on_lang_change(self, ed, var):
        try:
            ed.set_lang(var.get())
        except Exception:
            pass

    def _on_code_change(self):
        self._update_badges()
        try:
            found = self._active_freopen(self._brute_ed.get()) or self._active_freopen(self._cand_ed.get())
        except AttributeError:
            return
        try:
            if found and not self._freopen_bar.winfo_ismapped():
                self._freopen_bar.pack(fill="x", pady=(0, 12), before=self._editors_host)
            elif not found and self._freopen_bar.winfo_ismapped():
                self._freopen_bar.pack_forget()
        except tk.TclError:
            pass

    @staticmethod
    def _active_freopen(code: str) -> bool:
        return any(re.search(r'\b(freopen|fopen)\s*\(', ln.split("//", 1)[0]) for ln in code.splitlines())

    def _update_badges(self):

        try:
            brute = self._brute_ed.get().strip()
            cand = self._cand_ed.get().strip()
            has_brute = bool(brute) and brute != "import sys\ninput = sys.stdin.readline"
            self.shell.mark_done("code", has_brute and bool(cand))
            self.shell.mark_done("schema", bool(self.schema and self.schema.root.children))
            self.shell.mark_done("result", self._last_res is not None and not self._running)
        except (tk.TclError, AttributeError):
            pass

    def _update_input_chip(self):
        self._update_badges()

    def _page_schema(self):
        t = T()
        c, act = self.shell.add_page("schema", "Input")
        Btn(act, "Phân tích lại", cmd=self._analyze, style="secondary", size="lg", icon="wand").pack(side="right")
        self._schema_host = tk.Frame(c, bg=t["bg_root"])
        self._schema_host.pack(fill="both", expand=True)
        self._schema_panel = None
        self._show_schema_empty()

    def _show_schema_empty(self):
        t = T()
        for w in self._schema_host.winfo_children():
            w.destroy()
        self._schema_panel = None
        box = tk.Frame(self._schema_host, bg=t["bg_root"])
        box.place(relx=0.5, rely=0.42, anchor="center")
        EmptyState(box, "braces", "Chưa có Input", "Phân tích từ lời giải đúng hoặc tự chọn.",
                   action=("Phân tích từ lời giải", self._analyze), action_icon="wand", bg=t["bg_root"]).pack()
        Btn(box, "Tự chọn Input", cmd=self._manual_schema, style="quiet", bg=t["bg_root"]).pack(pady=(8, 0))

    def _manual_schema(self):
        self.schema = InputSchema(source=SchemaSource.MANUAL)
        self._show_schema()

    def _show_schema(self):
        for w in self._schema_host.winfo_children():
            w.destroy()
        self._schema_panel = SchemaEditorPanel(
            self._schema_host, self.schema,
            on_change=lambda s: (setattr(self, 'schema', s), self._update_input_chip()), bg=T()["bg_root"])
        self._schema_panel.pack(fill="both", expand=True)
        self._update_input_chip()

    def _analyze(self, then_run: bool = False):
        if self._running:
            self.shell.notice.show("Đang chạy", "warning")
            return
        code = self._brute_ed.get().strip()
        if not code or code == "import sys\ninput = sys.stdin.readline":
            self.shell.select("code")
            self.shell.notice.show("Chưa có lời giải đúng", "error", detail="Dán code vào ô bên trái.")
            return
        lang = Lang(self._brute_lang.get())
        self._set_status("running", "Đang phân tích Input...")
        self._log("Đang phân tích Input từ lời giải đúng...", "accent")

        def run():
            schema = analyze_code(code, lang)
            issues = get_issues(code, lang)
            self._safe_after(lambda: self._show_analysis(schema, issues, then_run))
        threading.Thread(target=run, daemon=True).start()

    def _show_analysis(self, schema: InputSchema, issues: list, then_run: bool = False):
        self.schema = schema
        self._show_schema()
        if not then_run and self.shell.current == "code":
            self.shell.select("schema")
        pct = int(schema.confidence * 100)
        self._log(f"Phân tích xong: {len(schema.root.children)} mục, chắc chắn {pct}%",
                  "success" if pct >= 70 else "warning")
        has_fr = self._active_freopen(self._brute_ed.get())
        msgs = []
        for iss in issues:
            m = iss.get('msg', '')
            if not m:
                continue
            if "freopen" in m.lower():
                if not has_fr:
                    continue
                m = "Code dùng freopen"
            msgs.append(m)
            self._log(f"  Lưu ý: {m}", "warning")
        self._set_status("ok", f"Input: {len(schema.root.children)} mục")
        if then_run and schema.root.children:
            self._toggle_stress()
            return
        if msgs:
            self.shell.notice.show("Lưu ý về code", "warning", detail=" • ".join(msgs[:3]))
        elif pct < 70:
            self.shell.notice.show("Nhận dạng chưa chắc chắn", "warning", detail="Kiểm tra lại Input.")
        elif self.shell.current == "result":
            pass


    def _show_no_result(self):
        t = T()
        for w in self._result_host.winfo_children():
            w.destroy()
        box = tk.Frame(self._result_host, bg=t["bg_root"])
        box.place(relx=0.5, rely=0.4, anchor="center")
        EmptyState(box, "bug", "Chưa có kết quả", "Nhập code rồi bấm Bắt đầu (F5).", bg=t["bg_root"]).pack()

    def _show_live(self):

        self._live_diff_key = None
        t = T()
        for w in self._result_host.winfo_children():
            w.destroy()
        _, sf = scrolled_frame(self._result_host, "bg_root")
        card = Card(sf, pad=18)
        card.pack(fill="x")
        b = card.body
        self._live_round_lbl = tk.Label(b, text="Đang khởi động...", bg=t["bg_panel"], fg=t["fg_bright"],
                                        font=font("heading"), anchor="w")
        self._live_round_lbl.pack(anchor="w")
        tk.Label(b, text="Input hiện tại", bg=t["bg_panel"], fg=t["fg_sec"],
                 font=font("small_b")).pack(anchor="w", pady=(12, 4))
        fr, self._live_inp = text_box(b, height=5)
        fr.pack(fill="x")
        set_text_safe(self._live_inp, "(chưa có test nào chạy)")
        tk.Label(b, text="So sánh Output", bg=t["bg_panel"], fg=t["fg_sec"],
                 font=font("small_b")).pack(anchor="w", pady=(14, 4))
        self._live_diff_host = tk.Frame(b, bg=t["bg_panel"])
        self._live_diff_host.pack(fill="x")
        tk.Label(self._live_diff_host, text="Đang chờ kết quả lần thử đầu tiên...", bg=t["bg_panel"],
                 fg=t["fg_muted"], font=font("body")).pack(anchor="w", pady=6)

    def _update_live(self, i: int, inp: str, brute_out: str, cand_out: str):
        if not self._running:
            return
        try:
            self._live_round_lbl.configure(text=f"Đang thử lần {i}")
            set_text_safe(self._live_inp, inp)

            key = (len(brute_out), len(cand_out), brute_out[:2000], cand_out[:2000])
            if key == getattr(self, "_live_diff_key", None):
                return
            self._live_diff_key = key
            for w in self._live_diff_host.winfo_children():
                w.destroy()
            self._make_diff_view(self._live_diff_host, brute_out, cand_out)
        except Exception:
            pass

    def _make_diff_view(self, parent, brute_out: str, cand_out: str):

        t = T()
        pbg = parent.cget("bg")
        brute_lines = brute_out.splitlines()
        cand_lines = cand_out.splitlines()
        max_len = max(len(brute_lines), len(cand_lines), 1)


        same_count = sum(1 for bl, cl in zip(brute_lines, cand_lines)
                         if bl == cl or bl.strip() == cl.strip())
        diff_count = max_len - same_count

        badge_row = tk.Frame(parent, bg=pbg)
        badge_row.pack(anchor="w", pady=(0, 8))
        ok_c, bad_c = t["fg_success"], t["fg_error"]
        tk.Label(badge_row, text=f"{same_count} dòng giống nhau", bg=blend(pbg, ok_c, 0.15), fg=ok_c,
                 font=font("small_b"), padx=10, pady=3).pack(side="left")
        tk.Label(badge_row, text=f"{diff_count} dòng khác nhau", bg=blend(pbg, bad_c if diff_count else ok_c, 0.15),
                 fg=bad_c if diff_count else ok_c, font=font("small_b"), padx=10, pady=3).pack(side="left", padx=(8, 0))

        body = tk.Frame(parent, bg=t["bg_code"], highlightthickness=1, highlightbackground=t["border"])
        body.pack(fill="x")
        MAX_SHOW = 40
        red_bg = blend(t["bg_code"], bad_c, 0.14)
        green_bg = blend(t["bg_code"], ok_c, 0.14)
        for i in range(min(max_len, MAX_SHOW)):
            bl = brute_lines[i] if i < len(brute_lines) else ""
            cl = cand_lines[i] if i < len(cand_lines) else ""
            bl_disp, bl_cut = truncate_for_display(bl, 4000)
            cl_disp, cl_cut = truncate_for_display(cl, 4000)
            if bl.strip() != cl.strip():
                row = tk.Frame(body, bg=t["bg_code"])
                row.pack(fill="x", pady=(8 if i > 0 else 4, 0), padx=6)
                tk.Label(row, text=f"Dòng {i + 1} - bài của bạn", bg=red_bg, fg=bad_c, font=font("small_b"),
                         anchor="w", padx=10, pady=3).pack(fill="x")
                tk.Label(row, text=cl_disp if cl != "" else "(trống / thiếu dòng)", bg=red_bg, fg=bad_c,
                         font=font("mono"), anchor="w", justify="left", wraplength=760, padx=10, pady=4).pack(fill="x")
                tk.Label(row, text=f"Dòng {i + 1} - đáp án đúng", bg=green_bg, fg=ok_c, font=font("small_b"),
                         anchor="w", padx=10, pady=3).pack(fill="x")
                tk.Label(row, text=bl_disp if bl != "" else "(trống / thiếu dòng)", bg=green_bg, fg=ok_c,
                         font=font("mono"), anchor="w", justify="left", wraplength=760, padx=10, pady=4).pack(fill="x")
                if bl_cut or cl_cut:
                    tk.Label(row, text="Dòng quá dài nên chỉ hiện một phần. Việc so sánh vẫn dùng đầy đủ dữ liệu.",
                             bg=t["bg_code"], fg=t["fg_muted"], font=font("small"), anchor="w").pack(fill="x")
            else:
                tk.Label(body, text=bl_disp, bg=t["bg_code"], fg=t["fg_sec"], font=font("mono"), anchor="w",
                         justify="left", wraplength=780, padx=12, pady=1).pack(fill="x")
        if max_len > MAX_SHOW:
            tk.Label(body, text=f"... còn {max_len - MAX_SHOW} dòng nữa (đã ẩn bớt)", bg=t["bg_code"],
                     fg=t["fg_muted"], font=font("small"), anchor="w", padx=12, pady=6).pack(fill="x")

    def _banner_card(self, parent, level, title, detail=""):
        t = T()
        color = {"ok": t["fg_success"], "bad": t["fg_error"], "warn": t["fg_warning"]}[level]
        ic = {"ok": "circle-check", "bad": "alert-circle", "warn": "alert-triangle"}[level]
        bg = blend(t["bg_panel"], color, 0.12)
        f = tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground=blend(bg, color, 0.45))
        f.pack(fill="x")
        tk.Label(f, text=icon_char(ic), font=icon_font(34), fg=color, bg=bg).pack(side="left", padx=(px(22), px(8)), pady=px(16))
        inner = tk.Frame(f, bg=bg)
        inner.pack(side="left", fill="x", expand=True, padx=(px(8), px(20)), pady=px(16))
        tk.Label(inner, text=title, bg=bg, fg=t["fg_bright"], font=font("heading"), anchor="w",
                 justify="left").pack(anchor="w")
        if detail:
            dl = tk.Label(inner, text=detail, bg=bg, fg=t["fg_main"], font=font("body"), anchor="w", justify="left")
            dl.pack(anchor="w", fill="x", pady=(4, 0))
            inner.bind("<Configure>", lambda e, dl=dl: dl.configure(wraplength=max(200, e.width)))
        return f, inner, bg

    def _show_result(self, res: StressResult):
        t = T()
        for w in self._result_host.winfo_children():
            w.destroy()
        _, sf = scrolled_frame(self._result_host, "bg_root")

        if res.stopped_reason == "compile_error":
            self._banner_card(sf, "bad", "Lỗi biên dịch",
                              "")
            fr, box = text_box(sf, height=12, wrap="word", fg="fg_error")
            fr.pack(fill="x", pady=(12, 0))
            set_text_safe(box, res.error)
            return

        if res.stopped_reason == "gen_error":
            _f, inner, bg = self._banner_card(sf, "warn", "Không sinh được test đúng giới hạn", res.error)
            Btn(inner, "Sửa Input", cmd=lambda: self.shell.select("schema"), style="secondary",
                bg=bg).pack(anchor="w", pady=(12, 0))
            return

        if res.ok:
            self._banner_card(sf, "ok", f"Không tìm thấy lỗi sau {res.round} lần thử",
                              "Hai bài cho kết quả giống nhau trên mọi test. Tăng số lần thử để kiểm tra kỹ hơn.")
            if res.last_input or res.last_expected_out or res.last_actual_out:
                card = Card(sf, pad=18)
                card.pack(fill="x", pady=(12, 0))
                b = card.body
                tk.Label(b, text=f"Test cuối (lần {res.round})", bg=t["bg_panel"], fg=t["fg_bright"],
                         font=font("subheading")).pack(anchor="w", pady=(0, 8))
                fr, box = text_box(b, height=4)
                fr.pack(fill="x")
                set_text_safe(box, res.last_input)
                tk.Label(b, text="So sánh Output", bg=t["bg_panel"], fg=t["fg_sec"],
                         font=font("small_b")).pack(anchor="w", pady=(14, 6))
                holder = tk.Frame(b, bg=t["bg_panel"])
                holder.pack(fill="x")
                self._make_diff_view(holder, res.last_expected_out, res.last_actual_out)
            return

        f, inner, bg = self._banner_card(
            sf, "bad", f"Có test cho kết quả khác nhau (lần thử {res.round})",
            "")
        inp = res.failing_test.input_data if res.failing_test else ""
        acts = tk.Frame(inner, bg=bg)
        acts.pack(anchor="w", pady=(12, 0))
        Btn(acts, "Lưu test", cmd=lambda: self._save_failing_test(res), style="primary", bg=bg).pack(side="left")
        Btn(acts, "Copy Input", cmd=lambda: self._copy_to_clipboard(inp, "dữ liệu vào"),
            style="secondary", bg=bg).pack(side="left", padx=(8, 0))
        if res.seed is not None:
            Btn(acts, "Chạy lại test này", cmd=lambda s=res.seed: self._rerun_with_seed(s), style="secondary",
                bg=bg, tooltip="Tạo lại chính xác test vừa tìm thấy - dùng sau khi bạn sửa code để kiểm tra đã hết lỗi chưa"
                ).pack(side="left", padx=(8, 0))

        card = Card(sf, pad=18)
        card.pack(fill="x", pady=(12, 0))
        b = card.body
        tk.Label(b, text="Input", bg=t["bg_panel"], fg=t["fg_bright"],
                 font=font("subheading")).pack(anchor="w", pady=(0, 6))
        fr, box = text_box(b, height=5)
        fr.pack(fill="x")
        set_text_safe(box, inp)
        hdr = tk.Frame(b, bg=t["bg_panel"])
        hdr.pack(fill="x", pady=(16, 6))
        tk.Label(hdr, text="So sánh Output", bg=t["bg_panel"], fg=t["fg_bright"],
                 font=font("subheading")).pack(side="left")
        Btn(hdr, "Copy Output của bạn", cmd=lambda: self._copy_to_clipboard(res.actual_out, "kết quả của bài bạn"),
            style="quiet", size="sm").pack(side="right")
        Btn(hdr, "Copy Output đúng", cmd=lambda: self._copy_to_clipboard(res.expected_out, "đáp án đúng"),
            style="quiet", size="sm").pack(side="right")
        holder = tk.Frame(b, bg=t["bg_panel"])
        holder.pack(fill="x")
        self._make_diff_view(holder, res.expected_out, res.actual_out)

    def _copy_to_clipboard(self, text: str, label: str = "nội dung"):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.shell.select("result") if self.shell.current != "result" else None
        self.shell.notice.show(f"Đã copy {label}", "success", timeout=2500)
        self._log(f"Đã sao chép {label} vào clipboard.", "info")

    def _rerun_with_seed(self, seed: int):
        if self._running:
            self.shell.notice.show("Đang chạy", "warning", detail="Hãy bấm \"Dừng lại\" trước.")
            return
        self._fixed_seed = seed
        self._log(f"Chạy lại đúng test đã tìm thấy (mã {seed})...", "accent")
        self._toggle_stress()

    def _save_failing_test(self, res: StressResult):
        path = filedialog.asksaveasfilename(title="Lưu test làm bài bị sai", defaultextension=".txt",
                                            initialfile="test_bi_sai.txt")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("=== INPUT ===\n")
                f.write(res.failing_test.input_data if res.failing_test else "")
                f.write("\n=== EXPECTED (brute) ===\n")
                f.write(res.expected_out)
                f.write("\n=== ACTUAL (candidate) ===\n")
                f.write(res.actual_out)
            self._log(f"Đã lưu test vào {path}", "success")
            self.shell.notice.show("Đã lưu test", "success", detail=path, timeout=6000)
        except Exception as e:
            self.shell.notice.show("Chưa lưu được test", "error", detail=f"{e}\nHãy chọn một thư mục khác rồi thử lại.")

    def _set_status(self, state: str, msg: str):
        self._status_v.set(msg)
        try:
            self._hero_lbl.configure(text=msg)
        except (AttributeError, tk.TclError):
            pass

    def _log(self, msg: str, level: str = "info"):
        self._log_history.append((msg, level))
        try:
            self._log_panel.log(msg, level)
        except Exception:
            pass

    def _safe_after(self, fn):
        try:
            if not self.root.winfo_exists():
                return
            self.root.after(0, fn)
        except Exception:
            pass


    def _open_into(self, editor: CodeEditor):
        if self._running:
            self.shell.notice.show("Đang tìm lỗi", "warning", detail="Hãy bấm \"Dừng lại\" trước khi đổi code.")
            return
        path = filedialog.askopenfilename(title="Chọn file code",
                                          filetypes=[("Mã nguồn", "*.cpp *.py *.txt"), ("Tất cả các file", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                editor.set(f.read())
            var = self._brute_lang if editor is self._brute_ed else self._cand_lang
            if path.endswith(".py"):
                var.set("python")
            elif path.endswith((".cpp", ".cc")):
                var.set("cpp")
            editor.set_lang(var.get())
            self._on_code_change()
            self.shell.select("code")
        except Exception as e:
            self.shell.select("code")
            self.shell.notice.show("Không mở được file", "error", detail=str(e))

    def _paste_into(self, editor: CodeEditor):
        try:
            editor.set(self.root.clipboard_get())
            self._on_code_change()
        except tk.TclError:
            self.shell.notice.show("Clipboard đang trống", "warning", detail="Hãy sao chép code trước (Ctrl+C), rồi bấm lại.")

    def _toggle_stress(self):
        if self._running:
            self._tester.stop()
            self._running = False
            self._sync_run_btns()
            self._set_status("idle", "Đã dừng")
            return

        if not self.schema or not self.schema.root.children:
            self._analyze(then_run=True)
            return

        problems = find_constraint_problems(self.schema)
        if problems:
            for p in problems:
                self._log(p["msg"], "error")
            self.shell.select("schema")
            more = f" (và {len(problems) - 3} lỗi khác)" if len(problems) > 3 else ""
            self.shell.notice.show("Giới hạn Input chưa hợp lệ", "error",
                                   detail=" • ".join(p["msg"] for p in problems[:3]) + more)
            return

        brute_code = self._brute_ed.get().strip()
        cand_code = self._cand_ed.get().strip()
        if not brute_code or not cand_code:
            self.shell.select("code")
            missing = "lời giải đúng" if not brute_code else "bài cần kiểm tra"
            self.shell.notice.show("Thiếu code", "error", detail=f"Chưa có {missing}.")
            return

        brute_lang = Lang(self._brute_lang.get())
        cand_lang = Lang(self._cand_lang.get())
        try:
            max_rounds = max(1, int(self._max_rounds_v.get()))
            tl = max(0.1, float(self._tl_v.get()))
        except Exception:
            max_rounds, tl = 200, 2.0
            self._max_rounds_v.set(200)
            self._tl_v.set(2.0)

        seed = self._fixed_seed
        self._fixed_seed = None
        self.shell.select("result")
        self.shell.notice.clear()
        self._running = True
        self._last_res = None
        self._update_badges()
        self._sync_run_btns()
        self._run_prog.reset()
        self._set_status("running", "Đang khởi động...")
        self._log(f"Bắt đầu tìm lỗi - thử tối đa {max_rounds} lần, mỗi lần tối đa {tl} giây"
                  + (f", chạy lại test mã {seed}" if seed else "") + "...", "accent")
        self._show_live()

        def _alive() -> bool:
            try: return bool(self.root.winfo_exists())
            except Exception: return False

        last_update_std = [0]

        def progress_cb(i, total):
            now = time.time()
            if i == total or now - last_update_std[0] > 0.05:
                last_update_std[0] = now
                if _alive(): self._safe_after(lambda: self._on_progress(i, total))

        last_live = [0]

        def live_cb(i, inp, brute_out, cand_out):


            now = time.time()
            if i == max_rounds or now - last_live[0] > 0.15:
                last_live[0] = now
                if _alive(): self._safe_after(lambda: self._update_live(i, inp, brute_out, cand_out))

        def run():
            try:
                res = self._tester.run(
                    self.schema, self.subtask,
                    cand_code, cand_lang, brute_code, brute_lang,
                    max_rounds=max_rounds, time_limit=tl,
                    progress_cb=progress_cb,
                    live_cb=live_cb,
                    start_seed=seed,
                )
            except MemoryError:
                res = StressResult(stopped_reason="compile_error", ok=False,
                                   error="Hết bộ nhớ khi sinh hoặc chạy test. Hãy giảm giới hạn Input.")
            except Exception as e:
                res = StressResult(stopped_reason="compile_error", ok=False, error=f"Lỗi khi tìm lỗi: {e}")
            if _alive(): self._safe_after(lambda: self._on_stress_done(res))
        threading.Thread(target=run, daemon=True).start()

    def _on_progress(self, i, total):
        if not self._running:
            return
        self._run_prog.set(i, total, "lần thử")
        self._set_status("running", f"Đang thử lần {i} / {total}")

    def _on_stress_done(self, res: StressResult):
        self._running = False
        self._last_res = res
        self._sync_run_btns()
        self._show_result(res)
        if res.stopped_reason == "compile_error":
            self._log(f"Lỗi biên dịch: {res.error[:200]}", "error")
            self._set_status("error", "Lỗi biên dịch")
        elif res.stopped_reason == "gen_error":
            self._log(res.error, "error")
            self._set_status("error", "Giới hạn Input chưa hợp lệ")
        elif res.stopped_reason == "found_bug":
            self._counterexamples.append(res)
            self._update_badges()
            self._log(f"Tìm thấy test làm hai bài khác nhau ở lần thử thứ {res.round}", "error")
            self._set_status("error", f"Tìm thấy lỗi ở lần thử thứ {res.round}")
        elif res.stopped_reason == "max_rounds":
            self._update_badges()
            self._log(f"Đã thử {res.round} lần, không tìm thấy lỗi.", "success")
            self._set_status("ok", f"Đã thử {res.round} lần - không thấy lỗi")
        else:
            self._log("Đã dừng tìm lỗi.", "info")
            self._set_status("idle", "Đã dừng")

    def _update_comp_status(self):
        self._comp_state = ("checking", None, None)
        self._render_comp_status()

        def run():
            comp = find_compiler()
            ver = get_compiler_version(comp) if comp else None
            self._safe_after(lambda: self._set_comp_status(comp, ver))
        threading.Thread(target=run, daemon=True).start()

    def _set_comp_status(self, comp, ver):
        self._comp_state = ("ok" if comp else "missing", comp, ver)
        self._render_comp_status()


    def _comment_freopen(self, editor: CodeEditor):
        code = editor.get()
        changed = [0]
        for pat in [r'(\s*)(freopen\s*\([^;]+;)', r'(\s*)(fopen\s*\([^;]+;)']:
            def do_c(m, c=changed):
                indent, stmt = m.group(1), m.group(2)
                if stmt.strip().startswith('//'):
                    return m.group(0)
                c[0] += 1
                return indent + '// ' + stmt
            code = re.sub(pat, do_c, code)
        if changed[0]:
            editor.set(code)
            self._log(f"Đã chuyển {changed[0]} dòng freopen sang nhập/xuất chuẩn", "success")
        return changed[0]

    def _comment_freopen_both(self):
        n = self._comment_freopen(self._brute_ed) + self._comment_freopen(self._cand_ed)
        self._on_code_change()
        self.shell.select("code")
        if n:
            self.shell.notice.show("Đã chuyển sang nhập/xuất chuẩn", "success",
                                  detail=f"{n} dòng freopen đã được tắt (chỉ tắt trong Testora, file gốc không đổi).", timeout=6000)
        else:
            self.shell.notice.show("Không thấy dòng freopen nào", "info", timeout=4000)


    def _render_comp_status(self):
        sp = self.shell.sp if hasattr(self, "shell") else {"dim": "#9aa"}
        state, comp, ver = self._comp_state
        m = re.search(r"\d+\.\d+(?:\.\d+)?", str(ver or ""))
        compiler_name = os.path.splitext(os.path.basename(comp or "compiler"))[0]
        try:
            if state == "checking":
                self._comp_icon.configure(text=icon_char("refresh"), fg=sp["dim"])
                self._comp_lbl.configure(text="Kiểm tra compiler...", fg=sp["dim"])
            elif state == "ok":
                ok_c = sp.get("ok", "#86efac")
                self._comp_icon.configure(text=icon_char("circle-check"), fg=ok_c)
                self._comp_lbl.configure(text=(compiler_name + " " + m.group(0)) if m else compiler_name, fg=ok_c)
            else:
                self._comp_icon.configure(text=icon_char("alert-triangle"), fg="#fde047")
                self._comp_lbl.configure(text="Chưa có compiler", fg="#fde047")
        except (tk.TclError, AttributeError):
            pass

    def _apply_theme(self, name):
        if name != theme.name:
            theme.set(name)

    def _on_theme_changed(self, name: str, old_palette: dict = None):
        try:
            if not self.root.winfo_exists():
                return
            self._brute_cache = self._brute_ed.get() if hasattr(self, "_brute_ed") else self._brute_cache
            self._cand_cache = self._cand_ed.get() if hasattr(self, "_cand_ed") else self._cand_cache
            cur = self.shell.current
            for child in self.root.winfo_children():
                if not isinstance(child, tk.Toplevel):
                    child.destroy()
            setup_ttk(self.root)
            self.root.configure(bg=T()["bg_root"])
            self._build()
            if self.schema and self.schema.root.children:
                self._show_schema()
            self._render_comp_status()
            self._on_code_change()
            if cur:
                self.shell.select(cur)
        except tk.TclError:
            pass

    def _save_session_notify(self):
        self._save_session()
        self.shell.notice.show("Đã lưu công việc", "success", detail="Lần sau mở Testora, bạn sẽ thấy lại phần đang làm.", timeout=3500)

    def _save_session(self):
        data = {
            "brute": self._brute_ed.get(), "cand": self._cand_ed.get(),
            "brute_lang": self._brute_lang.get(), "cand_lang": self._cand_lang.get(),
            "max_rounds": self._max_rounds_v.get(), "time_limit": self._tl_v.get(),
            "schema": self.schema.to_dict() if self.schema else None,
        }
        try:
            with open(self.SESSION_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self._log("Đã lưu công việc", "success")
        except Exception as e:
            self._log(f"Chưa lưu được công việc: {e}", "error")

    def _load_session(self):
        if not os.path.exists(self.SESSION_FILE):
            return
        try:
            with open(self.SESSION_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            if d.get("brute", "").strip():
                self._brute_ed.set(d["brute"])
            if d.get("cand", "").strip():
                self._cand_ed.set(d["cand"])
            self._brute_lang.set(d.get("brute_lang", "python"))
            self._cand_lang.set(d.get("cand_lang", "cpp"))
            self._brute_ed.set_lang(self._brute_lang.get())
            self._cand_ed.set_lang(self._cand_lang.get())
            self._max_rounds_v.set(d.get("max_rounds", 200))
            self._tl_v.set(d.get("time_limit", 2.0))
            if d.get("schema"):
                try:
                    self.schema = InputSchema.from_dict(d["schema"])
                    self._show_schema()
                except Exception:
                    pass
            self._on_code_change()
            self._log("Đã khôi phục công việc lần trước", "info")
        except Exception:
            pass

    def run(self):
        self.root.update_idletasks()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() - w) // 2
        y = (self.root.winfo_screenheight() - h) // 2
        self.root.geometry(f"+{x}+{y}")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.mainloop()

    def _teardown(self):
        try: self._tester.stop()
        except Exception: pass
        try: self._tester.cleanup()
        except Exception: pass
        try: self._save_session()
        except Exception: pass

    def _license_revoked(self, reason: str):
        messagebox.showwarning("License không còn hiệu lực",
                               "License đã bị suspend hoặc thu hồi. Testora sẽ đóng.\n\n" + reason,
                               parent=self.root)
        self._teardown()
        theme.unsubscribe(self._on_theme_changed)
        self.root.after(20, self.root.destroy)
        self.root.quit()

    def _on_close(self):
        if self._running:
            if not messagebox.askyesno("Thoát Testora", "Testora đang tìm lỗi. Bạn vẫn muốn thoát?", parent=self.root):
                return
        self._teardown()
        theme.unsubscribe(self._on_theme_changed)
        self.root.after(20, self.root.destroy)
        self.root.quit()

    def _switch_mode(self):
        if self._running:
            if not messagebox.askyesno("Về màn hình chính", "Testora đang tìm lỗi. Bạn vẫn muốn quay về?", parent=self.root):
                return
        self._teardown()
        theme.unsubscribe(self._on_theme_changed)
        self.switch_mode = True
        self.root.after(20, self.root.destroy)
        self.root.quit()
