from __future__ import annotations
import os, sys, time, shutil, subprocess, tempfile, threading, uuid
import ctypes
from dataclasses import dataclass, field
from typing import Callable, List, Optional

try:
    import psutil
except ImportError:
    psutil = None

from ..judge import hidden_process_kwargs, python_command

_IS_WINDOWS = os.name == "nt"
MAX_CAPTURE_BYTES = 64 * 1024 * 1024
MAX_STDERR_BYTES = 1024 * 1024
_CASE_SENSITIVE_UNAVAILABLE_VOLUMES = set()


@dataclass
class ExecOutcome:
    exit_code: Optional[int] = None
    time_ms: float = 0.0
    memory_kb: int = 0
    tle: bool = False
    mle: bool = False
    stderr: str = ""
    system_error: str = ""
    output_data: str = ""
    output_found: bool = False
    cancelled: bool = False


def _try_enable_case_sensitive_dir(path: str) -> None:
    if not _IS_WINDOWS:
        return
    volume = os.path.splitdrive(os.path.abspath(path))[0].casefold()
    if volume in _CASE_SENSITIVE_UNAVAILABLE_VOLUMES:
        return
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                                         ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                         ctypes.c_void_p)
        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.SetFileInformationByHandle.argtypes = (ctypes.c_void_p, ctypes.c_int,
                                                         ctypes.c_void_p, ctypes.c_uint32)
        kernel32.SetFileInformationByHandle.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel32.CloseHandle.restype = ctypes.c_int

        class _CaseSensitiveInfo(ctypes.Structure):
            _fields_ = [("Flags", ctypes.c_uint32)]

        handle = kernel32.CreateFileW(path, 0x0100, 0x7, None, 3, 0x02000000, None)
        invalid = ctypes.c_void_p(-1).value
        if handle not in (None, invalid):
            try:
                info = _CaseSensitiveInfo(1)
                if kernel32.SetFileInformationByHandle(handle, 23, ctypes.byref(info),
                                                       ctypes.sizeof(info)):
                    return
            finally:
                kernel32.CloseHandle(handle)

        result = subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", path, "enable"],
                                capture_output=True, timeout=5, **hidden_process_kwargs())
        if result.returncode != 0:
            _CASE_SENSITIVE_UNAVAILABLE_VOLUMES.add(volume)
    except Exception:
        try:
            subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", path, "enable"],
                            capture_output=True, timeout=5, **hidden_process_kwargs())
        except Exception:
            _CASE_SENSITIVE_UNAVAILABLE_VOLUMES.add(volume)


def _case_insensitive_path(dir_path: str, expected_name: str) -> str:
    exact = os.path.join(dir_path, expected_name)
    if os.path.isfile(exact):
        return exact
    try:
        matches = [name for name in os.listdir(dir_path)
                   if name.casefold() == expected_name.casefold()]
        return os.path.join(dir_path, matches[0]) if len(matches) == 1 else ""
    except OSError:
        return ""


class _MemoryWatcher(threading.Thread):
    def __init__(self, pid: int, limit_mb: int = 0, interval: float = 0.05):
        super().__init__(daemon=True)
        self.pid = pid
        self.interval = interval
        self.limit_kb = max(0, int(limit_mb or 0)) * 1024
        self.peak_kb = 0
        self.exceeded = False
        self._stop_evt = threading.Event()

    def run(self):
        if psutil is None:
            return
        try:
            proc = psutil.Process(self.pid)
        except Exception:
            return
        while not self._stop_evt.is_set():
            try:
                total = proc.memory_info().rss
                for child in proc.children(recursive=True):
                    try:
                        total += child.memory_info().rss
                    except Exception:
                        pass
                self.peak_kb = max(self.peak_kb, total // 1024)
                if self.limit_kb and total > self.limit_kb * 1024:
                    self.exceeded = True
                    break
            except Exception:
                break
            self._stop_evt.wait(self.interval)

    def stop(self):
        self._stop_evt.set()


def _kill_tree(pid: int):
    if psutil is not None:
        try:
            parent = psutil.Process(pid)
            procs = parent.children(recursive=True)
            procs.append(parent)
            for p in procs:
                try:
                    p.kill()
                except Exception:
                    pass
            return
        except Exception:
            pass
    if _IS_WINDOWS:
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, timeout=5, **hidden_process_kwargs())
            return
        except Exception:
            pass
    try:
        os.kill(pid, 9)
    except Exception:
        pass


def make_sandbox_dir(base_dir: str, job_id: str = "") -> str:
    job_id = job_id or uuid.uuid4().hex[:10]
    path = os.path.join(base_dir, f"job_{job_id}")
    os.makedirs(path, exist_ok=True)
    return path


