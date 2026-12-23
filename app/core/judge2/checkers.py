


























































from __future__ import annotations

import atexit
import hashlib
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

try:
    import resource as _resource                             
except Exception:                                            
    _resource = None

try:
    import psutil
except Exception:                                            
    psutil = None

from ..judge import compile_cpp, hidden_process_kwargs, python_command
from .models import CheckerConfig, JudgeVerdict

_IS_WINDOWS = os.name == "nt"
OUTPUT_CAP = 64 * 1024
MEM_SLACK_MB = 64
STDIN_DELIMITER = "=====TESTORA-SECTION====="


@dataclass
class CheckResult:
    verdict: JudgeVerdict
    score_ratio: float = 1.0
    message: str = ""
    runtime_ms: float = 0.0
    exit_code: Optional[int] = None
    stderr: str = ""


def _cke(msg: str, runtime_ms: float = 0.0, exit_code: Optional[int] = None,
         stderr: str = "") -> CheckResult:
    return CheckResult(JudgeVerdict.CKE, 0.0, msg[:500], runtime_ms, exit_code, stderr[:2000])


                                                                                   

@dataclass
class CheckerSpec:
    id: str
    label: str
    description: str
    options: List[dict] = field(default_factory=list)
    supports_partial: bool = False
    needs_source: bool = False
    needs_submission_source: bool = True                                                     
    protocol: str = ""                                                  
    aliases: Tuple[str, ...] = ()


def _opt(name, label, typ, default, help_, choices=None) -> dict:
    d = {"name": name, "label": label, "type": typ, "default": default, "help": help_}
    if choices is not None:
        d["choices"] = list(choices)
    return d


_D = CheckerConfig()

_LINE_OPTS = [
    _opt("case_sensitive", "Phân biệt hoa/thường", "bool", _D.case_sensitive, "Tắt: 'Yes' == 'yes'."),
    _opt("trim_trailing_ws", "Bỏ khoảng trắng cuối dòng / dòng trống cuối file", "bool",
         _D.trim_trailing_ws, "Bật: bỏ khoảng trắng cuối mỗi dòng và các dòng trống ở cuối file."),
    _opt("ignore_blank_lines", "Bỏ qua dòng trống", "bool", _D.ignore_blank_lines,
         "Bỏ mọi dòng trống ở bất kỳ vị trí nào."),
    _opt("line_ignore_ws", "Gộp khoảng trắng trong dòng", "bool", _D.line_ignore_ws,
         "Mọi dãy khoảng trắng trong dòng (và đầu/cuối dòng) coi như một dấu cách."),
]
_FLOAT_OPTS = [
    _opt("float_mode", "Kiểu sai số", "choice", _D.float_mode,
         "combined: |a-b| <= eps*max(1,|b|); abs: sai số tuyệt đối; rel: sai số tương đối; "
         "either: đạt abs hoặc rel.", ["combined", "abs", "rel", "either"]),
    _opt("float_eps", "eps (combined)", "float", _D.float_eps, "Dùng cho combined."),
    _opt("float_abs_eps", "eps tuyệt đối", "float", _D.float_abs_eps, "Dùng cho abs/either."),
    _opt("float_rel_eps", "eps tương đối", "float", _D.float_rel_eps, "Dùng cho rel/either."),
]
_EXT_OPTS = [
    _opt("custom_lang", "Ngôn ngữ checker", "choice", _D.custom_lang, "cpp hoặc python.", ["cpp", "python"]),
    _opt("timeout_s", "Timeout checker (s)", "float", _D.timeout_s, "Quá hạn là CKE."),
    _opt("checker_memory_mb", "Giới hạn bộ nhớ checker (MB)", "int", _D.checker_memory_mb, "8..4096."),
    _opt("score_regex", "Regex lấy điểm", "str", _D.score_regex,
         "Rỗng = mặc định theo protocol. Nhóm bắt đầu tiên là số 0..1."),
]

_PROTOCOL_DOC = ("legacy: argv input output answer; exit 0 AC, 1 WA, 2 AC+PE, khác CKE; điểm `score=`. "
                 "testlib: exit 0 AC,1 WA,2 PE->WA,3 fail->CKE,4 WA,7 points,8 WA. "
                 "themis: stdout dòng đầu là điểm 0..1. args: cfg.arg_order. "
                 "stdin: input/answer/output qua stdin, ngăn cách bởi " + STDIN_DELIMITER + ".")

_SPECS: "OrderedDict[str, CheckerSpec]" = OrderedDict()


def _add_spec(spec: CheckerSpec) -> None:
    _SPECS[spec.id] = spec


_add_spec(CheckerSpec("exact", "So sánh chính xác",
                      "Giống từng byte (chỉ chuẩn hoá \\r\\n -> \\n).",
                      [_LINE_OPTS[1]]))
_add_spec(CheckerSpec("token", "So sánh token (bỏ qua khoảng trắng)",
                      "So sánh từng token cách nhau bởi khoảng trắng/xuống dòng.",
                      aliases=("ignore_ws",)))
_add_spec(CheckerSpec("case_insensitive", "Token, không phân biệt hoa/thường",
                      "Như token nhưng 'YES' == 'yes'."))
_add_spec(CheckerSpec("line", "So sánh theo dòng", "So sánh từng dòng với các tuỳ chọn chuẩn hoá.",
                      list(_LINE_OPTS)))
_add_spec(CheckerSpec("float", "Số thực", "Token số so với sai số; token không phải số phải khớp chính xác.",
                      list(_FLOAT_OPTS)))
_add_spec(CheckerSpec("special", "Special Judge", "Chương trình checker riêng (C++/Python).",
                      [_opt("protocol", "Protocol", "choice", _D.protocol,
                            "Cách truyền tham số / đọc kết quả.",
                            ["legacy", "testlib", "themis", "args", "stdin"]),
                       _opt("arg_order", "Thứ tự tham số (args)", "str", _D.arg_order,
                            "Hoán vị của input,output,answer.")] + _EXT_OPTS,
                      supports_partial=True, needs_source=True, protocol=_PROTOCOL_DOC,
                      aliases=("custom", "custom_scoring")))
