from __future__ import annotations
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import os, sys, time, threading, queue, webbrowser, hashlib, uuid, shutil
from typing import Callable, Dict, List, Optional

from ...core.judge2.models import (
    JudgeSession, JudgeSessionConfig, JudgeProblem, JudgeTestCase, SubtaskDef,
    CheckerConfig, Student, JudgeVerdict, JudgeStatus, result_cell_label,
)
from ...core.judge2.pipeline import (JudgeManager, rank_students, CELL_OFF,
                                    recalculate_problem_history)
from ...core.judge2.scanner import scan_submission_root, infer_problem_codes
from ...core.judge2 import themis_io, testset_store, session_store, excel_export
from ...core.judge2.validation import validate_session
from ...core.models import TestCase as GenTestCase, SubtaskConfig as GenSubtaskConfig
from ...branding import APP_NAME, APP_TITLE, APP_ABOUT

from ..theme import theme, THEME_LABELS, blend, on_color
from ..widgets import (
    HelpDot, Btn, Check, Radio, Segmented, Card, Dialog, LogPanel, CodeEditor, entry, field, choice, popup_menu,
    text_box, font, px, icon_char, icon_font, setup_ttk, set_app_icon, set_text_safe,
)
from ..kit import AppShell, DataGrid, Stat, EmptyState, chip

def T(): return theme.t


def _time_seconds(value_ms: float) -> str:
    return f"{float(value_ms or 0.0) / 1000:.3f}"


def _memory_megabytes(value_kb: int) -> str:
    return f"{float(value_kb or 0) / 1024:.2f}"


def _progress_percent(done: int, total: int, status: str = "") -> int:
    if status == "Completed":
        return 100
    total = max(0, int(total or 0))
    if not total:
        return 0
    done = max(0, min(int(done or 0), total))
    return int(100 * done / total + 0.5)

VERDICT_COLOR_KEY = {
    "AC": "verdict_ac", "WA": "verdict_wa", "TLE": "verdict_tle", "MLE": "verdict_mle",
    "RE": "verdict_re", "CE": "verdict_ce", "SE": "verdict_wa", "N/A": "fg_muted",
    "PENDING": "fg_muted",
}

SECTIONS = [("board", "Bảng điểm", "trophy"), ("problems", "Bài & test", "list-check"),
            ("subs", "Bài nộp", "file-code"), ("stats", "Thống kê", "chart-bar")]

VERDICT_FILTER = [("Tất cả", "Tất cả"), ("AC", "AC"), ("WA", "WA"), ("TLE", "TLE"), ("MLE", "MLE"),
                  ("RE", "RE"), ("CE", "CE"), ("N/A", "Không nộp")]

CHECKER_OPTIONS = [
    ("exact", "So sánh kết quả"),
    ("text", "So sánh văn bản"),
    ("token", "So sánh theo từ"),
    ("float", "So sánh số thực"),
    ("json", "So sánh có cấu trúc (JSON)"),
    ("custom", "Checker riêng"),
    ("custom_scoring", "Checker riêng (chấm điểm)"),
]
CHECKER_LABEL = dict(CHECKER_OPTIONS)
SOURCE_LABEL = {"uploaded": "Thư mục / ZIP", "existing": "Thư viện", "generated": "Vừa tạo"}