def run_in_sandbox(exe: str, lang: str, sandbox_dir: str,
                    input_filename: str, output_filename: str, input_data: str,
                    time_limit_s: float, memory_limit_mb: int,
                    extra_args: Optional[List[str]] = None,
                    use_stdin: bool = False, use_stdout: bool = False,
                    input_file_aliases: Optional[List[str]] = None,
                    cancel_event: Optional[threading.Event] = None,
                    on_phase: Optional[Callable[[str], None]] = None) -> ExecOutcome:
    outcome = ExecOutcome()
    try:


        if not use_stdin:
            if on_phase:
                on_phase("Đang sao chép input")
            with open(os.path.join(sandbox_dir, input_filename), "w",
                      encoding="utf-8", newline="\n") as f:
                f.write(input_data)
            for alias in input_file_aliases or []:
                if alias.casefold() == input_filename.casefold() and alias != input_filename:
                    with open(os.path.join(sandbox_dir, alias), "w", encoding="utf-8", newline="\n") as f:
                        f.write(input_data)
    except OSError as e:
        outcome.system_error = f"Không chuẩn bị được sandbox: {e}"
        return outcome

    cmd = [exe] if lang == "cpp" else python_command(exe, extra_args)

    run_env = os.environ.copy()
    try:
        from ..paths import COMPILER_BIN_DIR
        if os.path.isdir(COMPILER_BIN_DIR):
            run_env["PATH"] = COMPILER_BIN_DIR + os.pathsep + run_env.get("PATH", "")
    except Exception:
        pass

    popen_kwargs = dict(
        cwd=sandbox_dir,
        stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=run_env,
    )
    if _IS_WINDOWS:
        popen_kwargs.update(hidden_process_kwargs(subprocess.CREATE_NEW_PROCESS_GROUP))

    watcher: Optional[_MemoryWatcher] = None
    proc = None
    stdout_b = b""
    stderr_b = b""
    try:
        with tempfile.TemporaryFile(mode="w+b", dir=sandbox_dir) as stdout_file, \
                tempfile.TemporaryFile(mode="w+b", dir=sandbox_dir) as stderr_file:
            stdin_file = None
            if use_stdin:
                stdin_file = tempfile.TemporaryFile(mode="w+b", dir=sandbox_dir)
                try:
                    for offset in range(0, len(input_data), 1024 * 1024):
                        stdin_file.write(input_data[offset:offset + 1024 * 1024].encode(
                            "utf-8", errors="replace"))
                    stdin_file.seek(0)
                except OSError as exc:
                    outcome.system_error = f"Không chuẩn bị được stdin: {exc}"
                    return outcome
            popen_kwargs["stdin"] = stdin_file if stdin_file else subprocess.DEVNULL
            popen_kwargs["stdout"] = stdout_file
            popen_kwargs["stderr"] = stderr_file
            t0 = time.perf_counter()
            try:
                if on_phase:
                    on_phase("Đang chạy test")
                proc = subprocess.Popen(cmd, **popen_kwargs)
                watcher = _MemoryWatcher(proc.pid, memory_limit_mb)
                watcher.start()
                deadline = t0 + max(0.0, float(time_limit_s))
                while proc.poll() is None:
                    if cancel_event is not None and cancel_event.is_set():
                        _kill_tree(proc.pid)
                        outcome.cancelled = True
                    elif watcher.exceeded:
                        _kill_tree(proc.pid)
                        outcome.mle = True
                    elif (os.fstat(stdout_file.fileno()).st_size > MAX_CAPTURE_BYTES or
                          os.fstat(stderr_file.fileno()).st_size > MAX_STDERR_BYTES):
                        _kill_tree(proc.pid)
                        outcome.system_error = ("Output vượt giới hạn 64 MiB hoặc log stderr vượt giới hạn 1 MiB.")
                    else:
                        remaining = deadline - time.perf_counter()
                        if remaining <= 0:
                            _kill_tree(proc.pid)
                            outcome.tle = True
                        else:
                            try:
                                proc.wait(timeout=min(0.05, remaining))
                            except subprocess.TimeoutExpired:
                                continue
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        _kill_tree(proc.pid)
                        try:
                            proc.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            pass
                    break
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                outcome.exit_code = proc.returncode
            finally:
                if watcher:
                    watcher.stop()
                    watcher.join(timeout=1)
                if stdin_file:
                    stdin_file.close()

            outcome.time_ms = elapsed_ms
            outcome.memory_kb = watcher.peak_kb if watcher else 0
            if memory_limit_mb > 0 and outcome.memory_kb > memory_limit_mb * 1024:
                outcome.mle = True
            if not outcome.tle and not outcome.mle and not outcome.cancelled and not outcome.system_error:
                if (os.fstat(stdout_file.fileno()).st_size > MAX_CAPTURE_BYTES or
                        os.fstat(stderr_file.fileno()).st_size > MAX_STDERR_BYTES):
                    outcome.system_error = "Output vượt giới hạn 64 MiB hoặc log stderr vượt giới hạn 1 MiB."
                else:
                    stdout_file.seek(0)
                    stderr_file.seek(0)
                    stdout_b = stdout_file.read(MAX_CAPTURE_BYTES + 1)
                    stderr_b = stderr_file.read(MAX_STDERR_BYTES)
            else:
                stderr_file.seek(0)
                stderr_b = stderr_file.read(MAX_STDERR_BYTES)
            outcome.stderr = stderr_b.decode("utf-8", errors="replace")[:2000]

    except FileNotFoundError:
        outcome.system_error = f"Không tìm thấy executable: {exe}"
    except PermissionError:
        outcome.system_error = f"Không có quyền chạy: {exe}"
    except Exception as e:
        outcome.system_error = f"Lỗi khởi động process: {e}"
    finally:
        if proc is not None and proc.poll() is None:
            _kill_tree(proc.pid)

    if not outcome.tle and not outcome.system_error and not outcome.cancelled:
        if use_stdout:
            outcome.output_data = stdout_b.decode("utf-8", errors="replace")
            outcome.output_found = True
        else:
            out_path = _case_insensitive_path(sandbox_dir, output_filename)
            if out_path and os.path.isfile(out_path):
                try:
                    if os.path.getsize(out_path) > MAX_CAPTURE_BYTES:
                        outcome.system_error = "Output vượt giới hạn 64 MiB."
                    else:
                        with open(out_path, "r", encoding="utf-8", errors="replace") as f:
                            outcome.output_data = f.read(MAX_CAPTURE_BYTES + 1)
                    outcome.output_found = True
                except OSError:
                    outcome.output_found = False
    return outcome


def cleanup_sandbox(path: str, keep: bool = False):
    if keep:
        return
    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass
