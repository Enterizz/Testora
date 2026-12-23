from __future__ import annotations
import os, re, subprocess, tempfile, shutil, threading, time, difflib
from typing import Callable, List, Optional, Tuple
from dataclasses import dataclass, field
from .models import TestCase, JudgeResult, Verdict, Lang, has_text

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def hidden_process_kwargs(extra_creationflags: int = 0) -> dict:
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        return {"creationflags": _NO_WINDOW | extra_creationflags,
                "startupinfo": startupinfo}
    return {}


_bundled_compiler_cache: Optional[str] = None
_bundled_compiler_checked = False


def _find_bundled_compiler() -> Optional[str]:
    global _bundled_compiler_cache, _bundled_compiler_checked
    if _bundled_compiler_checked:
        return _bundled_compiler_cache
    _bundled_compiler_checked = True
    try:
        from . import paths as _paths
        _bundled_compiler_cache = _paths.get_bundled_gxx()
    except Exception:
        _bundled_compiler_cache = None
    return _bundled_compiler_cache


def find_compiler() -> Optional[str]:
    try:
        from .compiler_settings import load_settings
        configured = load_settings().path
        if configured:
            return configured if os.path.isfile(configured) else configured
    except Exception:
        pass
    bundled = _find_bundled_compiler()
    if bundled:
        return bundled

    for name in ["g++", "g++.exe", "g++-14", "g++-13", "g++-12", "g++-11", "g++-10",
                 "clang++", "clang++.exe"]:
        p = shutil.which(name)
        if p:
            return p

    if os.name == "nt":
        user_home = os.path.expanduser("~")
        fixed_subs = [
            "MinGW64\\bin", "MinGW\\bin", "TDM-GCC-64\\bin",
            "msys64\\mingw64\\bin", "msys64\\ucrt64\\bin", "msys64\\clang64\\bin",
            "Dev-Cpp\\MinGW64\\bin", "codeblocks\\MinGW\\bin", "w64devkit\\bin",
            "mingw-w64\\bin", "mingw64\\bin",
        ]
        user_subs = [
            os.path.join(user_home, "scoop", "apps", "gcc", "current", "bin"),
            os.path.join(user_home, "scoop", "shims"),
            os.path.join(user_home, ".local", "bin"),
        ]
        for pf in [os.environ.get("ProgramFiles", "C:\\Program Files"),
                   os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)"),
                   os.environ.get("LOCALAPPDATA", ""),
                   os.environ.get("APPDATA", "")]:
            if not pf:
                continue
            for sub in ["MinGW64\\bin", "MinGW\\bin", "TDM-GCC-64\\bin",
                        "CodeBlocks\\MinGW\\bin", "Dev-Cpp\\MinGW64\\bin",
                        "mingw-w64\\bin", "Git\\usr\\bin"]:
                p = os.path.join(pf, sub, "g++.exe")
                if os.path.isfile(p):
                    return p
        for drive in "CDEF":
            for sub in fixed_subs:
                p = os.path.join(f"{drive}:\\", sub, "g++.exe")
                if os.path.isfile(p):
                    return p
        for p_dir in user_subs:
            p = os.path.join(p_dir, "g++.exe")
            if os.path.isfile(p):
                return p
            p = shutil.which("g++", path=p_dir)
            if p:
                return p
        vswhere = os.path.join(os.environ.get("ProgramFiles(x86)", ""),
                               "Microsoft Visual Studio", "Installer", "vswhere.exe")
        if os.path.isfile(vswhere):
            try:
                import subprocess as _sp
                res = _sp.run([vswhere, "-latest", "-property", "installationPath"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
                              **hidden_process_kwargs())
                vs_path = res.stdout.strip()
                if vs_path:
                    clang_path = os.path.join(vs_path, "VC", "Tools", "Llvm", "bin", "clang++.exe")
                    if os.path.isfile(clang_path):
                        return clang_path
            except Exception:
                pass
    return None

_compiler_version_cache: dict = {}

def get_compiler_version(compiler_path: str) -> str:
    if compiler_path in _compiler_version_cache:
        return _compiler_version_cache[compiler_path]
    result = os.path.basename(compiler_path)
    try:
        p = subprocess.run([compiler_path, "--version"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=5,
                           **hidden_process_kwargs())
        first_line = (p.stdout or p.stderr or "").splitlines()[0].strip()
        m = re.search(r'(\d+\.\d+(?:\.\d+)?)', first_line)
        name = "clang++" if "clang" in first_line.lower() else \
               ("g++" if ("g++" in first_line.lower() or "gcc" in first_line.lower()) else
                os.path.basename(compiler_path).replace(".exe", "").replace(".EXE", ""))
        if m:
            result = f"{name} {m.group(1)}"
        elif first_line:
            result = first_line[:40]
    except Exception:
        pass
    _compiler_version_cache[compiler_path] = result
    return result

import sys

def find_python() -> str:
    if sys.executable and os.path.exists(sys.executable):
        return sys.executable
    for cmd in ["python3","python","py"]:
        if shutil.which(cmd): return cmd
    return "python"


def python_command(script: str, args: Optional[List[str]] = None,
                   isolated: bool = False) -> List[str]:

    tail = [script, *(args or [])]
    if getattr(sys, "frozen", False):
        return [sys.executable, "--testora-run-python", *tail]
    command = [find_python()]
    if isolated:
        command.append("-I")
    return [*command, *tail]

def compile_cpp(code: str, extra_flags: List[str] = None, cancel_event: threading.Event = None) -> Tuple[Optional[str], str]:

    try:
        from .compiler_settings import load_settings
        compiler_settings = load_settings()
    except ValueError as e:
        return None, str(e)
    cc = find_compiler()
    if not cc:
        try:
            from . import paths as _paths
            reason = _paths.bundled_compiler_missing_reason()
        except Exception:
            reason = None
        if reason:
            return None, reason
        return None, "Không tìm thấy g++/clang++. Cài MinGW (Windows) hoặc g++ (Linux)."

    import uuid
    tmp_id = uuid.uuid4().hex[:8]
    tmp_dir = tempfile.gettempdir()
    src_path = os.path.join(tmp_dir, f"hsg_src_{tmp_id}.cpp")
    ext = ".exe" if os.name == "nt" else ""
    exe_path = os.path.join(tmp_dir, f"hsg_exe_{tmp_id}{ext}")

    try:
        with open(src_path, "w", encoding="utf-8") as f:
            f.write(code)
    except Exception as e:
        return None, f"Không ghi được file nguồn: {e}"

    flags = extra_flags or []
    last_err = "Lỗi biên dịch không xác định"

    env = os.environ.copy()
    try:
        from . import paths as _paths
        bin_dir = _paths.COMPILER_BIN_DIR
        if os.path.isdir(bin_dir):
            env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
    except Exception:
        pass

    from .compiler_settings import build_compile_command, compiler_kind
    compiler_type = compiler_settings.compiler_type or compiler_kind(cc, compiler_settings.version)
    static_flags = [] if compiler_type == "msvc" else ["-static-libgcc", "-static-libstdc++", "-static"]

    def _try_compile(cur_flags: List[str]) -> Tuple[bool, str]:
        nonlocal last_err
        try:
            current = compiler_settings.normalized()
            current.path = cc
            command = build_compile_command(current, src_path, exe_path, cur_flags)
            if cancel_event is None:
                p = subprocess.run(command, capture_output=True, text=True, timeout=30,
                                   encoding="utf-8", errors="replace",
                                   env=env, **hidden_process_kwargs())
                returncode, stderr, stdout = p.returncode, p.stderr or "", p.stdout or ""
            else:
                p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=env, **hidden_process_kwargs(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)))
                deadline = time.monotonic() + 30
                while True:
                    if cancel_event.is_set():
                        try:
                            from .judge2.sandbox import _kill_tree
                            _kill_tree(p.pid)
                        except Exception:
                            p.kill()
                        try:
                            p.communicate(timeout=3)
                        except Exception:
                            pass
                        last_err = "Đã hủy biên dịch theo yêu cầu dừng."
                        return False, last_err
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        try:
                            from .judge2.sandbox import _kill_tree
                            _kill_tree(p.pid)
                        except Exception:
                            p.kill()
                        p.communicate()
                        last_err = "Biên dịch quá thời gian (>30s)"
                        return False, last_err
                    try:
                        stdout_b, stderr_b = p.communicate(timeout=min(.1, remaining))
                        returncode = p.returncode
                        stdout = stdout_b.decode("utf-8", errors="replace")
                        stderr = stderr_b.decode("utf-8", errors="replace")
                        break
                    except subprocess.TimeoutExpired:
                        continue
            if returncode == 0:
                return True, ""
            last_err = (stderr or stdout or "Compile thất bại")[:600]
            return False, last_err
        except FileNotFoundError:
            last_err = f"Không tìm thấy compiler: {cc}"
            return False, last_err
        except PermissionError:
            last_err = f"Không có quyền chạy compiler: {cc}"
            return False, last_err
        except subprocess.TimeoutExpired:
            last_err = "Biên dịch quá thời gian (>30s)"
            return False, last_err
        except Exception as e:
            last_err = str(e)
            return False, last_err

    ok, err = _try_compile(static_flags + flags)
    if not ok and ("cannot find -l" in err or "-static" in err.lower()
                    or "does not support" in err.lower()):
        ok, err = _try_compile(flags)
    last_err = err
    if ok:
        try: os.unlink(src_path)
        except: pass
        return exe_path, ""

    try: os.unlink(src_path)
    except: pass
    try: os.unlink(exe_path)
    except: pass
    return None, last_err