class JudgeWindow(tk.Toplevel):
    def __init__(self, master, reuse_tests: Optional[List[GenTestCase]] = None,
                 reuse_problem_name: str = "", reuse_subtasks: Optional[List[GenSubtaskConfig]] = None,
                 reuse_tl: float = 1.0, reuse_ml: int = 256,
                 reuse_provider: Optional[Callable[[], Optional[dict]]] = None,
                 restored_session: Optional[JudgeSession] = None):
        super().__init__(master)
        self._master_ref = master
        t = T()
        self.title(APP_TITLE + " - Chấm bài")
        self.geometry("1440x900")
        self.minsize(1280, 720)
        try:
            self.state("zoomed")
        except tk.TclError:
            pass
        self.configure(bg=t["bg_root"])
        set_app_icon(self)
        setup_ttk(self)

        self.session = restored_session or JudgeSession(name=f"{APP_NAME} Judge")
        if self.session.name.strip() in ("Phiên chấm bài", "Phiên chấm bài mới"):
            self.session.name = f"{APP_NAME} Judge"
        self.manager: Optional[JudgeManager] = None

        self._closing = False
        self._event_q: "queue.Queue" = queue.Queue()
        self._work_dir = os.path.join(os.path.expanduser("~"), ".testgenx_judge", "work")
        self._test_extract_dirs: List[str] = []
        self._export_in_progress = False


        self._active_jobs: Dict[tuple, dict] = {}
        self._focused_job: Optional[tuple] = None
        self._progress_done = 0
        self._progress_total = 0
        self._progress_animation_generation = 0
        self._progress_hide_after_id = None
        self._completed_progress_visible = False
        self._task_row_visible = False
        self._session_error = ""
        self._task_status_detail = ""
        self._full_student = ""
        self._full_problem = ""
        self._full_test = ""
        os.makedirs(self._work_dir, exist_ok=True)

        self._reuse_tests = reuse_tests
        self._reuse_problem_name = reuse_problem_name
        self._reuse_subtasks = reuse_subtasks
        self._reuse_tl = reuse_tl
        self._reuse_ml = reuse_ml
        self._reuse_provider = reuse_provider
        self._log_history: List[tuple] = []
        self._log_open = False
        self._raw_status = "Idle"
        self._sb_sort_state = {}
        self._sb_col_fp = None
        self._after_ids = set()
        self._last_fp = None
        self._sig_stu = None
        self._sig_test = None

        self._build()
        theme.subscribe(self._on_theme_changed)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Control-s>", lambda e: self._save_session())
        self._later(150, self._poll_events)
        self._log(f"Sẵn sàng: {self.session.name}", "success")
        self._refresh_all()
        self._later(300, self._watch_live)
        self._later(3000, self._watch_disk)

    def _later(self, ms: int, fn):

        try:
            self._after_ids.add(self.after(ms, fn))
        except tk.TclError:
            pass

    def destroy(self):
        self._closing = True
        self._progress_animation_generation += 1
        for i in list(getattr(self, "_after_ids", ())):
            try:
                self.after_cancel(i)
            except Exception:
                pass
        super().destroy()

    def _build(self):
        t = T()
        self.shell = AppShell(self, "Chấm bài", SECTIONS, on_select=self._on_page,
                              settings_cmd=self._settings_menu, log_cmd=self._toggle_log)
        self.shell.pack(fill="both", expand=True)
        self._log_drawer = tk.Frame(self.shell.drawer_host, bg=t["bg_code"], height=px(220))
        self._log_drawer.pack_propagate(False)
        tk.Frame(self._log_drawer, bg=t["border"], height=1).pack(fill="x", side="top")
        self._log_panel = LogPanel(self._log_drawer)
        self._log_panel.pack(fill="both", expand=True)
        for msg, level in self._log_history[-300:]:
            self._log_panel.log(msg, level if level in LogPanel.LVLS else "info")
        self._sb_sort = (None, True)
        self._page_board()
        self._page_problems()
        self._page_subs()
        self._page_stats()
        self.shell.select("board")
        self._update_buttons()

    def _settings_menu(self, anchor):
        themes = [(THEME_LABELS.get(n, n), lambda n=n: self._apply_theme(n), n == theme.name)
                  for n in theme.available()]
        popup_menu(anchor, [
            ("Phiên chấm mới", self._new_session),
            ("Mở phiên", self._open_session_dialog),
            ("Lưu phiên", self._save_session),
            ("Cấu hình compiler...", self._compiler_settings_dialog),
            None,
            ("Giao diện màu", themes),
            ("Giới thiệu " + APP_NAME, lambda: messagebox.showinfo(APP_TITLE, APP_ABOUT, parent=self)),
            None,
            ("Đóng cửa sổ chấm bài", self._on_close),
        ])

    def _compiler_settings_dialog(self):
        from ..common.compiler_settings_dialog import show_compiler_settings
        show_compiler_settings(self, log=self._log)

    def _toggle_log(self):
        self._log_open = self.shell.toggle_drawer(self._log_drawer)

    def _apply_theme(self, name):
        if name != theme.name:
            theme.set(name)

    def _on_theme_changed(self, name: str, old_palette: dict = None):
        try:
            if not self.winfo_exists():
                return
            self._progress_animation_generation += 1
            cur = self.shell.current
            for child in self.winfo_children():
                if not isinstance(child, tk.Toplevel):
                    child.destroy()
            setup_ttk(self)
            self.configure(bg=T()["bg_root"])
            self._build()
            self._refresh_all()
            if cur:
                self.shell.select(cur)
        except tk.TclError:
            pass

    def _on_page(self, key: str):
        self._apply_live(force_page=key)

    def _notify(self, message: str, level: str = "info", detail: str = "", action=None,
                step: Optional[str] = None, timeout: int = 0):
        step = {"students": "board", "tests": "problems", "grade": "board"}.get(step, step)
        if step:
            self.shell.select(step)
        self.shell.notice.show(message, level, detail=detail, action=action, timeout=timeout)

    def _page_board(self):
        t = T()
        c, act = self.shell.add_page("board", "Bảng điểm")
        self._ctrl = tk.Frame(act, bg=t["bg_root"])
        self._ctrl.pack(side="right")
        self._btn_start = Btn(self._ctrl, "Bắt đầu chấm", cmd=self._on_start, style="primary", size="lg", icon="player-play")
        self._btn_pause = Btn(self._ctrl, "Tạm dừng", cmd=self._on_pause, style="secondary", size="lg", icon="player-pause")
        self._btn_resume = Btn(self._ctrl, "Tiếp tục", cmd=self._on_resume, style="primary", size="lg", icon="player-play")
        self._btn_stop = Btn(self._ctrl, "Dừng", cmd=self._on_stop, style="danger", size="lg", icon="player-stop")
        self._more_btn = Btn(act, icon="rotate", cmd=self._regrade_menu, style="secondary", size="lg", tooltip="Rejudge")
        self._more_btn.pack(side="right", padx=(0, 8))
        Btn(act, icon="file-spreadsheet", cmd=self._export_excel, style="excel", size="lg", tooltip="Xuất Excel").pack(side="right", padx=(0, 8))

        src = Card(c, pad=0)
        src.pack(fill="x", pady=(0, 6))
        row = tk.Frame(src.body, bg=t["bg_panel"])
        row.pack(fill="x", padx=px(14), pady=px(4))
        self._src_stu = self._source_block(row, "folder", "Bài làm", self._pick_submission_root,
                                           self._refresh_students, "Chọn thư mục")
        tk.Frame(row, bg=t["border"], width=1).pack(side="left", fill="y", padx=px(14))
        self._src_test = self._source_block(row, "database", "Bộ test", self._test_source_menu,
                                            self._refresh_tests, "Chọn bộ test", menu=True)

        self._prog_row = tk.Frame(c, bg=t["border"], height=px(36))
        self._prog_row.pack_propagate(False)
        progress_header = tk.Frame(self._prog_row, bg=t["bg_panel"])
        progress_header.pack(fill="x", padx=1, pady=(1, 0))
        self._progress_label = tk.Label(progress_header, text="Tiến trình chấm", width=15,
                                        bg=t["bg_panel"], fg=t["fg_sec"], font=font("small_b"), anchor="w")
        self._progress_label.pack(side="left", padx=(px(10), px(8)), pady=px(4))
        self._progressbar = ttk.Progressbar(progress_header, maximum=100, mode="determinate",
                                            style="Testora.Horizontal.TProgressbar")
        self._progressbar.pack(side="left", fill="x", expand=True, pady=px(7))
        self._progress_count_lbl = tk.Label(progress_header, text="0/0 bài", width=11,
                                            bg=t["bg_panel"], fg=t["fg_sec"], font=font("caption"), anchor="e")
        self._progress_count_lbl.pack(side="left", padx=(px(10), px(5)))
        self._progress_percent_lbl = tk.Label(progress_header, text="0%", width=4,
                                              bg=t["bg_panel"], fg=t["fg_bright"], font=font("small_b"), anchor="e")
        self._progress_percent_lbl.pack(side="left", padx=(0, px(10)))
        self._task_row = tk.Frame(self._prog_row, bg=t["bg_panel"])
        prow = self._task_row

        def status_divider(parent):
            tk.Frame(parent, bg=t["border"], width=1, height=px(22)).pack(
                side="left", padx=px(8), pady=px(10))

        def status_icon(parent, name, color=None):
            tk.Label(parent, text=icon_char(name), bg=t["bg_panel"],
                     fg=color or t["fg_muted"], font=icon_font(12)).pack(side="left", padx=(px(10), px(5)))

        status_icon(prow, "user")
        self._student_lbl = tk.Label(prow, text="", width=20, bg=t["bg_panel"], fg=t["fg_bright"],
                                     font=font("small_b"), anchor="w")
        self._student_lbl.pack(side="left")
        status_divider(prow)

        status_icon(prow, "file-code", t["fg_accent"])
        self._problem_lbl = tk.Label(prow, text="", width=14, bg=t["bg_panel"], fg=t["fg_sec"],
                                     font=font("small_b"), anchor="w")
        self._problem_lbl.pack(side="left")
        status_divider(prow)

        status_icon(prow, "flask")
        self._test_index_lbl = tk.Label(prow, text="", bg=t["bg_panel"], fg=t["fg_accent"],
                                        font=font("caption_b"), anchor="w")
        self._test_index_lbl.pack(side="left")
        self._test_name_lbl = tk.Label(prow, text="", width=18, bg=t["bg_panel"], fg=t["fg_muted"],
                                       font=font("small"), anchor="w")
        self._test_name_lbl.pack(side="left", padx=(px(7), 0))

        self._task_status_frame = tk.Frame(prow, bg=t["bg_panel"], width=px(220))
        self._task_status_frame.pack(side="right", fill="y", padx=(px(8), px(12)))
        self._task_status_frame.pack_propagate(False)
        self._task_state_icon = tk.Label(self._task_status_frame, text=icon_char("circle-dashed"), bg=t["bg_panel"],
                                         fg=t["fg_muted"], font=icon_font(12))
        self._task_state_icon.pack(side="right", padx=(px(7), 0))
        self._task_state_lbl = tk.Label(self._task_status_frame, text="Sẵn sàng chấm", width=21, bg=t["bg_panel"],
                                        fg=t["fg_sec"], font=font("small_b"), anchor="e")
        self._task_state_lbl.pack(side="right", fill="x", expand=True)

        from ..widgets import Tooltip
        self._task_tooltips = {
            self._student_lbl: (Tooltip(self._student_lbl, ""), lambda: self._full_student),
            self._problem_lbl: (Tooltip(self._problem_lbl, ""), lambda: self._full_problem),
            self._test_name_lbl: (Tooltip(self._test_name_lbl, ""), lambda: self._full_test),
            self._task_state_lbl: (Tooltip(self._task_state_lbl, ""), lambda: self._task_status_detail or self._session_error),
        }
        self._sync_task_row_visibility()

        self._board_holder = tk.Frame(c, bg=t["bg_root"])
        self._board_holder.pack(fill="both", expand=True)
        self._board_wrap = Card(self._board_holder, pad=0)
        bw = self._board_wrap.body
        tb = tk.Frame(bw, bg=t["bg_panel"])
        tb.pack(fill="x", padx=px(16), pady=(px(6), px(6)))
        tk.Label(tb, text=icon_char("search"), font=icon_font(13), fg=t["fg_muted"], bg=t["bg_panel"]).pack(side="left", padx=(0, 5))
        self._sb_search = tk.StringVar()
        eb = entry(tb, self._sb_search, width=12, dense=True)
        eb.pack(side="left", padx=(0, 8))
        eb.bind_entry("<KeyRelease>", lambda ev: self._refresh_scoreboard())
        self._sb_verdict_filter = tk.StringVar(value="Tất cả")
        choice(tb, self._sb_verdict_filter, VERDICT_FILTER, width=10, command=self._refresh_scoreboard, dense=True).pack(side="left")
        HelpDot(tb, "Bấm đúp ô điểm để xem chi tiết hoặc mở mã nguồn nếu chưa chấm. Chuột phải để Rejudge / xóa điểm.",
                bg=t["bg_panel"]).pack(side="left", padx=(6, 0))
        stats = tk.Frame(tb, bg=t["bg_panel"])
        stats.pack(side="right")
        self._tile_students = Stat(stats, "học sinh", "0", bg=t["bg_panel"], value_role="subheading", label_role="caption")
        self._tile_problems = Stat(stats, "bài", "0", bg=t["bg_panel"], value_role="subheading", label_role="caption")
        self._tile_graded = Stat(stats, "có kết quả", "0 / 0", bg=t["bg_panel"], value_role="subheading", label_role="caption")
        self._tile_avg = Stat(stats, "điểm TB", "-", bg=t["bg_panel"], value_role="subheading", label_role="caption")
        for i, s_ in enumerate((self._tile_students, self._tile_problems, self._tile_graded, self._tile_avg)):
            s_.pack(side="left", padx=(0 if i == 0 else px(16), 0))
        self._sb_grid = DataGrid(bw, [], row_h=44, header_h=36, on_click=self._on_sb_click, on_dclick=self._on_sb_dclick,
                                 on_rclick=self._on_sb_rclick, on_header=self._on_sb_header, zebra=False)
        self._sb_grid.pack(fill="both", expand=True, padx=px(16), pady=(0, px(14)))
        self._board_onboard = tk.Frame(self._board_holder, bg=t["bg_panel"], highlightthickness=1, highlightbackground=t["border"])
        ob = tk.Frame(self._board_onboard, bg=t["bg_panel"])
        ob.place(relx=0.5, rely=0.45, anchor="center")
        self._onboard_msg = EmptyState(ob, "trophy", "Chưa có gì để chấm", "", bg=t["bg_panel"])
        self._onboard_msg.pack()
        r = tk.Frame(ob, bg=t["bg_panel"])
        r.pack(pady=(20, 0))
        self._ob_stu = Btn(r, "Chọn thư mục bài làm", cmd=self._pick_submission_root, style="primary", size="lg", icon="folder-open", bg=t["bg_panel"])
        self._ob_stu.pack(side="left", padx=6)
        self._ob_test = Btn(r, "Chọn bộ test", cmd=lambda: self._test_source_menu(self._ob_test), style="primary", size="lg", icon="database", bg=t["bg_panel"])
        self._ob_test.pack(side="left", padx=6)

    def _source_block(self, parent, ic, label, change_cmd, refresh_cmd, empty_text, menu=False) -> dict:
        t = T()
        f = tk.Frame(parent, bg=t["bg_panel"])
        f.pack(side="left", fill="x", expand=True)
        tile = tk.Frame(f, bg=blend(t["bg_panel"], t["accent"], 0.11), width=px(26), height=px(26))
        tile.pack(side="left")
        tile.pack_propagate(False)
        tk.Label(tile, text=icon_char(ic), font=icon_font(13), fg=t["fg_accent"], bg=tile.cget("bg")).place(relx=.5, rely=.5, anchor="center")
        col = tk.Frame(f, bg=t["bg_panel"])
        col.pack(side="left", padx=(px(10), 0), fill="x", expand=True)
        tk.Label(col, text=label, bg=t["bg_panel"], fg=t["fg_muted"], font=font("caption")).pack(anchor="w")
        val = tk.Label(col, text=empty_text, bg=t["bg_panel"], fg=t["fg_bright"], font=font("small_b"), anchor="w")
        val.pack(anchor="w", fill="x")
        btns = tk.Frame(f, bg=t["bg_panel"])
        btns.pack(side="right")
        ch = Btn(btns, "Đổi", cmd=(lambda: change_cmd(ch)) if menu else change_cmd, style="secondary", size="sm", bg=t["bg_panel"])
        ch.pack(side="left")
        Btn(btns, icon="refresh", cmd=refresh_cmd, style="quiet", size="sm", tooltip="Cập nhật", bg=t["bg_panel"]).pack(side="left", padx=(4, 0))
        return {"value": val, "empty": empty_text}

    def _test_source_menu(self, anchor):
        items = []
        if self._reuse_tests or self._reuse_provider:
            items.append(("Bộ test vừa tạo", self._quick_setup_from_reuse))
        items += [("Bộ test đã lưu", self._open_library_dialog), ("Thư mục bộ test...", self._choose_test_folder),
                  ("File ZIP...", self._choose_test_zip)]
        popup_menu(anchor, items)

    def _regrade_menu(self):
        popup_menu(self._more_btn, [("Rejudge tất cả", self._rejudge_all), None,
                                    ("Xóa toàn bộ điểm", lambda: self._clear_scores())])

    def _update_buttons(self):
        st = self._raw_status
        for b in (self._btn_start, self._btn_pause, self._btn_resume, self._btn_stop):
            b.pack_forget()
        if st in ("Running", "Scanning", "Validating"):
            self._btn_pause.pack(side="left", padx=(0, 10))
            self._btn_stop.pack(side="left")
        elif st == "Pausing":
            self._btn_stop.pack(side="left")
        elif st == "Paused":
            self._btn_resume.pack(side="left", padx=(0, 10))
            self._btn_stop.pack(side="left")
        elif st == "Stopping":
            self._btn_stop.pack(side="left")
        else:
            self._btn_start.pack(side="left")
        self._btn_stop.set_enabled(st in ("Running", "Pausing", "Paused"))
        self._sync_progress_row()

    def _sync_progress_row(self):
        active = self._raw_status in ("Running", "Scanning", "Validating", "Pausing",
                                       "Paused", "Stopping")
        visible = active or (self._raw_status == "Completed" and self._completed_progress_visible)
        try:
            if visible:
                if not self._prog_row.winfo_manager():
                    self._prog_row.pack(fill="x", pady=(0, 4), before=self._board_holder)
            elif self._prog_row.winfo_manager():
                self._prog_row.pack_forget()
        except tk.TclError:
            pass

    def _cancel_progress_hide(self):
        timer_id = self._progress_hide_after_id
        self._progress_hide_after_id = None
        if timer_id:
            try:
                self.after_cancel(timer_id)
            except tk.TclError:
                pass
            self._after_ids.discard(timer_id)

    def _show_completed_progress_briefly(self):
        self._cancel_progress_hide()
        if self._progress_total <= 0:
            self._completed_progress_visible = False
            return
        self._completed_progress_visible = True
        timer_id = None

        def hide():
            self._after_ids.discard(timer_id)
            if self._progress_hide_after_id != timer_id:
                return
            self._progress_hide_after_id = None
            self._completed_progress_visible = False
            self._sync_progress_row()

        try:
            timer_id = self.after(5000, hide)
            self._progress_hide_after_id = timer_id
            self._after_ids.add(timer_id)
        except tk.TclError:
            self._completed_progress_visible = False

    def _refresh_all(self):
        self._update_sources()
        self._refresh_scoreboard()
        self._refresh_problems()
        self._refresh_submissions()
        self._refresh_statistics()
        self._update_step_marks()
        self._sync_progress_row()

    def _update_step_marks(self):
        try:
            self.shell.mark_done("problems", bool(self.session.problems))
            has_res = any(self.session.history.values())
            self.shell.mark_done("subs", has_res)
            self.shell.mark_done("stats", has_res)
        except (tk.TclError, AttributeError):
            pass

    def _update_sources(self):
        try:
            root = self.session.config.submission_root
            n = len(self.session.students)
            self._src_stu["value"].configure(text=(self._short_path(root) + f"  ·  {n} học sinh") if root else self._src_stu["empty"])
            codes = [p.code for p in self.session.problems]
            self._src_test["value"].configure(
                text=(", ".join(codes[:3]) + (f" +{len(codes) - 3}" if len(codes) > 3 else "") +
                      f"  ·  {sum(len(p.tests) for p in self.session.problems)} test") if codes else self._src_test["empty"])
        except tk.TclError:
            pass

    @staticmethod
    def _short_path(root: str) -> str:
        trimmed = root.rstrip("/").rstrip(chr(92))
        return os.path.basename(trimmed) or root

    def _update_tiles(self, graded, total, avg):
        try:
            self._tile_students.set(str(sum(1 for s in self.session.students if getattr(s, "enabled", True))))
            probs = [p for p in self.session.problems if getattr(p, "enabled", True)]
            self._tile_problems.set(str(len(probs)))
            done = total > 0 and graded >= total
            self._tile_graded.set(f"{graded} / {total}", "ok" if done else "")
            if avg is None:
                self._tile_avg.set("-")
            else:
                top = sum(p.total_declared_score() for p in probs)
                self._tile_avg.set(f"{avg:.1f} / {top:g}" if top else f"{avg:.1f}", "ok")
        except tk.TclError:
            pass

    @staticmethod
    def _cell_style(r) -> dict:
        if r is CELL_OFF or r == CELL_OFF:
            return {"text": "Tắt", "fg": "fg_muted"}
        if r is None:
            return {"text": "Chờ chấm", "chip": "muted"}
        label = result_cell_label(r)
        v = r.verdict.value
        if v == "AC":
            tone = "ok"
        elif v in ("N/A", "PENDING"):
            tone = "muted"
        elif r.score > 1e-9:
            tone = "warn"
        else:
            tone = "bad"
        return {"text": label, "chip": tone}

    def _refresh_scoreboard(self):
        problems = self.session.problems
        if not self.session.students or not problems:
            self._board_wrap.pack_forget()
            self._prog_row.pack_forget()
            self._btn_start.set_enabled(False)
            self._board_onboard.pack(fill="both", expand=True)
            need_s, need_t = not self.session.students, not problems
            self._ob_stu.pack_forget()
            self._ob_test.pack_forget()
            if need_s:
                self._ob_stu.pack(side="left", padx=6)
            if need_t:
                self._ob_test.pack(side="left", padx=6)
            self._ob_stu.set_style("primary")
            self._ob_test.set_style("primary" if need_t and not need_s else "secondary" if need_s else "primary")
            self._update_tiles(0, 0, None)
            self._refresh_counts()
            return
        self._board_onboard.pack_forget()
        self._btn_start.set_enabled(True)
        self._board_wrap.pack(fill="both", expand=True)
        cols = [dict(id="on", title="Chấm", kind="check", align="center", min=70),
                dict(id="student", title="Học sinh", kind="bold", flex=2, sortable=True, min=180, max=340)]
        for p in problems:
            enabled = getattr(p, "enabled", True)
            cols.append(dict(id="p:" + p.code, title=p.code if enabled else f"{p.code} (tắt)", align="center",
                             sortable=True, min=90, max=150, flex=1))
        cols.append(dict(id="total", title="Tổng", kind="title", align="e", sortable=True, min=90))
        self._sb_grid.set_columns(cols)
        self._sb_pcols = {"p:" + p.code: p.code for p in problems}

        data = rank_students(self.session)
        students_by_name = {student.name: student for student in self.session.students}
        ranked = sorted([d for d in data if d.get("enabled", True)], key=lambda d: -d["total_score"])
        rank_of, last, pos = {}, None, 0
        for i, d in enumerate(ranked, 1):
            if d["total_score"] != last:
                pos, last = i, d["total_score"]
            rank_of[d["student"]] = pos
        search = self._sb_search.get().strip().lower()
        vf = self._sb_verdict_filter.get()
        rows, graded, total_cells, sums, scored = [], 0, 0, 0.0, 0
        for d in data:
            enabled = d.get("enabled", True)
            if enabled:
                for p in problems:
                    if not getattr(p, "enabled", True):
                        continue
                    total_cells += 1
                    r = d["cells"].get(p.code)
                    if r is not None and r != CELL_OFF and r.verdict.value != "PENDING":
                        graded += 1
                if any(d["cells"].get(p.code) not in (None, CELL_OFF) for p in problems):
                    sums += d["total_score"]
                    scored += 1
            if search and search not in d["student"].lower():
                continue
            if vf != "Tất cả":
                verdicts = [c.verdict.value for c in d["cells"].values() if hasattr(c, "verdict")]
                if vf not in verdicts:
                    continue
            stu = students_by_name.get(d["student"])
            label = d["student"] + (" (đã xóa khỏi nguồn)" if stu is not None and not getattr(stu, "available", True) else "")
            cells = {"on": {"kind": "check", "on": enabled},
                     "student": label, "total": (f"{d['total_score']:g}" if enabled else "-")}
            for p in problems:
                cells["p:" + p.code] = self._cell_style(d["cells"].get(p.code))
            rows.append(dict(id=d["student"], cells=cells, muted=not enabled, _score=d["total_score"],
                             _rank=rank_of.get(d["student"], 10 ** 6), _cells=d["cells"]))
        col, asc = self._sb_sort
        def keyf(r):
            if col == "rank":
                return (r["_rank"], r["id"].lower())
            if col == "student":
                return r["id"].lower()
            if col == "total":
                return r["_score"]
            code = self._sb_pcols.get(col)
            cell = r["_cells"].get(code) if code else None
            return getattr(cell, "score", -1) if cell is not None and cell != CELL_OFF else -1
        if col:
            rows.sort(key=keyf, reverse=not asc)
        self._sb_grid.set_rows(rows)
        self._sb_grid.set_sort(col, asc)
        self._update_tiles(graded, total_cells, (sums / scored) if scored else None)
        self._refresh_counts()

    def _refresh_counts(self):

        return

    def _on_sb_header(self, cid):
        if cid == "on":
            self._toggle_all_students()
            return
        cur, asc = self._sb_sort
        self._sb_sort = (cid, not asc if cur == cid else (cid != "total" and cid not in self._sb_pcols))
        self._refresh_scoreboard()

    def _on_sb_click(self, rid, cid, e):
        if cid != "on":
            return False
        student = next((s for s in self.session.students if s.name == rid), None)
        if student is None:
            return True
        student.enabled = not getattr(student, "enabled", True)
        self._log(f"{'Bật' if student.enabled else 'Tắt'} chấm '{student.name}'.", "info")
        self._refresh_scoreboard()
        return True

    def _on_sb_dclick(self, rid, cid, e):
        code = self._sb_pcols.get(cid)
        if code:
            if self.session.latest_result(rid, code):
                self._show_detail(rid, code)
            else:
                self._show_submission_source(rid, code)

    def _show_submission_source(self, student_name: str, problem_code: str):
        student = next((item for item in self.session.students if item.name == student_name), None)
        submission = next((item for item in (student.files if student else [])
                           if item.problem_code.casefold() == problem_code.casefold()), None)
        if submission is None:
            self._notify("Không tìm thấy bài nộp", "info",
                         detail=f"{student_name} · {problem_code}", timeout=4000)
            return
        try:
            with open(submission.path, "r", encoding="utf-8", errors="replace") as source:
                content = source.read()
        except OSError as exc:
            self._notify("Không đọc được mã nguồn", "error",
                         detail=f"{submission.path}\n{exc}")
            return

        dialog = Dialog(self, os.path.basename(submission.path), subtitle=f"{student_name} · {problem_code}",
                        width=900, height=700, scroll=False, modal=False)
        editor = CodeEditor(dialog.body, lang="python" if submission.lang == "python" else "cpp")
        editor.pack(fill="both", expand=True)
        editor.set(content)
        editor.text.configure(state="disabled")
        dialog.add_buttons(primary=("Đóng", dialog.close))

    def _on_sb_rclick(self, rid, cid, e):
        item = rid
        problem_code = self._sb_pcols.get(cid)
        m = tk.Menu(self, tearoff=0)
        if problem_code:
            m.add_command(label=f"Chi tiết {problem_code}", command=lambda: self._show_detail(item, problem_code))
            m.add_command(label=f"Rejudge {problem_code} (học sinh này)",
                          command=lambda: self._do_rejudge(lambda: self.manager.rejudge_student_problem(item, problem_code)))
            m.add_command(label=f"Rejudge {problem_code} (tất cả)",
                          command=lambda: self._do_rejudge(lambda: self.manager.rejudge_problem_all(problem_code)))
            m.add_command(label=f"Thiết lập test {problem_code}", command=lambda: self._open_test_config_dialog(problem_code))
            m.add_separator()
            m.add_command(label=f"Xóa điểm {problem_code} (học sinh này)", command=lambda: self._clear_scores(student=item, problem=problem_code))
            m.add_command(label=f"Xóa điểm {problem_code} (tất cả)", command=lambda: self._clear_scores(problem=problem_code))
            m.add_separator()
        m.add_command(label="Rejudge tất cả bài của học sinh", command=lambda: self._do_rejudge(lambda: self.manager.rejudge_student_all(item)))
        m.add_command(label="Xóa điểm của học sinh", command=lambda: self._clear_scores(student=item))
        m.add_command(label="Lịch sử nộp bài", command=lambda: self._show_history(item, problem_code))
        m.add_separator()
        m.add_command(label="Xóa toàn bộ điểm", command=self._clear_scores)
        m.tk_popup(e.x_root, e.y_root)

    def _toggle_all_students(self):
        if not self.session.students:
            return
        select_all = not all(getattr(s, "enabled", True) for s in self.session.students)
        for s in self.session.students:
            s.enabled = select_all
        self._log("Đã chọn tất cả học sinh." if select_all else "Đã bỏ chọn tất cả học sinh.", "info")
        self._refresh_scoreboard()

    def _page_problems(self):
        t = T()
        c, act = self.shell.add_page("problems", "Bài & test")
        add = Btn(act, "Thêm bộ test", cmd=lambda: self._test_source_menu(add), style="primary", size="lg", icon="plus")
        add.pack(side="right")
        row = tk.Frame(c, bg=t["bg_root"])
        row.pack(fill="x", pady=(0, 12))
        Btn(row, "Thiết lập bài", cmd=self._config_selected_problem, style="secondary", icon="adjustments").pack(side="left")
        Btn(row, "Thiết lập từng test", cmd=self._config_selected_tests, style="secondary", icon="list-details").pack(side="left", padx=8)
        Btn(row, "Cập nhật", cmd=self._refresh_tests, style="quiet", icon="refresh").pack(side="left")
        Btn(row, "Bỏ bài", cmd=self._remove_selected_problem, style="quiet_danger", icon="trash").pack(side="right")
        cols = [dict(id="enabled", title="Chấm", kind="check", align="center", min=64),
                dict(id="code", title="Bài", kind="bold", min=110),
                dict(id="tests", title="Test", align="center"),
                dict(id="tl", title="Time limit", align="center"),
                dict(id="ml", title="Memory", align="center"),
                dict(id="io", title="Input / Output", flex=2, max=300),
                dict(id="checker", title="Checker", flex=2, max=300),
                dict(id="score", title="Điểm", align="center", kind="bold"),
                dict(id="source", title="Nguồn", kind="chip", align="center", min=110)]
        self._prob_grid = DataGrid(c, cols, row_h=54, header_h=46, on_click=self._on_prob_click,
                                   empty=("list-check", "Chưa có bộ test"), on_dclick=lambda rid, cid, e: self._open_problem_config_dialog(rid))
        self._prob_grid.pack(fill="both", expand=True)

    def _selected_problem_code(self) -> Optional[str]:
        sel = self._prob_grid.selection()
        return sel[0] if sel else None

    def _config_selected_problem(self):
        if not self.session.problems:
            self._notify("Chưa có bộ test", "warning")
            return
        code = self._selected_problem_code()
        if not code and len(self.session.problems) > 1:
            self._notify("Chọn một bài trước", "info", timeout=3000)
            return
        self._open_problem_config_dialog(code or self.session.problems[0].code)

    def _config_selected_tests(self):
        if not self.session.problems:
            self._notify("Chưa có bộ test", "warning")
            return
        code = self._selected_problem_code()
        if not code and len(self.session.problems) > 1:
            self._notify("Chọn một bài trước", "info", timeout=3000)
            return
        self._open_test_config_dialog(code or self.session.problems[0].code)

    def _refresh_problems(self):
        rows = []
        for p in self.session.problems:
            in_desc = "stdin" if p.use_stdin else p.get_input_filename()
            out_desc = "stdout" if p.use_stdout else p.get_output_filename()
            enabled = getattr(p, "enabled", True)
            rows.append(dict(id=p.code, muted=not enabled, cells=dict(
                enabled={"kind": "check", "on": enabled}, code=p.code, tests=str(len(p.tests)),
                tl=f"{p.time_limit:g}s", ml=f"{p.memory_limit} MB", io=f"{in_desc}  ->  {out_desc}",
                checker=CHECKER_LABEL.get(p.checker.kind, p.checker.kind), score=f"{p.total_declared_score():g}",
                source={"text": SOURCE_LABEL.get(p.source_kind, p.source_kind), "chip": "info"})))
        self._prob_grid.set_rows(rows)

    def _on_prob_click(self, rid, cid, e):
        if cid != "enabled":
            return False
        prob = next((p for p in self.session.problems if p.code == rid), None)
        if prob is None:
            return True
        prob.enabled = not getattr(prob, "enabled", True)
        self._log(f"{'Bật' if prob.enabled else 'Tắt'} chấm bài '{prob.code}'.", "info")
        self._refresh_problems()
        self._refresh_scoreboard()
        return True

    def _remove_selected_problem(self):
        selected = self._prob_grid.selection()
        if not selected:
            self._notify("Chọn một bài trước", "info", timeout=3000)
            return
        if self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING):
            self._notify("Đang chấm", "warning", detail="Dừng trước khi bỏ bài.")
            return
        code = selected[0]
        if not messagebox.askyesno("Bỏ bài", f"Bỏ bài '{code}' khỏi phiên chấm?", parent=self):
            return
        self.session.problems = [p for p in self.session.problems if p.code != code]
        self._log(f"Đã bỏ bài '{code}'.", "success")
        self._refresh_all()

    def _page_subs(self):
        c, act = self.shell.add_page("subs", "Bài nộp")
        cols = [dict(id="student", title="Học sinh", kind="bold", flex=2, min=180, max=320),
                dict(id="problem", title="Bài", align="center", min=100),
                dict(id="lang", title="Ngôn ngữ", align="center"),
                dict(id="verdict", title="Kết quả", kind="chip", align="center", min=110),
                dict(id="score", title="Điểm", kind="big", align="center"),
                dict(id="time", title="Thời gian (s)", align="e")]
        self._sub_grid = DataGrid(c, cols, row_h=54, header_h=46, empty=("file-code", "Chưa có bài nộp nào được chấm"),
                                  on_dclick=lambda rid, cid, e: self._on_sub_open(rid))
        self._sub_grid.pack(fill="both", expand=True)
        self._sub_keys = {}

    def _refresh_submissions(self):
        rows, self._sub_keys = [], {}
        for lst in self.session.history.values():
            for r in lst:
                if not r.is_latest:
                    continue
                rid = f"{r.student}|{r.problem}"
                self._sub_keys[rid] = (r.student, r.problem)
                v = r.verdict.value
                tone = "ok" if v == "AC" else ("muted" if v in ("N/A", "PENDING") else ("warn" if r.score > 1e-9 else "bad"))
                rows.append(dict(id=rid, cells=dict(student=r.student, problem=r.problem, lang=r.lang,
                                                    verdict={"text": v, "chip": tone}, score=f"{r.score:g}",
                                                    time=f"{_time_seconds(r.total_time_ms)} s")))
        self._sub_grid.set_rows(rows)

    def _on_sub_open(self, rid):
        pair = self._sub_keys.get(rid)
        if pair:
            self._show_detail(pair[0], pair[1])

    def _page_stats(self):
        c, act = self.shell.add_page("stats", "Thống kê")
        cols = [dict(id="problem", title="Bài", kind="bold", min=110), dict(id="subs", title="Bài nộp", align="center"),
                dict(id="ac", title="AC", kind="chip", align="center"), dict(id="wa", title="WA", kind="chip", align="center"),
                dict(id="tle", title="TLE", kind="chip", align="center"), dict(id="mle", title="MLE", kind="chip", align="center"),
                dict(id="re", title="RE", kind="chip", align="center"), dict(id="ce", title="CE", kind="chip", align="center"),
                dict(id="avg", title="Điểm TB", kind="big", align="center"), dict(id="acrate", title="Tỉ lệ AC", kind="bold", align="e")]
        self._stat_grid = DataGrid(c, cols, row_h=54, header_h=46, empty=("chart-bar", "Chưa có thống kê"))
        self._stat_grid.pack(fill="both", expand=True)

    def _refresh_statistics(self):
        rows = []
        for p in self.session.problems:
            results = [self.session.latest_result(s.name, p.code) for s in self.session.students]
            results = [r for r in results if r]
            n = len(results) or 1
            counts = {k: 0 for k in ("AC", "WA", "TLE", "MLE", "RE", "CE")}
            for r in results:
                if r.verdict.value in counts:
                    counts[r.verdict.value] += 1
            avg = sum(r.score for r in results) / n if results else 0
            acrate = counts["AC"] / n * 100 if results else 0


            cells = {k.lower(): {"text": str(c), "chip": VERDICT_COLOR_KEY[k] if c else "muted"}
                     for k, c in counts.items()}
            rows.append(dict(id=p.code, cells=dict(
                problem=p.code, subs=str(len(results)), **cells,
                avg=f"{avg:.1f}", acrate=f"{acrate:.0f}%")))
        self._stat_grid.set_rows(rows)


    def _fingerprint(self):

        s = self.session
        stu = tuple((x.name, getattr(x, "enabled", True), len(x.files), getattr(x, "available", True))
                    for x in s.students)
        prob = tuple((p.code, getattr(p, "enabled", True), len(p.tests), sum(1 for t in p.tests if t.enabled),
                      p.time_limit, p.memory_limit, p.use_stdin, p.use_stdout, p.checker.kind, p.max_score)
                     for p in s.problems)
        res = tuple((k, len(v), (v[-1].verdict.value, v[-1].score, getattr(v[-1], "timestamp", 0)) if v else None)
                    for k, v in sorted(s.history.items()))
        return (stu, prob, res, self._raw_status)

    def _apply_live(self, force_page: Optional[str] = None):
        try:
            self._update_sources()
            self._refresh_scoreboard()
            page = force_page or self.shell.current
            if page == "problems":
                self._refresh_problems()
            elif page == "subs":
                self._refresh_submissions()
            elif page == "stats":
                self._refresh_statistics()
            self._update_step_marks()
        except (tk.TclError, AttributeError):
            pass

    def _watch_live(self):
        if self._closing:
            return
        try:
            if not self.winfo_exists():
                return
            fp = self._fingerprint()
            if fp != self._last_fp:
                self._last_fp = fp
                self._apply_live()
        except tk.TclError:
            return
        except Exception:
            pass
        self._later(300, self._watch_live)

    @staticmethod
    def _disk_signature(paths, limit: int = 4000):
        sig, n = [], 0
        for p in paths:
            try:
                if os.path.isfile(p):
                    st = os.stat(p)
                    sig.append((p, st.st_mtime_ns, st.st_size))
                    continue
                for dp, dn, fn in os.walk(p):
                    sig.append((dp, len(dn), len(fn)))
                    for f in fn:
                        fpath = os.path.join(dp, f)
                        try:
                            st = os.stat(fpath)
                        except OSError:
                            continue
                        sig.append((fpath, st.st_mtime_ns, st.st_size))
                        n += 1
                        if n >= limit:
                            return tuple(sorted(sig, key=lambda x: str(x[0])))
            except OSError:
                sig.append((p, None, None))
        return tuple(sorted(sig, key=lambda x: str(x[0])))

    def _watch_disk(self):

        if self._closing:
            return
        try:
            if not self.winfo_exists():
                return
            if self._raw_status not in ("Running", "Scanning", "Validating", "Paused", "Stopping"):
                root = self.session.config.submission_root
                if root and os.path.isdir(root):
                    sig = self._disk_signature([root])
                    if self._sig_stu is None:
                        self._sig_stu = sig
                    elif sig != self._sig_stu:
                        self._sig_stu = None
                        self._log("Bài làm có thay đổi - tự cập nhật.", "info")
                        self._refresh_students(silent=True)
                paths = sorted({p.source_ref for p in self.session.problems
                                if getattr(p, "source_kind", "") == "uploaded" and p.source_ref and os.path.exists(p.source_ref)})
                if paths:
                    sig = self._disk_signature(paths)
                    if self._sig_test is None:
                        self._sig_test = sig
                    elif sig != self._sig_test:
                        self._sig_test = None
                        self._log("Bộ test có thay đổi - tự cập nhật.", "info")
                        self._refresh_tests(silent=True)
        except tk.TclError:
            return
        except Exception:
            pass
        self._later(3000, self._watch_disk)

    def _open_library_dialog(self):
        libs = testset_store.list_testsets()
        dlg = Dialog(self, "Bộ test đã lưu", width=900, height=560, scroll=False)
        t = T()
        cols = [dict(id="code", title="Bài", kind="bold", min=120), dict(id="n", title="Test", align="center"),
                dict(id="tl", title="Time limit", align="center"), dict(id="ml", title="Memory", align="center"),
                dict(id="checker", title="Checker", flex=1), dict(id="score", title="Điểm", align="center")]
        rows = [dict(id=str(i), cells=dict(code=it["code"], n=str(it["num_tests"]), tl=f"{it['time_limit']:g}s",
                                           ml=f"{it['memory_limit']} MB", checker=CHECKER_LABEL.get(it["checker"], it["checker"]),
                                           score=f"{it['max_score']:g}")) for i, it in enumerate(libs)]
        grid = DataGrid(dlg.body, cols, row_h=50, header_h=44, multi=True, empty=("database", "Thư viện trống"))
        grid.pack(fill="both", expand=True)
        grid.set_rows(rows)

        def confirm():
            sel = [libs[int(i)]["code"] for i in grid.selection()]
            if not sel:
                dlg.notice.show("Chọn ít nhất một bộ test", "warning")
                return
            dlg.close()
            problems = [p for p in (testset_store.load_testset(code) for code in sel) if p]
            if problems:
                self._merge_problems(problems)
                self._log(f"Đã dùng {len(problems)} bộ test: {', '.join(sel)}", "success")
                self._refresh_all()
                self._notify(f"Đã thêm {len(problems)} bài", "success", timeout=4000)

        def delete_selected():
            selected = [libs[int(i)]["code"] for i in grid.selection()]
            if not selected:
                dlg.notice.show("Chọn bộ test cần xóa", "warning")
                return
            if not messagebox.askyesno("Xóa bộ test", "Xóa khỏi thư viện: " + ", ".join(selected) + "?", parent=dlg):
                return
            for code in selected:
                testset_store.delete_testset(code)
            dlg.close()
            self._open_library_dialog()

        dlg.add_buttons(primary=("Dùng bộ test", confirm), secondary=("Đóng", dlg.close),
                        extra=[("Xóa", delete_selected)])

    def _open_test_config_dialog(self, problem_code: Optional[str] = None):
        if not self.session.problems:
            self._notify("Chưa có bộ test", "warning", step="problems")
            return
        problems = self.session.problems
        if problem_code:
            problems = [p for p in problems if p.code == problem_code]
            if not problems:
                return
        t = T()
        dlg = Dialog(self, f"Test của {problems[0].code}" if len(problems) == 1 else "Test",
                     subtitle="Đúp tiêu đề Chấm để bật/tắt tất cả. Đúp tên test để xem Input/Output; đúp ô Điểm, Time hoặc Memory để sửa.",
                     width=980, height=680, scroll=False)
        nb = ttk.Notebook(dlg.body) if len(problems) > 1 else None
        if nb:
            nb.pack(fill="both", expand=True)
        for problem in problems:
            frame = tk.Frame(nb if nb else dlg.body, bg=t["bg_panel"])
            if nb:
                nb.add(frame, text=problem.code)
            else:
                frame.pack(fill="both", expand=True)
            cols = [dict(id="enabled", title="Chấm", kind="check", align="center", min=64),
                    dict(id="test", title="Test", kind="bold", flex=1, min=140),
                    dict(id="status", title="Trạng thái", kind="chip", align="center", min=120),
                    dict(id="score", title="Điểm", align="center", min=90),
                    dict(id="time", title="Thời gian (s)", align="center", min=120),
                    dict(id="memory", title="Bộ nhớ (MB)", align="center", min=120)]

            def build_rows(pr=problem):
                return [dict(id=x.name, muted=not x.enabled, cells=dict(
                    enabled={"kind": "check", "on": x.enabled}, test=x.name,
                    status={"text": "Sẵn sàng" if x.available else "Không còn", "chip": "ok" if x.available else "bad"},
                    score=f"{x.score:g}" if x.score else "-", time=f"{x.time_limit:g}" if x.time_limit else "-",
                    memory=str(x.memory_limit) if x.memory_limit else "-")) for x in pr.tests]
            holder = {}

            def on_click(rid, cid, e, pr=problem, h=holder):
                if cid != "enabled":
                    return False
                test = next((c for c in pr.tests if c.name == rid), None)
                if test:
                    test.enabled = not test.enabled
                    h["g"].set_rows(build_rows(pr))
                    self.after_idle(self._refresh_scoreboard)
                    self.after_idle(self._refresh_problems)
                return True

            header_click = {"after": None}

            def on_header(cid, pr=problem, h=holder, pending=header_click):


                if cid != "enabled":
                    return
                timer = pending.get("after")
                if timer is not None:
                    try:
                        self.after_cancel(timer)
                    except tk.TclError:
                        pass
                    pending["after"] = None
                    enable_all = any(not test.enabled for test in pr.tests)
                    for test in pr.tests:
                        test.enabled = enable_all
                    h["g"].set_rows(build_rows(pr))
                    self._refresh_scoreboard()
                    self._refresh_problems()
                    return
                try:
                    pending["after"] = self.after(350, lambda: pending.update(after=None))
                except tk.TclError:
                    pending["after"] = None

            def on_dclick(rid, cid, e, pr=problem, h=holder):
                if cid == "test":
                    test = next((c for c in pr.tests if c.name == rid), None)
                    if not test:
                        return
                    try:
                        input_data, output_data = test.read_data()
                    except OSError as exc:
                        self._notify("Không đọc được test", "error", detail=str(exc))
                        return
                    view = Dialog(self, f"Input / Output · {pr.code} · {test.name}",
                                  subtitle="Dữ liệu tham chiếu của test", width=1040, height=680, scroll=False)
                    columns = tk.Frame(view.body, bg=t["bg_panel"])
                    columns.pack(fill="both", expand=True)
                    columns.rowconfigure(0, weight=1)
                    columns.columnconfigure(0, weight=1, uniform="test-data")
                    columns.columnconfigure(1, weight=1, uniform="test-data")
                    for column, (title, content) in enumerate((("Input", input_data), ("Output mong đợi", output_data))):
                        pane = tk.Frame(columns, bg=t["bg_panel"])
                        pane.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 8 if column == 0 else 0))
                        tk.Label(pane, text=title, bg=t["bg_panel"], fg=t["fg_bright"], font=font("body_b")).pack(anchor="w", pady=(0, 6))
                        box_frame, box = text_box(pane, height=24, wrap="none", fg="fg_main", bg="bg_card")
                        box_frame.pack(fill="both", expand=True)

                        preview = content[:500_000]
                        set_text_safe(box, preview + ("\n\n[Đã rút gọn phần còn lại của file]" if len(content) > len(preview) else ""))
                        try:
                            box.configure(state="disabled")
                        except tk.TclError:
                            pass
                    view.add_buttons(primary=("Đóng", view.close))
                    return
                if cid not in ("score", "time", "memory"):
                    return
                g = h["g"]
                bb = g.cell_bbox(rid, cid)
                test = next((c for c in pr.tests if c.name == rid), None)
                if not bb or not test:
                    return
                cur = {"score": test.score, "time": test.time_limit, "memory": test.memory_limit}[cid]
                ent = tk.Entry(g.cv, bg=t["bg_input"], fg=t["fg_bright"], insertbackground=t["fg_bright"], justify="center",
                               relief="solid", bd=1, font=font("body"), highlightthickness=2,
                               highlightbackground=t["border_focus"], highlightcolor=t["border_focus"])
                ent.insert(0, f"{cur:g}" if cur else "")
                ent.select_range(0, "end")
                x, y, w, hh = bb
                ent.place(x=x + 6, y=y + 8, width=w - 12, height=hh - 16)

                def finish(_e=None):
                    try:
                        val = ent.get().strip()
                        num = float(val or 0)
                        if cid == "score":
                            test.score = max(0.0, num)
                            recalculate_problem_history(self.session, pr)
                        elif cid == "time":
                            test.time_limit = max(0.0, num)
                        else:
                            test.memory_limit = max(0, int(num))
                    except ValueError:
                        ent.configure(fg=t["fg_error"])
                        ent.focus_set()
                        return
                    ent.destroy()
                    g.set_rows(build_rows(pr))
                    self.after_idle(self._refresh_scoreboard)
                    self.after_idle(self._refresh_problems)
                    if cid == "score":
                        self.after_idle(self._refresh_submissions)
                        self.after_idle(self._refresh_statistics)
                ent.bind("<Return>", finish)
                ent.bind("<FocusOut>", finish)
                ent.bind("<Escape>", lambda _e: ent.destroy())
                ent.focus_set()

            g = DataGrid(frame, cols, row_h=48, header_h=44, on_click=on_click,
                         on_dclick=on_dclick, on_header=on_header,
                         empty=("flask", "Không có test"))
            holder["g"] = g
            g.pack(fill="both", expand=True, pady=(8 if nb else 0, 0))
            g.set_rows(build_rows())

        def done():
            self._refresh_problems()
            self._refresh_scoreboard()
            dlg.close()
        dlg.add_buttons(primary=("Xong", done))

    def _show_detail(self, student: str, problem: str):
        res = self.session.latest_result(student, problem)
        if res is None:
            self._notify("Chưa có kết quả", "info", detail=f"{student} · {problem}", timeout=4000)
            return
        t = T()
        v = res.verdict.value
        tone = "ok" if v == "AC" else ("muted" if v in ("N/A", "PENDING") else ("warn" if res.score > 1e-9 else "bad"))
        dlg = Dialog(self, f"{student}  ·  {problem}", width=920, height=680, scroll=False, modal=False)
        head = tk.Frame(dlg.body, bg=t["bg_panel"])
        head.pack(fill="x", pady=(0, 14))
        chip(head, v, tone, bg=t["bg_panel"]).pack(side="left")
        tk.Label(head, text=f"{res.score:g} / {res.max_score:g}", bg=t["bg_panel"], fg=t["fg_bright"], font=font("stat")).pack(side="left", padx=(18, 0))
        tk.Label(head, text=f"{_time_seconds(res.total_time_ms)} s  ·  {_memory_megabytes(res.max_memory_kb)} MB", bg=t["bg_panel"], fg=t["fg_sec"],
                 font=font("body")).pack(side="left", padx=(18, 0))
        if not res.compile_ok:
            tk.Label(dlg.body, text="Lỗi biên dịch", bg=t["bg_panel"], fg=t["fg_bright"], font=font("body_b")).pack(anchor="w", pady=(0, 6))
            fr, box = text_box(dlg.body, height=12, wrap="word", fg="fg_error")
            fr.pack(fill="both", expand=True)
            set_text_safe(box, res.compile_error or "(không có thông tin)")
            dlg.add_buttons(primary=("Đóng", dlg.close))
            return
        cols = [dict(id="test", title="Test", kind="bold", flex=1, min=120), dict(id="verdict", title="Kết quả", kind="chip", align="center", min=100),
                dict(id="score", title="Điểm", align="center"), dict(id="time", title="Thời gian (s)", align="center", min=120),
                dict(id="mem", title="Bộ nhớ (MB)", align="center", min=120), dict(id="msg", title="Ghi chú", flex=2, max=320)]
        rows = []
        for i, tr in enumerate(res.test_results):
            tv = tr.verdict.value
            tt = "ok" if tv == "AC" else ("muted" if tv in ("N/A", "PENDING") else "bad")
            rows.append(dict(id=str(i), cells=dict(test=tr.test_name, verdict={"text": tv, "chip": tt}, score=f"{tr.score:g}",
                                                    time=_time_seconds(tr.time_ms), mem=_memory_megabytes(tr.memory_kb), msg=tr.message or "")))
        g = DataGrid(dlg.body, cols, row_h=46, header_h=42, empty=("flask", "Không có test"))
        g.pack(fill="both", expand=True)
        g.set_rows(rows)

        def _open_source():
            try:
                with open(res.source_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except OSError as e:
                content = f"(Không đọc được: {e})"
            sw = Dialog(dlg, os.path.basename(res.source_path), subtitle=student, width=860, height=680, scroll=False, modal=False)
            ed = CodeEditor(sw.body, lang="python" if res.source_path.lower().endswith(".py") else "cpp")
            ed.pack(fill="both", expand=True)
            ed.set(content)
            sw.add_buttons(primary=("Đóng", sw.close))

        def _view_test():
            sel = g.selection()
            if not sel:
                self._notify("Hãy chọn một test trước", "info", timeout=3000)
                return
            tr = res.test_results[int(sel[0])]
            if self.manager is None:
                self._notify("Không thể xem chi tiết lúc này", "warn", timeout=3000)
                return
            if getattr(self, "_inspect_busy", False):
                self._notify("Đang chạy lại một test khác, vui lòng đợi", "info", timeout=2000)
                return
            self._inspect_busy = True
            self._notify(f"Đang chạy lại {tr.test_name}...", "info", timeout=2000)


            def _work(test_name=tr.test_name):
                try:
                    data = self.manager.inspect_test(student, problem, test_name)
                except Exception as e:
                    data = dict(input="", expected="", actual="", verdict="SE",
                                message=f"Lỗi khi chạy lại: {e}", time_ms=0.0, memory_kb=0)

                def _show():
                    self._inspect_busy = False
                    if getattr(self, "_closing", False):
                        return
                    if not data:
                        self._notify("Không tìm thấy dữ liệu test", "warn", timeout=4000)
                        return
                    try:
                        if not dlg.winfo_exists():
                            return
                    except tk.TclError:
                        return
                    self._show_test_detail(dlg, student, problem, test_name, data)
                try:
                    self.after(0, _show)
                except tk.TclError:
                    self._inspect_busy = False
            threading.Thread(target=_work, daemon=True).start()

        dlg.add_buttons(primary=("Đóng", dlg.close), extra=[("Xem test", _view_test), ("Xem code", _open_source)])

    def _show_test_detail(self, parent, student: str, problem: str, test_name: str, data: dict):
        t = T()
        tv = data.get("verdict", "N/A")
        tone = "ok" if tv == "AC" else ("muted" if tv in ("N/A", "PENDING") else "bad")
        vw = Dialog(parent, f"Test {test_name}", subtitle=f"{student}  ·  {problem}", width=920, height=700, scroll=False, modal=False)
        head = tk.Frame(vw.body, bg=t["bg_panel"])
        head.pack(fill="x", pady=(0, 10))
        chip(head, tv, tone, bg=t["bg_panel"]).pack(side="left")
        tk.Label(head, text=f"{_time_seconds(data.get('time_ms', 0.0))} s  ·  {_memory_megabytes(data.get('memory_kb', 0))} MB",
                 bg=t["bg_panel"], fg=t["fg_sec"], font=font("body")).pack(side="left", padx=(14, 0))
        if data.get("message"):
            msg = tk.Label(vw.body, text=data["message"], bg=t["bg_panel"],
                            fg=(t["fg_sec"] if tv == "AC" else t["fg_error"]), font=font("body"),
                            anchor="w", justify="left")
            msg.pack(fill="x", pady=(0, 10))
            vw.body.bind("<Configure>", lambda e, m=msg: m.configure(wraplength=max(240, e.width - 4)), add="+")

        exp_lines = (data.get("expected") or "").splitlines()
        act_lines = (data.get("actual") or "").splitlines()
        diff_line = None
        if tv not in ("AC", "N/A"):
            n = max(len(exp_lines), len(act_lines))
            for i in range(n):
                e = exp_lines[i] if i < len(exp_lines) else None
                a = act_lines[i] if i < len(act_lines) else None
                if e != a:
                    diff_line = i
                    break

        cols = tk.Frame(vw.body, bg=t["bg_panel"])
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=1)
        cols.columnconfigure(1, weight=1)
        cols.rowconfigure(1, weight=1)

        tk.Label(cols, text="Input", bg=t["bg_panel"], fg=t["fg_sec"], font=font("small_b")).grid(row=0, column=0, sticky="w", pady=(0, 4))
        fr_in, box_in = text_box(cols, height=8, wrap="none")
        fr_in.grid(row=1, column=0, sticky="nsew", padx=(0, 6), pady=(0, 10))
        set_text_safe(box_in, data.get("input", ""))

        tk.Label(cols, text="Đáp án đúng", bg=t["bg_panel"], fg=t["fg_sec"], font=font("small_b")).grid(row=0, column=1, sticky="w", pady=(0, 4))
        fr_exp, box_exp = text_box(cols, height=8, wrap="none")
        fr_exp.grid(row=1, column=1, sticky="nsew", padx=(6, 0), pady=(0, 10))
        set_text_safe(box_exp, data.get("expected", ""))

        tk.Label(vw.body, text="Output của bạn", bg=t["bg_panel"], fg=t["fg_sec"], font=font("small_b")).pack(anchor="w", pady=(0, 4))
        fr_act, box_act = text_box(vw.body, height=8, wrap="none")
        fr_act.pack(fill="both", expand=True)
        set_text_safe(box_act, data.get("actual", ""))

        if diff_line is not None:
            box_exp.tag_configure("diff", background=t["fg_error"], foreground=on_color(t["fg_error"]))
            box_act.tag_configure("diff", background=t["fg_error"], foreground=on_color(t["fg_error"]))
            ln = diff_line + 1
            for box in (box_exp, box_act):
                try:
                    box.tag_add("diff", f"{ln}.0", f"{ln}.end")
                    box.see(f"{ln}.0")
                except tk.TclError:
                    pass
            hint = tk.Label(vw.body, text=f"⚠ Sai khác bắt đầu từ dòng {ln}", bg=t["bg_panel"],
                             fg=t["fg_error"], font=font("small_b"))
            hint.pack(anchor="w", pady=(6, 0))

        vw.add_buttons(primary=("Đóng", vw.close))

    def _show_history(self, student: str, problem: Optional[str]):
        lst = self.session.history.get(self.session.hkey(student, problem), []) if problem else []
        dlg = Dialog(self, "Lịch sử nộp bài", subtitle=f"{student} / {problem or '-'}", width=640, height=520, scroll=False, modal=False)
        cols = [dict(id="time", title="Thời điểm", kind="bold", flex=1), dict(id="verdict", title="Kết quả", kind="chip", align="center"),
                dict(id="score", title="Điểm", align="center")]
        rows = []
        for i, r in enumerate(reversed(lst)):
            v = r.verdict.value
            rows.append(dict(id=str(i), cells=dict(time=time.strftime("%H:%M:%S %d/%m", time.localtime(r.timestamp)),
                                                   verdict={"text": v, "chip": "ok" if v == "AC" else "bad"}, score=f"{r.score:g}")))
        g = DataGrid(dlg.body, cols, row_h=46, header_h=42, empty=("history", "Chưa có lịch sử"))
        g.pack(fill="both", expand=True)
        g.set_rows(rows)
        dlg.add_buttons(primary=("Đóng", dlg.close))

    def _handle_event(self, kind: str, data: dict):
        if kind == "excel_export_result":
            self._export_in_progress = False
            if data.get("ok"):
                out = data.get("path", "")
                if not excel_export.has_openpyxl():
                    self._log("Chưa cài openpyxl - đã xuất CSV thay thế. Cài 'pip install openpyxl' để xuất .xlsx đầy đủ.", "warning")
                self._log(f"Đã xuất scoreboard: {out}", "success")
                self._notify("Đã xuất Excel", "success", detail=str(out), timeout=10000)
            else:
                self._notify("Chưa xuất được bảng điểm", "error",
                             detail=f"{data.get('error', 'Lỗi không xác định')}\nHãy đóng file Excel nếu đang mở, hoặc chọn nơi lưu khác.")
        elif kind == "log":
            self._log(data.get("msg", ""), data.get("level", "info"))
        elif kind == "status":
            raw_status = data.get("status", "")
            self._raw_status = raw_status
            if raw_status == "Completed":
                self._show_completed_progress_briefly()
            elif raw_status in ("Running", "Scanning", "Validating", "Pausing", "Paused", "Stopping"):
                self._cancel_progress_hide()
                self._completed_progress_visible = False
            else:
                self._cancel_progress_hide()
                self._completed_progress_visible = False
            if raw_status in ("Completed", "Stopped", "Error", "Idle"):
                self._active_jobs.clear()
                self._focused_job = None
                if raw_status == "Error":
                    self._session_error = data.get("error", self._session_error)
                elif raw_status in ("Completed", "Stopped", "Idle"):
                    self._session_error = ""
            self._update_current_job_label()
            self._update_buttons()
            if raw_status == "Completed":
                self._notify("Đã chấm xong", "success", action=("Xuất Excel", self._export_excel), timeout=12000)
            elif raw_status == "Error":
                self._notify("Chấm bài gặp lỗi", "error", detail="Xem Log để biết chi tiết.")
        elif kind == "progress":
            done, total = data.get("done", 0), data.get("total", 0)
            self._progress_done, self._progress_total = done, total
            self._update_progress_count()
        elif kind == "job_started":
            student, problem = data.get("student", ""), data.get("problem", "")
            self._session_error = ""
            key = (student, problem)
            self._active_jobs[key] = {"student": student, "problem": problem, "test": "", "index": 0,
                                      "total": 0, "phase": "Đang chuẩn bị"}
            self._focused_job = key
            self._update_current_job_label()
        elif kind == "source_loading":
            key = (data.get("student", ""), data.get("problem", ""))
            task = self._active_jobs.get(key)
            if task:
                task["phase"] = "Đang nạp bài"
                self._focused_job = key
            self._update_current_job_label()
        elif kind == "compile_started":
            student, problem = data.get("student", ""), data.get("problem", "")
            key = (student, problem)
            self._active_jobs.setdefault(key, {"student": student, "problem": problem})["phase"] = "Đang biên dịch"
            self._focused_job = key
            self._update_current_job_label()
        elif kind in ("compile_succeeded", "source_loaded"):
            key = (data.get("student", ""), data.get("problem", ""))
            task = self._active_jobs.get(key)
            if task:
                task["phase"] = "Biên dịch thành công" if kind == "compile_succeeded" else "Đã nạp bài"
            self._update_current_job_label()
        elif kind == "test_started":
            student, problem, test = data.get("student", ""), data.get("problem", ""), data.get("test", "")
            index, total = data.get("test_index", 0), data.get("test_total", 0)
            key = (student, problem)
            task = self._active_jobs.setdefault(key, {"student": student, "problem": problem})
            task.update(test=test, index=index, total=total, phase="Đang chạy test")
            self._focused_job = key
            self._update_current_job_label()
        elif kind == "test_phase":
            key = (data.get("student", ""), data.get("problem", ""))
            task = self._active_jobs.get(key)
            if task and (not data.get("test") or task.get("test") == data.get("test")):
                task["phase"] = data.get("phase", "")
                self._focused_job = key
            self._update_current_job_label()
        elif kind == "test_result":
            key = (data.get("student", ""), data.get("problem", ""))
            task = self._active_jobs.get(key)
            if task:
                task["phase"] = self._verdict_label(data.get("verdict", ""))
            self._update_current_job_label()
        elif kind == "submission_done":
            key = (data.get("student", ""), data.get("problem", ""))
            self._active_jobs.pop(key, None)
            if self._focused_job == key:
                self._focused_job = next(reversed(self._active_jobs), None) if self._active_jobs else None
            self._update_current_job_label()


    def _choose_test_folder(self):
        path = filedialog.askdirectory(title="Chọn thư mục chứa bộ test", parent=self)
        if path:
            self._import_test_source(path)

    def _choose_test_zip(self):
        path = filedialog.askopenfilename(title="Chọn file ZIP chứa bộ test",
                                          filetypes=[("File ZIP", "*.zip")], parent=self)
        if path:
            self._import_test_source(path)

    def _log(self, msg: str, level: str = "info"):
        level = level if level in LogPanel.LVLS else "info"
        self._log_history.append((msg, level))
        try:
            self._log_panel.log(msg, level)
        except Exception:
            pass

    def _show_feedback(self, message: str, level: str = "info"):
        self._log(message, level)
        try:
            self._notify(message, level if level in ("info", "success", "warning", "error") else "info", timeout=7000)
        except Exception:
            pass

    def _open_problem_config_dialog(self, code: Optional[str] = None):
        problems = [p for p in self.session.problems if code is None or p.code == code]
        if not problems:
            self._notify("Chưa có bài nào để thiết lập", "warning", detail="Hãy chọn nguồn bộ test trước.", step="tests")
            return
        dlg = Dialog(self, f"Thiết lập bài {problems[0].code}" if len(problems) == 1 else "Thiết lập các bài",
                     subtitle="Thiết lập mặc định thường đã đủ dùng. Chỉ đổi khi bài của học sinh đọc/ghi dữ liệu khác đi.",
                     width=780, height=740)
        t = T()
        entries = {}
        for p in problems:
            card = Card(dlg.body, title=p.code if len(problems) > 1 else "", pad=18)
            card.pack(fill="x", pady=(0, 12))
            b = card.body
            bgp = t["bg_panel"]

            tl_var = tk.StringVar(value=str(p.time_limit))
            ml_var = tk.StringVar(value=str(p.memory_limit))
            score_var = tk.StringVar(value=f"{p.max_score:g}")
            row = tk.Frame(b, bg=bgp)
            row.pack(fill="x")
            for i, (label, var, hint) in enumerate([("Thời gian tối đa (giây)", tl_var, "Mỗi test"),
                                                    ("Bộ nhớ tối đa (MB)", ml_var, "Mỗi test"),
                                                    ("Điểm tối đa của bài", score_var, "")]):
                f, s = field(row, label, hint)
                f.grid(row=0, column=i, sticky="nw", padx=(0, 24))
                entry(s, var, width=9, mono=True).pack(anchor="w")

            stdin_var = tk.BooleanVar(value=p.use_stdin)
            stdout_var = tk.BooleanVar(value=p.use_stdout)
            in_name_var = tk.StringVar(value=p.input_filename or p.get_input_filename())
            out_name_var = tk.StringVar(value=p.output_filename or p.get_output_filename())

            def io_block(title, use_std_var, std_text, file_text, name_var):
                tk.Label(b, text=title, bg=bgp, fg=t["fg_bright"], font=font("body_b")).pack(anchor="w", pady=(18, 6))
                Radio(b, std_text, use_std_var, True, bg=bgp).pack(anchor="w", pady=2)
                r = tk.Frame(b, bg=bgp)
                r.pack(anchor="w", fill="x", pady=2)
                Radio(r, file_text, use_std_var, False, bg=bgp).pack(side="left")
                ebox = entry(r, name_var, width=18, mono=True)
                ebox.pack(side="left", padx=(12, 0))

                def sync(*_):
                    try:
                        ebox.set_enabled(not use_std_var.get())
                    except tk.TclError:
                        pass
                use_std_var.trace_add("write", sync)
                sync()
            io_block("Bài của học sinh đọc dữ liệu từ đâu?", stdin_var,
                     "Luồng nhập chuẩn", "Đọc từ file:", in_name_var)
            io_block("Bài của học sinh ghi kết quả ra đâu?", stdout_var,
                     "Luồng ra chuẩn", "Ghi ra file:", out_name_var)

            checker_var = tk.StringVar(value=p.checker.kind)
            float_eps_var = tk.StringVar(value=str(p.checker.options.get("abs_tol", p.checker.float_eps)))
            checker_option_vars = {
                "case_sensitive": tk.BooleanVar(value=p.checker.options.get("case_sensitive", True)),
                "normalize_newlines": tk.BooleanVar(value=p.checker.options.get("normalize_newlines", True)),
                "trim_trailing_whitespace": tk.BooleanVar(value=p.checker.options.get("trim_trailing_whitespace", True)),
                "trim_final_newline": tk.BooleanVar(value=p.checker.options.get("trim_final_newline", True)),
                "trim_line_end": tk.BooleanVar(value=p.checker.options.get("trim_line_end", False)),
                "trim_line_start": tk.BooleanVar(value=p.checker.options.get("trim_line_start", False)),
                "collapse_whitespace": tk.BooleanVar(value=p.checker.options.get("collapse_whitespace", False)),
                "ignore_blank_lines": tk.BooleanVar(value=p.checker.options.get("ignore_blank_lines", False)),
                "trim_output": tk.BooleanVar(value=p.checker.options.get("trim_output", False)),
                "ignore_bom": tk.BooleanVar(value=p.checker.options.get("ignore_bom", False)),
            }
            checker_path_var = tk.StringVar(value=p.checker.custom_path)
            f, s = field(b, "Cách so sánh kết quả", "Mặc định bỏ qua khác biệt LF/CRLF, khoảng trắng cuối dòng và dòng xuống cuối output.")
            f.pack(fill="x", pady=(18, 0))
            choice(s, checker_var, CHECKER_OPTIONS, width=44).pack(anchor="w")
            float_box = tk.Frame(s, bg=bgp)
            tk.Label(float_box, text="Sai số tuyệt đối / tương đối mặc định", bg=bgp, fg=t["fg_sec"], font=font("small")).pack(side="left")
            entry(float_box, float_eps_var, width=12, mono=True).pack(side="left", padx=8)
            text_box = tk.Frame(s, bg=bgp)
            option_labels = [
                ("case_sensitive", "Phân biệt hoa thường"), ("normalize_newlines", "Chuẩn hóa xuống dòng"),
                ("trim_line_end", "Bỏ khoảng trắng cuối dòng"), ("trim_line_start", "Bỏ khoảng trắng đầu dòng"),
                ("collapse_whitespace", "Gộp khoảng trắng liên tiếp"), ("ignore_blank_lines", "Bỏ dòng trống"),
                ("trim_output", "Bỏ khoảng trắng hai đầu output"),
            ]
            for index, (key, label) in enumerate(option_labels):
                Check(text_box, label, checker_option_vars[key], bg=bgp).grid(row=index // 2, column=index % 2, sticky="w", padx=(0, 16), pady=2)
            bom_row = tk.Frame(s, bg=bgp)
            for label, key in (("Chuẩn hóa xuống dòng LF/CRLF", "normalize_newlines"),
                               ("Bỏ khoảng trắng cuối dòng", "trim_trailing_whitespace"),
                               ("Không phân biệt dòng xuống cuối output", "trim_final_newline"),
                               ("Bỏ qua BOM đầu file", "ignore_bom")):
                Check(bom_row, label, checker_option_vars[key], bg=bgp).pack(anchor="w", pady=2)
            path_holder = tk.Frame(b, bg=bgp)
            f2, s2 = field(path_holder, "File chương trình chấm riêng (.cpp hoặc .py)",
                           (f"Đã nạp chương trình chấm ({len(p.checker.custom_source.splitlines())} dòng)"
                            if p.checker.custom_source.strip() else "Chỉ cần khi chọn \"chương trình chấm riêng\" ở trên."))
            f2.pack(fill="x", pady=(14, 0))
            rr = tk.Frame(s2, bg=bgp)
            rr.pack(fill="x")
            entry(rr, checker_path_var, mono=True).pack(side="left", fill="x", expand=True)

            def pick_checker(pv=checker_path_var, parent=dlg):
                path = filedialog.askopenfilename(title="Chọn file chương trình chấm",
                                                  filetypes=[("C++ / Python", "*.cpp *.py")], parent=parent)
                if path:
                    pv.set(path)
            Btn(rr, "Chọn file", cmd=pick_checker, style="secondary", bg=bgp).pack(side="left", padx=(10, 0))

            def sync_checker(*_, pv=checker_var, holder=path_holder):
                if pv.get() == "float": float_box.pack(anchor="w", pady=(8, 0))
                else: float_box.pack_forget()
                if pv.get() == "text": text_box.pack(anchor="w", pady=(8, 0))
                else: text_box.pack_forget()
                if pv.get() == "exact": bom_row.pack(anchor="w", pady=(8, 0))
                else: bom_row.pack_forget()
                if pv.get() in ("custom", "custom_scoring"):
                    holder.pack(fill="x")
                else:
                    holder.pack_forget()
            checker_var.trace_add("write", sync_checker)
            sync_checker()
            tk.Label(b, text=f"Bài này có {len(p.tests)} test.", bg=bgp, fg=t["fg_sec"], font=font("small")).pack(anchor="w", pady=(16, 0))
            entries[p.code] = (tl_var, ml_var, score_var, checker_var, checker_path_var,
                               in_name_var, stdin_var, out_name_var, stdout_var)

        def apply_all():
            for p in problems:
                if p.code not in entries:
                    continue
                (tl_var, ml_var, score_var, checker_var, checker_path_var,
                 in_name_var, stdin_var, out_name_var, stdout_var) = entries[p.code]
                try:
                    p.time_limit = max(0.1, float(tl_var.get()))
                except ValueError:
                    pass
                try:
                    p.memory_limit = max(1, int(float(ml_var.get())))
                except ValueError:
                    pass
                try:
                    p.max_score = max(0.0, float(score_var.get()))
                except ValueError:
                    pass
                cpath = checker_path_var.get().strip()
                if checker_var.get() in ("custom", "custom_scoring") and cpath:
                    if not os.path.isfile(cpath):
                        dlg.notice.show("Không tìm thấy file chương trình chấm", "error",
                                        detail=f"{cpath}\nHãy bấm \"Chọn file\" để chọn lại.")
                        return
                    try:
                        with open(cpath, "r", encoding="utf-8", errors="replace") as f:
                            src = f.read()
                    except OSError as e:
                        dlg.notice.show("Không đọc được file chương trình chấm", "error", detail=str(e))
                        return
                    p.checker.custom_source = src
                    p.checker.custom_lang = "cpp" if cpath.lower().endswith(".cpp") else "python"
                    p.checker.custom_path = cpath
                    p.checker.protocol_version = 1
                    self._log(f"Đã nạp chương trình chấm từ: {cpath} ({len(src.splitlines())} dòng)", "success")
                elif not cpath:
                    p.checker.custom_path = ""
                    p.checker.custom_source = ""
                    p.checker.custom_lang = ""
                p.use_stdin = stdin_var.get()
                p.use_stdout = stdout_var.get()
                p.input_filename = "" if p.use_stdin else in_name_var.get().strip()
                p.output_filename = "" if p.use_stdout else out_name_var.get().strip()
                p.checker.kind = checker_var.get()
                for key, var in checker_option_vars.items():
                    p.checker.options[key] = bool(var.get())
                if p.checker.kind == "float":
                    try:
                        tolerance = float(float_eps_var.get())
                        if tolerance < 0 or not __import__("math").isfinite(tolerance):
                            raise ValueError()
                        p.checker.float_eps = tolerance
                        p.checker.options.update(abs_tol=tolerance, rel_tol=tolerance, tolerance_mode="combined")
                    except ValueError:
                        dlg.notice.show("Sai số không hợp lệ", "error", detail="Nhập một số hữu hạn không âm.")
                        return
                recalculate_problem_history(self.session, p)
            dlg.close()
            self._refresh_all()
            self._log("Đã cập nhật thiết lập bài.", "success")
            self._notify("Đã lưu thiết lập", "success", timeout=3000)

        dlg.add_buttons(primary=("Lưu thiết lập", apply_all), secondary=("Hủy", dlg.close))

    def _on_start(self):
        if self._raw_status in ("Running", "Pausing", "Paused", "Stopping", "Scanning", "Validating") or self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING):
            self._notify("Phiên chấm đang hoạt động", "info", timeout=2500)
            return
        report = validate_session(self.session)
        if report.errors:
            step = "board" if not self.session.students else ("problems" if not self.session.problems else None)
            self._notify("Chưa thể chấm", "error",
                         detail="\n".join("• " + e for e in report.errors[:8]) ,
                         action=("Đến đó", lambda s=step: self.shell.select(s)) if step else None)
            return
        t = T()
        dlg = Dialog(self, "Bắt đầu chấm?", subtitle="",
                     width=640, height=460 if report.warnings else 340)
        card = Card(dlg.body, pad=16)
        card.pack(fill="x")
        for label, val in [("Học sinh", report.num_students), ("Bài", report.num_problems),
                           ("Bài nộp", report.num_submissions), ("Test", report.num_tests)]:
            r = tk.Frame(card.body, bg=t["bg_panel"])
            r.pack(fill="x", pady=3)
            tk.Label(r, text=label, bg=t["bg_panel"], fg=t["fg_sec"], font=font("body")).pack(side="left")
            tk.Label(r, text=str(val), bg=t["bg_panel"], fg=t["fg_bright"], font=font("body_b")).pack(side="right")
        if report.warnings:
            tk.Label(dlg.body, text="Lưu ý", bg=t["bg_panel"], fg=t["fg_warning"],
                     font=font("body_b")).pack(anchor="w", pady=(16, 6))
            fr, box = text_box(dlg.body, height=5, wrap="word", fg="fg_main", bg="bg_card")
            fr.pack(fill="x")
            set_text_safe(box, "\n".join("• " + w for w in report.warnings[:15]))

        def go():
            dlg.close()
            self._ensure_manager()
            self._log("Bắt đầu chấm bài...", "accent")
            self.shell.notice.clear()
            self._reset_progress_state()
            def show_reset_scoreboard():
                self._refresh_scoreboard()
                self._refresh_submissions()
                self._refresh_statistics()
            self.manager.start_all(on_reset=show_reset_scoreboard)
        dlg.add_buttons(primary=("Bắt đầu chấm", go), secondary=("Quay lại", dlg.close))

    def _do_rejudge(self, fn):
        if self._raw_status in ("Running", "Pausing", "Paused", "Stopping") or self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING):
            self._notify("Phiên chấm đang hoạt động", "info", timeout=2500)
            return
        if not self._ensure_manager():
            return
        self._log("Đang chấm lại...", "info")
        self._reset_progress_state()
        fn()

    @staticmethod
    def _remove_score_records(session: JudgeSession, student: Optional[str] = None,
                              problem: Optional[str] = None) -> int:
        keys = []
        for key in session.history:
            matches_student = student is None or key.startswith(f"{student}::")
            matches_problem = problem is None or key.endswith(f"::{problem}")
            if matches_student and matches_problem:
                keys.append(key)
        for key in keys:
            session.history.pop(key, None)
        return len(keys)

    def _clear_scores(self, student: Optional[str] = None, problem: Optional[str] = None):
        if self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING):
            messagebox.showwarning("Chưa thể xóa điểm",
                                   "Hãy kết thúc lượt chấm hiện tại trước khi xóa điểm.", parent=self)
            return
        if student and problem:
            description = f"bài '{problem}' của học sinh '{student}'"
        elif student:
            description = f"tất cả điểm của học sinh '{student}'"
        elif problem:
            description = f"điểm bài '{problem}' của tất cả học sinh"
        else:
            description = "toàn bộ điểm trong phiên này"
        if not messagebox.askyesno("Xóa điểm", f"Bạn có chắc muốn xóa {description}?", parent=self):
            return
        removed = self._remove_score_records(self.session, student, problem)
        if not removed:
            self._notify("Không có điểm nào để xóa", "info", timeout=4000)
            return
        try:
            session_store.save_session(self.session)
        except Exception:
            pass
        self._refresh_scoreboard()
        self._refresh_submissions()
        self._refresh_statistics()
        self._log(f"Đã xóa {removed} kết quả: {description}.", "info")

    def _pick_submission_root(self):
        self._sig_stu = None
        path = filedialog.askdirectory(title="Chọn thư mục chứa bài làm của học sinh",
                                        parent=self)
        if not path:
            return
        students, warnings = scan_submission_root(path)
        for student in students:
            student.fingerprint = _student_fingerprint(student)
        self.session.students = students
        self.session.config.submission_root = path
        for w in warnings:
            self._log(w, "warning")
        self._log(f"Đã tìm thấy {len(students)} học sinh trong '{path}'.", "success")
        if students:
            self._notify(f"Đã tìm thấy {len(students)} học sinh", "success", timeout=4000)
        else:
            self._notify("Không thấy bài làm nào", "warning", detail="Cần thư mục riêng cho từng học sinh, ví dụ NguyenVanA/BAI1.cpp.")
        codes = infer_problem_codes(students)
        if codes:
            self._log(f"Các bài phát hiện từ bài làm: {', '.join(codes)}", "info")
        self._refresh_all()

    def _import_test_source(self, path: str):
        self._sig_test = None
        problems, warnings = self._import_test_package(path)
        for w in warnings:
            self._log(w, "warning")
        if not problems:
            detail = "\n".join(warnings) if warnings else "Không nhận diện được cặp input/output hợp lệ."
            self._notify("Không thấy bộ test hợp lệ", "warning", detail=detail)
            return

        for p in problems:
            p.source_kind = "uploaded"
            p.source_ref = path
            for test in p.tests:
                test.fingerprint = _test_fingerprint(test)
        self._merge_problems(problems)
        self._log(f"Đã nạp {len(problems)} bài từ '{path}'.", "success")
        detail = "\n".join(warnings) if warnings else ""
        self._notify(f"Đã nạp {len(problems)} bài từ bộ test", "success", detail=detail, timeout=6000)
        self._refresh_all()

    def _import_test_package(self, path: str):
        retained = None
        if os.path.isfile(path) and path.lower().endswith(".zip"):
            retained = os.path.join(self._work_dir, "test_imports", uuid.uuid4().hex)
        try:
            problems, warnings = themis_io.import_test_package(
                path, lazy=True, retained_extract_dir=retained)
        except Exception:
            if retained:
                shutil.rmtree(retained, ignore_errors=True)
            raise
        if retained:
            if problems:
                self._test_extract_dirs.append(retained)
            else:
                shutil.rmtree(retained, ignore_errors=True)
        return problems, warnings

    def _merge_problems(self, new_problems: List[JudgeProblem]):
        self._sig_test = None
        by_code = {p.code: p for p in self.session.problems}
        for np_ in new_problems:
            by_code[np_.code] = np_
        self.session.problems = list(by_code.values())

    def _refresh_students(self, silent: bool = False):
        root = self.session.config.submission_root
        if not root or not os.path.isdir(root):
            if silent:
                return
            self._notify("Chưa có thư mục bài làm", "warning",
                         detail="Bấm \"Chọn thư mục bài làm\" trước, hoặc thư mục cũ không còn tồn tại.")
            return
        fresh_students, warnings = scan_submission_root(root)
        for w in warnings:
            self._log(w, "warning")
        existing_by_name = {s.name: s for s in self.session.students}
        merged: List[Student] = []
        fresh_names = set()
        added, updated = 0, 0
        modified, restored = 0, 0
        for fs in fresh_students:
            fs.fingerprint = _student_fingerprint(fs)
            fresh_names.add(fs.name)
            old = existing_by_name.get(fs.name)
            if old is None:
                merged.append(fs)
                added += 1
            else:
                if old.fingerprint and old.fingerprint != fs.fingerprint:
                    modified += 1
                    old.warnings = [w for w in old.warnings if not w.startswith("Đã thay đổi")] + [
                        "Đã thay đổi kể từ lần chấm trước — hãy chấm lại khi cần."]
                if not getattr(old, "available", True):
                    restored += 1
                old.files = fs.files
                old.warnings = fs.warnings + [w for w in old.warnings if w.startswith("Đã thay đổi")]
                old.fingerprint = fs.fingerprint
                old.available = True
                merged.append(old)
                updated += 1
        removed = sum(1 for s in self.session.students if s.name not in fresh_names)
        self.session.students = merged
        msg = f"Đã cập nhật danh sách học sinh: thêm {added}, cập nhật {updated}, có bài đã sửa {modified}, khôi phục {restored}."
        if removed:
            msg += f" Đã bỏ {removed} học sinh không còn trong thư mục bài làm."

        (self._log(msg, "success") if silent else self._show_feedback(msg, "success"))
        self._sig_stu = None
        self._refresh_all()

    def _refresh_tests(self, silent: bool = False):
        if not self.session.problems:
            if silent:
                return
            self._notify("Chưa có bộ test nào để cập nhật", "warning", detail="Hãy chọn một nguồn bộ test trước.")
            return
        fresh_by_code: Dict[str, JudgeProblem] = {}
        fresh_codes_by_path: Dict[str, set] = {}
        uploaded_paths = {p.source_ref for p in self.session.problems
                          if getattr(p, "source_kind", "") == "uploaded" and p.source_ref}
        for path in uploaded_paths:
            if not os.path.exists(path):
                self._log(f"Làm mới test: không tìm thấy '{path}' (đã bị xoá/di chuyển) - bỏ qua.", "warning")
                continue
            probs, warns = self._import_test_package(path)
            for w in warns:
                self._log(w, "warning")
            fresh_codes_by_path[path] = {np_.code for np_ in probs}
            for np_ in probs:
                fresh_by_code[np_.code] = np_
        for p in self.session.problems:
            if getattr(p, "source_kind", "") == "existing" and p.source_ref:
                fresh = testset_store.load_testset(p.source_ref)
                if fresh:
                    fresh_by_code[p.code] = fresh

        existing_codes = {p.code for p in self.session.problems}
        updated, skipped = 0, 0
        for p in self.session.problems:
            fresh = fresh_by_code.get(p.code)
            if fresh is None:
                skipped += 1
                continue
            old_by_name = {t.name: t for t in p.tests}
            new_names = {t.name for t in fresh.tests}
            merged_tests = []
            added_tests = modified_tests = restored_tests = 0
            for new_test in fresh.tests:
                new_test.fingerprint = _test_fingerprint(new_test)
                old_test = old_by_name.get(new_test.name)
                if old_test is None:
                    merged_tests.append(new_test)
                    added_tests += 1
                    continue
                if old_test.fingerprint and old_test.fingerprint != new_test.fingerprint:
                    modified_tests += 1
                if not getattr(old_test, "available", True):
                    restored_tests += 1

                if new_test.input_path or new_test.expected_path:


                    old_test.set_data_paths(new_test.input_path, new_test.expected_path)
                else:
                    old_test.input_data = new_test.input_data
                    old_test.expected_data = new_test.expected_data
                old_test.fingerprint = new_test.fingerprint
                old_test.available = True
                merged_tests.append(old_test)
            removed_tests = 0
            for old_test in p.tests:
                if old_test.name not in new_names:
                    old_test.available = False
                    merged_tests.append(old_test)
                    removed_tests += 1
            p.tests = merged_tests
            updated += 1
            if added_tests or modified_tests or restored_tests or removed_tests:
                self._log(
                    f"{p.code}: thêm {added_tests}, thay đổi {modified_tests}, "
                    f"khôi phục {restored_tests}, đã xóa {removed_tests} test.", "info")
            if p.subtasks and set(old_by_name) != new_names:
                self._log(f"Bài '{p.code}': số/tên test đã thay đổi - kiểm tra lại các nhóm test "
                          f"(có thể còn tham chiếu tới test không còn tồn tại).", "warning")


        new_problems = []
        for path, codes in fresh_codes_by_path.items():
            for code in codes:
                if code not in existing_codes and fresh_by_code.get(code) is not None:
                    np_ = fresh_by_code[code]
                    for test in np_.tests:
                        test.fingerprint = _test_fingerprint(test)
                    np_.source_kind = "uploaded"
                    np_.source_ref = path
                    new_problems.append(np_)
                    existing_codes.add(code)
        if new_problems:
            self.session.problems = self.session.problems + new_problems
            self._log(f"Đã thêm {len(new_problems)} bài mới từ nguồn: "
                      f"{', '.join(p.code for p in new_problems)}.", "success")


        removed_problems = []
        kept_problems = []
        for p in self.session.problems:
            src = getattr(p, "source_ref", None)
            if (getattr(p, "source_kind", "") == "uploaded" and src in fresh_codes_by_path
                    and p.code not in fresh_codes_by_path[src]):
                removed_problems.append(p)
            else:
                kept_problems.append(p)
        if removed_problems:
            self.session.problems = kept_problems
            self._log(f"Đã bỏ {len(removed_problems)} bài không còn trong nguồn: "
                      f"{', '.join(p.code for p in removed_problems)}.", "warning")

        msg = f"Đã làm mới test cho {updated} bài (giữ nguyên nhóm test, cách so kết quả, giới hạn và các lựa chọn bạn đã chỉnh)."
        if new_problems:
            msg += f" Thêm mới {len(new_problems)} bài."
        if removed_problems:
            msg += f" Bỏ {len(removed_problems)} bài không còn trong nguồn."
        if skipped:
            msg += f" {skipped} bài không có nguồn gốc để làm mới (test dùng trực tiếp từ màn hình sinh test)."

        (self._log(msg, "success") if silent else self._show_feedback(msg, "success"))
        self._sig_test = None
        self._refresh_all()

    def _quick_setup_from_reuse(self):
        fresh = self._reuse_provider() if self._reuse_provider else None
        source_tests = fresh["tests"] if fresh else self._reuse_tests
        if not source_tests:
            self._notify("Chưa có bộ test vừa tạo", "warning",
                         detail="Hãy tạo xong bộ test ở màn hình tạo bộ test rồi quay lại đây.")
            return
        problem_name = fresh["problem_name"] if fresh else self._reuse_problem_name
        source_subtasks = fresh["subtasks"] if fresh else self._reuse_subtasks
        time_limit = fresh["time_limit"] if fresh else self._reuse_tl
        memory_limit = fresh["memory_limit"] if fresh else self._reuse_ml
        code = (problem_name or "BAI1").strip().upper() or "BAI1"
        tests = [JudgeTestCase(name=f"test{i+1:02d}", input_data=tc.input_data,
                                expected_data=tc.output_data or "")
                 for i, tc in enumerate(source_tests)]
        subtasks = []
        if source_subtasks:
            for sk in source_subtasks:
                names = [f"test{i+1:02d}" for i, tc in enumerate(source_tests)
                         if tc.subtask_name == sk.name]
                subtasks.append(SubtaskDef(name=sk.name, test_names=names, score=sk.score))
        problem = JudgeProblem(code=code, tests=tests, subtasks=subtasks,
                                time_limit=time_limit, memory_limit=memory_limit,
                                source_kind="uploaded")
        for test in problem.tests:
            test.fingerprint = _test_fingerprint(test)
        self._merge_problems([problem])
        self._log(f"Đã dùng {len(tests)} test vừa tạo cho bài '{code}'.", "success")
        self._notify(f"Đã dùng {len(tests)} test vừa tạo cho bài {code}", "success", timeout=6000)
        self._refresh_all()

    def _ensure_manager(self) -> bool:
        if self.manager is None:
            self.manager = JudgeManager(self.session, self._work_dir, on_event=self._on_manager_event)
        return True

    def _on_manager_event(self, kind: str, data: dict):
        self._event_q.put((kind, data))

    def _poll_events(self):
        drained = 0
        needs_results_refresh = False
        try:
            while drained < 500:
                kind, data = self._event_q.get_nowait()
                drained += 1
                self._handle_event(kind, data)


                if kind == "status" and data.get("status") in ("Completed", "Stopped", "Error"):
                    needs_results_refresh = True
        except queue.Empty:
            pass
        if needs_results_refresh:
            self._refresh_scoreboard()
            self._refresh_submissions()
            self._refresh_statistics()
        self._later(200, self._poll_events)

    def _update_current_job_label(self):
        if not self._active_jobs:
            self._full_student = ""
            self._full_problem = ""
            self._full_test = ""
            self._student_lbl.configure(text="")
            self._problem_lbl.configure(text="")
            self._test_index_lbl.configure(text="")
            self._test_name_lbl.configure(text="")
            summary = {
                "Idle": "Sẵn sàng chấm", "Scanning": "Đang chuẩn bị", "Validating": "Đang kiểm tra",
                "Running": "Đang chuyển bài", "Pausing": "Đang tạm dừng", "Paused": "Đã tạm dừng",
                "Stopping": "Đang dừng", "Completed": "Đã hoàn tất", "Stopped": "Đã dừng",
                "Error": "Lỗi hệ thống",
            }.get(self._raw_status, "Sẵn sàng chấm")
            self._task_status_detail = self._session_error or summary
            icon, color = self._phase_icon_color(summary)
            self._task_state_lbl.configure(text=self._ellipsis(summary, 22))
            self._task_state_icon.configure(text=icon_char(icon), fg=color)
            self._update_progress_count()
            for _widget, (tooltip, getter) in self._task_tooltips.items():
                tooltip.text = getter() or ""
            self._sync_task_row_visibility()
            return
        key = self._focused_job if self._focused_job in self._active_jobs else next(reversed(self._active_jobs))
        job = self._active_jobs[key]
        self._full_student = job.get("student", "")
        self._full_problem = job.get("problem", "")
        self._full_test = job.get("test", "")
        student_display = self._ellipsis(self._full_student, 20)
        problem_display = self._ellipsis(self._full_problem, 14)
        test_display = self._ellipsis(self._full_test, 18)
        self._student_lbl.configure(text=student_display)
        self._problem_lbl.configure(text=problem_display)
        index, total = job.get("index", 0), job.get("total", 0)
        self._test_index_lbl.configure(text=f"TEST {index}/{total}" if job.get("test") and total else "")
        self._test_name_lbl.configure(text=test_display)
        phase = job.get("phase", "")
        display_phase = {"Pausing": "Đang tạm dừng", "Paused": "Đã tạm dừng",
                         "Stopping": "Đang dừng tác vụ"}.get(self._raw_status, phase)
        icon, color = self._phase_icon_color(display_phase)
        self._task_state_icon.configure(text=icon_char(icon), fg=color)
        more = len(self._active_jobs) - 1
        self._task_status_detail = display_phase + (f" · {more} tác vụ khác" if more else "")
        self._task_state_lbl.configure(text=self._ellipsis(self._task_status_detail, 22))
        for _widget, (tooltip, getter) in self._task_tooltips.items():
            tooltip.text = getter() or ""
        self._sync_task_row_visibility()

    def _sync_task_row_visibility(self):

        active = bool(self._active_jobs) and self._raw_status not in (
            "Idle", "Completed", "Stopped", "Error")
        if active == self._task_row_visible:
            return
        try:
            if active:
                self._prog_row.configure(height=px(78))
                if not self._task_row.winfo_manager():
                    self._task_row.pack(fill="both", expand=True, padx=1, pady=(0, 1))
            else:
                if self._task_row.winfo_manager():
                    self._task_row.pack_forget()
                self._prog_row.configure(height=px(36))
            self._task_row_visible = active
        except tk.TclError:
            pass

    def _update_progress_count(self):
        total = max(0, int(self._progress_total or 0))
        done = max(0, min(int(self._progress_done or 0), total)) if total else 0
        percent = _progress_percent(done, total, self._raw_status)
        self._progress_count_lbl.configure(text=f"{done}/{total} bài")
        self._progress_percent_lbl.configure(text=f"{percent}%")
        labels = {
            "Idle": "Tiến trình chấm", "Scanning": "Đang chuẩn bị", "Validating": "Đang kiểm tra",
            "Running": "Đang chấm", "Pausing": "Đang tạm dừng", "Paused": "Đã tạm dừng",
            "Stopping": "Đang dừng", "Stopped": "Đã dừng chấm", "Completed": "Đã chấm xong",
            "Error": "Lỗi hệ thống",
        }
        self._progress_label.configure(text=labels.get(self._raw_status, "Tiến trình chấm"))
        self._animate_progress_to(percent)

    def _animate_progress_to(self, target: int):

        try:
            if float(self._progressbar["value"]) != float(target):
                self._progress_animation_generation += 1
                self._progressbar.configure(value=target)
        except (AttributeError, tk.TclError, ValueError):
            pass

    @staticmethod
    def _verdict_label(verdict: str) -> str:
        return {"AC": "Test đạt", "WA": "Wrong Answer", "TLE": "Timeout", "MLE": "Vượt bộ nhớ",
                "RE": "Runtime Error", "CE": "Compile Error", "SE": "Lỗi hệ thống", "N/A": "Không có bài",
                "PENDING": "Chương trình bị dừng"}.get(verdict, verdict)

    @staticmethod
    def _ellipsis(value: str, limit: int) -> str:
        return value if len(value) <= limit else value[:max(1, limit - 1)].rstrip() + "…"

    def _phase_icon_color(self, phase):
        t = T()
        if phase in ("Đang biên dịch", "Đang chạy test", "Đang so sánh output", "Đang chấm output", "Đang chuẩn bị", "Đang nạp bài",
                     "Đang sao chép input", "Đang chuyển bài", "Đang chuyển test", "Đang kiểm tra"):
            return "cpu", t["fg_accent"]
        if phase in ("Test đạt", "Biên dịch thành công", "Đã nạp bài", "Đã hoàn tất"):
            return "circle-check", t["fg_success"]
        if phase in ("Wrong Answer", "Timeout", "Vượt bộ nhớ", "Runtime Error", "Compile Error", "Lỗi hệ thống"):
            return "circle-x", t["fg_error"]
        if phase in ("Đang tạm dừng", "Đã tạm dừng", "Đang dừng", "Đang dừng tác vụ", "Đã dừng", "Đã dừng chấm"):
            return "player-pause" if "tạm dừng" in phase else "player-stop", t["fg_warning"]
        return "circle-dashed", t["fg_muted"]

    def _reset_progress_state(self):
        self._cancel_progress_hide()
        self._completed_progress_visible = False
        self._active_jobs.clear()
        self._focused_job = None
        self._progress_done = self._progress_total = 0
        self._raw_status = "Idle"
        self._session_error = ""
        self._task_status_detail = ""
        self._update_current_job_label()

    def _on_pause(self):
        if self.manager and self.session.status == JudgeStatus.RUNNING:
            self.manager.pause(); self._log("Đang yêu cầu tạm dừng chấm.", "warning")

    def _on_resume(self):
        if self.manager and self.session.status == JudgeStatus.PAUSED:
            self.manager.resume(); self._log("Đã tiếp tục chấm.", "info")

    def _on_stop(self):
        if self.manager and self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED):
            self.manager.stop(); self._log("Đang dừng chấm...", "warning")

    def _rejudge_all(self):
        if self._raw_status in ("Running", "Pausing", "Paused", "Stopping") or self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING):
            self._notify("Phiên chấm đang hoạt động", "info", timeout=2500)
            return
        if not self.session.students or not self.session.problems:
            return
        if not messagebox.askyesno("Chấm lại tất cả",
                                    "Chấm lại toàn bộ bài? (kết quả cũ vẫn được giữ trong lịch sử)",
                                    parent=self):
            return
        self._ensure_manager()
        self._log("Đang chấm lại toàn bộ...", "accent")
        self.manager.rejudge_all()

    def _new_session(self):
        if self._raw_status in ("Running", "Pausing", "Paused", "Stopping") or self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING):
            self._notify("Phiên chấm vẫn đang hoạt động", "warning",
                         detail="Hãy dừng hoặc chờ phiên hiện tại kết thúc trước khi tạo phiên mới.")
            return
        if not messagebox.askyesno("Phiên mới", "Bắt đầu phiên chấm mới? Nếu chưa lưu, phiên hiện tại sẽ không còn.",
                                    parent=self):
            return
        if self.manager:
            self.manager.shutdown()
        self._cleanup_test_extracts()
        name = simpledialog.askstring("Phiên mới", "Tên phiên:", initialvalue=f"{APP_NAME} Judge", parent=self)
        self.session = JudgeSession(name=name or f"{APP_NAME} Judge")
        self.manager = None
        self._reset_progress_state()
        self.shell.set_subtitle("board", self.session.name)
        self._refresh_all()
        self._log("Đã tạo phiên mới.", "success")

    def _save_session(self):
        default_name = f"{self.session.name.replace(' ', '_')}.judge"
        path = filedialog.asksaveasfilename(title="Lưu phiên chấm", defaultextension=".judge",
                                             initialfile=default_name,
                                             filetypes=[("Phiên chấm", "*.judge")],
                                             parent=self)
        if not path:
            return False
        try:
            sdir = session_store.save_session(self.session)
            import zipfile
            with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
                for root, dirs, files in os.walk(sdir):
                    for file in files:
                        abs_path = os.path.join(root, file)
                        rel_path = os.path.relpath(abs_path, sdir)
                        zf.write(abs_path, rel_path)
            self._cleanup_test_extracts()
            self._log(f"Đã lưu phiên vào {path}", "success")
            return True
        except Exception as e:
            self._log(f"Lưu phiên lỗi: {e}", "error")
            messagebox.showerror("Lỗi lưu phiên", str(e), parent=self)
            return False

    def _cleanup_test_extracts(self):
        for path in self._test_extract_dirs:
            shutil.rmtree(path, ignore_errors=True)
        self._test_extract_dirs.clear()

    def _open_session_dialog(self):
        if self._raw_status in ("Running", "Pausing", "Paused", "Stopping") or self.session.status in (
                JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING):
            self._notify("Phiên chấm vẫn đang hoạt động", "warning",
                         detail="Hãy dừng hoặc chờ phiên hiện tại trước khi mở phiên khác.")
            return
        path = filedialog.askopenfilename(title="Mở phiên chấm",
                                           filetypes=[("Phiên chấm", "*.judge")],
                                           parent=self)
        if not path:
            return
        try:
            import zipfile, uuid, json
            session_id = str(uuid.uuid4())
            sdir = session_store._session_dir(session_id)
            with zipfile.ZipFile(path, 'r') as zf:
                themis_io._extract_zip_safely(zf, sdir)
            meta_path = os.path.join(sdir, "session.json")
            if os.path.isfile(meta_path):
                with open(meta_path, "r", encoding="utf-8") as f:
                    d = json.load(f)
                d["session_id"] = session_id
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump(d, f, ensure_ascii=False, indent=2)
            loaded = session_store.load_session(session_id)
            if loaded:
                if self.manager:
                    self.manager.shutdown()
                self._cleanup_test_extracts()
                self.session = loaded
                self.manager = None
                self._reset_progress_state()
                self.shell.set_subtitle("board", self.session.name)
                self._refresh_all()
                self._log(f"Đã mở phiên '{self.session.name}'.", "success")
            else:
                self._log("Không mở được phiên: file không đúng định dạng.", "error")
        except Exception as e:
            self._log(f"Mở phiên lỗi: {e}", "error")
            messagebox.showerror("Lỗi mở phiên", str(e), parent=self)

    def _export_excel(self):
        if not self.session.students:
            self._notify("Chưa có điểm", "warning", detail="Hãy chọn thư mục bài làm và chấm bài trước.")
            return
        if self._export_in_progress:
            self._notify("Đang xuất bảng điểm", "info", timeout=2500)
            return
        default = f"{self.session.name.replace(' ', '_')}_scoreboard.xlsx"
        path = filedialog.asksaveasfilename(title="Xuất bảng điểm", defaultextension=".xlsx",
                                             initialfile=default,
                                             filetypes=[("Excel", "*.xlsx"), ("CSV", "*.csv")],
                                             parent=self)
        if not path:
            return
        self._export_in_progress = True
        self._notify("Đang xuất bảng điểm", "info", detail="Bạn có thể tiếp tục làm việc trong Testora.")

        def export_in_background():
            try:
                out = excel_export.export_scoreboard(self.session, path)
                self._event_q.put(("excel_export_result", {"ok": True, "path": out}))
            except Exception as exc:
                self._event_q.put(("excel_export_result", {"ok": False, "error": str(exc)}))

        threading.Thread(target=export_in_background, name="testora-excel-export", daemon=False).start()

    def _on_close(self):
        if self._closing:
            return

        try:
            tk_alive = bool(self.tk.call("winfo", "exists", "."))
        except tk.TclError:
            tk_alive = False

        if tk_alive:
            answer = messagebox.askyesnocancel(
                "Đóng cửa sổ chấm bài",
                "Bạn có muốn lưu phiên chấm hiện tại trước khi đóng không?\n\n"
                "Có: chọn nơi lưu.\nKhông: đóng mà không lưu.\nHủy: quay lại chấm bài.",
                parent=self)
            if answer is None:
                return
            if answer and not self._save_session():
                return
        else:
            try:
                session_store.save_session(self.session)
            except Exception:
                pass
        self._closing = True
        theme.unsubscribe(self._on_theme_changed)
        grading_active = self.manager is not None and self.session.status in (
            JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING)
        if self.manager:
            self.manager.shutdown()
        if not grading_active:
            self._cleanup_test_extracts()
        if tk_alive:
            try:
                self.destroy()
            except tk.TclError:
                pass


def _test_fingerprint(test: JudgeTestCase) -> str:
    digest = hashlib.sha256()
    digest.update(test.name.encode("utf-8", errors="replace"))
    for path, signature, data in (
            (test.input_path, test._input_signature, test._input_data),
            (test.expected_path, test._expected_signature, test._expected_data)):
        digest.update(b"\0")
        if path:
            digest.update(os.path.normcase(os.path.abspath(path)).encode("utf-8", errors="replace"))
            digest.update(repr(signature).encode("ascii", errors="replace"))
        else:
            digest.update(data.encode("utf-8", errors="replace"))
    return digest.hexdigest()


def _student_fingerprint(student: Student) -> str:

    digest = hashlib.sha256()
    for submission in sorted(student.files, key=lambda item: item.path.lower()):
        digest.update(submission.problem_code.encode("utf-8", errors="replace"))
        digest.update(b"\0")
        try:
            with open(submission.path, "rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            digest.update(b"<unreadable>")
        digest.update(b"\0")
    return digest.hexdigest()
