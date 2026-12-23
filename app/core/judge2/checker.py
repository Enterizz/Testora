
from __future__ import annotations

import json
import hashlib
import math
import os
import re
import re
import subprocess
import tempfile
import time
import threading
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Callable, Optional

from ..judge import compile_cpp, hidden_process_kwargs, python_command
from .models import CheckerConfig, JudgeVerdict

MAX_OUTPUT_BYTES = 16 * 1024 * 1024
MAX_CUSTOM_LOG = 2000
MAX_CUSTOM_OUTPUT = 64 * 1024


@dataclass
class CheckResult:
    verdict: JudgeVerdict
    score_ratio: float = 1.0
    message: str = ""
    runtime_ms: float = 0.0
    exit_code: Optional[int] = None
    stderr: str = ""


@dataclass(frozen=True)
class CheckerSpec:
    kind: str
    name: str
    description: str
    compare: Callable


def _result(ok: bool, message: str = "") -> CheckResult:
    return CheckResult(JudgeVerdict.AC if ok else JudgeVerdict.WA, 1.0 if ok else 0.0, message[:500])


def _exact(expected: str, actual: str, cfg: CheckerConfig) -> CheckResult:
    e, a = expected.encode("utf-8"), actual.encode("utf-8")
    if cfg.options.get("ignore_bom", False):
        e, a = e.removeprefix(b"\xef\xbb\xbf"), a.removeprefix(b"\xef\xbb\xbf")
    if cfg.options.get("normalize_newlines", True):
        e = e.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        a = a.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if cfg.options.get("trim_trailing_whitespace", True):
        e = b"\n".join(line.rstrip(b" \t") for line in e.split(b"\n"))
        a = b"\n".join(line.rstrip(b" \t") for line in a.split(b"\n"))
    if cfg.options.get("trim_final_newline", True):
        e, a = e.rstrip(b"\n"), a.rstrip(b"\n")
    if len(e) > MAX_OUTPUT_BYTES or len(a) > MAX_OUTPUT_BYTES:
        return CheckResult(JudgeVerdict.WA, 0.0, "Output vượt giới hạn checker (16 MiB)")
    if e == a:
        return _result(True)
    pos = next((i for i, (x, y) in enumerate(zip(e, a)) if x != y), min(len(e), len(a)))
    return _result(False, f"Byte khác đầu tiên tại vị trí {pos}; expected {len(e)} byte, actual {len(a)} byte")


def _text(expected: str, actual: str, cfg: CheckerConfig) -> CheckResult:
    opt = cfg.options
    def normalize(value: str) -> str:
        if opt.get("normalize_newlines", True):
            value = value.replace("\r\n", "\n").replace("\r", "\n")
        lines = value.split("\n")
        if opt.get("trim_line_end", False): lines = [x.rstrip() for x in lines]
        if opt.get("trim_line_start", False): lines = [x.lstrip() for x in lines]
        if opt.get("ignore_blank_lines", False): lines = [x for x in lines if x.strip()]
        value = "\n".join(lines)
        if opt.get("collapse_whitespace", False): value = re.sub(r"\s+", " ", value)
        if opt.get("trim_output", False): value = value.strip()
        if not opt.get("case_sensitive", True): value = value.casefold()
        return value
    e, a = normalize(expected), normalize(actual)
    if len(expected.encode("utf-8")) > MAX_OUTPUT_BYTES or len(actual.encode("utf-8")) > MAX_OUTPUT_BYTES:
        return CheckResult(JudgeVerdict.WA, 0.0, "Output vượt giới hạn checker (16 MiB)")
    if e == a: return _result(True)
    pos = next((i for i, (x, y) in enumerate(zip(e, a)) if x != y), min(len(e), len(a)))
    return _result(False, f"Văn bản khác tại ký tự {pos} theo quy tắc đã chọn")


def _tokens(expected: str, actual: str, cfg: CheckerConfig) -> CheckResult:
    e, a = expected.split(), actual.split()
    if not cfg.options.get("case_sensitive", True): e, a = [x.casefold() for x in e], [x.casefold() for x in a]
    if e == a: return _result(True)
    for i in range(min(len(e), len(a))):
        if e[i] != a[i]: return _result(False, f"Token {i + 1}: expected {e[i]!r}, actual {a[i]!r}")
    return _result(False, f"Số token khác nhau: expected {len(e)}, actual {len(a)}")