def save_script(code: str, suffix=".py") -> str:
    f = tempfile.NamedTemporaryFile(suffix=suffix, mode="w", delete=False, encoding="utf-8")
    f.write(code); f.close()
    return f.name


def _get_peak_memory_kb(pid: int) -> int:

    try:
        import psutil
        try:
            p = psutil.Process(pid)
            return int(p.memory_info().rss / 1024)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return 0
    except ImportError:
        pass
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmPeak:"):
                    return int(line.split()[1])
    except: pass
    return 0


def compare_exact(expected: str, actual: str) -> Tuple[bool, str]:
    e = expected.rstrip('\n'); a = actual.rstrip('\n')
    if e == a: return True, ""
    diff = _make_diff(e, a)
    return False, diff

def compare_ignore_ws(expected: str, actual: str) -> Tuple[bool, str]:
    e_lines = [l.split() for l in expected.strip().splitlines()]
    a_lines = [l.split() for l in actual.strip().splitlines()]
    if e_lines == a_lines: return True, ""
    return False, _make_diff(expected.strip(), actual.strip())

def compare_float(expected: str, actual: str, eps: float = 1e-6) -> Tuple[bool, str]:
    e_toks = expected.split(); a_toks = actual.split()
    if len(e_toks) != len(a_toks):
        return False, f"Số token khác nhau: expected {len(e_toks)}, got {len(a_toks)}"
    for et, at in zip(e_toks, a_toks):
        try:
            ev = float(et); av = float(at)
            if abs(ev - av) > eps * max(1.0, abs(ev)):
                return False, f"Sai: expected {et}, got {at} (eps={eps})"
        except ValueError:
            if et != at: return False, f"Token không match: {et!r} vs {at!r}"
    return True, ""

