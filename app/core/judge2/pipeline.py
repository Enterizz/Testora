from __future__ import annotations
import os, time, hashlib, threading, tempfile, shutil
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple
import re

from ..judge import compile_cpp, save_script
from .models import (
    JudgeSession, JudgeProblem, Student, SubmissionFile, SubmissionResult,
    TestResult, JudgeVerdict, worse_verdict, JudgeStatus,
)
from .sandbox import run_in_sandbox, make_sandbox_dir, cleanup_sandbox
from .checker import run_checker


EventCB = Callable[[str, dict], None]


def test_max_scores(problem: JudgeProblem) -> Dict[str, float]:
    active_tests = [t for t in problem.tests
                    if getattr(t, "enabled", True) and getattr(t, "available", True)]
    if active_tests and any(t.score for t in active_tests):
        return {test.name: test.score for test in problem.tests}
    score = problem.max_score / (len(active_tests) or 1)
    return {test.name: score for test in problem.tests}


def recalculate_result_scores(problem: JudgeProblem, result: SubmissionResult) -> None:

    current = test_max_scores(problem)
    for test_result in result.test_results:
        if test_result.test_name not in current:
            continue
        if test_result.score_ratio is None:

            test_result.score_ratio = (test_result.score / test_result.max_score
                                      if test_result.max_score > 0 else 0.0)
        ratio = min(1.0, max(0.0, float(test_result.score_ratio)))
        test_result.max_score = current[test_result.test_name]
        test_result.score = round(test_result.max_score * ratio, 4)
    result.max_score = problem.total_declared_score()
    result.score = round(sum(test.score for test in result.test_results), 2)


def recalculate_problem_history(session: JudgeSession, problem: JudgeProblem) -> None:

    with session.history_lock:
        for results in session.history.values():
            for result in results:
                if result.problem == problem.code:
                    recalculate_result_scores(problem, result)

def recommend_worker_count(mode: str = "balanced", *, cpu_count: Optional[int] = None,
                           available_memory_bytes: Optional[int] = None,
                           job_count: Optional[int] = None) -> int:

    return 1


def _file_fingerprint(path: str) -> str:
    try:
        st = os.stat(path)
        return f"{path}:{st.st_mtime_ns}:{st.st_ctime_ns}:{st.st_size}"
    except OSError:
        return path


@dataclass
class _CompileEntry:
    ok: bool
    exe: str = ""
    error: str = ""
    lang: str = "cpp"
    input_file_aliases: List[str] = field(default_factory=list)


def _freopen_input_aliases(source: str) -> List[str]:
    aliases = []
    patterns = (
        r'freopen\s*\(\s*["\']([^"\']+)["\']\s*,\s*["\']r',
        r'open\s*\(\s*["\']([^"\']+)["\']\s*,\s*["\']r',
    )
    for pattern in patterns:
        aliases.extend(re.findall(pattern, source, flags=re.IGNORECASE))
    return list(dict.fromkeys(aliases))


