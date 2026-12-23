from __future__ import annotations
import tkinter as tk
from tkinter import filedialog, messagebox
import threading, os, json, re, time
from typing import List, Optional

from ...core.models import (
    Problem, SubtaskConfig, TestCase, JudgeResult,
    Lang, Verdict, InputSchema, SchemaNode, NodeKind,
    TokenType, Constraint, SchemaSource, has_text
)
from ...core.analyzer  import analyze_code, get_issues
from ...core.schema    import SchemaGenerator, find_constraint_problems, GEN_ERR_PREFIX
from ...core.judge     import JudgeEngine, JudgeConfig
from ...core.license_watchdog import LicenseWatchdog
from ...core.exporter  import Exporter, ExportConfig, FORMAT_PRESETS
from ...branding import APP_NAME, APP_TITLE, APP_ABOUT
from ..theme      import theme, THEME_LABELS
from ..widgets    import (
    Btn, Check, Radio, Segmented, Card, LogPanel, ProgressBar, CodeEditor, field, entry, choice, popup_menu,
    text_box, font, blend, px, icon_char, icon_font, setup_ttk, set_app_icon, set_text_safe,
)
from ..kit import AppShell, DataGrid, Tile, EmptyState, tone_color
from ..common.templates     import _tmpl_n_array
from ..common.schema_editor import SchemaEditorPanel
from ..common.subtask       import SubtaskPanel, var_kinds

def T(): return theme.t

SECTIONS = [("code", "Lời giải", "code"), ("schema", "Input", "braces"), ("groups", "Subtask", "layers-subtract"),
            ("tests", "Test", "flask"), ("export", "Export", "package-export")]

EDGE_LABELS = {"min": "nhỏ nhất", "max": "lớn nhất", "sorted": "dãy tăng dần", "perm": "hoán vị",
               "palindrome": "đối xứng", "single": "1 phần tử", "boundary": "sát biên"}

FILTER_OPTIONS = [("all", "Tất cả"), ("ok", "Có đáp án"), ("input", "Chưa có đáp án"),
                  ("err", "Lỗi"), ("edge", "Test biên")]

FORMAT_DESC = {
    "vnoj":       ("VNOJ / VOJ", "bai101.inp / bai101.out"),
    "themis":     ("Themis", "BAI/test01/BAI.INP"),
    "codeforces": ("Codeforces", "bai101 / bai101.a"),
    "icpc":       ("ICPC / Kattis", "bai101.in / bai101.ans"),
    "custom":     ("Tùy chỉnh", "Tự đặt prefix và đuôi file"),
}


