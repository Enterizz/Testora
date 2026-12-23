




from __future__ import annotations
import csv
import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional, Tuple

from ...core import compile_config as cc
from ...core.judge2 import bulk, exam_package, rescan, session_store
from ...core.judge2.models import JudgeStatus, CheckerConfig
from ...core.judge2.pipeline import JudgeManager
from ...core.judge2.scanner import scan_submission_root
from ...core.judge2.submission_watcher import SubmissionWatcher
from ..common import config_dialogs as cd
from ..theme import theme
from ..widgets import Dialog, Btn, text_box, set_text_safe, font
from ..kit import DataGrid, chip


def T():
    return theme.t


class JudgeExtrasMixin:
                                                                                 
    def _is_busy(self) -> bool:
        if self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING):
            self._notify("Đang chấm", "warning", detail="Hãy dừng hoặc đợi chấm xong trước khi đổi cấu hình hàng loạt.")
            return True
        return False

    def _after_config_change(self, message: str = ""):
        n = bulk.refresh_stale(self.session, reason=message or "Cấu hình chấm đã thay đổi")
        self._refresh_all()
        if n:
            self._notify(f"{n} kết quả cần chấm lại", "info",
                         detail="Điểm cũ vẫn được giữ cho đến khi chấm lại thành công.",
                         action=("Chấm lại các bài này", self._rejudge_stale), timeout=12000)

    def _bulk_backup(self):
        folder = os.path.join(os.path.expanduser("~"), ".testgenx_judge", "backups")
        try:
            path = exam_package.backup_session(self.session, folder, "truoc_ap_dung")
            exam_package.prune_backups(folder, keep=10)
            return path
        except Exception as e:                                                              
            self._log(f"Không sao lưu được trước khi áp dụng hàng loạt: {e}", "warning")
            return None

    def _open_bulk(self, entity: str, targets, scope_text: str, all_targets=None, title: str = "",
                   initial_changes=None, initial_group: str = ""):
        if entity != "defaults" and self._is_busy():
            return
        def done(rep):
            message = getattr(rep, "ui_message", rep.summary())
            detail = getattr(rep, "ui_detail", "")
            self._after_config_change(message)
            self._notify(message, "success" if not rep.failed else "warning", detail=detail,
                         action=("Hoàn tác", lambda: self._undo_entry(rep.entry_id)) if rep.ok and rep.entry_id else None,
                         timeout=15000)
        cd.open_bulk_dialog(self, self.session, entity, targets, scope_text, scope_all_targets=all_targets,
                            title=title, backup=self._bulk_backup, log=self._log,
                            on_done=done, initial_changes=initial_changes, initial_group=initial_group)

    def _undo_entry(self, entry_id: str):
        rep = bulk.undo_entry(self.session, entry_id)
        self._log("Hoàn tác: " + rep.summary(), "success" if not rep.failed else "warning")
        if rep.failed:
            messagebox.showwarning("Hoàn tác", "\n".join(rep.failures[:8]), parent=self)
        self._after_config_change("Hoàn tác thay đổi hàng loạt")

                                                                                  
    def _compile_dialog_app(self):
        cur = cc.load_app_config()

        def save(c):
            if c is not None:
                cc.save_app_config(c)
                self._log("Đã lưu cấu hình biên dịch mặc định của ứng dụng.", "success")
                self._after_config_change("Cấu hình biên dịch của ứng dụng đã đổi")
        cd.open_compile_config_dialog(self, cur, save, title="Cấu hình biên dịch - cả ứng dụng",
                                      subtitle="Dùng cho mọi kỳ thi trừ khi kỳ thi hoặc bài có cấu hình riêng.")

    def _compile_dialog_session(self):
        def save(c):
            if self._is_busy():
                return
            self.session.compile_config = c
            self._log("Đã đặt cấu hình biên dịch cho kỳ thi." if c else "Kỳ thi dùng cấu hình biên dịch của ứng dụng.", "success")
            self._after_config_change("Cấu hình biên dịch của kỳ thi đã đổi")
        cd.open_compile_config_dialog(self, self.session.compile_config or cc.load_app_config(), save,
                                      title="Cấu hình biên dịch - kỳ thi này", allow_inherit=True,
                                      subtitle="Ưu tiên hơn cấu hình ứng dụng, thấp hơn cấu hình riêng của từng bài.")

    def _compile_dialog_problem(self, code: Optional[str] = None):
        code = code or self._selected_problem_code()
        p = next((x for x in self.session.problems if x.code == code), None)
        if p is None:
            self._notify("Chọn một bài trước", "info", timeout=3000)
            return

        def save(c):
            if self._is_busy():
                return
            bulk_op = bulk.BulkOp("problem", [p.code], {"compile_config": c.to_dict() if c else None},
                                  label=f"Cấu hình biên dịch bài {p.code}", scope_text=f"Bài {p.code}")
            rep = bulk.apply_op(self.session, bulk_op)
            self._log(rep.summary(), "success" if not rep.failed else "warning")
            self._after_config_change(f"Cấu hình biên dịch bài {p.code} đã đổi")

        def apply_to_many(c):
            all_codes = [problem.code for problem in self.session.problems]
            if not all_codes:
                self._notify("Chưa có bài để áp dụng", "info", timeout=3000)
                return
            selected = self._prob_grid.selection()
            self._open_bulk("problem", selected,
                            f"Bài đã chọn: {', '.join(selected)}" if selected else "Chưa chọn nhiều bài",
                            all_codes, title="Áp dụng compiler",
                            initial_changes={"compile_config": c.to_dict()}, initial_group="compiler")
        from ...core.judge2.pipeline import effective_compile_config
        cd.open_compile_config_dialog(self, p.compile_config or effective_compile_config(self.session, p), save,
                                      title=f"Cấu hình biên dịch - bài {p.code}", allow_inherit=True,
                                      on_apply_all=apply_to_many)

    def _runtime_env_dialog(self):
        cd.open_runtime_env_dialog(self, on_saved=lambda: self._log("Đã lưu môi trường chấm.", "success"))

                                                                                
    def _checker_dialog_problem(self, code: Optional[str] = None):
        code = code or self._selected_problem_code()
        p = next((x for x in self.session.problems if x.code == code), None)
        if p is None:
            self._notify("Chọn một bài trước", "info", timeout=3000)
            return

        def save(c):
            if c is None or self._is_busy():
                return
            op = bulk.BulkOp("problem", [p.code], {"checker": c.to_dict()}, label=f"Checker bài {p.code}", scope_text=f"Bài {p.code}")
            rep = bulk.apply_op(self.session, op)
            self._log(rep.summary(), "success" if not rep.failed else "warning")
            self._after_config_change(f"Checker bài {p.code} đã đổi")
        cd.open_checker_dialog(self, p.checker, save, title=f"Checker - bài {p.code}")

    def _checker_dialog_test(self, code: str, test_names: List[str]):
        p = next((x for x in self.session.problems if x.code == code), None)
        if p is None or not test_names or self._is_busy():
            return
        first = next((t for t in p.tests if t.name == test_names[0]), None)

        def save(c):
            op = bulk.BulkOp("test", [(code, n) for n in test_names], {"checker": c.to_dict() if c else None},
                             label=f"Checker {len(test_names)} test của {code}", scope_text=f"{len(test_names)} test của bài {code}")
            rep = bulk.apply_op(self.session, op, backup=self._bulk_backup)
            self._log(rep.summary(), "success" if not rep.failed else "warning")
            self._after_config_change("Checker từng test đã đổi")
        cd.open_checker_dialog(self, (first.checker if first and first.checker else p.checker), save,
                               title=f"Checker riêng - {len(test_names)} test", allow_inherit=True,
                               subtitle="Để trống (Theo bài) nếu muốn test dùng checker của bài.")

                                                                                                
    def _bulk_problems(self):
        sel = self._prob_grid.selection()
        allc = [p.code for p in self.session.problems]
        if not allc:
            self._notify("Chưa có bộ test", "warning")
            return
        self._open_bulk("problem", sel, f"Bài đã chọn: {', '.join(sel)}" if sel else "Chưa chọn bài", allc,
                        title="Áp dụng cho các bài")

    def _bulk_tests(self, code: str, selected: List[str], all_names: List[str]):
        self._open_bulk("test", [(code, n) for n in selected], f"{len(selected)} test đã chọn của bài {code}",
                        [(code, n) for n in all_names], title=f"Áp dụng cho test của {code}")

    def _bulk_students(self, selected: List[str]):
        allnames = [s.name for s in self.session.students]
        if not allnames:
            self._notify("Chưa có học sinh", "warning")
            return
        self._open_bulk("student", selected, f"{len(selected)} học sinh đã chọn", allnames, title="Áp dụng cho học sinh")

    def _bulk_defaults(self):
        self._open_bulk("defaults", [], "Mặc định cho bài mới nạp", title="Mặc định cho bài mới")

    def _history_dialog(self):
        cd.open_change_history_dialog(self, self.session, on_change=lambda: self._after_config_change("Hoàn tác"))

                                                                                 
    def _rejudge_stale(self):
        self._ensure_manager()
        n = self.manager.rejudge_stale()
        self._log(f"Chấm lại {n} bài có kết quả lỗi thời.", "accent")
        if not n:
            self._notify("Không có kết quả nào lỗi thời", "info", timeout=3000)

    def _rejudge_failed(self):
        self._ensure_manager()
        n = self.manager.rejudge_failed()
        self._log(f"Chấm lại {n} bài lỗi (CE/RE/SE/CKE).", "accent")
        if not n:
            self._notify("Không có bài lỗi để chấm lại", "info", timeout=3000)

    def _rejudge_pairs_confirm(self, pairs: List[Tuple[str, str]], what: str):
        if not pairs:
            return
        if len(pairs) > 5 and not messagebox.askyesno("Chấm lại", f"Chấm lại {what} ({len(pairs)} bài)? Điểm cũ giữ đến khi chấm xong.", parent=self):
            return
        self._ensure_manager()
        self._log(f"Chấm lại {what}...", "accent")
        self.manager.rejudge_pairs(pairs)

    def _rejudge_tests_dialog(self, student: str, problem: str):
        p = next((x for x in self.session.problems if x.code == problem), None)
        if p is None:
            return
        t = T()
        dlg = Dialog(self, f"Chấm lại test - {student} · {problem}", subtitle="Chọn các test cần chấm lại (các test khác giữ nguyên kết quả).",
                     width=620, height=560, scroll=False)
        g = DataGrid(dlg.body, [dict(id="test", title="Test", kind="bold", flex=1, min=140),
                                dict(id="old", title="Kết quả cũ", kind="chip", align="center", min=110)],
                     row_h=38, header_h=38, multi=True, empty=("flask", "Không có test"))
        g.pack(fill="both", expand=True)
        res = self.session.latest_result(student, problem)
        old = {tr.test_name: tr.verdict.value for tr in (res.test_results if res else [])}
        g.set_rows([dict(id=x.name, cells=dict(test=x.name, old={"text": old.get(x.name, "-"), "chip": "ok" if old.get(x.name) == "AC" else "muted"}))
                    for x in p.tests])

        def go():
            sel = g.selection()
            if not sel:
                dlg.notice.show("Chọn ít nhất một test", "warning")
                return
            dlg.close()
            self._ensure_manager()
            self.manager.rejudge_tests(student, problem, sel)
            self._log(f"Chấm lại {len(sel)} test của {student}/{problem}.", "accent")

        def failed_only():
            bad = [n for n, v in old.items() if v != "AC"]
            g.select_ids(bad) if hasattr(g, "select_ids") else None
            dlg.notice.show(f"{len(bad)} test chưa AC", "info")
        dlg.add_buttons(primary=("Chấm lại", go), secondary=("Hủy", dlg.close))

    def _rejudge_menu_items(self, m: tk.Menu, student: str, problem_code: Optional[str]):

        if problem_code:
            m.add_command(label=f"Chấm lại một số test của {problem_code}...",
                          command=lambda: self._rejudge_tests_dialog(student, problem_code))
            m.add_command(label=f"Chấm lại {problem_code} cho các học sinh đã chọn",
                          command=lambda: self._rejudge_pairs_confirm(
                              [(s, problem_code) for s in (self._sb_grid.selection() or [student])], f"bài {problem_code} (học sinh đã chọn)"))
        m.add_separator()
        m.add_command(label="Chấm lại các bài lỗi (CE/RE/SE/CKE)", command=self._rejudge_failed)
        m.add_command(label="Chấm lại các kết quả lỗi thời (sau khi đổi cấu hình)", command=self._rejudge_stale)

                                                                                
    def _run_info_dialog(self, student: str, problem: str):
        res = self.session.latest_result(student, problem)
        if res is None:
            return
        t = T()
        dlg = Dialog(self, f"Thông tin lượt chấm · {student} · {problem}", width=860, height=640, scroll=False, modal=False)
        lines = [f"Run ID: {res.run_id or '-'}", f"Thời điểm: {time.strftime('%d/%m/%Y %H:%M:%S', time.localtime(res.timestamp)) if res.timestamp else '-'}",
                 f"Kết quả: {res.verdict.value}  |  Điểm: {res.score:g}/{res.max_score:g}",
                 f"Checker: {res.checker_kind or '-'}", f"Compiler: {res.compile_compiler or '-'}",
                 f"Lệnh biên dịch: {' '.join(res.compile_command) if isinstance(res.compile_command, list) else (res.compile_command or '-')}"]
        if res.stale:
            lines.append("Kết quả lỗi thời: " + "; ".join(res.stale_reasons or ["cấu hình đã đổi"]))
        if res.system_error:
            lines.append("Lỗi hệ thống (không phải lỗi của thí sinh): " + str(res.system_error))
        if res.compile_warnings:
            lines.append("Cảnh báo biên dịch:\n" + str(res.compile_warnings)[:2000])
        if not res.compile_ok:
            lines.append("Lỗi biên dịch:\n" + (res.compile_error or ""))
        fr, box = text_box(dlg.body, height=10, wrap="word", fg="fg_main", bg="bg_card")
        fr.pack(fill="x")
        set_text_safe(box, "\n".join(lines))
        cols = [dict(id="test", title="Test", kind="bold", flex=1, min=100), dict(id="v", title="KQ", kind="chip", align="center", min=80),
                dict(id="score", title="Điểm", align="center", min=70), dict(id="time", title="ms", align="center", min=80),
                dict(id="mem", title="KB", align="center", min=90), dict(id="chk", title="Checker", align="center", min=100),
                dict(id="msg", title="Ghi chú", flex=2, max=300)]
        g = DataGrid(dlg.body, cols, row_h=34, header_h=36, empty=("flask", "Không có test"))
        g.pack(fill="both", expand=True, pady=(10, 0))
        g.set_rows([dict(id=str(i), cells=dict(test=tr.test_name,
                                               v={"text": tr.verdict.value, "chip": "ok" if tr.verdict.value == "AC" else "bad"},
                                               score=f"{tr.score:g}", time=f"{tr.time_ms:.0f}", mem=str(tr.memory_kb),
                                               chk=getattr(tr, "checker_kind", "") or "", msg=tr.message or ""))
                    for i, tr in enumerate(res.test_results)])

        def export_csv():
            path = filedialog.asksaveasfilename(parent=dlg, defaultextension=".csv", initialfile=f"{student}_{problem}.csv",
                                                filetypes=[("CSV", "*.csv")])
            if not path:
                return
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["Test", "Kết quả", "Điểm", "Time (ms)", "Memory (KB)", "Checker", "Ghi chú"])
                for tr in res.test_results:
                    w.writerow([tr.test_name, tr.verdict.value, tr.score, round(tr.time_ms, 1), tr.memory_kb,
                                getattr(tr, "checker_kind", ""), tr.message or ""])
            self._log(f"Đã xuất báo cáo: {path}", "success")
        dlg.add_buttons(primary=("Đóng", dlg.close), extra=[("Xuất CSV", export_csv)])

                                                                                                  
    def _save_exam(self):
        if self._is_busy():
            return
        path = filedialog.asksaveasfilename(title="Lưu kỳ thi", defaultextension=exam_package.PACKAGE_EXT,
                                            initialfile=f"{self.session.name.replace(' ', '_')}{exam_package.PACKAGE_EXT}",
                                            filetypes=[("Kỳ thi Testora", "*" + exam_package.PACKAGE_EXT)], parent=self)
        if not path:
            return
        inc = messagebox.askyesno("Lưu kỳ thi", "Kèm bài làm của học sinh trong gói?\n(Có: gói tự đủ để chuyển máy. Không: gói nhẹ hơn.)", parent=self)
        try:
            try:
                rep = exam_package.save_exam(self.session, path, include_sources=inc, overwrite=False)
            except exam_package.PackageExists:
                if not messagebox.askyesno("Ghi đè?", "Tệp đã tồn tại. Ghi đè?", parent=self):
                    return
                rep = exam_package.save_exam(self.session, path, include_sources=inc, overwrite=True)
            self._log(rep.summary(), "success")
            for w in rep.warnings[:5]:
                self._log(w, "warning")
            self._notify("Đã lưu kỳ thi", "success", detail=rep.path, timeout=8000)
        except Exception as e:
            self._log(f"Lưu kỳ thi lỗi: {e}", "error")
            messagebox.showerror("Lỗi lưu kỳ thi", str(e), parent=self)

    def _open_exam(self):
        if self._is_busy():
            return
        path = filedialog.askopenfilename(title="Mở kỳ thi", filetypes=[("Kỳ thi Testora", "*" + exam_package.PACKAGE_EXT), ("Tất cả", "*.*")], parent=self)
        if not path:
            return
        chk = exam_package.verify_package(path)
        if not chk.ok:
            messagebox.showerror("Không mở được", chk.summary(), parent=self)
            return
        if not chk.integrity_ok and not messagebox.askyesno("Gói bị lỗi", chk.summary() + "\n\nVẫn mở phần còn dùng được?", parent=self):
            return
        base = os.path.join(os.path.expanduser("~"), ".testgenx_judge", "exams")
        rep = exam_package.open_exam(path, exam_package.make_extract_dir(base), new_session_id=True)
        if not rep.ok or rep.session is None:
            messagebox.showerror("Không mở được", rep.summary(), parent=self)
            return
        if self.manager:
            self.manager.shutdown()
        self.session, self.manager = rep.session, None
        self.shell.set_subtitle("board", self.session.name)
        for w in rep.warnings[:10]:
            self._log(w, "warning")
        bulk.refresh_stale(self.session, "Mở lại kỳ thi")
        self._sig_stu = self._sig_test = None
        self._refresh_all()
        self._log(f"Đã mở kỳ thi '{self.session.name}'. {rep.summary()}", "success")

    def _backup_now(self):
        try:
            p = exam_package.backup_session(self.session, os.path.join(os.path.expanduser("~"), ".testgenx_judge", "backups"), "thu_cong")
            self._log(f"Đã sao lưu: {p}", "success")
            self._notify("Đã sao lưu kỳ thi", "success", detail=p, timeout=6000)
        except Exception as e:
            messagebox.showerror("Sao lưu lỗi", str(e), parent=self)

                                                                                 
    def _rescan_students(self, silent: bool = False):
        root = self.session.config.submission_root
        if not root or not os.path.isdir(root):
            if not silent:
                self._notify("Chưa có thư mục bài làm", "warning")
            return None
        fresh, warns = scan_submission_root(root, priority=self.session.source_priority or None)
        from .judge_window import _student_fingerprint
        for s in fresh:
            s.fingerprint = _student_fingerprint(s)
        merged, diff = rescan.apply_student_diff(self.session.students, fresh)
        self.session.students = merged
        for w in warns + rescan.name_mismatch_warnings(fresh, [p.code for p in self.session.problems])[:20]:
            self._log(w, "warning")
        msg = "Quét lại bài làm: " + diff.summary() + ". Điểm cũ được giữ."
        self._log(msg, "success")
        if not silent:
            self._notify("Đã quét lại bài làm", "success", detail=diff.summary(), timeout=6000)
        self._sig_stu = None
        bulk.refresh_stale(self.session, "Bài làm đã thay đổi")
        self._refresh_all()
        return diff

                                                                                                 
    def _toggle_watch(self, auto_grade: bool = False):
        if getattr(self, "_watcher", None) is not None:
            self._watcher = None
            self._log("Đã tắt theo dõi thư mục nộp bài.", "info")
            return
        root = self.session.config.submission_root
        if not root or not os.path.isdir(root):
            self._notify("Chưa có thư mục bài làm", "warning")
            return
        try:
            self._watcher = SubmissionWatcher(root, settle_seconds=2.0, priority=self.session.source_priority or None)
            st = next((h["state"] for h in reversed(self.session.submit_history or []) if isinstance(h, dict) and "state" in h), None)
            if st:
                self._watcher.restore(st)
        except Exception as e:
            self._notify("Không bật được theo dõi", "error", detail=str(e))
            return
        self._watch_auto = auto_grade
        self._log("Đã bật theo dõi thư mục nộp bài" + (" (tự chấm)." if auto_grade else " (hỏi trước khi chấm)."), "success")
        self._later(2000, self._watch_tick)

    def _watch_tick(self):
        w = getattr(self, "_watcher", None)
        if w is None or self._closing:
            return
        try:
            events = w.poll()
        except Exception as e:
            self._log(f"Theo dõi lỗi: {e}", "error")
            events = []
        pairs = []
        for ev in events:
            if ev.kind in ("new", "changed"):
                pairs.append((ev.student, ev.problem_code))
                self._log(f"Bài nộp {ev.kind}: {ev.student}/{ev.problem_code} (v{ev.version})", "info")
            elif ev.kind == "duplicate":
                self._log(f"Bài nộp trùng nội dung: {ev.student}/{ev.problem_code}", "info")
            elif ev.kind in ("invalid", "root_unavailable"):
                self._log(ev.reason, "warning")
        if events:
            hist = [h for h in (self.session.submit_history or []) if "state" not in h]
            for ev in events:
                hist.append(dict(kind=ev.kind, student=ev.student, problem=ev.problem_code, version=ev.version,
                                 sha256=ev.sha256, reason=ev.reason, time=time.time()))
            self.session.submit_history = hist[-480:] + [{"state": w.state()}]
        if pairs:
            self._rescan_students(silent=True)
            if not self.session.problems or self._is_busy_quiet():
                pass
            elif getattr(self, "_watch_auto", False) or messagebox.askyesno(
                    "Bài nộp mới", f"Có {len(pairs)} bài nộp mới/đã sửa. Chấm ngay?", parent=self):
                self._ensure_manager()
                self.manager.rejudge_pairs([p for p in pairs if any(s.name == p[0] for s in self.session.students)])
        self._later(2000, self._watch_tick)

    def _is_busy_quiet(self) -> bool:
        return self.session.status in (JudgeStatus.STOPPING,)