def _make_diff(expected: str, actual: str) -> str:
    diff = list(difflib.unified_diff(
        expected.splitlines(keepends=True)[:50],
        actual.splitlines(keepends=True)[:50],
        fromfile="Expected", tofile="Actual", lineterm=""
    ))
    return "".join(diff[:30])


@dataclass
class RunResult:
    stdout:    str   = ""
    stderr:    str   = ""
    exit_code: int   = 0
    time_ms:   float = 0.0
    memory_kb: int   = 0
    tle:       bool  = False
    mle:       bool  = False

def run_one(exe: str, lang: str, inp: str,
            time_limit: float, memory_limit_mb: int, args: List[str] = None) -> RunResult:

    cmd = [exe] if lang == "cpp" else python_command(exe, args)
    result = RunResult()
    run_env = os.environ.copy()
    try:
        from . import paths as _paths
        if os.path.isdir(_paths.COMPILER_BIN_DIR):
            run_env["PATH"] = _paths.COMPILER_BIN_DIR + os.pathsep + run_env.get("PATH", "")
    except Exception:
        pass
    try:
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=run_env,
            **hidden_process_kwargs()
        )
        pid = proc.pid
        try:
            stdout, stderr = proc.communicate(
                input=inp.encode("utf-8", errors="replace"),
                timeout=time_limit * 3
            )
            result.time_ms   = (time.perf_counter() - t0) * 1000
            result.stdout    = stdout.decode("utf-8", errors="replace")
            result.stderr    = stderr.decode("utf-8", errors="replace")
            result.exit_code = proc.returncode
            result.memory_kb = _get_peak_memory_kb(pid)
            if result.time_ms > time_limit * 1000:
                result.tle = True
            if memory_limit_mb > 0 and result.memory_kb > memory_limit_mb * 1024:
                result.mle = True
        except subprocess.TimeoutExpired:
            try: proc.kill()
            except: pass
            try:
                stdout, stderr = proc.communicate(timeout=2)
                result.stdout = stdout.decode("utf-8", errors="replace")
                result.stderr = stderr.decode("utf-8", errors="replace")
            except: pass
            result.time_ms = (time.perf_counter() - t0) * 1000
            result.tle = True
        except Exception as inner_e:
            result.stderr = f"Lỗi khi chạy: {inner_e}"
            result.exit_code = -1
    except FileNotFoundError:
        result.stderr   = f"Không tìm thấy file thực thi: {exe}"
        result.exit_code = -1
    except PermissionError:
        result.stderr   = f"Không có quyền chạy: {exe}"
        result.exit_code = -1
    except Exception as e:
        result.stderr   = f"Lỗi khởi động process: {e}"
        result.exit_code = -1
    return result