_add_spec(CheckerSpec("partial", "Chấm điểm một phần (built-in)",
                      "Điểm theo tỉ lệ dòng/token đúng; chỉ AC khi đúng toàn bộ.",
                      [_opt("partial_mode", "Cách tính", "choice", _D.partial_mode,
                            "line_ratio, token_ratio hoặc steps (bậc thang theo tỉ lệ dòng đúng).",
                            ["line_ratio", "token_ratio", "steps"]),
                       _opt("partial_steps", "Bậc thang", "list", [],
                            "[[tỉ lệ đúng tối thiểu, tỉ lệ điểm], ...]")] + list(_LINE_OPTS),
                      supports_partial=True))
_add_spec(CheckerSpec("output_only", "Output-only",
                      "Thí sinh nộp file output; so sánh theo dòng.",
                      [_opt("output_pattern", "Mẫu tên file output", "str", _D.output_pattern,
                            "Placeholder {problem} {test}.")] + list(_LINE_OPTS),
                      needs_submission_source=False))
_add_spec(CheckerSpec("adapter", "Custom Checker Adapter",
                      "Checker ngoài theo một adapter có tên (testlib, themis, stdin, exitcode-score...).",
                      [_opt("adapter", "Adapter", "choice", "", "Tên adapter đã đăng ký.", None)]
                      + _EXT_OPTS, supports_partial=True, needs_source=True, protocol=_PROTOCOL_DOC))

KIND_ALIASES: Dict[str, str] = {
    "custom": "special", "custom_scoring": "special", "ignore_ws": "token",
    "special_judge": "special", "spj": "special", "casefold": "case_insensitive",
}
BUILTIN_KINDS = ("exact", "token", "case_insensitive", "line", "float", "partial", "output_only")
EXTERNAL_KINDS = ("special", "adapter")


def normalize_kind(kind) -> str:
    k = str(kind or "").strip().lower().replace("-", "_")
    if not k:
        return "exact"
    return KIND_ALIASES.get(k, k)


def describe_all() -> List[CheckerSpec]:
    specs = list(_SPECS.values())
    names = list_adapters()
    for s in specs:
        if s.id == "adapter":
            for o in s.options:
                if o["name"] == "adapter":
                    o["choices"] = names
    return specs


def checker_label(kind) -> str:
    k = normalize_kind(kind)
    s = _SPECS.get(k)
    return s.label if s else str(kind)


                                                                                          