class JudgeManager:
    def __init__(self, session: JudgeSession, work_dir: str, on_event: Optional[EventCB] = None):
        self.session = session
        self.work_dir = work_dir
        os.makedirs(self.work_dir, exist_ok=True)
        self.on_event = on_event or (lambda kind, data: None)

        self._worker_thread: Optional[threading.Thread] = None
        self._pause_evt = threading.Event()
        self._pause_evt.set()
        self._stop_flag = threading.Event()
        self._lock = threading.Lock()
        self._compile_cache: Dict[str, _CompileEntry] = {}
        self._total_jobs = 0
        self._done_jobs = 0
        self._finished_job_keys: set[Tuple[str, str]] = set()
        self._job_gen = 0
        self._pause_requested = False
        self._active_job_keys: set[Tuple[str, str]] = set()
        self._paused_job_keys: set[Tuple[str, str]] = set()


    def start_all(self, on_reset: Optional[Callable[[], None]] = None):
        jobs = self._build_jobs(self._all_pairs())


        with self.session.history_lock:
            for student, problem, _sub_file, _only_tests in jobs:
                max_scores = test_max_scores(problem)
                pending = SubmissionResult(
                    student=student.name, problem=problem.code,
                    verdict=JudgeVerdict.PENDING, score=0.0,
                    max_score=problem.total_declared_score(),
                    test_results=[TestResult(test_name=test.name,
                                             verdict=JudgeVerdict.PENDING,
                                             max_score=max_scores.get(test.name, 0.0))
                                  for test in problem.tests
                                  if getattr(test, "enabled", True) and getattr(test, "available", True)],
                )
                self.session.add_result(pending)


        if on_reset:
            on_reset()
        self._run_jobs(jobs)

    def rejudge_test(self, student: str, problem: str, test_name: str):
        self._run_jobs(self._build_jobs([(student, problem)], only_tests={test_name}))

    def inspect_test(self, student: str, problem: str, test_name: str) -> Optional[Dict]:



        student_obj = next((s for s in self.session.students if s.name == student), None)
        problem_obj = next((p for p in self.session.problems if p.code == problem), None)
        if not student_obj or not problem_obj:
            return None
        tc = next((t for t in problem_obj.tests if t.name == test_name), None)
        if tc is None:
            return None
        input_data, expected_data = tc.read_data()
        sub_file = next((f for f in student_obj.files if f.problem_code == problem), None)
        if not sub_file:
            return dict(input=input_data, expected=expected_data, actual="",
                        verdict="N/A", message="Chưa có bài nộp", time_ms=0.0, memory_kb=0)

        entry = self._compile(sub_file)
        if not entry.ok:
            return dict(input=tc.input_data, expected=tc.expected_data, actual="",
                        verdict="CE", message=entry.error, time_ms=0.0, memory_kb=0)

        sandbox_dir = make_sandbox_dir(os.path.join(self.work_dir, "sandbox"))
        try:
            outcome = run_in_sandbox(
                exe=entry.exe, lang=entry.lang, sandbox_dir=sandbox_dir,
                input_filename=problem_obj.get_input_filename(),
                input_file_aliases=entry.input_file_aliases,
                output_filename=problem_obj.get_output_filename(),
                input_data=input_data,
                time_limit_s=tc.time_limit if tc.time_limit > 0 else problem_obj.time_limit,
                memory_limit_mb=tc.memory_limit if tc.memory_limit > 0 else problem_obj.memory_limit,
                use_stdin=problem_obj.use_stdin, use_stdout=problem_obj.use_stdout,
            )

            if outcome.system_error:
                verdict, msg = "SE", outcome.system_error
            elif outcome.tle:
                verdict, msg = "TLE", "Quá thời gian cho phép"
            elif outcome.mle:
                verdict, msg = "MLE", "Quá bộ nhớ cho phép"
            elif outcome.exit_code not in (0, None):
                verdict, msg = "RE", f"Exit code {outcome.exit_code}"
            elif not outcome.output_found:
                verdict = "WA"
                msg = ("Lỗi tệp I/O: chương trình không ghi output ra stdout" if problem_obj.use_stdout else
                       f"Lỗi tệp I/O: chương trình không tạo tệp output '{problem_obj.get_output_filename()}'")
            else:
                check = run_checker(problem_obj.checker, input_data, expected_data, outcome.output_data)
                verdict, msg = check.verdict.value, check.message
            return dict(input=input_data, expected=expected_data, actual=outcome.output_data,
                        verdict=verdict, message=msg, time_ms=outcome.time_ms, memory_kb=outcome.memory_kb)
        finally:
            cleanup_sandbox(sandbox_dir, keep=self.session.config.keep_debug_files)

    def rejudge_submission(self, student: str, problem: str):
        self._run_jobs(self._build_jobs([(student, problem)]))

    def rejudge_student_problem(self, student: str, problem: str):
        self.rejudge_submission(student, problem)

    def rejudge_student_all(self, student: str):
        st = next((s for s in self.session.students if s.name == student), None)
        if st is not None and not getattr(st, "enabled", True):
            self.on_event("log", {"level": "warning",
                                   "msg": f"Học sinh '{student}' đang bị tắt (untick) - bỏ qua rejudge hàng loạt."})
            return
        pairs = [(student, p.code) for p in self.session.problems if getattr(p, "enabled", True)]
        self._run_jobs(self._build_jobs(pairs))

    def rejudge_problem_all(self, problem: str):
        pr = next((p for p in self.session.problems if p.code == problem), None)
        if pr is not None and not getattr(pr, "enabled", True):
            self.on_event("log", {"level": "warning",
                                   "msg": f"Bài '{problem}' đang bị tắt (untick) - bỏ qua rejudge hàng loạt."})
            return
        pairs = [(s.name, problem) for s in self.session.students if getattr(s, "enabled", True)]
        self._run_jobs(self._build_jobs(pairs))

    def rejudge_all(self):
        self._clear_compile_cache()
        self.start_all()

    def pause(self):
        self._pause_evt.clear()
        with self._lock:
            self._pause_requested = True
            acknowledged = not self._active_job_keys
        if acknowledged:
            self._set_paused_status()
        else:
            self.on_event("status", {"status": "Pausing"})

    def resume(self):
        with self._lock:
            self._pause_requested = False
            self._paused_job_keys.clear()
        self._pause_evt.set()
        self.session.status = JudgeStatus.RUNNING
        self.on_event("status", {"status": JudgeStatus.RUNNING.value})

    def stop(self):
        self._stop_flag.set()
        with self._lock:
            self._pause_requested = False
            self._paused_job_keys.clear()
        self._pause_evt.set()
        self.session.status = JudgeStatus.STOPPING
        self.on_event("status", {"status": JudgeStatus.STOPPING.value})

    def shutdown(self):
        active = self.session.status in (JudgeStatus.RUNNING, JudgeStatus.PAUSED, JudgeStatus.STOPPING)
        if active:
            self.stop()
        worker = self._worker_thread
        if active and worker and worker.is_alive():
            def clean_when_stopped():
                worker.join()
                self._clear_compile_cache()
            threading.Thread(target=clean_when_stopped, name="testora-compile-cleanup",
                             daemon=True).start()
        else:
            self._clear_compile_cache()

    def _clear_compile_cache(self):
        with self._lock:
            entries = list(self._compile_cache.values())
            self._compile_cache.clear()
        for entry in entries:
            if entry.exe:
                try:
                    os.remove(entry.exe)
                except OSError:
                    pass


    def _all_pairs(self) -> List[Tuple[str, str]]:
        pairs = []
        for s in self.session.students:
            if not getattr(s, "enabled", True) or not getattr(s, "available", True):
                continue
            for p in self.session.problems:
                if not getattr(p, "enabled", True):
                    continue
                pairs.append((s.name, p.code))
        return pairs

    def _build_jobs(self, pairs: List[Tuple[str, str]], only_tests: Optional[set] = None):
        problem_by_code = {p.code: p for p in self.session.problems}
        student_by_name = {s.name: s for s in self.session.students}
        files_by_student = {}
        for student in student_by_name.values():
            indexed = {}
            for sub_file in student.files:
                indexed.setdefault(sub_file.problem_code, sub_file)
            files_by_student[student.name] = indexed
        jobs = []
        for student_name, problem_code in pairs:
            student = student_by_name.get(student_name)
            problem = problem_by_code.get(problem_code)
            if not student or not problem:
                continue
            sub_file = files_by_student[student.name].get(problem_code)
            jobs.append((student, problem, sub_file, only_tests))
        return jobs

    def _run_jobs(self, jobs):
        self._job_gen += 1
        gen = self._job_gen
        self._stop_flag.clear()
        self._pause_evt.set()
        with self._lock:
            self._pause_requested = False
            self._active_job_keys.clear()
            self._paused_job_keys.clear()
        self.session.status = JudgeStatus.RUNNING
        self.on_event("status", {"status": JudgeStatus.RUNNING.value})

        with self._lock:
            self._total_jobs = len(jobs)
            self._done_jobs = 0
            self._finished_job_keys.clear()
        self.on_event("progress", {"done": 0, "total": len(jobs)})

        self._worker_thread = threading.Thread(
            target=self._process_jobs, args=(gen, list(jobs)),
            name="testora-serial-judge", daemon=True)
        self._worker_thread.start()

    def _process_jobs(self, gen: int, jobs):

        worker_error = ""
        for student, problem, sub_file, only_tests in jobs:
            if self._stop_flag.is_set() or gen != self._job_gen:
                break
            try:
                self._run_one_submission(student, problem, sub_file, only_tests, gen)
            except Exception as e:
                if self._stop_flag.is_set() or gen != self._job_gen:
                    continue
                worker_error = str(e)
                self.on_event("log", {"level": "error", "msg": f"Worker lỗi: {e}"})
                failed = SubmissionResult(student=student.name, problem=problem.code,
                                          verdict=JudgeVerdict.SE, compile_ok=False,
                                          compile_error=f"Lỗi hệ thống khi chấm bài: {e}",
                                          max_score=problem.total_declared_score())
                self._finish(student, problem, failed)
        with self._lock:
            self._active_job_keys.clear()
            self._paused_job_keys.clear()
        if gen == self._job_gen:
            final = (JudgeStatus.STOPPED if self._stop_flag.is_set() else
                     JudgeStatus.ERROR if worker_error else JudgeStatus.COMPLETED)
            self.session.status = final
            self.on_event("status", {"status": final.value, "error": worker_error})

    def _set_paused_status(self):
        with self._lock:
            if not self._pause_requested or self.session.status == JudgeStatus.PAUSED:
                return
            self.session.status = JudgeStatus.PAUSED
        self.on_event("status", {"status": JudgeStatus.PAUSED.value})

    def _pause_checkpoint(self, key: Tuple[str, str], gen: int) -> bool:



        if self._stop_flag.is_set() or gen != self._job_gen:
            return False
        if self._pause_evt.is_set():
            return True
        with self._lock:
            if self._pause_requested:
                self._paused_job_keys.add(key)
                acknowledged = self._active_job_keys.issubset(self._paused_job_keys)
            else:
                acknowledged = False
        if acknowledged:
            self._set_paused_status()
        self._pause_evt.wait()
        with self._lock:
            self._paused_job_keys.discard(key)
        return not self._stop_flag.is_set() and gen == self._job_gen


    def _run_one_submission(self, student: Student, problem: JudgeProblem,
                             sub_file: Optional[SubmissionFile],
                             only_tests: Optional[set], gen: int):
        key = (student.name, problem.code)
        if not self._pause_checkpoint(key, gen):
            return
        with self._lock:
            self._active_job_keys.add(key)
        self.on_event("job_started", {"student": student.name, "problem": problem.code})
        if not self._pause_checkpoint(key, gen):
            with self._lock:
                self._active_job_keys.discard(key)
            return
        self.on_event("log", {"level": "info",
                               "msg": f"Đang chấm {student.name} / {problem.code}"})

        res = SubmissionResult(student=student.name, problem=problem.code,
                                max_score=problem.total_declared_score())
        test_max_scores = self._test_max_scores(problem)

        if not sub_file:
            res.verdict = JudgeVerdict.NA
            res.compile_ok = False
            self._finish(student, problem, res)
            return

        res.source_path = sub_file.path
        res.lang = sub_file.lang

        self.on_event("source_loading", {"student": student.name, "problem": problem.code})
        if sub_file.lang == "cpp":
            self.on_event("compile_started", {"student": student.name, "problem": problem.code})
        entry = self._compile(sub_file)
        if self._stop_flag.is_set() or gen != self._job_gen:
            with self._lock:
                self._active_job_keys.discard((student.name, problem.code))
            return
        if not entry.ok:
            res.verdict = JudgeVerdict.CE
            res.compile_ok = False
            res.compile_error = entry.error
            res.test_results = [TestResult(test_name=t.name, verdict=JudgeVerdict.CE,
                                            max_score=test_max_scores.get(t.name, 0.0))
                                 for t in problem.tests]
            self._finish(student, problem, res)
            return
        if sub_file.lang == "cpp":
            self.on_event("compile_succeeded", {"student": student.name, "problem": problem.code})
        else:
            self.on_event("source_loaded", {"student": student.name, "problem": problem.code})

        prior = self.session.latest_result(student.name, problem.code)
        prior_by_name = {t.test_name: t for t in prior.test_results} if (prior and only_tests) else {}

        test_results: List[TestResult] = []
        active_tests = [test for test in problem.tests
                        if getattr(test, "enabled", True) and getattr(test, "available", True)]
        test_total = len(active_tests)
        for tc in problem.tests:
            if not getattr(tc, "enabled", True) or not getattr(tc, "available", True):
                continue
            if self._stop_flag.is_set() or gen != self._job_gen:
                break
            if not self._pause_checkpoint(key, gen):
                break
            if only_tests is not None and tc.name not in only_tests:
                if tc.name in prior_by_name:
                    test_results.append(prior_by_name[tc.name])
                    continue
            self.on_event("test_started", {"student": student.name, "problem": problem.code,
                                            "test": tc.name,
                                            "test_index": len(test_results) + 1,
                                            "test_total": test_total})
            tr = self._run_one_test(entry, problem, tc, student.name,
                                    max_score=test_max_scores.get(tc.name, 0.0))
            test_results.append(tr)
            self.on_event("test_result", {"student": student.name, "problem": problem.code,
                                           "test": tc.name, "verdict": tr.verdict.value})

        if self._stop_flag.is_set() or gen != self._job_gen:
            return

        res.test_results = test_results
        recalculate_result_scores(problem, res)
        res.verdict = self._aggregate_verdict(test_results)
        res.total_time_ms = max((t.time_ms for t in test_results), default=0.0)
        res.max_memory_kb = max((t.memory_kb for t in test_results), default=0)
        self._finish(student, problem, res)

    def _finish(self, student: Student, problem: JudgeProblem, res: SubmissionResult):


        recalculate_result_scores(problem, res)
        with self._lock:
            key = (student.name, problem.code)
            if key in self._finished_job_keys:
                return
            self._finished_job_keys.add(key)
            self.session.add_result(res)
            self._done_jobs += 1
            done, total = self._done_jobs, self._total_jobs
            self._active_job_keys.discard(key)
            self._paused_job_keys.discard(key)
            acknowledge_pause = self._pause_requested and self._active_job_keys.issubset(self._paused_job_keys)
        detail = res.compile_error or next((test.message for test in res.test_results
                                            if test.message and test.verdict not in (JudgeVerdict.AC,)), "")
        self.on_event("submission_done", {"student": student.name, "problem": problem.code,
                                           "verdict": res.verdict.value, "score": res.score,
                                           "detail": detail[:3000]})
        self.on_event("progress", {"done": done, "total": total})
        if acknowledge_pause:
            self._set_paused_status()


    def _compile(self, sub_file: SubmissionFile) -> _CompileEntry:
        from ..compiler_settings import load_settings
        key = repr((_file_fingerprint(sub_file.path), load_settings().cache_key()))
        with self._lock:
            cached = self._compile_cache.get(key)
        if cached:
            return cached

        try:
            with open(sub_file.path, "r", encoding="utf-8", errors="replace") as f:
                code = f.read()
        except OSError as e:
            entry = _CompileEntry(ok=False, error=f"Không đọc được source: {e}", lang=sub_file.lang)
            with self._lock:
                self._compile_cache[key] = entry
            return entry

        if sub_file.lang == "cpp":
            exe, err = compile_cpp(code, cancel_event=self._stop_flag)
            entry = _CompileEntry(ok=bool(exe), exe=exe or "", error=err, lang="cpp",
                                  input_file_aliases=_freopen_input_aliases(code))
        else:
            exe = save_script(code, ".py")
            entry = _CompileEntry(ok=True, exe=exe, lang="python",
                                  input_file_aliases=_freopen_input_aliases(code))

        if not self._stop_flag.is_set():
            with self._lock:
                self._compile_cache[key] = entry
        elif entry.exe:
            try:
                os.remove(entry.exe)
            except OSError:
                pass
        return entry


    def _run_one_test(self, entry: _CompileEntry, problem: JudgeProblem, tc, student: str = "",
                      max_score: Optional[float] = None) -> TestResult:
        if max_score is None:
            max_score = self._test_max_score(problem, tc.name)
        tr = TestResult(test_name=tc.name, max_score=max_score)
        input_data, expected_data = tc.read_data()

        sandbox_dir = make_sandbox_dir(os.path.join(self.work_dir, "sandbox"))
        try:
            outcome = run_in_sandbox(
                exe=entry.exe, lang=entry.lang, sandbox_dir=sandbox_dir,
                input_filename=problem.get_input_filename(),
                input_file_aliases=entry.input_file_aliases,
                output_filename=problem.get_output_filename(),
                input_data=input_data,
                time_limit_s=tc.time_limit if tc.time_limit > 0 else problem.time_limit,
                memory_limit_mb=tc.memory_limit if tc.memory_limit > 0 else problem.memory_limit,
                use_stdin=problem.use_stdin, use_stdout=problem.use_stdout,
                cancel_event=self._stop_flag,
                on_phase=lambda phase: self.on_event("test_phase", {"student": student,
                                                                      "problem": problem.code,
                                                                      "test": tc.name, "phase": phase}),
            )
        finally:
            pass

        tr.time_ms = outcome.time_ms
        tr.memory_kb = outcome.memory_kb
        tr.stderr = outcome.stderr

        if outcome.cancelled:
            tr.verdict = JudgeVerdict.PENDING
            tr.message = "Đã dừng theo yêu cầu"
            cleanup_sandbox(sandbox_dir, keep=self.session.config.keep_debug_files)
            return tr

        if outcome.system_error:
            tr.verdict = JudgeVerdict.SE
            tr.message = outcome.system_error
        elif outcome.tle:
            tr.verdict = JudgeVerdict.TLE
        elif outcome.mle:
            tr.verdict = JudgeVerdict.MLE
        elif outcome.exit_code not in (0, None):
            tr.verdict = JudgeVerdict.RE
            tr.message = f"Exit code {outcome.exit_code}"
        elif not outcome.output_found:
            tr.verdict = JudgeVerdict.WA
            if problem.use_stdout:
                tr.message = "Lỗi tệp I/O: chương trình không ghi output ra stdout"
            else:
                tr.message = ("Lỗi tệp I/O: chương trình không tạo tệp output "
                              f"'{problem.get_output_filename()}'")
        else:
            self.on_event("test_phase", {"student": student, "problem": problem.code,
                                          "test": tc.name, "phase": "Đang so sánh output"})
            checker_cfg = problem.checker
            if tc.checker:
                from .models import CheckerConfig
                checker_cfg = CheckerConfig.from_dict(tc.checker)
            check = run_checker(checker_cfg, input_data, expected_data, outcome.output_data,
                                cancel_event=self._stop_flag)
            tr.verdict = check.verdict
            tr.message = check.message
            tr.checker_runtime_ms = check.runtime_ms
            tr.checker_exit_code = check.exit_code
            if check.stderr:
                tr.stderr = (tr.stderr + "\n[checker]\n" + check.stderr).strip()[:4000]
            tr.score = round(max_score * check.score_ratio, 4) if check.verdict != JudgeVerdict.SE else 0.0
            tr.score_ratio = check.score_ratio if check.verdict != JudgeVerdict.SE else 0.0
            if check.verdict in (JudgeVerdict.AC, JudgeVerdict.PARTIAL, JudgeVerdict.PE):
                tr.score = round(max_score * check.score_ratio, 4)

        cleanup_sandbox(sandbox_dir, keep=self.session.config.keep_debug_files)
        return tr

    def _test_max_score(self, problem: JudgeProblem, test_name: str) -> float:
        return self._test_max_scores(problem).get(test_name, 0.0)

    def _test_max_scores(self, problem: JudgeProblem) -> Dict[str, float]:
        return test_max_scores(problem)

    def _aggregate_verdict(self, results: List[TestResult]) -> JudgeVerdict:
        if not results:
            return JudgeVerdict.NA
        v = JudgeVerdict.AC
        for r in results:
            v = worse_verdict(v, r.verdict)
        return v

    def _compute_score(self, problem: JudgeProblem, results: List[TestResult]) -> float:
        return round(sum(r.score for r in results), 2)


def _safe(name: str) -> str:
    import re
    return re.sub(r"[^A-Za-z0-9_\-]+", "_", name)[:60] or "x"


CELL_OFF = "OFF"


def rank_students(session: JudgeSession) -> List[dict]:
    with session.history_lock:
        return _rank_students_locked(session)


def _rank_students_locked(session: JudgeSession) -> List[dict]:
    rows = []
    for s in session.students:
        s_enabled = getattr(s, "enabled", True)
        total_score = 0.0
        total_time = 0.0
        ac_count = 0
        cells = {}
        for p in session.problems:
            if not getattr(p, "enabled", True):
                cells[p.code] = CELL_OFF
                continue
            r = session.latest_result(s.name, p.code)
            if r:
                if s_enabled:
                    total_score += r.score
                    total_time += r.total_time_ms
                if r.verdict == JudgeVerdict.AC:
                    ac_count += 1
                cells[p.code] = r
            else:
                cells[p.code] = None
        rows.append({"student": s.name, "total_score": total_score if s_enabled else 0.0,
                      "total_time_ms": total_time, "ac_count": ac_count, "cells": cells,
                      "enabled": s_enabled})

    for index, r in enumerate(rows, start=1):
        r["rank"] = index
    return rows