@dataclass
class JudgeConfig:
    compare_mode: str   = "exact"
    float_eps:    float = 1e-6
    special_judge_code: str = ""

    max_threads:  int   = 1
    show_diff:    bool  = True

class JudgeEngine:


    def __init__(self):
        self._stop = threading.Event()
        self._exe: Optional[str] = None
        self._lang: str = "cpp"

    def stop(self): self._stop.set()

    def compile(self, code: str, lang: Lang) -> Tuple[bool, str]:

        self._lang = lang.value
        if lang == Lang.CPP:
            exe, err = compile_cpp(code)
            if not exe: return False, err
            self._exe = exe
        else:
            self._exe = save_script(code, ".py")
        return True, ""

    def judge_all(
        self,
        tests: List[TestCase],
        subtask_tl: float = 1.0,
        subtask_ml: int   = 256,
        cfg: JudgeConfig  = None,
        progress_cb: Optional[Callable] = None,
        subtask_tl_map: dict = None,
        subtask_ml_map: dict = None,
    ) -> List[JudgeResult]:
        if cfg is None: cfg = JudgeConfig()
        self._stop.clear()
        results: List[JudgeResult] = []
        done = 0
        for tc in tests:
            if self._stop.is_set():
                break
            tl = (subtask_tl_map or {}).get(tc.subtask_id, subtask_tl)
            ml = (subtask_ml_map or {}).get(tc.subtask_id, subtask_ml)
            results.append(self._judge_one(tc, tl, ml, cfg))
            done += 1
            if progress_cb:
                progress_cb(done, len(tests))
        results.sort(key=lambda r: r.test_id)
        return results

    def _judge_one(self, tc: TestCase, tl: float, ml: int,
                    cfg: JudgeConfig) -> JudgeResult:
        r = JudgeResult(test_id=tc.test_id, subtask_id=tc.subtask_id,
                        subtask_name=tc.subtask_name)
        if not self._exe:
            r.verdict = Verdict.CE; r.stderr = "Chưa biên dịch"
            return r

        run = run_one(self._exe, self._lang, tc.input_data, tl, ml)
        r.time_ms    = run.time_ms
        r.memory_kb  = run.memory_kb
        r.actual_out = run.stdout
        r.stderr     = run.stderr[:500]
        r.expected_out = tc.output_data

        if run.tle:
            r.verdict = Verdict.TLE; return r
        if run.mle:
            r.verdict = Verdict.MLE; return r
        if run.exit_code not in (0, None):
            r.verdict = Verdict.RE
            r.stderr  = f"Exit code {run.exit_code}\n{run.stderr[:300]}"
            return r

        if tc.input_only or not has_text(tc.output_data):
            r.verdict = Verdict.SK
            return r

        if cfg.compare_mode == "ignore_ws":
            ok, diff = compare_ignore_ws(tc.output_data, run.stdout)
        elif cfg.compare_mode == "float":
            ok, diff = compare_float(tc.output_data, run.stdout, cfg.float_eps)
        else:
            ok, diff = compare_exact(tc.output_data, run.stdout)

        if ok:
            r.verdict = Verdict.AC
        else:
            ws_ok, _ = compare_ignore_ws(tc.output_data, run.stdout)
            r.verdict = Verdict.PE if ws_ok else Verdict.WA
            if cfg.show_diff: r.diff = diff
        return r

    def run_single(self, code: str, lang: Lang,
                    inp: str, tl: float = 2.0) -> Tuple[str, str, float]:

        ok, err = self.compile(code, lang)
        if not ok: return "", err, 0.0
        run = run_one(self._exe, lang.value, inp, tl, 512)
        try: os.unlink(self._exe)
        except: pass
        return run.stdout, run.stderr, run.time_ms

    def cleanup(self):
        if self._exe and os.path.exists(self._exe):
            try: os.unlink(self._exe)
            except: pass
        self._exe = None

    def __del__(self):
        self.cleanup()