def _floats(expected: str, actual: str, cfg: CheckerConfig) -> CheckResult:
    e, a = expected.split(), actual.split()
    if len(e) != len(a): return _result(False, f"Số token khác nhau: expected {len(e)}, actual {len(a)}")
    opt = cfg.options
    mode = opt.get("tolerance_mode", "combined")
    try:
        at = Decimal(str(opt.get("abs_tol", cfg.float_eps)))
        rt = Decimal(str(opt.get("rel_tol", cfg.float_eps)))
        if not at.is_finite() or not rt.is_finite() or at < 0 or rt < 0: raise ValueError()
    except Exception:
        return CheckResult(JudgeVerdict.SE, 0.0, "Cấu hình sai số không hợp lệ")
    for i, (et, av) in enumerate(zip(e, a), 1):
        try: x, y = Decimal(et), Decimal(av)
        except InvalidOperation:
            if et.casefold() != av.casefold() if not opt.get("case_sensitive", True) else et != av:
                return _result(False, f"Token {i} không phải số hoặc không khớp: {et!r} / {av!r}")
            continue
        if x.is_nan() or y.is_nan():
            if opt.get("allow_nan", False) and x.is_nan() and y.is_nan(): continue
            return _result(False, f"NaN không được chấp nhận tại token {i}")
        if x.is_infinite() or y.is_infinite():
            if opt.get("allow_infinity", True) and x == y: continue
            return _result(False, f"Vô cực không hợp lệ hoặc khác nhau tại token {i}")
        delta = abs(x-y)
        limit = at if mode == "absolute" else rt * abs(x) if mode == "relative" else max(at, rt * abs(x))
        if delta > limit: return _result(False, f"Token {i}: expected {et}, actual {av}, sai số {delta} > {limit}")
    return _result(True)


def _json(expected: str, actual: str, cfg: CheckerConfig) -> CheckResult:
    try: e, a = json.loads(expected), json.loads(actual)
    except (ValueError, TypeError) as exc: return _result(False, f"JSON không hợp lệ: {str(exc)[:180]}")
    def equal(x, y):
        if type(x) is not type(y): return False
        if isinstance(x, dict):
            if cfg.options.get("allow_extra_fields", False):
                if not x.keys() <= y.keys(): return False
            elif x.keys() != y.keys(): return False
            return all(equal(x[k], y[k]) for k in x)
        if isinstance(x, list):
            return (len(x) == len(y) or cfg.options.get("allow_extra_items", False)) and all(equal(i, j) for i, j in zip(x, y))
        return x == y
    return _result(equal(e, a), "JSON khác cấu trúc hoặc giá trị")


_REGISTRY: dict[str, CheckerSpec] = {}
def register_checker(spec: CheckerSpec, *, replace: bool = False) -> None:
    if spec.kind in _REGISTRY and not replace: raise ValueError(f"Checker already registered: {spec.kind}")
    _REGISTRY[spec.kind] = spec

for _spec in (
    CheckerSpec("exact", "So sánh chính xác", "Output phải khớp từng byte.", _exact),
    CheckerSpec("text", "So sánh văn bản", "Chọn quy tắc chữ hoa, khoảng trắng và xuống dòng.", _text),
    CheckerSpec("ignore_ws", "So sánh theo từ", "Bỏ qua xuống dòng và khoảng trắng giữa token.", _tokens),
    CheckerSpec("token", "So sánh theo từ", "Bỏ qua xuống dòng và khoảng trắng giữa token.", _tokens),
    CheckerSpec("float", "So sánh số thực", "So sánh token số với sai số đã cấu hình.", _floats),
    CheckerSpec("json", "So sánh có cấu trúc (JSON)", "So sánh kiểu, cấu trúc và giá trị JSON.", _json),
): register_checker(_spec)


def checker_catalog() -> list[dict]:
    return [dict(kind=s.kind, name=s.name, description=s.description) for s in _REGISTRY.values()]