def _nl(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n")


def _short(s, n=60) -> str:
    r = repr(s)
    return r if len(r) <= n else r[:n - 3] + "..."


def _line_norm(text: str, cfg: CheckerConfig) -> List[str]:
    lines = _nl(text).split("\n")
    out = []
    for ln in lines:
        if cfg.line_ignore_ws:
            ln = " ".join(ln.split())
        elif cfg.trim_trailing_ws:
            ln = ln.rstrip()
        if not cfg.case_sensitive:
            ln = ln.casefold()
        out.append(ln)
    if cfg.ignore_blank_lines:
        out = [x for x in out if x.strip()]
    elif cfg.trim_trailing_ws:
        while out and out[-1] == "":
            out.pop()
    return out


def _diff_lines(e: List[str], a: List[str], what="Dòng") -> str:
    for i in range(min(len(e), len(a))):
        if e[i] != a[i]:
            return f"{what} {i + 1} khác: expected {_short(e[i])}, got {_short(a[i])}"
    return f"Số {what.lower()} khác nhau: expected {len(e)}, got {len(a)}"


def _cmp_exact(cfg, expected, actual):
    e, a = _nl(expected), _nl(actual)
    if cfg.trim_trailing_ws:
        e, a = e.rstrip("\n"), a.rstrip("\n")
    if e == a:
        return True, ""
    return False, _diff_lines(e.split("\n"), a.split("\n"))


def _cmp_token(cfg, expected, actual, fold=False):
    e, a = expected.split(), actual.split()
    if fold:
        e, a = [x.casefold() for x in e], [x.casefold() for x in a]
    if e == a:
        return True, ""
    return False, _diff_lines(e, a, "Token")


def _cmp_line(cfg, expected, actual):
    e, a = _line_norm(expected, cfg), _line_norm(actual, cfg)
    if e == a:
        return True, ""
    return False, _diff_lines(e, a)


_NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")
_SPEC_NUM_RE = re.compile(r"^[+-]?(?:nan|inf|infinity)$", re.IGNORECASE)


def _parse_num(tok: str) -> Optional[float]:
    if _NUM_RE.match(tok) or _SPEC_NUM_RE.match(tok):
        try:
            return float(tok)
        except (ValueError, OverflowError):
            return None
    return None


def _num_close(av: float, ev: float, cfg: CheckerConfig) -> bool:
    if math.isnan(ev) or math.isnan(av):
        return math.isnan(ev) and math.isnan(av)
    if math.isinf(ev) or math.isinf(av):
        return av == ev
    d = abs(av - ev)
    mode = (cfg.float_mode or "combined").lower()
    if mode == "abs":
        return d <= cfg.float_abs_eps
    if mode == "rel":
        return d <= cfg.float_rel_eps * abs(ev)
    if mode == "either":
        return d <= cfg.float_abs_eps or d <= cfg.float_rel_eps * abs(ev)
    return d <= cfg.float_eps * max(1.0, abs(ev))


def _cmp_float(cfg, expected, actual):
    e, a = expected.split(), actual.split()
    if len(e) != len(a):
        return False, f"Số token khác nhau: expected {len(e)}, got {len(a)}"
    for i, (et, at) in enumerate(zip(e, a)):
        if et == at:
            continue
        ev, av = _parse_num(et), _parse_num(at)
        if ev is None or av is None:
            return False, f"Token {i + 1} không khớp: expected {_short(et)}, got {_short(at)}"
        if not _num_close(av, ev, cfg):
            return False, f"Token {i + 1} sai số: expected {et}, got {at} (mode={cfg.float_mode})"
    return True, ""


def _sorted_steps(cfg) -> List[Tuple[float, float]]:
    steps = []
    for st in cfg.partial_steps or []:
        lo, sc = float(st[0]), float(st[1])
        if not (math.isfinite(lo) and math.isfinite(sc)) or not (0 <= lo <= 1) or not (0 <= sc <= 1):
            raise ValueError("bậc thang ngoài khoảng 0..1")
        steps.append((lo, sc))
    steps.sort()
    return steps


def _cmp_partial(cfg, expected, actual) -> CheckResult:
    mode = (cfg.partial_mode or "line_ratio").lower()
    if mode not in ("line_ratio", "token_ratio", "steps"):
        return _cke(f"partial_mode không hợp lệ: {cfg.partial_mode!r}")
    try:
        steps = _sorted_steps(cfg) if mode == "steps" else []
        if mode == "steps" and not steps:
            return _cke("partial_steps rỗng")
    except (ValueError, TypeError, IndexError) as e:
        return _cke(f"partial_steps không hợp lệ: {e}")
    if mode == "token_ratio":
        e, a = expected.split(), actual.split()
    else:
        e, a = _line_norm(expected, cfg), _line_norm(actual, cfg)
    denom = max(len(e), len(a))
    matched = sum(1 for i in range(min(len(e), len(a))) if e[i] == a[i])
    ratio = 1.0 if denom == 0 else matched / denom
    if matched == denom and len(e) == len(a):
        return CheckResult(JudgeVerdict.AC, 1.0, "")
    score = ratio
    if mode == "steps":
        score = 0.0
        for lo, sc in steps:
            if ratio >= lo:
                score = sc
    unit = "token" if mode == "token_ratio" else "dòng"
    return CheckResult(JudgeVerdict.WA, min(max(score, 0.0), 0.999999999),
                       f"Đúng {matched}/{denom} {unit} ({ratio:.1%}); {_diff_lines(e, a, 'Token' if mode == 'token_ratio' else 'Dòng')}"[:500])


                                                                                                  

_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
_BAD_CHARS = re.compile(r'[\x00-\x1f<>:"/\\|?*]')


def _safe_part(s: str) -> str:
    s = _BAD_CHARS.sub("_", str(s))
    s = s.replace("..", "_")
    return s


def output_only_filename(cfg, problem_code: str, test_name: str) -> str:


    pattern = getattr(cfg, "output_pattern", "") or "{problem}_{test}.out"
    p, t = _safe_part(problem_code), _safe_part(test_name)
    name = pattern.replace("{problem}", p).replace("{test}", t)
    name = _safe_part(name).strip().strip(".")
    if not name.strip("_ "):
        name = _safe_part(f"{problem_code}_{test_name}.out").strip(".") or "output.out"
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    return name[:200]


                                                                                           

_DEFAULT_SCORE_RE = r"score\s*=\s*([\d.]+)"
_FLOAT_TXT = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _clean(s: str) -> str:
    return _ANSI_RE.sub("", s or "").replace("\x00", "").strip()


def _to_score(txt: str) -> Tuple[Optional[float], str]:
    t = txt.strip()
    if "," in t and "." not in t:
        t = t.replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None, f"Checker trả score không hợp lệ: {txt[:30]!r}"
    if not math.isfinite(v) or not 0.0 <= v <= 1.0:
        return None, "Checker trả score không hợp lệ (phải trong khoảng 0..1)"
    return v, ""


def _extract_score(text: str, regex: str) -> Tuple[Optional[float], str]:

    try:
        rx = re.compile(regex, re.IGNORECASE)
    except re.error as e:
        return None, f"score_regex không hợp lệ: {e}"
    m = rx.search(text)
    if not m:
        return None, ""
    grp = m.group(1) if rx.groups >= 1 else m.group(0)
    if grp is None:
        return None, ""
    return _to_score(grp)


                                                                                      

class CheckerAdapter:
    name = ""
    label = ""
    uses_stdin = False

    def describe(self) -> str:
        return self.label or self.name

    def build_argv(self, exe_or_cmd, paths: Dict[str, str], cfg=None) -> List[str]:
        base = [exe_or_cmd] if isinstance(exe_or_cmd, str) else list(exe_or_cmd)
        return base + [paths["input"], paths["output"], paths["answer"]]

    def stdin_payload(self, input_data: str, expected: str, actual: str) -> Optional[bytes]:
        return None

    def parse_result(self, returncode: int, stdout: str, stderr: str,
                     score_regex: str = "") -> CheckResult:
        raise NotImplementedError

                         
    @staticmethod
    def _mk(verdict, ratio, msg, rc, stderr) -> CheckResult:
        return CheckResult(verdict, ratio, msg[:500], 0.0, rc, stderr.strip()[:2000])


def _simple_codes(rc, stdout, stderr, score_regex, default_regex, ac_codes=(0,), wa_codes=(1, 2),
                  pe_codes=(2,)) -> CheckResult:
    msg = _clean(stdout)
    err = _clean(stderr)
    regex = score_regex or default_regex
    score = None
    if regex:
        score, e = _extract_score(msg, regex)
        if e:
            return _cke(e, 0.0, rc, err)
    if rc in ac_codes:
        return CheckResult(JudgeVerdict.AC, score if score is not None else 1.0, msg[:500], 0.0, rc, err[:2000])
    if rc in wa_codes:
        prefix = "PE: " if rc in pe_codes else ""
        return CheckResult(JudgeVerdict.WA, score if score is not None else 0.0,
                           (prefix + msg)[:500], 0.0, rc, err[:2000])
    return _cke(f"Checker exit={rc}: {(msg or err or 'không có chẩn đoán')[:450]}", 0.0, rc, err)


class LegacyAdapter(CheckerAdapter):
    name, label = "legacy", "Legacy Testora (0 AC / 1 WA / 2 AC+PE)"

    def parse_result(self, returncode, stdout, stderr, score_regex=""):
        msg = (stdout or "").strip()[:500]                                                          
        err = (stderr or "").strip()[:2000]
        score = None
        if score_regex:
            score, e = _extract_score((stdout or ""), score_regex)
        else:
            score, e = _extract_score(msg, _DEFAULT_SCORE_RE)
        if e:
            return _cke(e, 0.0, returncode, err)
        if returncode == 0:
            return CheckResult(JudgeVerdict.AC, score if score is not None else 1.0, msg, 0.0, returncode, err)
        if returncode == 2:
            return CheckResult(JudgeVerdict.AC, score if score is not None else 1.0,
                               "PE: " + msg[:490], 0.0, returncode, err)
        if returncode == 1:
            return CheckResult(JudgeVerdict.WA, score if score is not None else 0.0, msg, 0.0, returncode, err)
        return _cke(f"Checker exit={returncode}: {(msg or err or 'không có chẩn đoán')[:450]}", 0.0, returncode, err)


class TestlibAdapter(CheckerAdapter):
    name, label = "testlib", "testlib.h (0 AC, 1 WA, 2 PE, 3 fail, 4 dirt, 7 points, 8 EOF)"
    __test__ = False                                              

    def parse_result(self, returncode, stdout, stderr, score_regex=""):
        out, err = _clean(stdout), _clean(stderr)
        msg = (err or out)
        rc = returncode
        if rc == 3:
            return _cke("Checker báo fail: " + (msg or "không có chẩn đoán")[:450], 0.0, rc, err)
        if rc == 7:
            rx = score_regex or r"\bpoints\s+(" + _FLOAT_TXT + r")"
            score, e = None, ""
            for src in (err, out):
                score, e = _extract_score(src, rx)
                if score is not None or e:
                    break
            if e:
                return _cke(e, 0.0, rc, err)
            if score is None:
                return _cke("Checker trả exit 7 (points) nhưng không có điểm hợp lệ", 0.0, rc, err)
            if score >= 1.0 - 1e-12:
                return CheckResult(JudgeVerdict.AC, 1.0, msg[:500], 0.0, rc, err[:2000])
            return CheckResult(JudgeVerdict.WA, score, msg[:500], 0.0, rc, err[:2000])
        if rc not in (0, 1, 2, 4, 8):
            return _cke(f"Checker exit={rc}: {(msg or 'không có chẩn đoán')[:450]}", 0.0, rc, err)
        score = None
        if score_regex:
            score, e = _extract_score(out + "\n" + err, score_regex)
            if e:
                return _cke(e, 0.0, rc, err)
        if rc == 0:
            return CheckResult(JudgeVerdict.AC, score if score is not None else 1.0, msg[:500], 0.0, rc, err[:2000])
        prefix = "PE: " if rc == 2 else ""
        return CheckResult(JudgeVerdict.WA, score if score is not None else 0.0,
                           (prefix + msg)[:500], 0.0, rc, err[:2000])


class ThemisAdapter(CheckerAdapter):
    name, label = "themis", "Themis (stdout dòng đầu là điểm 0..1)"
    _LINE = re.compile(r"^\s*(?:score\s*=\s*)?(" + _FLOAT_TXT.replace("[-+]?", "") + r"|\d+,\d+)\s*$", re.IGNORECASE)

    def parse_result(self, returncode, stdout, stderr, score_regex=""):
        out, err = _clean(stdout), _clean(stderr)
        if returncode != 0:
            return _cke(f"Checker (themis) exit={returncode}: {(out or err or 'không có chẩn đoán')[:450]}",
                        0.0, returncode, err)
        lines = [ln for ln in out.splitlines() if ln.strip()]
        if not lines:
            return _cke("Checker (themis) không in điểm ra stdout", 0.0, returncode, err)
        if score_regex:
            score, e = _extract_score(out, score_regex)
            comment = " ".join(lines)
            if e or score is None:
                return _cke(e or "score_regex không khớp stdout của checker", 0.0, returncode, err)
        else:
            m = self._LINE.match(lines[0])
            if not m:
                return _cke(f"Dòng đầu stdout không phải điểm: {lines[0][:60]!r}", 0.0, returncode, err)
            score, e = _to_score(m.group(1))
            if e:
                return _cke(e, 0.0, returncode, err)
            comment = " ".join(lines[1:])
        if score >= 1.0 - 1e-9:
            return CheckResult(JudgeVerdict.AC, 1.0, comment[:500], 0.0, returncode, err[:2000])
        return CheckResult(JudgeVerdict.WA, score, comment[:500], 0.0, returncode, err[:2000])


def parse_arg_order(s) -> Optional[List[str]]:
    parts = [p.strip().lower() for p in str(s or "").replace(";", ",").split(",")]
    if sorted(parts) == ["answer", "input", "output"]:
        return parts
    return None


class ArgsAdapter(CheckerAdapter):
    name, label = "args", "Thứ tự tham số tuỳ chỉnh (cfg.arg_order)"

    def build_argv(self, exe_or_cmd, paths, cfg=None):
        order = parse_arg_order(getattr(cfg, "arg_order", "input,output,answer")) or ["input", "output", "answer"]
        base = [exe_or_cmd] if isinstance(exe_or_cmd, str) else list(exe_or_cmd)
        return base + [paths[k] for k in order]

    def parse_result(self, returncode, stdout, stderr, score_regex=""):
        return _simple_codes(returncode, stdout, stderr, score_regex, _DEFAULT_SCORE_RE)


class StdinAdapter(CheckerAdapter):
    name, label = "stdin", "stdin (input + answer + output, ngăn cách bởi dòng delimiter)"
    uses_stdin = True

    def build_argv(self, exe_or_cmd, paths, cfg=None):
        return [exe_or_cmd] if isinstance(exe_or_cmd, str) else list(exe_or_cmd)

    def stdin_payload(self, input_data, expected, actual):
        def sec(s):
            s = _nl(s)
            return s if s.endswith("\n") or not s else s + "\n"
        text = sec(input_data) + STDIN_DELIMITER + "\n" + sec(expected) + STDIN_DELIMITER + "\n" + sec(actual)
        return text.encode("utf-8", errors="replace")

    def parse_result(self, returncode, stdout, stderr, score_regex=""):
        return _simple_codes(returncode, stdout, stderr, score_regex, _DEFAULT_SCORE_RE)


class ExitcodeScoreAdapter(CheckerAdapter):
    name, label = "exitcode-score", "Exit code (0 AC, khác 0 WA)"

    def parse_result(self, returncode, stdout, stderr, score_regex=""):
        out, err = _clean(stdout), _clean(stderr)
        score = None
        if score_regex:
            score, e = _extract_score(out, score_regex)
            if e:
                return _cke(e, 0.0, returncode, err)
        if returncode == 0:
            return CheckResult(JudgeVerdict.AC, score if score is not None else 1.0, out[:500], 0.0, returncode, err[:2000])
        return CheckResult(JudgeVerdict.WA, score if score is not None else 0.0,
                           (out or err)[:500], 0.0, returncode, err[:2000])


_ADAPTERS: Dict[str, CheckerAdapter] = {}
_ADAPTER_LOCK = threading.Lock()


def _akey(name) -> str:
    return str(name or "").strip().lower().replace("_", "-")


def register_adapter(adapter) -> CheckerAdapter:

    inst = adapter() if isinstance(adapter, type) else adapter
    if not inst.name:
        raise ValueError("adapter phải có name")
    with _ADAPTER_LOCK:
        _ADAPTERS[_akey(inst.name)] = inst
    return inst


def get_adapter(name) -> Optional[CheckerAdapter]:
    with _ADAPTER_LOCK:
        return _ADAPTERS.get(_akey(name))


def list_adapters() -> List[str]:
    with _ADAPTER_LOCK:
        return sorted(a.name for a in _ADAPTERS.values())


for _cls in (LegacyAdapter, TestlibAdapter, ThemisAdapter, ArgsAdapter, StdinAdapter, ExitcodeScoreAdapter):
    register_adapter(_cls)

PROTOCOLS = ("legacy", "testlib", "themis", "args", "stdin")


                                                                                           

def _find_testlib_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [os.path.normpath(os.path.join(here, "..", "..", "..")),
             os.path.normpath(os.path.join(here, "..", "..")), here]
    try:
        from ..paths import APP_DIR                
        cands.append(APP_DIR)
    except Exception:
        pass
    for c in cands:
        if os.path.isfile(os.path.join(c, "testlib.h")):
            return c
    return ""


_TESTLIB_DIR = _find_testlib_dir()


def _norm_lang(lang) -> str:
    l = str(lang or "cpp").strip().lower()
    if l in ("cpp", "c++", "cc", "cxx"):
        return "cpp"
    if l in ("python", "py", "python3"):
        return "python"
    return l


class _Entry:
    __slots__ = ("path", "error", "ts")

    def __init__(self, path, error):
        self.path, self.error, self.ts = path, error, time.time()


_CACHE_MAX = 32
_FAIL_TTL = 30.0
_cache: "OrderedDict[str, _Entry]" = OrderedDict()
_key_locks: Dict[str, threading.Lock] = {}
_cache_lock = threading.Lock()
_py_dir: Optional[str] = None


def _drop_file(path):
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass


def _cleanup_all():
    with _cache_lock:
        for e in _cache.values():
            _drop_file(e.path)
        _cache.clear()
    if _py_dir:
        shutil.rmtree(_py_dir, ignore_errors=True)


atexit.register(_cleanup_all)


def _valid_entry(e: Optional[_Entry]) -> bool:
    if e is None:
        return False
    if e.path:
        return os.path.exists(e.path)
    return (time.time() - e.ts) < _FAIL_TTL


def prepare_checker(source: str, lang: str) -> Tuple[Optional[str], str]:


    lang = _norm_lang(lang)
    key = hashlib.sha256((lang + "\0" + _TESTLIB_DIR + "\0" + source).encode("utf-8", "replace")).hexdigest()
    with _cache_lock:
        ent = _cache.get(key)
        if _valid_entry(ent):
            _cache.move_to_end(key)
            return ent.path, ent.error
        klock = _key_locks.setdefault(key, threading.Lock())
    with klock:
        with _cache_lock:
            ent = _cache.get(key)
            if _valid_entry(ent):
                return ent.path, ent.error
        path, err = None, ""
        try:
            if lang == "cpp":
                flags = []                                                                 
                if _TESTLIB_DIR:
                    flags.append(f"-I{_TESTLIB_DIR}")
                path, err = compile_cpp(source, extra_flags=flags)
                path = path or None
            elif lang == "python":
                global _py_dir
                with _cache_lock:
                    if _py_dir is None or not os.path.isdir(_py_dir):
                        _py_dir = tempfile.mkdtemp(prefix="testora_chk_py_")
                    d = _py_dir
                path = os.path.join(d, key[:24] + ".py")
                with open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(source)
            else:
                err = f"Ngôn ngữ checker không hỗ trợ: {lang}"
        except Exception as e:
            path, err = None, f"{e}"
        with _cache_lock:
            old = _cache.pop(key, None)
            if old is not None and old.path != path:
                _drop_file(old.path)
            _cache[key] = _Entry(path, err)
            while len(_cache) > _CACHE_MAX:
                _, victim = _cache.popitem(last=False)
                _drop_file(victim.path)
            _key_locks.pop(key, None)
        return path, err


                                                                                               

def _make_preexec(mem_bytes: int, cpu_s: int, fsize: int):
    res = _resource

    def _apply():
        for name, val in (("RLIMIT_CORE", 0), ("RLIMIT_AS", mem_bytes), ("RLIMIT_CPU", cpu_s),
                          ("RLIMIT_FSIZE", fsize)):
            try:
                if val is not None and val >= 0:
                    res.setrlimit(getattr(res, name), (val, val))
            except Exception:
                pass
    return _apply


def _kill(proc) -> None:
    try:
        from .sandbox import _kill_tree
        _kill_tree(proc.pid)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    if not _IS_WINDOWS:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            pass


def _drain(stream, buf: bytearray, cap: int) -> None:
    try:
        while True:
            chunk = stream.read1(65536) if hasattr(stream, "read1") else stream.read(65536)
            if not chunk:
                break
            room = cap - len(buf)
            if room > 0:
                buf.extend(chunk[:room])
    except Exception:
        pass


def _feed(stream, data: bytes) -> None:
    try:
        stream.write(data)
    except Exception:
        pass
    try:
        stream.close()
    except Exception:
        pass


@dataclass
class _Exec:
    returncode: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    runtime_ms: float = 0.0
    timed_out: bool = False
    mem_exceeded: bool = False
    error: str = ""


def _tree_rss(proc_ps) -> int:
    total = 0
    try:
        procs = [proc_ps] + proc_ps.children(recursive=True)
    except Exception:
        procs = [proc_ps]
    for p in procs:
        try:
            total += p.memory_info().rss
        except Exception:
            pass
    return total


def _execute(argv: List[str], cwd: str, timeout_s: float, mem_mb: int,
             stdin_bytes: Optional[bytes]) -> _Exec:
    res = _Exec()
    env = os.environ.copy()
    try:
        from ..paths import COMPILER_BIN_DIR
        if os.path.isdir(COMPILER_BIN_DIR):
            env["PATH"] = COMPILER_BIN_DIR + os.pathsep + env.get("PATH", "")
    except Exception:
        pass
    kw = dict(cwd=cwd, env=env,
              stdin=subprocess.PIPE if stdin_bytes is not None else subprocess.DEVNULL,
              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if _IS_WINDOWS:
        kw.update(hidden_process_kwargs(subprocess.CREATE_NEW_PROCESS_GROUP))
    else:
        kw["start_new_session"] = True
        if _resource is not None:
            kw["preexec_fn"] = _make_preexec((mem_mb + MEM_SLACK_MB) * 1024 * 1024,
                                             int(math.ceil(timeout_s)) + 1, 64 * 1024 * 1024)
    out_b, err_b = bytearray(), bytearray()
    threads: List[threading.Thread] = []
    t0 = time.perf_counter()
    try:
        proc = subprocess.Popen(argv, **kw)
    except FileNotFoundError:
        res.error = f"Không tìm thấy file checker: {argv[0]}"
        return res
    except PermissionError:
        res.error = f"Không có quyền chạy checker: {argv[0]}"
        return res
    except Exception as e:
        res.error = f"Không khởi động được checker: {e}"
        return res
    try:
        for stream, buf in ((proc.stdout, out_b), (proc.stderr, err_b)):
            th = threading.Thread(target=_drain, args=(stream, buf, OUTPUT_CAP), daemon=True)
            th.start()
            threads.append(th)
        if stdin_bytes is not None:
            th = threading.Thread(target=_feed, args=(proc.stdin, stdin_bytes), daemon=True)
            th.start()
            threads.append(th)
        deadline = t0 + timeout_s
        ps = None
        if _IS_WINDOWS and psutil is not None:
            try:
                ps = psutil.Process(proc.pid)
            except Exception:
                ps = None
        if ps is not None:
            limit_b = mem_mb * 1024 * 1024
            while proc.poll() is None:
                if time.perf_counter() >= deadline:
                    res.timed_out = True
                    break
                if _tree_rss(ps) > limit_b:
                    res.mem_exceeded = True
                    break
                time.sleep(0.01)
        else:
            try:
                proc.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                res.timed_out = True
        if res.timed_out or res.mem_exceeded:
            _kill(proc)
        try:
            proc.wait(timeout=5)
        except Exception:
            _kill(proc)
        res.runtime_ms = (time.perf_counter() - t0) * 1000.0
        for th in threads:
            th.join(timeout=2.0)
        res.returncode = None if (res.timed_out or res.mem_exceeded) else proc.returncode
    except Exception as e:
        res.error = f"Lỗi khi chạy checker: {e}"
        _kill(proc)
    finally:
        for s in (proc.stdout, proc.stderr, proc.stdin):
            try:
                if s:
                    s.close()
            except Exception:
                pass
    res.stdout = bytes(out_b).decode("utf-8", errors="replace")
    res.stderr = bytes(err_b).decode("utf-8", errors="replace")
    return res


def _crash_name(rc: int) -> Optional[str]:
    if rc is None:
        return None
    if rc < 0 and not _IS_WINDOWS:
        try:
            return signal.Signals(-rc).name
        except Exception:
            return f"signal {-rc}"
    if _IS_WINDOWS and (rc < 0 or rc >= 0xC0000000):
        return f"0x{rc & 0xFFFFFFFF:08X}"
    return None


                                                                                              

def _load_source(cfg) -> str:
    src = cfg.custom_source or ""
    if not src.strip() and cfg.custom_path and os.path.isfile(cfg.custom_path):
        try:
            if os.path.getsize(cfg.custom_path) <= 2 * 1024 * 1024:
                with open(cfg.custom_path, "r", encoding="utf-8", errors="replace") as f:
                    return f.read()
        except OSError:
            pass
    return src


def _resolve_adapter(cfg, kind: str) -> Tuple[Optional[CheckerAdapter], str]:
    name = cfg.adapter if kind == "adapter" else (cfg.protocol or "legacy")
    if kind == "adapter" and not str(name or "").strip():
        return None, "Chưa chọn adapter cho checker"
    ad = get_adapter(name)
    if ad is None:
        return None, f"Adapter/protocol không tồn tại: {name!r}"
    return ad, ""


def _run_external(cfg: CheckerConfig, kind: str, input_data: str, expected: str, actual: str) -> CheckResult:
    ad, err = _resolve_adapter(cfg, kind)
    if ad is None:
        return _cke(err)
    try:
        timeout_s = float(cfg.timeout_s)
        mem_mb = int(cfg.checker_memory_mb)
    except (TypeError, ValueError):
        return _cke("Cấu hình timeout/bộ nhớ checker không hợp lệ")
    if not math.isfinite(timeout_s) or timeout_s <= 0:
        return _cke("Timeout checker phải > 0")
    if not 8 <= mem_mb <= 4096:
        return _cke("Giới hạn bộ nhớ checker phải trong 8..4096 MB")
    if ad.name == "args" and parse_arg_order(cfg.arg_order) is None:
        return _cke(f"arg_order không hợp lệ: {cfg.arg_order!r} (cần hoán vị của input,output,answer)")

    lang = _norm_lang(cfg.custom_lang)
    command = [str(x) for x in (cfg.adapter_command or []) if str(x) != ""]
    py_lang = False
    if command:
        base = command
    else:
        source = _load_source(cfg)
        if not source.strip():
            return _cke("Checker chưa có mã nguồn")
        if lang not in ("cpp", "python"):
            return _cke(f"Ngôn ngữ checker không hỗ trợ: {cfg.custom_lang!r}")
        exe, cerr = prepare_checker(source, lang)
        if not exe:
            return _cke("Không compile được checker: " + (cerr or "lỗi không rõ")[:420])
        if lang == "cpp":
            base = [exe]
        else:
            base = python_command(exe, isolated=True)
            py_lang = True

    tmp_dir = tempfile.mkdtemp(prefix="testora_checker_")
    try:
        paths = {"input": os.path.join(tmp_dir, "input.txt"),
                 "output": os.path.join(tmp_dir, "output.txt"),
                 "answer": os.path.join(tmp_dir, "answer.txt")}
        try:
            for k, data in (("input", input_data), ("output", actual), ("answer", expected)):
                with open(paths[k], "w", encoding="utf-8", errors="replace", newline="\n") as f:
                    f.write(data)
        except OSError as e:
            return _cke(f"Không chuẩn bị được thư mục checker: {e}")
        argv = ad.build_argv(base, paths, cfg)
        stdin_b = ad.stdin_payload(input_data, expected, actual) if ad.uses_stdin else None
        ex = _execute(argv, tmp_dir, timeout_s, mem_mb, stdin_b)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    errs = _clean(ex.stderr)[:2000]
    if ex.error:
        return _cke(ex.error, ex.runtime_ms, None, errs)
    if ex.timed_out:
        return _cke(f"Checker chạy quá thời gian ({timeout_s:g}s)", ex.runtime_ms, None, errs)
    if ex.mem_exceeded:
        return _cke(f"Checker vượt giới hạn bộ nhớ ({mem_mb} MB)", ex.runtime_ms, None, errs)
    rc = ex.returncode
    crash = _crash_name(rc)
    if crash:
        low = (ex.stderr or "").lower()
        if "bad_alloc" in low or "memoryerror" in low or "cannot allocate" in low:
            return _cke(f"Checker vượt giới hạn bộ nhớ ({mem_mb} MB) hoặc hết bộ nhớ", ex.runtime_ms, rc, errs)
        return _cke(f"Checker bị crash ({crash})", ex.runtime_ms, rc, errs)
    if py_lang and rc != 0 and "Traceback (most recent call last)" in (ex.stderr or ""):
        if "MemoryError" in ex.stderr:
            return _cke(f"Checker vượt giới hạn bộ nhớ ({mem_mb} MB)", ex.runtime_ms, rc, errs)
        last = [ln for ln in ex.stderr.strip().splitlines() if ln.strip()][-1:]
        return _cke("Checker Python gặp ngoại lệ: " + (last[0] if last else "")[:400], ex.runtime_ms, rc, errs)
    try:
        r = ad.parse_result(rc, ex.stdout, ex.stderr, cfg.score_regex or "")
    except Exception as e:
        return _cke(f"Lỗi khi đọc kết quả checker: {e}", ex.runtime_ms, rc, errs)
    r.runtime_ms = ex.runtime_ms
    if r.verdict not in (JudgeVerdict.AC, JudgeVerdict.WA, JudgeVerdict.CKE):
        r = _cke("Adapter trả verdict không hợp lệ", ex.runtime_ms, rc, errs)
    if not isinstance(r.score_ratio, (int, float)) or not math.isfinite(r.score_ratio) \
            or not 0.0 <= r.score_ratio <= 1.0:
        return _cke("Checker trả score không hợp lệ (phải trong khoảng 0..1)", ex.runtime_ms, rc, errs)
    return r


                                                                                         

def run_checker(cfg: CheckerConfig, input_data: str, expected: str, actual: str, *,
                problem_code: str = "", test_name: str = "") -> CheckResult:

    try:
        kind = normalize_kind(cfg.kind)
        input_data = "" if input_data is None else str(input_data)
        expected = "" if expected is None else str(expected)
        actual = "" if actual is None else str(actual)
        if kind in EXTERNAL_KINDS:
            return _run_external(cfg, kind, input_data, expected, actual)
        if kind not in BUILTIN_KINDS:
            return _cke(f"Loại checker không hỗ trợ: {cfg.kind!r}")
        if kind == "float":
            for v in ((cfg.float_eps,) if (cfg.float_mode or "combined") == "combined"
                      else (cfg.float_abs_eps, cfg.float_rel_eps)):
                if not isinstance(v, (int, float)) or math.isnan(v) or v < 0:
                    return _cke(f"Sai số float không hợp lệ: {v!r}")
            if (cfg.float_mode or "combined") not in ("combined", "abs", "rel", "either"):
                return _cke(f"float_mode không hợp lệ: {cfg.float_mode!r}")
        if not actual.strip() and expected.strip():
            return CheckResult(JudgeVerdict.WA, 0.0, "Không có output")
        if kind == "partial":
            return _cmp_partial(cfg, expected, actual)
        if kind == "exact":
            ok, diff = _cmp_exact(cfg, expected, actual)
        elif kind == "token":
            ok, diff = _cmp_token(cfg, expected, actual)
        elif kind == "case_insensitive":
            ok, diff = _cmp_token(cfg, expected, actual, fold=True)
        elif kind == "float":
            ok, diff = _cmp_float(cfg, expected, actual)
        else:                                                      
            ok, diff = _cmp_line(cfg, expected, actual)
        if ok:
            return CheckResult(JudgeVerdict.AC, 1.0, "")
        return CheckResult(JudgeVerdict.WA, 0.0, diff[:500])
    except Exception as e:                                                  
        return _cke(f"Lỗi nội bộ checker: {e}")


                                                                                        

def _finite_pos(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0


def validate_checker(cfg: CheckerConfig, check_files: bool = True) -> Tuple[List[str], List[str]]:

    errors: List[str] = []
    warns: List[str] = []
    kind = normalize_kind(cfg.kind)
    if kind not in _SPECS:
        errors.append(f"Loại checker không hỗ trợ: {cfg.kind!r}")
        return errors, warns

    if cfg.score_regex:
        try:
            rx = re.compile(cfg.score_regex)
            if rx.groups < 1:
                warns.append("score_regex không có nhóm bắt (...): sẽ dùng cả đoạn khớp làm điểm")
        except re.error as e:
            errors.append(f"score_regex không hợp lệ: {e}")

    if kind == "float":
        mode = cfg.float_mode
        if mode not in ("combined", "abs", "rel", "either"):
            errors.append(f"float_mode không hợp lệ: {mode!r} (combined|abs|rel|either)")
            mode = "combined"
        need = {"combined": [("float_eps", cfg.float_eps)], "abs": [("float_abs_eps", cfg.float_abs_eps)],
                "rel": [("float_rel_eps", cfg.float_rel_eps)],
                "either": [("float_abs_eps", cfg.float_abs_eps), ("float_rel_eps", cfg.float_rel_eps)]}[mode]
        for n, v in need:
            if not _finite_pos(v):
                errors.append(f"{n} phải là số hữu hạn > 0 (đang là {v!r})")
            elif v >= 1:
                warns.append(f"{n}={v:g} rất lớn, hầu như chấp nhận mọi giá trị")

    if kind == "partial":
        pm = cfg.partial_mode
        if pm not in ("line_ratio", "token_ratio", "steps"):
            errors.append(f"partial_mode không hợp lệ: {pm!r}")
        elif pm == "steps":
            steps = cfg.partial_steps or []
            if not steps:
                errors.append("partial_mode=steps cần ít nhất một bậc [tỉ lệ tối thiểu, tỉ lệ điểm]")
            good = []
            for i, st in enumerate(steps):
                try:
                    if len(st) != 2:
                        raise ValueError
                    lo, sc = float(st[0]), float(st[1])
                    if not (math.isfinite(lo) and math.isfinite(sc) and 0 <= lo <= 1 and 0 <= sc <= 1):
                        raise ValueError
                    good.append((lo, sc))
                except (ValueError, TypeError):
                    errors.append(f"Bậc thang #{i + 1} không hợp lệ: {st!r} (cần [0..1, 0..1])")
            los = [g[0] for g in good]
            if len(set(los)) != len(los):
                errors.append("partial_steps có tỉ lệ tối thiểu bị trùng")
            if good and los != sorted(los):
                warns.append("partial_steps chưa sắp xếp tăng dần theo tỉ lệ (sẽ tự sắp xếp khi chấm)")
            sc_sorted = [g[1] for g in sorted(good)]
            if sc_sorted != sorted(sc_sorted):
                warns.append("Điểm của partial_steps không tăng theo tỉ lệ đúng")

    if kind == "output_only":
        pat = cfg.output_pattern or ""
        if not pat.strip():
            errors.append("output_pattern không được rỗng")
        else:
            if "/" in pat or "\\" in pat or ".." in pat or os.path.isabs(pat) or re.match(r"^[A-Za-z]:", pat):
                errors.append("output_pattern không được chứa đường dẫn, '..' hoặc ký tự phân cách thư mục")
            unknown = set(re.findall(r"\{([^}]*)\}", pat)) - {"problem", "test"}
            if unknown:
                errors.append("output_pattern có placeholder lạ: " + ", ".join(sorted(unknown)))
            if "{test}" not in pat:
                warns.append("output_pattern không có {test}: mọi test dùng chung một file output")

    if kind in EXTERNAL_KINDS:
        if not _finite_pos(cfg.timeout_s):
            errors.append(f"timeout_s của checker phải > 0 (đang là {cfg.timeout_s!r})")
        elif cfg.timeout_s > 60:
            warns.append("timeout_s của checker > 60 giây, có thể làm chậm cả phiên chấm")
        try:
            mm = int(cfg.checker_memory_mb)
            if not 8 <= mm <= 4096:
                errors.append(f"checker_memory_mb phải trong khoảng 8..4096 (đang là {mm})")
        except (TypeError, ValueError):
            errors.append(f"checker_memory_mb không hợp lệ: {cfg.checker_memory_mb!r}")
        lang = _norm_lang(cfg.custom_lang)
        if lang not in ("cpp", "python"):
            errors.append(f"custom_lang không hỗ trợ: {cfg.custom_lang!r} (cpp|python)")
        if kind == "adapter":
            if not str(cfg.adapter or "").strip():
                errors.append("Chưa chọn adapter")
            elif get_adapter(cfg.adapter) is None:
                errors.append(f"Adapter không tồn tại: {cfg.adapter!r} (có: {', '.join(list_adapters())})")
            ad_name = _akey(cfg.adapter)
        else:
            if get_adapter(cfg.protocol) is None:
                errors.append(f"Protocol không hỗ trợ: {cfg.protocol!r} ({', '.join(PROTOCOLS)})")
            ad_name = _akey(cfg.protocol)
        if ad_name == "args" and parse_arg_order(cfg.arg_order) is None:
            errors.append(f"arg_order không hợp lệ: {cfg.arg_order!r} (cần hoán vị của input,output,answer)")
        if ad_name == "testlib" and lang == "python":
            warns.append("Protocol testlib thường dành cho checker C++ dùng testlib.h")
        has_cmd = bool([x for x in (cfg.adapter_command or []) if str(x)])
        has_src = bool((cfg.custom_source or "").strip())
        path_ok = bool(cfg.custom_path) and (not check_files or os.path.isfile(cfg.custom_path))
        if has_cmd:
            if check_files:
                exe0 = str(cfg.adapter_command[0])
                if not (os.path.isfile(exe0) or shutil.which(exe0)):
                    errors.append(f"Không tìm thấy lệnh checker: {exe0}")
        elif not has_src:
            if cfg.custom_path and path_ok:
                warns.append("custom_source rỗng nhưng custom_path tồn tại: mã nguồn sẽ được nạp từ file")
            elif cfg.custom_path:
                errors.append(f"Thiếu mã nguồn checker và không tìm thấy file: {cfg.custom_path}")
            else:
                errors.append("Thiếu mã nguồn checker (custom_source) hoặc lệnh checker")
    return errors, warns