class BruteForceJudge:


    def compare_solutions(
        self,
        sol_code: str, sol_lang: Lang,
        brute_code: str, brute_lang: Lang,
        tests: List[TestCase],
        tl: float = 3.0,
        progress_cb=None,
    ) -> Tuple[List[JudgeResult], List[TestCase]]:

        sol_eng   = JudgeEngine()
        brute_eng = JudgeEngine()
        ok1, e1 = sol_eng.compile(sol_code, sol_lang)
        ok2, e2 = brute_eng.compile(brute_code, brute_lang)
        if not ok1: return [JudgeResult(0, 0, "", verdict=Verdict.CE, stderr=e1)], []
        if not ok2: return [JudgeResult(0, 0, "", verdict=Verdict.CE, stderr=e2)], []

        results = []; bad = []
        for i, tc in enumerate(tests):
            r1 = sol_eng._judge_one(tc, tl, 512, JudgeConfig())
            r2 = brute_eng._judge_one(tc, tl, 512, JudgeConfig())
            tc.output_data = r2.actual_out
            ok, diff = compare_ignore_ws(r2.actual_out, r1.actual_out)
            r1.expected_out = r2.actual_out
            r1.verdict = Verdict.AC if ok else Verdict.WA
            r1.diff = diff
            results.append(r1)
            if not ok: bad.append(tc)
            if progress_cb: progress_cb(i + 1, len(tests))

        sol_eng.cleanup(); brute_eng.cleanup()
        return results, bad