def validate_checker_config(cfg: CheckerConfig) -> list[str]:
    errors = []
    if cfg.kind in ("custom", "custom_scoring"):
        if not cfg.custom_source.strip() and not cfg.custom_path: errors.append("Chưa có source hoặc đường dẫn checker")
        if cfg.protocol_version not in (0, 1): errors.append("Phiên bản giao thức checker không được hỗ trợ")
        try:
            if not math.isfinite(float(cfg.timeout_s)) or cfg.timeout_s <= 0: errors.append("Timeout checker phải hữu hạn và lớn hơn 0")
        except (TypeError, ValueError): errors.append("Timeout checker phải là số hữu hạn lớn hơn 0")
    elif cfg.kind not in _REGISTRY:
        errors.append(f"Loại checker không hỗ trợ: {cfg.kind}")
    if cfg.kind == "float" and cfg.options.get("tolerance_mode", "combined") not in ("absolute", "relative", "combined"):
        errors.append("Chế độ sai số không hợp lệ")
    return errors


_compiled_checker_cache: dict = {}
def _get_compiled_checker(cfg: CheckerConfig) -> Optional[str]:
    from ..compiler_settings import load_settings
    source = cfg.custom_source
    if cfg.custom_path and not source:
        with open(cfg.custom_path, "r", encoding="utf-8") as f: source = f.read()
    key = (hashlib.sha256(source.encode("utf-8")).hexdigest(), load_settings().cache_key(), cfg.custom_lang)
    if key in _compiled_checker_cache: return _compiled_checker_cache[key]
    if cfg.custom_lang == "cpp":
        include_dir = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        exe, _err = compile_cpp(source, extra_flags=[f"-I{include_dir}"])
        _compiled_checker_cache[key] = exe
    else:
        f = tempfile.NamedTemporaryFile(suffix=".py", mode="w", delete=False, encoding="utf-8")
        f.write(source); f.close(); _compiled_checker_cache[key] = f.name
    return _compiled_checker_cache[key]