class TeacherApp:
    SESSION_FILE = os.path.expanduser("~/.testgenx_teacher.json")

    def __init__(self):
        t = T()
        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("1440x900")
        self.root.minsize(1100, 700)
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        set_app_icon(self.root)
        self.root.configure(bg=t["bg_root"])

        self.problem = Problem()
        self.problem.subtasks = [SubtaskConfig(name="Subtask 1")]
        self._gen_mode = type("_fakevar", (), {"get": lambda s: "schema", "set": lambda s, v: None})()
        self.tests: List[TestCase] = []
        self._shown_tests: List[TestCase] = []
        self._cur_test: Optional[TestCase] = None
        self.j_results: List[JudgeResult] = []
        self.is_gen = False
        self.is_judge = False
        self._judge = JudgeEngine()
        self._gen = SchemaGenerator()
        self._exporter = Exporter()
        self._log_history: List[tuple] = []
        self._comp_state = ("checking", None, None)
        self._last_export_dir: Optional[str] = None
        self._active_judge_engine = None
        self._schema_panel = None
        self._analyzed_code = ""
        self._schema_kinds = {}
        self._var_init()

        setup_ttk(self.root)
        self._build()
        self._load_session()
        theme.subscribe(self._on_theme_changed)
        self._license_watchdog = LicenseWatchdog(self.root, self._license_revoked)
        self._update_comp_status()
        self._log(f"{APP_NAME} sẵn sàng.", "success")

    def _var_init(self):
        self._lang = tk.StringVar(value="cpp")
        self._brute_on = tk.BooleanVar(value=False)
        self._brute_lang = tk.StringVar(value="python")
        self._test_filter = tk.StringVar(value="all")
        self._prob_name = tk.StringVar(value="bai1")
        self._folder_name = tk.StringVar(value="")
        self._outdir = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Desktop", "hsg_tests"))
        self._exp_fmt = tk.StringVar(value="vnoj")
        self._inp_pfx = tk.StringVar(value="")
        self._out_pfx = tk.StringVar(value="")
        self._inp_ext = tk.StringVar(value=".inp")
        self._out_ext = tk.StringVar(value=".out")
        self._zpad = tk.StringVar(value="2")
        self._zip_v = tk.BooleanVar(value=True)
        self._grp_v = tk.BooleanVar(value=False)
        self._status_v = tk.StringVar(value="Sẵn sàng")
        self._brute_open = False
        self._log_open = False
        self._code_cache = ""
        self._brute_cache = "import sys\ninput = sys.stdin.readline\n\n"

    def _build(self):
        t = T()
        self.shell = AppShell(
            self.root, "Tạo bộ test", SECTIONS, on_select=self._on_step, home_cmd=self._switch_mode,
            settings_cmd=self._settings_menu, log_cmd=self._toggle_log,
            tools=[("gavel", "Chấm bài học sinh", self._open_judge_window)])
        self.shell.pack(fill="both", expand=True)
        self._log_drawer = tk.Frame(self.shell.drawer_host, bg=t["bg_code"], height=px(220))
        self._log_drawer.pack_propagate(False)
        tk.Frame(self._log_drawer, bg=t["border"], height=1).pack(fill="x", side="top")
        self._log_panel = LogPanel(self._log_drawer)
        self._log_panel.pack(fill="both", expand=True)
        for msg, level in self._log_history[-300:]:
            self._log_panel.log(msg, level)
        self._page_code()
        self._page_schema()
        self._page_groups()
        self._page_tests()
        self._page_export()
        self._build_status()
        self.shell.select("code")
        self._update_badges()
        self.root.bind("<Control-o>", lambda e: self._open_code())
        self.root.bind("<Control-s>", lambda e: self._save_session_notify())
        self.root.bind("<Control-Return>", lambda e: self._analyze())
        self.root.bind("<F5>", lambda e: self._start_gen())

    def _settings_menu(self, anchor):
        themes = [(THEME_LABELS.get(n, n), lambda n=n: self._apply_theme(n), n == theme.name)
                  for n in theme.available()]
        popup_menu(anchor, [
            ("Mở lời giải từ file...", self._open_code),
            ("Lưu công việc", self._save_session_notify),
            ("Bỏ freopen trong code", self._comment_freopen),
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
        return show_compiler_settings(self.root, log=self._log)

    def _browse_compiler(self, variable):
        path = filedialog.askopenfilename(title="Chọn compiler executable",
            filetypes=[("Compiler executable", "*.exe"), ("All files", "*.*")], parent=self.root)
        if path:
            variable.set(path)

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

    def _on_step(self, key: str):
        if key == "tests":
            self._refresh_test_list()

    def _update_badges(self):

        try:
            sh = self.shell
            sh.mark_done("code", bool(self._editor.get().strip()))
            sh.mark_done("schema", bool(self.problem.schema and self.problem.schema.root.children))
            sh.mark_done("groups", bool(self.problem.subtasks))
            sh.mark_done("tests", bool(self.tests))
            sh.mark_done("export", bool(getattr(self, "_exported", False)))
        except (tk.TclError, AttributeError):
            pass

    def _page_code(self):
        t = T()
        c, act = self.shell.add_page("code", "Lời giải mẫu")
        Btn(act, "Phân tích Input", cmd=self._analyze, style="primary", size="lg", icon="wand",
            tooltip="Ctrl+Enter").pack(side="right")
        card = Card(c, pad=0)
        card.pack(fill="both", expand=True)
        b = card.body
        bar = tk.Frame(b, bg=t["bg_panel"])
        bar.pack(fill="x", padx=px(18), pady=px(14))
        Segmented(bar, [("cpp", "C++"), ("python", "Python")], self._lang, command=self._on_lang_change,
                  bg=t["bg_panel"]).pack(side="left")
        Btn(bar, "Xóa", cmd=self._clear_code, style="quiet", size="sm", icon="trash").pack(side="right")
        Btn(bar, "Mở file", cmd=self._open_code, style="quiet", size="sm", icon="folder-open").pack(side="right", padx=4)
        Btn(bar, "Dán", cmd=self._paste_code, style="quiet", size="sm", icon="clipboard").pack(side="right", padx=4)

        self._freopen_bar = tk.Frame(b, bg=blend(t["bg_panel"], t["fg_warning"], 0.14))
        fbg = self._freopen_bar.cget("bg")
        tk.Label(self._freopen_bar, text=icon_char("alert-triangle"), font=icon_font(18), fg=t["fg_warning"], bg=fbg).pack(side="left", padx=(16, 8), pady=8)
        tk.Label(self._freopen_bar, text="Code dùng freopen", bg=fbg, fg=t["fg_bright"], font=font("body_b")).pack(side="left")
        Btn(self._freopen_bar, "Bỏ freopen", cmd=self._comment_freopen, style="secondary", size="sm", bg=fbg).pack(side="right", padx=12, pady=6)

        self._brute_holder = tk.Frame(b, bg=t["bg_panel"])
        self._brute_holder.pack(side="bottom", fill="x", padx=px(18), pady=(px(10), px(14)))
        self._brute_toggle = Btn(self._brute_holder, "", cmd=self._toggle_brute, style="quiet", size="sm", icon="chevron-right")
        self._brute_toggle.pack(anchor="w")
        self._brute_body = tk.Frame(self._brute_holder, bg=t["bg_panel"])
        r = tk.Frame(self._brute_body, bg=t["bg_panel"])
        r.pack(fill="x", pady=(6, 10))
        Check(r, "Dùng khi lời giải mẫu không chạy được", self._brute_on, bg=t["bg_panel"]).pack(side="left", padx=(0, 24))
        Segmented(r, [("python", "Python"), ("cpp", "C++")], self._brute_lang, size="sm", bg=t["bg_panel"]).pack(side="left")
        self._brute_ed = CodeEditor(self._brute_body)
        self._brute_ed.text.configure(height=6)
        self._brute_ed.set(self._brute_cache)
        self._brute_ed.pack(fill="x")
        self._sync_brute_toggle()
        self._editor = CodeEditor(b, lang=self._lang.get(), on_change=self._on_code_change,
                                  placeholder="Dán lời giải mẫu vào đây...")
        self._editor.text.configure(height=10)
        self._editor.pack(fill="both", expand=True, padx=px(18), pady=(0, 0))
        self._editor.text.bind("<Control-Return>", lambda e: (self._analyze(), "break")[1])
        self._editor.text.bind("<F5>", lambda e: self._start_gen())
        if self._code_cache:
            self._editor.set(self._code_cache)

    def _toggle_brute(self):
        self._brute_open = not self._brute_open
        self._sync_brute_toggle()

    def _sync_brute_toggle(self):
        if self._brute_open:
            self._brute_toggle.set_text("Lời giải dự phòng")
            self._brute_toggle.set_icon("chevron-down")
            self._brute_body.pack(fill="x")
        else:
            self._brute_toggle.set_text("Lời giải dự phòng")
            self._brute_toggle.set_icon("chevron-right")
            self._brute_body.pack_forget()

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
        EmptyState(box, "braces", "Chưa có Input", "Phân tích từ lời giải hoặc tự chọn.",
                   action=("Phân tích từ lời giải", self._analyze), action_icon="wand", bg=t["bg_root"]).pack()
        Btn(box, "Tự chọn Input", cmd=self._manual_schema, style="quiet", bg=t["bg_root"]).pack(pady=(8, 0))

    def _manual_schema(self):
        self._set_schema_panel(InputSchema(source=SchemaSource.MANUAL))
        self._on_schema_edited(self._schema_panel.schema)

    def _set_schema_panel(self, schema: InputSchema):
        for w in self._schema_host.winfo_children():
            w.destroy()
        self._schema_panel = SchemaEditorPanel(
            self._schema_host, schema,
            on_change=self._on_schema_edited, bg=T()["bg_root"])
        self._schema_panel.pack(fill="both", expand=True)
        self._update_badges()

    def _on_schema_edited(self, schema: InputSchema):


        new_kinds = var_kinds(schema)
        if schema is self.problem.schema:
            for sk in self.problem.subtasks:
                sk.constraints = {v: c for v, c in sk.constraints.items()
                                  if self._schema_kinds.get(v, new_kinds.get(v)) == new_kinds.get(v)}
        self._schema_kinds = new_kinds
        self.problem.schema = schema
        try:
            self._sk_panel.set_schema(schema)
        except (tk.TclError, AttributeError):
            pass
        self._update_badges()

    def _page_groups(self):
        t = T()
        c, act = self.shell.add_page("groups", "Subtask", scroll=True)
        Btn(act, "Thêm subtask", cmd=lambda: self._sk_panel._add(), style="primary", size="lg", icon="plus").pack(side="right")
        row = tk.Frame(c, bg=t["bg_root"])
        row.pack(fill="x", pady=(0, 16))
        self._tile_sk = Tile(row, "Subtask", "0", icon="layers-subtract")
        self._tile_sk.pack(side="left", fill="x", expand=True)
        self._tile_tests = Tile(row, "Tổng test", "0", icon="flask")
        self._tile_tests.pack(side="left", fill="x", expand=True, padx=12)
        self._tile_score = Tile(row, "Tổng điểm", "0", icon="target")
        self._tile_score.pack(side="left", fill="x", expand=True)
        host = tk.Frame(c, bg=t["bg_root"])
        host.pack(fill="x")
        self._sk_panel = SubtaskPanel(host, self.problem.subtasks, self.problem.schema,
                                      self._on_subtasks_change, bg=t["bg_root"])
        self._sk_panel.pack(fill="x")
        self._update_groups_summary()

    def _update_groups_summary(self):
        sks = self.problem.subtasks
        total = sum(sk.total_tests() for sk in sks)
        score = sum(sk.score for sk in sks)
        try:
            self._tile_sk.set(str(len(sks)))
            self._tile_tests.set(str(total))
            self._tile_score.set(f"{score:g}", "ok" if score == 100 else ("warn" if sks else ""))
        except (tk.TclError, AttributeError):
            pass
        self._update_badges()

    def _on_subtasks_change(self, subtasks):
        self.problem.subtasks = subtasks

        self._schema_kinds = var_kinds(self.problem.schema)
        try:
            if self._schema_panel is not None:
                self._schema_panel._rebuild()
        except tk.TclError:
            pass
        self._update_groups_summary()

    def _page_tests(self):
        t = T()
        c, act = self.shell.add_page("tests", "Test")
        hero = Card(c, pad=0)
        hero.pack(fill="x", pady=(0, 16))
        hb = hero.body
        row = tk.Frame(hb, bg=t["bg_panel"])
        row.pack(fill="x", padx=px(24), pady=px(20))
        self._gen_btn = Btn(row, "Dừng" if self.is_gen else "Tạo test", cmd=self._start_gen,
                            style="danger" if self.is_gen else "primary", size="hero",
                            icon="player-stop" if self.is_gen else "player-play", tooltip="F5")
        self._gen_btn.pack(side="left")
        info = tk.Frame(row, bg=t["bg_panel"])
        info.pack(side="left", fill="x", expand=True, padx=(px(28), 0))
        self._gen_status_lbl = tk.Label(info, text="Sẵn sàng", bg=t["bg_panel"], fg=t["fg_bright"], font=font("subheading"), anchor="w")
        self._gen_status_lbl.pack(anchor="w")
        self._gen_prog = ProgressBar(info, bg=t["bg_panel"])
        self._gen_prog.pack(fill="x", pady=(6, 0))
        stats = tk.Frame(row, bg=t["bg_panel"])
        stats.pack(side="right", padx=(px(28), 0))
        self._st_total = self._mini_stat(stats, "Test")
        self._st_ok = self._mini_stat(stats, "Có đáp án", "ok")
        self._st_err = self._mini_stat(stats, "Lỗi", "bad")

        pw = tk.PanedWindow(c, orient="horizontal", bg=t["bg_root"], sashwidth=12, sashrelief="flat", bd=0)
        pw.pack(fill="both", expand=True)
        left = Card(pw, pad=0)
        pw.add(left, minsize=px(360), width=px(470))
        lb = left.body
        fr = tk.Frame(lb, bg=t["bg_panel"])
        fr.pack(fill="x", padx=px(16), pady=px(14))
        choice(fr, self._test_filter, FILTER_OPTIONS, width=22, command=self._refresh_test_list).pack(side="left")
        cols = [dict(id="id", title="Test", kind="bold", min=70), dict(id="group", title="Subtask", flex=1, max=220),
                dict(id="state", title="Trạng thái", kind="chip", align="e", min=110)]
        self._test_grid = DataGrid(lb, cols, row_h=46, header_h=42, on_select=self._on_test_select,
                                   empty=("flask", "Chưa có test"))
        self._test_grid.pack(fill="both", expand=True, padx=px(16), pady=(0, px(16)))

        right = Card(pw, pad=0)
        pw.add(right, minsize=px(420))
        rb = right.body
        dh = tk.Frame(rb, bg=t["bg_panel"])
        dh.pack(fill="x", padx=px(20), pady=px(14))
        self._test_detail_hdr = tk.Label(dh, text="Chọn một test", bg=t["bg_panel"], fg=t["fg_bright"], font=font("heading"), anchor="w")
        self._test_detail_hdr.pack(side="left")
        Btn(dh, icon="pencil", cmd=self._edit_test_output, style="quiet", tooltip="Sửa đáp án").pack(side="right")
        Btn(dh, icon="copy", cmd=self._copy_test_output, style="quiet", tooltip="Copy Output").pack(side="right", padx=4)
        Btn(dh, icon="copy", cmd=self._copy_test_input, style="quiet", tooltip="Copy Input").pack(side="right", padx=4)
        body = tk.Frame(rb, bg=t["bg_panel"])
        body.pack(fill="both", expand=True, padx=px(20), pady=(0, px(20)))
        tk.Label(body, text="Input", bg=t["bg_panel"], fg=t["fg_sec"], font=font("small_b")).pack(anchor="w")
        f1, self._test_inp = text_box(body, height=6)
        f1.pack(fill="both", expand=True, pady=(6, 14))
        tk.Label(body, text="Output", bg=t["bg_panel"], fg=t["fg_sec"], font=font("small_b")).pack(anchor="w")
        f2, self._test_out = text_box(body, height=6)
        f2.pack(fill="both", expand=True, pady=(6, 0))
        self._refresh_test_list()

    def _gen_progress(self, done: int, total: int):

        try:
            self._gen_prog.set(done, total, "test")
            self._st_total.configure(text=str(done))
            self._gen_status_lbl.configure(text=f"Đang tạo {done} / {total} test...")
        except (tk.TclError, AttributeError):
            pass

    def _mini_stat(self, parent, label, tone=""):
        t = T()
        f = tk.Frame(parent, bg=t["bg_panel"])
        f.pack(side="left", padx=(px(20), 0))
        v = tk.Label(f, text="0", bg=t["bg_panel"], fg=tone_color(tone) if tone else t["fg_bright"], font=font("stat"))
        v.pack(anchor="w")
        tk.Label(f, text=label, bg=t["bg_panel"], fg=t["fg_sec"], font=font("small")).pack(anchor="w")
        return v

    def _refresh_test_list(self):
        try:
            grid = self._test_grid
        except AttributeError:
            return
        self._shown_tests = []
        rows = []
        fv = self._test_filter.get()
        for tc in self.tests:
            has_out = has_text(tc.output_data)
            if fv == "ok" and (tc.error or not has_out): continue
            if fv == "input" and (tc.error or has_out): continue
            if fv == "err" and not tc.error: continue
            if fv == "edge" and not tc.is_edge: continue
            if tc.error:
                st = {"text": "Lỗi", "chip": "bad"}
            elif not has_out:
                st = {"text": "Chưa có đáp án", "chip": "warn"}
            else:
                st = {"text": "OK", "chip": "ok"}
            grp = tc.subtask_name + (f" ({EDGE_LABELS.get(tc.edge_kind, tc.edge_kind)})" if tc.edge_kind else "")
            rows.append(dict(id=str(len(self._shown_tests)), cells=dict(id=f"#{tc.test_id:03d}", group=grp, state=st)))
            self._shown_tests.append(tc)
        grid.set_rows(rows, keep_selection=False)
        ok = sum(1 for tc in self.tests if not tc.error and has_text(tc.output_data))
        er = sum(1 for tc in self.tests if tc.error)
        try:
            self._st_total.configure(text=str(len(self.tests)))
            self._st_ok.configure(text=str(ok))
            self._st_err.configure(text=str(er))
        except (tk.TclError, AttributeError):
            pass
        self._update_badges()

    def _on_test_select(self, ids=None):
        if not ids:
            return
        tc = self._shown_tests[int(ids[0])]
        self._cur_test = tc
        self._test_detail_hdr.configure(
            text=f"Test #{tc.test_id}" + (f"  ·  {EDGE_LABELS.get(tc.edge_kind, tc.edge_kind)}" if tc.edge_kind else ""))
        set_text_safe(self._test_inp, tc.input_data)
        if tc.error:
            self._test_out.configure(fg=T()["verdict_re"])
            set_text_safe(self._test_out, tc.error if tc.error.startswith(GEN_ERR_PREFIX)
                          else f"Lời giải mẫu báo lỗi:\n{tc.error}")
        elif has_text(tc.output_data):
            self._test_out.configure(fg=T()["fg_code"])
            set_text_safe(self._test_out, tc.output_data)
        else:
            self._test_out.configure(fg=T()["fg_sec"])
            set_text_safe(self._test_out, "Chưa có đáp án.")

    def _page_export(self):
        t = T()
        c, act = self.shell.add_page("export", "Export", scroll=True)
        Btn(act, "Export", cmd=self._do_export, style="primary", size="lg", icon="package-export").pack(side="right")

        tk.Label(c, text="Format", bg=t["bg_root"], fg=t["fg_bright"], font=font("heading")).pack(anchor="w", pady=(0, 10))
        grid = tk.Frame(c, bg=t["bg_root"])
        grid.pack(fill="x")
        self._fmt_cards = {}
        icons = {"vnoj": "file-zip", "themis": "folder", "codeforces": "code", "icpc": "trophy", "custom": "adjustments"}
        n = len(FORMAT_DESC)
        for i, (key, (label, preview)) in enumerate(FORMAT_DESC.items()):
            card = self._format_card(grid, key, label, preview, icons.get(key, "file-text"))
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 7, 0 if i == n - 1 else 7))
            grid.columnconfigure(i, weight=1, uniform="fmt")

        cols = tk.Frame(c, bg=t["bg_root"])
        cols.pack(fill="x", pady=(16, 0))
        cols.columnconfigure(0, weight=1, uniform="ex")
        cols.columnconfigure(1, weight=1, uniform="ex")

        c1 = Card(cols, "Lưu vào", pad=22)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        b = c1.body
        r = tk.Frame(b, bg=t["bg_panel"])
        r.pack(fill="x")
        f, s_ = field(r, "Tên bài")
        f.pack(side="left", padx=(0, 24), anchor="n")
        entry(s_, self._prob_name, width=18, mono=True).pack(anchor="w")
        f, s_ = field(r, "Thư mục")
        f.pack(side="left", anchor="n")
        entry(s_, self._folder_name, width=18, mono=True).pack(anchor="w")
        f, s_ = field(b, "Vị trí")
        f.pack(fill="x", pady=(18, 0))
        rr = tk.Frame(s_, bg=t["bg_panel"])
        rr.pack(fill="x")
        entry(rr, self._outdir).pack(side="left", fill="x", expand=True)
        Btn(rr, "Chọn", cmd=lambda: self._outdir.set(filedialog.askdirectory() or self._outdir.get()),
            style="secondary", icon="folder-open").pack(side="left", padx=(10, 0))
        Check(b, "Nén .zip", self._zip_v, bg=t["bg_panel"]).pack(anchor="w", pady=(20, 4))
        Check(b, "Tách thư mục theo subtask", self._grp_v, bg=t["bg_panel"]).pack(anchor="w", pady=4)

        c2 = Card(cols, "Tên file", pad=22)
        c2.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        b2 = c2.body
        pv = tk.Frame(b2, bg=t["bg_code"], highlightthickness=1, highlightbackground=t["border"])
        pv.pack(fill="x")
        self._fmt_preview = pv
        self._fname_prev_lbl = tk.Label(pv, text="", bg=t["bg_code"], fg=t["fg_accent"], font=font("mono", 13, "bold"),
                                        padx=18, pady=16, anchor="w", justify="left")
        self._fname_prev_lbl.pack(anchor="w", fill="x")
        self._custom_section = tk.Frame(b2, bg=t["bg_card"], highlightthickness=1, highlightbackground=t["border"])
        cs = tk.Frame(self._custom_section, bg=t["bg_card"])
        cs.pack(fill="x", padx=16, pady=14)
        grid2 = tk.Frame(cs, bg=t["bg_card"])
        grid2.pack(anchor="w")
        for i, (label, var, w) in enumerate([("Prefix input", self._inp_pfx, 12), ("Đuôi input", self._inp_ext, 8),
                                             ("Prefix output", self._out_pfx, 12), ("Đuôi output", self._out_ext, 8),
                                             ("Số chữ số", self._zpad, 5)]):
            f, s_ = field(grid2, label, bg="bg_card")
            f.grid(row=i // 2, column=i % 2, sticky="nw", padx=(0, 28), pady=(0, 10))
            entry(s_, var, width=w, mono=True).pack(anchor="w")
        for sv in (self._inp_pfx, self._out_pfx, self._inp_ext, self._out_ext, self._zpad, self._prob_name):
            sv.trace_add("write", lambda *_: self._update_fname_preview())

        tk.Label(c, text="Sau khi export", bg=t["bg_root"], fg=t["fg_sec"], font=font("small_b")).pack(anchor="w", pady=(22, 8))
        r = tk.Frame(c, bg=t["bg_root"])
        r.pack(anchor="w")
        Btn(r, "Mở Judge", cmd=self._open_judge_window, style="secondary", icon="gavel").pack(side="left")
        Btn(r, "Lưu vào thư viện Judge", cmd=self._save_to_judge_library, style="secondary", icon="database").pack(side="left", padx=(10, 0))
        self._on_fmt_change()

    def _format_card(self, parent, key, label, preview, ic):
        t = T()
        card = tk.Frame(parent, bg=t["bg_panel"], highlightthickness=2, highlightbackground=t["border"], cursor="hand2")
        inner = tk.Frame(card, bg=t["bg_panel"], cursor="hand2")
        inner.pack(fill="both", expand=True, padx=px(18), pady=px(16))
        icl = tk.Label(inner, text=icon_char(ic), font=icon_font(26), fg=t["fg_accent"], bg=t["bg_panel"])
        icl.pack(anchor="w")
        tl = tk.Label(inner, text=label, font=font("body_b"), fg=t["fg_bright"], bg=t["bg_panel"], anchor="w")
        tl.pack(anchor="w", pady=(10, 2))
        pl = tk.Label(inner, text=preview, font=font("small"), fg=t["fg_sec"], bg=t["bg_panel"], anchor="w",
                      justify="left", wraplength=px(250))
        pl.pack(anchor="w")
        self._fmt_cards[key] = card

        card.bind("<Configure>", lambda e: pl.configure(wraplength=max(80, e.width - px(44))))

        def pick(_e=None):
            self._exp_fmt.set(key)
            self._on_fmt_change()
        for w in (card, inner, icl, tl, pl):
            w.bind("<Button-1>", pick)
        return card

    def _paint_format_cards(self):
        t = T()
        for key, card in self._fmt_cards.items():
            sel = key == self._exp_fmt.get()
            bg = blend(t["bg_panel"], t["accent"], 0.09) if sel else t["bg_panel"]
            card.configure(highlightbackground=t["accent"] if sel else t["border"], bg=bg)
            stack = [card] + list(card.winfo_children())
            for w in stack:
                for ch in ([w] + list(w.winfo_children())):
                    try:
                        ch.configure(bg=bg)
                    except tk.TclError:
                        pass


    def _notify(self, message, level="info", detail="", action=None, step=None, timeout=0):
        if step:
            self.shell.select(step)
        self.shell.notice.show(message, level, detail=detail, action=action, timeout=timeout)

    def _set_status(self, msg: str):
        self._status_v.set(msg)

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

    def _apply_theme(self, name):
        if name != theme.name:
            theme.set(name)

    def _on_theme_changed(self, name: str, _old_palette: dict = None):

        try:
            if not self.root.winfo_exists():
                return
            self._code_cache = self._editor.get().rstrip("\n") if hasattr(self, "_editor") else ""
            self._brute_cache = self._brute_ed.get() if hasattr(self, "_brute_ed") else self._brute_cache
            cur = self.shell.current if hasattr(self, "flow") else "code"
            for child in self.root.winfo_children():
                if not isinstance(child, tk.Toplevel):
                    child.destroy()
            setup_ttk(self.root)
            self.root.configure(bg=T()["bg_root"])
            self._build()
            if self.problem.schema and self.problem.schema.root.children:
                self._set_schema_panel(self.problem.schema)
            self._refresh_test_list()
            self._render_comp_status()
            if cur:
                self.shell.select(cur)
        except tk.TclError:
            pass

    def _update_comp_status(self):
        self._comp_state = ("checking", None, None)
        self._render_comp_status()

        def run():
            from ...core.judge import find_compiler, get_compiler_version
            comp = find_compiler()
            ver = get_compiler_version(comp) if comp else None
            self._safe_after(lambda: self._set_comp_status(comp, ver))
        threading.Thread(target=run, daemon=True).start()

    def _set_comp_status(self, comp, ver):
        self._comp_state = ("ok" if comp else "missing", comp, ver)
        self._render_comp_status()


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

    def _on_fmt_change(self):
        fmt = self._exp_fmt.get()
        p = FORMAT_PRESETS.get(fmt, {})
        try:
            if fmt != "custom":
                self._inp_pfx.set(p.get("input_prefix", ""))
                self._out_pfx.set(p.get("output_prefix", ""))
                self._inp_ext.set(p.get("input_ext", ".inp"))
                self._out_ext.set(p.get("output_ext", ".out"))
                self._zpad.set(str(p.get("zero_pad", 2)))
            self._grp_v.set(p.get("group_by_subtask", False))
        except Exception:
            pass
        try:
            if fmt == "custom":
                self._custom_section.pack(fill="x", pady=(12, 0), after=self._fmt_preview)
            else:
                self._custom_section.pack_forget()
        except Exception:
            pass
        self._paint_format_cards()
        self._update_fname_preview()

    def _update_fname_preview(self):
        try:
            prob = self._prob_name.get().strip() or "bai"
            fmt = self._exp_fmt.get()
            p = FORMAT_PRESETS.get(fmt, {})
            pad = max(1, int(self._zpad.get() or 2))
            num = "1".zfill(pad)
            if fmt == "themis":
                code = re.sub(r"[^A-Za-z0-9_]+", "", prob).upper() or "BAI"
                self._fname_prev_lbl.configure(text=f"{code}/test01/{code}.INP\n{code}/test01/{code}.OUT")
                return
            if fmt == "custom":
                ip = self._inp_pfx.get(); ie = self._inp_ext.get()
                op = self._out_pfx.get(); oe = self._out_ext.get()
                inp_name = f"{ip}{prob}{num}{ie}" if not ip else f"{ip}{num}{ie}"
                out_name = f"{op}{prob}{num}{oe}" if not op else f"{op}{num}{oe}"
            else:
                ie = p.get("input_ext", ".inp")
                oe = p.get("output_ext", ".out")
                inp_name = f"{prob}{num}{ie}"
                out_name = f"{prob}{num}{oe}"
            self._fname_prev_lbl.configure(text=f"{inp_name}\n{out_name}")
        except Exception:
            pass

    def _on_lang_change(self):
        lang = self._lang.get()
        self.problem.lang = Lang(lang)
        try:
            self._editor.set_lang(lang)
        except Exception:
            pass

    @staticmethod
    def _active_freopen(code: str) -> bool:
        return any(re.search(r'\b(freopen|fopen)\s*\(', ln.split("//", 1)[0])
                   for ln in code.splitlines())

    def _on_code_change(self):
        self._update_badges()
        found = self._active_freopen(self._editor.get())
        try:
            if found and not self._freopen_bar.winfo_ismapped():
                self._freopen_bar.pack(side="bottom", fill="x", padx=px(18), pady=(10, 10), before=self._editor)
            elif not found and self._freopen_bar.winfo_ismapped():
                self._freopen_bar.pack_forget()
        except tk.TclError:
            pass

    def _open_code(self):
        path = filedialog.askopenfilename(
            title="Chọn file lời giải",
            filetypes=[("Mã nguồn C++ / Python", "*.cpp *.cc *.py"), ("Tất cả các file", "*.*")])
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                code = f.read()
            self._editor.set(code)
            lang = "python" if path.endswith(".py") else "cpp"
            self._lang.set(lang)
            self.problem.lang = Lang(lang)
            self._editor.set_lang(lang)
            self._on_code_change()
            self.shell.select("code")
            self._log(f"Đã mở file: {os.path.basename(path)}", "success")
        except Exception as e:
            self._notify("Không mở được file", "error", detail=str(e), step="code")

    def _paste_code(self):
        try:
            self._editor.set(self.root.clipboard_get())
            self._on_code_change()
            self._log("Đã dán code từ clipboard", "info")
        except tk.TclError:
            self._notify("Clipboard trống", "warning", step="code", timeout=4000)

    def _clear_code(self):
        if messagebox.askyesno("Xóa hết code", "Xóa toàn bộ lời giải mẫu trong khung này?", parent=self.root):
            self._editor.clear()
            self._on_code_change()

    def _comment_freopen(self):
        code = self._editor.get()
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
            self._editor.set(code)
            self._on_code_change()
            self._log(f"Đã chuyển {changed[0]} dòng freopen sang nhập/xuất chuẩn", "success")
            self._notify("Đã bỏ freopen", "success", detail=f"{changed[0]} dòng", step="code", timeout=5000)
        else:
            self._notify("Không có freopen", "info", step="code", timeout=3000)

    def _analyze(self):
        if self.is_gen:
            self._notify("Đang tạo test", "warning")
            return
        code = self._editor.get().strip()
        if not code:
            self._notify("Chưa có lời giải", "error", detail="Dán code hoặc mở file.", step="code")
            return
        lang = Lang(self._lang.get())
        self._set_status("Đang nhận dạng dữ liệu vào...")
        self._log("Đang đọc code để nhận dạng dữ liệu vào...", "accent")

        def run():
            schema = analyze_code(code, lang)
            issues = get_issues(code, lang)
            self._safe_after(lambda: self._show_analysis(schema, issues, code))
        threading.Thread(target=run, daemon=True).start()

    def _show_analysis(self, schema: InputSchema, issues: list, code: str = ""):
        same_code = bool(code) and code == self._analyzed_code
        self._analyzed_code = code
        if same_code:


            old_kinds = var_kinds(self.problem.schema)
            new_kinds = var_kinds(schema)
            for subtask in self.problem.subtasks:
                subtask.constraints = {var: c for var, c in subtask.constraints.items()
                                       if var in new_kinds and old_kinds.get(var) == new_kinds[var]}
        else:

            for subtask in self.problem.subtasks:
                subtask.constraints = {}
        self.problem.schema = schema
        self._schema_kinds = var_kinds(schema)
        self._sk_panel.set_schema(schema, self.problem.subtasks)
        self._set_schema_panel(schema)
        self._update_badges()
        if self.shell.current == "code":
            self.shell.select("schema")
        pct = int(schema.confidence * 100)
        self._set_status(f"Đã nhận dạng {len(schema.root.children)} mục dữ liệu vào")
        self._log(f"Nhận dạng xong: {len(schema.root.children)} mục, độ chắc chắn {pct}%",
                  "success" if pct >= 70 else "warning")
        has_fr = self._active_freopen(self._editor.get())
        msgs = []
        for iss in issues:
            m = iss.get('msg', '')
            if not m:
                continue
            if "freopen" in m.lower():
                if not has_fr:
                    continue
                m = "Code đang đọc/ghi bằng file (freopen). Hãy chuyển sang nhập/xuất chuẩn ở Bước 1."
            msgs.append(m)
            self._log(f"  Lưu ý: {m}", "warning")
        if msgs:
            self._notify("Lưu ý về code", "warning", detail=" • ".join(msgs[:3]))
        elif pct < 70:
            self._notify("Nhận dạng chưa chắc chắn", "warning", detail="Kiểm tra lại Input.")

    def _use_default_and_gen(self):
        schema = _tmpl_n_array()
        self._set_schema_panel(schema)
        self._on_schema_edited(schema)
        self._start_gen()

    def _start_gen(self):
        if self.is_gen:
            self.is_gen = False
            self._gen_btn.set_text("Tạo test"); self._gen_btn.set_icon("player-play")
            self._gen_btn.set_style("primary")
            self._set_status("Đã dừng")
            if getattr(self, "_active_judge_engine", None):
                self._active_judge_engine.stop()
            return
        schema = self.problem.schema
        if not schema or not schema.root.children:
            self._notify("Chưa có Input", "error", detail="Phân tích từ lời giải hoặc chọn mẫu.", action=("Dùng mẫu n + dãy", self._use_default_and_gen), step="tests")
            return
        subtasks = self.problem.subtasks
        if not subtasks:
            self._notify("Chưa có subtask", "error", action=("Thêm subtask", lambda: self.shell.select("groups")), step="tests")
            return
        problems = find_constraint_problems(schema, subtasks)
        if problems:
            for p in problems:
                self._log(p["msg"], "error")
            more = f" (và {len(problems) - 3} lỗi khác)" if len(problems) > 3 else ""
            self._notify("Giới hạn chưa hợp lệ", "error",
                         detail=" • ".join(p["msg"] for p in problems[:3]) + more,
                         step="groups" if any(p["subtask"] for p in problems) else "schema")
            return
        self.shell.select("tests")
        self.shell.notice.clear()


        self.tests = []
        self._cur_test = None
        self._refresh_test_list()
        try:
            self._test_detail_hdr.configure(text="Chọn một test")
            set_text_safe(self._test_inp, "")
            set_text_safe(self._test_out, "")
        except (tk.TclError, AttributeError):
            pass
        code = self._editor.get().strip()
        brute = self._brute_ed.get().strip() if self._brute_on.get() else ""
        lang = Lang(self._lang.get())
        blang = Lang(self._brute_lang.get())
        self.is_gen = True
        self._gen_btn.set_text("Dừng"); self._gen_btn.set_icon("player-stop")
        self._gen_btn.set_style("danger")
        self._gen_prog.reset()
        total = sum(sk.total_tests() for sk in subtasks)
        self._log(f"Đang tạo {total} test...", "accent")
        self._set_status("Đang tạo test...")
        self._gen_status_lbl.configure(text=f"Đang tạo {total} test...")

        def run():
            try:
                _run_body()
            except MemoryError:
                self._safe_after(lambda: self._gen_failed("Hết bộ nhớ khi sinh test. Hãy giảm kích thước hoặc số test."))
            except Exception as e:
                self._safe_after(lambda e=e: self._gen_failed(f"Lỗi khi sinh test: {e}"))

        def _run_body():
            all_tests: List[TestCase] = []
            tid = 1
            gen = SchemaGenerator()
            last_tick = [0.0]

            def _gen_prog(done_in_sk, _tot_sk, base=0):

                now = time.monotonic()
                if now - last_tick[0] < 0.1:
                    return
                last_tick[0] = now
                self._safe_after(lambda d=base + done_in_sk: self._gen_progress(d, total))

            for si, sk in enumerate(subtasks):
                if not self.is_gen:
                    break
                base = len(all_tests)
                tcs = gen.generate_tests(schema, sk, stop_flag=lambda: not self.is_gen,
                                         progress_cb=lambda d, t, b=base: _gen_prog(d, t, b))
                for tc in tcs:
                    tc.test_id = tid
                    tc.subtask_id = si
                    all_tests.append(tc)
                    tid += 1
                self._safe_after(lambda d=len(all_tests): self._gen_progress(d, total))

            if not self.is_gen:
                self._safe_after(lambda: self._gen_done([]))
                return

            if code:
                j = JudgeEngine()
                self._active_judge_engine = j
                ok, err = j.compile(code, lang)
                if not ok and brute:
                    ok, err = j.compile(brute, blang)
                if ok:
                    tl_map = {si: sk.time_limit for si, sk in enumerate(subtasks)}
                    ml_map = {si: sk.memory_limit for si, sk in enumerate(subtasks)}

                    def _prog(done, tot):
                        self._safe_after(lambda d=done: self._gen_progress(d, total))
                    results = j.judge_all(all_tests, cfg=JudgeConfig(),
                                          subtask_tl_map=tl_map, subtask_ml_map=ml_map,
                                          progress_cb=_prog)
                    by_id = {tc.test_id: tc for tc in all_tests}
                    for r in results:
                        tc = by_id.get(r.test_id)
                        if not tc:
                            continue
                        tc.output_data = r.actual_out
                        tc.input_only = (r.verdict == Verdict.SK)
                        if r.verdict == Verdict.RE and not tc.error:
                            tc.error = r.stderr
                    if hasattr(j, "cleanup"):
                        j.cleanup()
                else:
                    self._safe_after(lambda e=err: self._compile_failed(e))
                self._active_judge_engine = None

            if self.is_gen:
                self._safe_after(lambda: self._gen_done(all_tests))
        threading.Thread(target=run, daemon=True).start()

    def _gen_failed(self, msg: str):

        self.is_gen = False
        try:
            self._gen_btn.set_text("Tạo test"); self._gen_btn.set_icon("player-play")
            self._gen_btn.set_style("primary")
            self._gen_status_lbl.configure(text="Đã dừng do lỗi")
        except (tk.TclError, AttributeError):
            pass
        self._active_judge_engine = None
        self._set_status("Lỗi khi sinh test")
        self._log(msg, "error")
        self._notify("Không tạo được test", "error", detail=msg, step="tests")

    def _compile_failed(self, err):
        self._log(f"Lời giải mẫu không biên dịch được: {err}", "error")
        short = (err or "").strip()
        if len(short) > 400:
            short = short[:400] + "..."
        self._notify("Lời giải mẫu lỗi, chưa có đáp án", "error", detail=short, action=("Xem code", lambda: self.shell.select("code")))

    def _gen_done(self, tests: List[TestCase]):
        self._exported = False
        self.is_gen = False
        self._gen_btn.set_text("Tạo test"); self._gen_btn.set_icon("player-play")
        self._gen_btn.set_style("primary")
        self.tests = tests
        self._gen_prog.set(len(tests), len(tests), "test")
        self._refresh_test_list()
        if not tests:
            self._gen_status_lbl.configure(text="Đã dừng - chưa có test nào")
            self._set_status("Đã dừng")
            return
        has_out = any(has_text(tc.output_data) for tc in tests)
        if has_out:
            ok_n = sum(1 for tc in tests if has_text(tc.output_data) and not tc.error)
            msg = f"Đã tạo {len(tests)} test, {ok_n} test có đáp án."
            self._log(f"Tạo xong {len(tests)} test ({ok_n} có đáp án)", "success")
            self._set_status(f"Đã tạo {len(tests)} test")
            self._update_badges()
            self._notify("Đã tạo xong", "success", timeout=5000)
        else:
            msg = f"Đã tạo {len(tests)} test nhưng chưa có đáp án."
            self._log(f"Đã tạo {len(tests)} dữ liệu vào - chưa có đáp án", "warning")
            self._set_status(f"{len(tests)} test, chưa có đáp án")
            self._notify("Chưa có đáp án", "warning", detail="Cần lời giải mẫu chạy được, hoặc sửa đáp án thủ công.")
        self._gen_status_lbl.configure(text=msg)


    def _copy_test_input(self):
        if not self._cur_test:
            self._notify("Chọn một test trước", "info", timeout=3000)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self._cur_test.input_data)
        self._notify("Đã copy Input", "success", timeout=2000)
        self._log("Đã sao chép dữ liệu vào của test", "info")

    def _copy_test_output(self):
        if not self._cur_test:
            self._notify("Chọn một test trước", "info", timeout=3000)
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self._cur_test.output_data or "")
            self.root.update_idletasks()
            self._notify("Đã copy Output", "success", timeout=2000)
            self._log("Đã sao chép dữ liệu ra của test", "info")
        except tk.TclError as e:
            self._notify("Không sao chép được Output", "error", detail=str(e))

    def _edit_test_output(self):
        if not self._cur_test:
            self._notify("Chọn một test trước", "info", timeout=3000)
            return
        tc = self._cur_test
        from ..widgets import Dialog
        if len(tc.output_data) > 2_000_000:
            self._notify("Đáp án quá lớn để sửa", "warning", detail=f"{len(tc.output_data):,} ký tự. Hãy sửa bằng editor ngoài.")
            return
        dlg = Dialog(self.root, f"Sửa đáp án - test #{tc.test_id}",
                     subtitle="Nội dung này sẽ được lưu làm đáp án của test.", width=760, height=600, scroll=False)

        def _sv():
            tc.output_data = ed.get("1.0", tk.END)
            tc.input_only = False
            self._on_test_select(None)
            self._refresh_test_list()
            dlg.close()
            self._log(f"Đã sửa đáp án của test #{tc.test_id}", "success")
        dlg.add_buttons(primary=("Lưu đáp án", _sv), secondary=("Hủy", dlg.close))
        fr, ed = text_box(dlg.body, height=10, readonly=False, fg="fg_bright")
        fr.pack(fill="both", expand=True)
        ed.insert("1.0", tc.output_data)

    def _do_export(self):
        if self.is_gen:
            self._notify("Đang tạo test", "warning")
            return
        valid = [tc for tc in self.tests if not tc.error]
        if not valid:
            self._notify("Chưa có test để lưu", "error", action=("Đến Test", lambda: self.shell.select("tests")), step="export")
            return
        try:
            pad = int(self._zpad.get())
        except Exception:
            pad = 2
        prob = self._prob_name.get().strip() or "bai"
        folder = self._folder_name.get().strip() or prob
        cfg = ExportConfig(
            format=self._exp_fmt.get(), problem_name=folder,
            output_dir=self._outdir.get(), zip_output=self._zip_v.get(),
            input_prefix=self._inp_pfx.get(), output_prefix=self._out_pfx.get(),
            input_ext=self._inp_ext.get(), output_ext=self._out_ext.get(),
            zero_pad=pad, group_by_subtask=self._grp_v.get(),
            themis_time_limit=self.problem.subtasks[0].time_limit if self.problem.subtasks else 1.0,
            themis_memory_limit=self.problem.subtasks[0].memory_limit if self.problem.subtasks else 256,
        )
        if not cfg.output_dir:
            cfg.output_dir = filedialog.askdirectory(title="Chọn nơi lưu bộ test")
            if not cfg.output_dir:
                return
        self._set_status("Đang lưu bộ test...")

        def do():
            try:
                path = self._exporter.export(valid, cfg)
                self._safe_after(lambda: self._export_done(path))
            except Exception as e:
                self._safe_after(lambda e=e: self._notify("Export lỗi", "error", detail=str(e), step="export"))
        threading.Thread(target=do, daemon=True).start()

    def _export_done(self, path):
        self._exported = True
        self._update_badges()
        self._log(f"Đã lưu bộ test: {path}", "success")
        self._set_status("Đã lưu bộ test")
        d = os.path.dirname(path) if os.path.isfile(path) else path
        self._last_export_dir = d
        self._notify("Đã export", "success", detail=str(path), action=("Mở thư mục", self._open_export_dir))

    def _open_export_dir(self):
        import subprocess
        d = self._last_export_dir
        if not d:
            return
        try:
            if os.name == "nt":
                os.startfile(d)
            else:
                subprocess.Popen(["xdg-open", d])
        except Exception:
            pass

    def _open_judge_window(self):
        from .judge_window import JudgeWindow
        valid_tests = [tc for tc in self.tests if not tc.error]
        try:
            tl = self.problem.subtasks[0].time_limit if self.problem.subtasks else 1.0
            ml = self.problem.subtasks[0].memory_limit if self.problem.subtasks else 256
        except Exception:
            tl, ml = 1.0, 256
        JudgeWindow(self.root,
                    reuse_tests=valid_tests or None,
                    reuse_problem_name=self._prob_name.get().strip() or "BAI1",
                    reuse_subtasks=self.problem.subtasks,
                    reuse_tl=tl, reuse_ml=ml,
                    reuse_provider=self._current_judge_testset)

    def _current_judge_testset(self):
        tests = [tc for tc in self.tests if not tc.error]
        if not tests:
            return None
        subtasks = self.problem.subtasks
        return {
            "tests": tests,
            "problem_name": self._prob_name.get().strip() or "BAI1",
            "subtasks": subtasks,
            "time_limit": subtasks[0].time_limit if subtasks else 1.0,
            "memory_limit": subtasks[0].memory_limit if subtasks else 256,
        }

    def _save_to_judge_library(self):
        from ...core.judge2 import testset_store
        from ...core.judge2.models import CheckerConfig as JCheckerConfig
        valid_tests = [tc for tc in self.tests if not tc.error]
        if not valid_tests:
            self._notify("Chưa có test để lưu", "error", action=("Đến Test", lambda: self.shell.select("tests")), step="export")
            return
        prob_name = self._prob_name.get().strip() or "bai1"
        tl = self.problem.subtasks[0].time_limit if self.problem.subtasks else 1.0
        ml = self.problem.subtasks[0].memory_limit if self.problem.subtasks else 256
        checker_kind = "float" if self.problem.compare_mode == "float" else \
                       ("ignore_ws" if self.problem.compare_mode == "ignore_ws" else "exact")
        code = testset_store.save_testset(
            prob_name, valid_tests, subtasks=self.problem.subtasks,
            time_limit=tl, memory_limit=ml,
            checker=JCheckerConfig(kind=checker_kind, float_eps=self.problem.float_eps))
        self._log(f"Đã lưu {len(valid_tests)} test vào thư viện chấm bài với tên '{code}'.", "success")
        self._notify(f"Đã lưu vào thư viện: {code}", "success", action=("Mở Judge", self._open_judge_window), step="export")

    def _save_session_notify(self):
        self._save_session()
        self._notify("Đã lưu", "success", timeout=2500)

    def _save_session(self):
        data = {
            "code": self._editor.get() if hasattr(self, "_editor") else "",
            "brute": self._brute_ed.get() if hasattr(self, "_brute_ed") else "",
            "brute_on": self._brute_on.get(), "lang": self._lang.get(),
            "brute_lang": self._brute_lang.get(), "prob_name": self._prob_name.get(),
            "folder_name": self._folder_name.get(), "gen_mode": "schema",
            "outdir": self._outdir.get(),
            "schema": self.problem.schema.to_dict() if self.problem.schema else None,
            "subtasks": [
                {"name": sk.name, "score": sk.score, "num_tests": sk.num_tests,
                 "time_limit": sk.time_limit, "memory_limit": sk.memory_limit,
                 "edge_min": sk.edge_min, "edge_max": sk.edge_max, "edge_special": sk.edge_special,
                 "constraints": {k: vars(c).copy() for k, c in sk.constraints.items()}}
                for sk in self.problem.subtasks
            ]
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
            if d.get("code", "").strip():
                self._editor.set(d["code"])
            if d.get("brute", "").strip():
                self._brute_ed.set(d["brute"])
            self._brute_on.set(d.get("brute_on", False))
            self._lang.set(d.get("lang", "cpp"))
            self._on_lang_change()
            self._on_code_change()
            self._brute_lang.set(d.get("brute_lang", "python"))
            self._prob_name.set(d.get("prob_name", "bai1"))
            self._folder_name.set(d.get("folder_name", ""))
            self._outdir.set(d.get("outdir", os.path.join(os.path.expanduser("~"), "Desktop", "hsg_tests")))
            if d.get("schema"):
                try:
                    schema = InputSchema.from_dict(d["schema"])
                    self._set_schema_panel(schema)
                    self._on_schema_edited(schema)
                    self._analyzed_code = d.get("code", "").strip()
                except Exception:
                    pass
            sks = d.get("subtasks", [])
            if sks:
                self.problem.subtasks = []
                for s in sks:
                    cons = {k: Constraint(**c) for k, c in s.get("constraints", {}).items()
                            if isinstance(c, dict)}
                    self.problem.subtasks.append(SubtaskConfig(
                        name=s.get("name", "Nhóm"), score=s.get("score", 100),
                        num_tests=s.get("num_tests", 10), time_limit=s.get("time_limit", 1.0),
                        memory_limit=s.get("memory_limit", 256),
                        edge_min=s.get("edge_min", 1), edge_max=s.get("edge_max", 1),
                        edge_special=s.get("edge_special", 0), constraints=cons))
                self._sk_panel.subtasks = self.problem.subtasks
                self._sk_panel._rebuild()
                self._update_groups_summary()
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
        try: self._judge.stop()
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
        if self.is_gen or self.is_judge:
            if not messagebox.askyesno("Thoát Testora", "Testora đang tạo test. Bạn vẫn muốn thoát?", parent=self.root):
                return
        self._teardown()
        theme.unsubscribe(self._on_theme_changed)
        self.root.after(20, self.root.destroy)
        self.root.quit()

    def _switch_mode(self):
        if self.is_gen or self.is_judge:
            if not messagebox.askyesno("Về màn hình chính", "Testora đang tạo test. Bạn vẫn muốn quay về?", parent=self.root):
                return
        self._teardown()
        theme.unsubscribe(self._on_theme_changed)
        self.switch_mode = True
        self.root.after(20, self.root.destroy)
        self.root.quit()