def _run_custom_checker(cfg: CheckerConfig, input_data: str, expected: str, actual: str,
                        cancel_event: Optional[threading.Event] = None) -> CheckResult:
    try: exe = _get_compiled_checker(cfg)
    except Exception as exc: return CheckResult(JudgeVerdict.SE, 0.0, f"Không nạp được checker: {exc}")
    if not exe: return CheckResult(JudgeVerdict.SE, 0.0, "Không biên dịch được checker")
    with tempfile.TemporaryDirectory(prefix="testora_checker_") as td:
        paths = [os.path.join(td, x) for x in ("input.txt", "answer.txt", "output.txt", "config.json")]
        try:
            for path, data in zip(paths[:3], (input_data, expected, actual)):
                with open(path, "w", encoding="utf-8", newline="") as f: f.write(data)
            with open(paths[3], "w", encoding="utf-8") as f: json.dump(cfg.options, f)
            cmd = [exe] if cfg.custom_lang == "cpp" else python_command(exe)
            cmd.extend(paths)
            started = time.perf_counter()
            with tempfile.TemporaryFile(mode="w+b", dir=td) as out_file, tempfile.TemporaryFile(mode="w+b", dir=td) as err_file:
                p = subprocess.Popen(cmd, stdout=out_file, stderr=err_file, cwd=td, **hidden_process_kwargs())
                deadline = started + max(.1, cfg.timeout_s)
                overflow = False
                while p.poll() is None:
                    if cancel_event is not None and cancel_event.is_set():
                        try:
                            from .sandbox import _kill_tree
                            _kill_tree(p.pid)
                        except Exception:
                            p.kill()
                        p.wait(timeout=2)
                        return CheckResult(JudgeVerdict.PENDING, 0.0, "Đã dừng checker theo yêu cầu")
                    if time.perf_counter() >= deadline:
                        try:
                            from .sandbox import _kill_tree
                            _kill_tree(p.pid)
                        except Exception:
                            p.kill()
                        p.wait(timeout=2)
                        return CheckResult(JudgeVerdict.SE, 0.0, f"Checker timeout sau {cfg.timeout_s:g}s")
                    if os.fstat(out_file.fileno()).st_size > MAX_CUSTOM_OUTPUT or os.fstat(err_file.fileno()).st_size > MAX_CUSTOM_LOG * 4:
                        overflow = True
                        try:
                            from .sandbox import _kill_tree
                            _kill_tree(p.pid)
                        except Exception:
                            p.kill()
                        p.wait(timeout=2)
                        break
                    time.sleep(.01)
                ms = (time.perf_counter()-started)*1000
                if overflow:
                    return CheckResult(JudgeVerdict.SE, 0.0, "Checker vượt giới hạn stdout/stderr", ms, p.returncode)
                out_file.seek(0); err_file.seek(0)
                stdout = out_file.read(MAX_CUSTOM_OUTPUT + 1).decode("utf-8", errors="replace")
                stderr = err_file.read(MAX_CUSTOM_LOG).decode("utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            return CheckResult(JudgeVerdict.SE, 0.0, f"Checker timeout sau {cfg.timeout_s:g}s")
        except Exception as exc: return CheckResult(JudgeVerdict.SE, 0.0, f"Lỗi chạy checker: {exc}")
        if cfg.protocol_version == 0:
            return _legacy_checker_result(p.returncode, stdout, stderr, ms)
        try:
            def strict_object(pairs):
                obj = {}
                for key, value in pairs:
                    if key in obj: raise ValueError(f"duplicate field: {key}")
                    obj[key] = value
                return obj
            data = json.loads(stdout, object_pairs_hook=strict_object)
            if (not isinstance(data, dict) or type(data.get("protocol")) is not int or data.get("protocol") != 1
                    or set(data) - {"protocol", "status", "score", "message"}
                    or data.get("status") not in ("accepted", "wrong_answer", "partial", "format_error")):
                raise ValueError("protocol/status không hợp lệ")
            score = data.get("score")
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError("score phải là số hữu hạn trong khoảng 0..1")
            if p.returncode != 0: raise ValueError(f"exit code {p.returncode}")
            status = data["status"]
            verdict = {"accepted": JudgeVerdict.AC, "wrong_answer": JudgeVerdict.WA,
                       "partial": JudgeVerdict.PARTIAL, "format_error": JudgeVerdict.PE}[status]
            if status == "accepted" and score != 1: raise ValueError("accepted yêu cầu score=1")
            if status == "wrong_answer" and score != 0: raise ValueError("wrong_answer yêu cầu score=0")
            message = data.get("message", "")
            if not isinstance(message, str): raise ValueError("message phải là chuỗi")
            return CheckResult(verdict, float(score), message[:500], ms, p.returncode, stderr)
        except (ValueError, TypeError) as exc:
            return CheckResult(JudgeVerdict.SE, 0.0, f"Checker Error: kết quả JSON không hợp lệ ({exc})", ms, p.returncode, stderr)


def _legacy_checker_result(returncode: int, stdout: str, stderr: str, runtime_ms: float) -> CheckResult:

    message = stdout.strip()[:500]
    match = re.search(r"score\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)", message, re.I)
    score = None
    if match:
        try: score = float(match.group(1))
        except ValueError: pass
        if score is None or not math.isfinite(score) or not 0 <= score <= 1:
            return CheckResult(JudgeVerdict.SE, 0.0, "Checker cũ trả score không hợp lệ", runtime_ms, returncode, stderr)
    if returncode == 0: return CheckResult(JudgeVerdict.AC, 1.0 if score is None else score, message, runtime_ms, returncode, stderr)
    if returncode == 2: return CheckResult(JudgeVerdict.PE, 1.0 if score is None else score, message, runtime_ms, returncode, stderr)
    if returncode == 1: return CheckResult(JudgeVerdict.WA, 0.0 if score is None else score, message, runtime_ms, returncode, stderr)
    detail = message or stderr or "không có chẩn đoán"
    return CheckResult(JudgeVerdict.SE, 0.0, f"Checker exit={returncode}: {detail[:450]}", runtime_ms, returncode, stderr)


def run_checker(cfg: CheckerConfig, input_data: str, expected: str, actual: str,
                cancel_event: Optional[threading.Event] = None) -> CheckResult:
    errors = validate_checker_config(cfg)
    if errors: return CheckResult(JudgeVerdict.SE, 0.0, "; ".join(errors))
    if cfg.kind in ("custom", "custom_scoring"): return _run_custom_checker(cfg, input_data, expected, actual, cancel_event)
    return _REGISTRY[cfg.kind].compare(expected, actual, cfg)
