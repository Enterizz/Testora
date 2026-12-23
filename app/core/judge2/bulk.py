








from __future__ import annotations
import copy
import os
import re
import time
import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..compile_config import CompileConfig, validate_config
from .models import (JudgeSession, JudgeProblem, JudgeTestCase, CheckerConfig, JudgeVerdict, new_id)
from .runtime_env import load_runtime_env
from . import checkers

                                                                              
              
                                                                              
@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    kind: str                                                                            
    affects_score: bool = True                                               
    help: str = ""


PROBLEM_FIELDS: List[FieldSpec] = [
    FieldSpec("checker", "Checker (cách so sánh output)", "checker"),
    FieldSpec("compile_config", "Cấu hình biên dịch (compiler, chuẩn, cờ, -O)", "compile"),
    FieldSpec("time_limit", "Time limit (giây)", "float"),
    FieldSpec("memory_limit", "Memory limit (MB)", "int"),
    FieldSpec("max_score", "Điểm tối đa của bài / thang điểm", "float"),
    FieldSpec("use_stdin", "Đọc input từ stdin", "bool"),
    FieldSpec("use_stdout", "Ghi output ra stdout", "bool"),
    FieldSpec("input_filename", "Tên file input", "text"),
    FieldSpec("output_filename", "Tên file output", "text"),
    FieldSpec("group_rules", "Quy tắc tính điểm nhóm test", "group_rules"),
    FieldSpec("enabled", "Bật chấm bài", "bool", affects_score=False),
]
TEST_FIELDS: List[FieldSpec] = [
    FieldSpec("score", "Điểm của test", "float"),
    FieldSpec("time_limit", "Time limit riêng (giây, 0 = theo bài)", "float"),
    FieldSpec("memory_limit", "Memory limit riêng (MB, 0 = theo bài)", "int"),
    FieldSpec("checker", "Checker riêng (rỗng = theo bài)", "checker"),
    FieldSpec("subtask", "Nhóm test", "text"),
    FieldSpec("enabled", "Bật test", "bool", affects_score=False),
]
STUDENT_FIELDS: List[FieldSpec] = [FieldSpec("enabled", "Bật chấm học sinh", "bool", affects_score=False)]
DEFAULT_FIELDS = [f for f in PROBLEM_FIELDS if f.key not in ("enabled",)]

FIELDS = {"problem": PROBLEM_FIELDS, "test": TEST_FIELDS, "student": STUDENT_FIELDS, "defaults": DEFAULT_FIELDS}


def field_spec(entity: str, key: str) -> Optional[FieldSpec]:
    return next((f for f in FIELDS.get(entity, []) if f.key == key), None)


                                                                              
          
                                                                              
@dataclass
class BulkOp:
    entity: str                                                                   
    targets: List[Any]                                                                                                  
    changes: Dict[str, Any]                                                                                 
    label: str = ""                                                                                               
    scope_text: str = ""                                                           


@dataclass
class PreviewItem:
    target: str
    field: str
    field_label: str
    old: Any
    new: Any
    status: str = "change"                                   
    error: str = ""


@dataclass
class Preview:
    op: BulkOp
    items: List[PreviewItem] = field(default_factory=list)
    n_targets: int = 0
    n_problems: int = 0
    n_tests: int = 0
    n_changed: int = 0
    n_invalid: int = 0
    stale_results: int = 0
    running_warning: str = ""

    @property
    def can_apply(self) -> bool:
        return self.n_changed > 0 and not self.running_warning

    def summary(self) -> str:
        parts = [f"{self.n_targets} mục tiêu"]
        if self.n_problems:
            parts.append(f"{self.n_problems} bài")
        if self.n_tests:
            parts.append(f"{self.n_tests} test")
        parts.append(f"{self.n_changed} thay đổi")
        if self.n_invalid:
            parts.append(f"{self.n_invalid} không hợp lệ")
        if self.stale_results:
            parts.append(f"{self.stale_results} kết quả sẽ cần chấm lại")
        return ", ".join(parts)


@dataclass
class ApplyReport:
    entry_id: str = ""
    ok: int = 0
    unchanged: int = 0
    failed: int = 0
    failures: List[str] = field(default_factory=list)
    marked_stale: int = 0

    def summary(self) -> str:
        s = f"Đã áp dụng cho {self.ok} mục"
        if self.unchanged:
            s += f", {self.unchanged} mục không đổi"
        if self.failed:
            s += f", {self.failed} mục lỗi"
        if self.marked_stale:
            s += f"; {self.marked_stale} kết quả cần chấm lại"
        return s


                                                                              
                                                          
                                                                              
def _enc(key: str, v: Any) -> Any:
    if key in ("checker",):
        return v.to_dict() if isinstance(v, CheckerConfig) else v
    if key == "compile_config":
        return v.to_dict() if isinstance(v, CompileConfig) else v
    return copy.deepcopy(v)


def _dec(key: str, v: Any) -> Any:
    if key == "checker":
        return CheckerConfig.from_dict(v) if isinstance(v, dict) else None
    if key == "compile_config":
        return CompileConfig.from_dict(v) if isinstance(v, dict) else None
    return copy.deepcopy(v)


def _get(obj: Any, key: str) -> Any:
    return _enc(key, getattr(obj, key, None))


def _set(obj: Any, key: str, value: Any) -> None:
    setattr(obj, key, _dec(key, value))


def _problem(session: JudgeSession, code: str) -> Optional[JudgeProblem]:
    return next((p for p in session.problems if p.code == code), None)


def _test(session: JudgeSession, code: str, name: str) -> Optional[JudgeTestCase]:
    p = _problem(session, code)
    return next((t for t in p.tests if t.name == name), None) if p else None


def _student(session: JudgeSession, name: str):
    return next((s for s in session.students if s.name == name), None)


def _resolve(session: JudgeSession, entity: str, target: Any):
    if entity == "problem":
        return _problem(session, target)
    if entity == "test":
        return _test(session, target[0], target[1])
    if entity == "student":
        return _student(session, target)
    return None


def _label(entity: str, target: Any) -> str:
    if entity == "test":
        return f"{target[0]}/{target[1]}"
    if entity == "defaults":
        return "Bài tạo mới"
    return str(target)


                                                                              
                  
                                                                              
_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def validate_value(entity: str, key: str, value: Any) -> Optional[str]:

    env = load_runtime_env()
    try:
        if key == "time_limit":
            v = float(value)
            if entity == "test" and v == 0:
                return None
            if not (0.05 <= v <= 120):
                return "Time limit phải trong khoảng 0.05 - 120 giây"
        elif key == "memory_limit":
            v = int(value)
            if entity == "test" and v == 0:
                return None
            if v < 4:
                return "Memory limit tối thiểu 4 MB"
            if v > env.max_memory_mb:
                return f"Memory limit vượt trần của môi trường chấm ({env.max_memory_mb} MB)"
        elif key in ("max_score", "score"):
            if float(value) < 0:
                return "Điểm không được âm"
        elif key in ("use_stdin", "use_stdout", "enabled"):
            if not isinstance(value, bool):
                return "Giá trị phải là bật/tắt"
        elif key in ("input_filename", "output_filename"):
            v = str(value).strip()
            if _BAD_NAME.search(v) or v in (".", ".."):
                return "Tên file chứa ký tự không hợp lệ"
        elif key == "subtask":
            if len(str(value)) > 60 or _BAD_NAME.search(str(value)):
                return "Tên nhóm test không hợp lệ"
        elif key == "checker":
            if value is None:
                return None if entity == "test" else "Bài phải có checker"
            errs, _ = checkers.validate_checker(CheckerConfig.from_dict(value), check_files=False)
            return errs[0] if errs else None
        elif key == "compile_config":
            if value is None:
                return None                                                     
            rep = validate_config(CompileConfig.from_dict(value), probe=True)
            return rep.errors[0] if rep.errors else None
        elif key == "group_rules":
            if not isinstance(value, dict) or any(r not in ("sum", "all") for r in value.values()):
                return "Quy tắc nhóm chỉ nhận 'sum' hoặc 'all'"
    except (TypeError, ValueError):
        return "Giá trị không đúng định dạng"
    return None


def _coerce(entity: str, key: str, value: Any) -> Any:
    spec = field_spec(entity, key)
    if spec is None:
        return value
    if spec.kind == "float":
        return float(value)
    if spec.kind == "int":
        return int(float(value))
    if spec.kind == "bool":
        return bool(value) if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "bật")
    if spec.kind == "text":
        return str(value).strip()
    return value


                                                                              
                                
                                                                              
def build_preview(session: JudgeSession, op: BulkOp) -> Preview:
    pv = Preview(op=op, n_targets=len(op.targets) if op.entity != "defaults" else 1)
    if session.status.value in ("Running", "Paused", "Stopping"):
        pv.running_warning = "Đang chấm bài - hãy dừng hoặc đợi chấm xong trước khi áp dụng hàng loạt."
    problems_touched = set()
    affects = any((field_spec(op.entity, k) or FieldSpec(k, k, "text")).affects_score for k in op.changes)
    targets = op.targets if op.entity != "defaults" else ["*"]
    for target in targets:
        if op.entity == "defaults":
            obj = None
        else:
            obj = _resolve(session, op.entity, target)
        tlabel = _label(op.entity, target)
        if obj is None and op.entity != "defaults":
            pv.items.append(PreviewItem(tlabel, "", "", None, None, "invalid", "Không tìm thấy mục này"))
            pv.n_invalid += 1
            continue
        if op.entity == "test":
            problems_touched.add(target[0])
        elif op.entity == "problem":
            problems_touched.add(target)
        for key, newv in op.changes.items():
            spec = field_spec(op.entity, key)
            if spec is None:
                pv.items.append(PreviewItem(tlabel, key, key, None, newv, "invalid", "Trường không hỗ trợ"))
                pv.n_invalid += 1
                continue
            try:
                newv = _coerce(op.entity, key, newv)
            except (TypeError, ValueError):
                pv.items.append(PreviewItem(tlabel, key, spec.label, None, newv, "invalid", "Giá trị không đúng định dạng"))
                pv.n_invalid += 1
                continue
            err = validate_value(op.entity, key, newv)
            old = session.problem_defaults.get(key) if op.entity == "defaults" else _get(obj, key)
            if err:
                pv.items.append(PreviewItem(tlabel, key, spec.label, old, newv, "invalid", err))
                pv.n_invalid += 1
            elif old == newv:
                pv.items.append(PreviewItem(tlabel, key, spec.label, old, newv, "same"))
            else:
                pv.items.append(PreviewItem(tlabel, key, spec.label, old, newv, "change"))
                pv.n_changed += 1
    pv.n_problems = len(problems_touched)
    if op.entity == "test":
        pv.n_tests = len(op.targets)
    elif op.entity == "problem":
        pv.n_tests = sum(len(_problem(session, c).tests) for c in problems_touched if _problem(session, c))
    if affects and op.entity in ("problem", "test"):
        for code in problems_touched:
            for st in session.students:
                r = session.latest_result(st.name, code)
                if r is not None and r.verdict not in (JudgeVerdict.PENDING, JudgeVerdict.NA):
                    pv.stale_results += 1
    return pv


def apply_op(session: JudgeSession, op: BulkOp,
             backup: Optional[Callable[[], Any]] = None) -> ApplyReport:

    rep = ApplyReport(entry_id=new_id())
    if session.status.value in ("Running", "Paused", "Stopping"):
        rep.failed = 1
        rep.failures.append("Đang chấm bài - không thể áp dụng hàng loạt lúc này.")
        return rep
    if backup is not None:
        try:
            backup()
        except Exception as e:                                                                     
            rep.failures.append(f"Không sao lưu được trước khi áp dụng: {e}")
    records: List[dict] = []
    affected_problems = set()
    targets = op.targets if op.entity != "defaults" else ["*"]
    for target in targets:
        obj = None if op.entity == "defaults" else _resolve(session, op.entity, target)
        if obj is None and op.entity != "defaults":
            rep.failed += 1
            rep.failures.append(f"{_label(op.entity, target)}: không tìm thấy")
            continue
        staged: List[Tuple[str, Any, Any]] = []
        bad = None
        for key, newv in op.changes.items():
            try:
                newv = _coerce(op.entity, key, newv)
            except (TypeError, ValueError):
                bad = f"{key}: giá trị không đúng định dạng"
                break
            err = validate_value(op.entity, key, newv)
            if err:
                bad = f"{key}: {err}"
                break
            old = session.problem_defaults.get(key) if op.entity == "defaults" else _get(obj, key)
            if old != newv:
                staged.append((key, old, newv))
        if bad:                                                                                      
            rep.failed += 1
            rep.failures.append(f"{_label(op.entity, target)}: {bad}")
            continue
        if not staged:
            rep.unchanged += 1
            continue
        for key, old, newv in staged:
            if op.entity == "defaults":
                session.problem_defaults[key] = copy.deepcopy(newv)
            else:
                _set(obj, key, newv)
            records.append({"target": list(target) if isinstance(target, tuple) else target,
                            "field": key, "before": old, "after": newv})
        rep.ok += 1
        if op.entity == "test":
            affected_problems.add(target[0])
        elif op.entity == "problem":
            affected_problems.add(target)
    if records:
        session.change_log.append({"id": rep.entry_id, "time": time.time(), "label": op.label or "Thay đổi hàng loạt",
                                   "scope": op.scope_text, "entity": op.entity, "records": records,
                                   "undone": False})
        del session.change_log[:-200]
        rep.marked_stale = refresh_stale(session, reason=f"{op.label or 'Thay đổi cấu hình'}")
    return rep


def undo_entry(session: JudgeSession, entry_id: str) -> ApplyReport:
    rep = ApplyReport(entry_id=entry_id)
    if session.status.value in ("Running", "Paused", "Stopping"):
        rep.failed, rep.failures = 1, ["Đang chấm bài - không thể hoàn tác lúc này."]
        return rep
    entry = next((e for e in session.change_log if e.get("id") == entry_id), None)
    if entry is None or entry.get("undone"):
        rep.failed, rep.failures = 1, ["Không tìm thấy thao tác hoặc đã hoàn tác rồi."]
        return rep
    entity = entry["entity"]
    for rc in reversed(entry["records"]):
        target = tuple(rc["target"]) if isinstance(rc["target"], list) else rc["target"]
        key = rc["field"]
        if entity == "defaults":
            if rc["before"] is None:
                session.problem_defaults.pop(key, None)
            else:
                session.problem_defaults[key] = copy.deepcopy(rc["before"])
            rep.ok += 1
            continue
        obj = _resolve(session, entity, target)
        if obj is None:
            rep.failed += 1
            rep.failures.append(f"{_label(entity, target)}: mục không còn tồn tại")
            continue
        if _get(obj, key) != rc["after"]:
            rep.failed += 1
            rep.failures.append(f"{_label(entity, target)}.{key}: đã bị sửa sau thao tác này - không hoàn tác để tránh mất thay đổi mới")
            continue
        _set(obj, key, rc["before"])
        rep.ok += 1
    entry["undone"] = True
    rep.marked_stale = refresh_stale(session, reason="Hoàn tác: " + entry.get("label", ""))
    return rep


                                                                              
                  
                                                                              
def refresh_stale(session: JudgeSession, reason: str = "") -> int:


    from .pipeline import grading_fingerprint, effective_compile_config
    count = 0
    probs = {p.code: p for p in session.problems}
    cache: Dict[Tuple[str, str], str] = {}
    for key, lst in session.history.items():
        if not lst:
            continue
        r = lst[-1]
        p = probs.get(r.problem)
        if p is None or r.verdict in (JudgeVerdict.PENDING, JudgeVerdict.NA):
            continue
        ck = (p.code, r.lang)
        if ck not in cache:
            cache[ck] = grading_fingerprint(p, effective_compile_config(session, p, r.lang))
        reasons = []
        if r.grading_fp and r.grading_fp != cache[ck]:
            reasons.append(reason or "Cấu hình chấm đã thay đổi từ lần chấm trước")
        fps = (r.compile_config or {}).get("test_fps")
        if isinstance(fps, dict):
            now = {t.name: t.fingerprint for t in p.tests}
            if fps != now:
                reasons.append("Bộ test đã thay đổi từ lần chấm trước")
        sha = (r.compile_config or {}).get("source_sha256")
        if sha and r.source_path and os.path.isfile(r.source_path):
            try:
                if os.path.getmtime(r.source_path) > r.timestamp:
                    h = hashlib.sha256()
                    with open(r.source_path, "rb") as f:
                        for chunk in iter(lambda: f.read(1 << 20), b""):
                            h.update(chunk)
                    if h.hexdigest() != sha:
                        reasons.append("File bài làm đã thay đổi từ lần chấm trước")
            except OSError:
                pass
        r.stale = bool(reasons)
        r.stale_reasons = reasons
        if reasons:
            count += 1
    return count


                                                                              
                        
                                                                              
def copy_fields_from(session: JudgeSession, entity: str, source: Any, keys: List[str]) -> Dict[str, Any]:

    obj = _resolve(session, entity, source)
    if obj is None:
        raise KeyError("Không tìm thấy mục nguồn")
    return {k: _get(obj, k) for k in keys}


def apply_defaults_to_problem(session: JudgeSession, problem: JudgeProblem) -> List[str]:

    applied = []
    for key, val in (session.problem_defaults or {}).items():
        if field_spec("defaults", key) is None or validate_value("problem", key, val):
            continue
        _set(problem, key, val)
        applied.append(key)
    return applied


def validate_selection(session: JudgeSession, problem_codes: List[str],
                       tests: Optional[List[Tuple[str, str]]] = None) -> List[str]:

    out: List[str] = []
    wanted = set(tests or [])
    for code in problem_codes:
        p = _problem(session, code)
        if p is None:
            out.append(f"{code}: không tồn tại")
            continue
        errs, warns = checkers.validate_checker(p.checker, check_files=False)
        out += [f"{code}: checker - {e}" for e in errs] + [f"{code}: checker (lưu ý) - {w}" for w in warns]
        if p.compile_config:
            out += [f"{code}: biên dịch - {e}" for e in validate_config(p.compile_config).errors]
        names = [t.name for t in p.tests]
        for n in {x for x in names if names.count(x) > 1}:
            out.append(f"{code}: trùng tên test '{n}'")
        for t in p.tests:
            if wanted and (code, t.name) not in wanted:
                continue
            if not t.input_data.strip():
                out.append(f"{code}/{t.name}: thiếu input")
            if not t.expected_data.strip() and not (t.checker or p.checker).kind in ("special", "custom", "custom_scoring"):
                out.append(f"{code}/{t.name}: thiếu đáp án")
            if t.checker:
                errs, _ = checkers.validate_checker(t.checker, check_files=False)
                out += [f"{code}/{t.name}: checker - {e}" for e in errs]
            if t.time_limit < 0 or t.memory_limit < 0:
                out.append(f"{code}/{t.name}: giới hạn âm")
        known = set(names)
        for st in p.subtasks:
            miss = [n for n in st.test_names if n not in known]
            if miss:
                out.append(f"{code}: nhóm '{st.name}' tham chiếu test không tồn tại: {', '.join(miss)}")
    return out


def rename_tests(session: JudgeSession, code: str, names: List[str], pattern: str,
                 start: int = 1) -> ApplyReport:


    rep = ApplyReport(entry_id=new_id())
    p = _problem(session, code)
    if p is None:
        rep.failed, rep.failures = 1, ["Không tìm thấy bài"]
        return rep
    if session.status.value in ("Running", "Paused", "Stopping"):
        rep.failed, rep.failures = 1, ["Đang chấm bài - không thể đổi tên test lúc này."]
        return rep
    mapping: Dict[str, str] = {}
    try:
        for i, old in enumerate(names):
            new = pattern.format(n=start + i, name=old, problem=code)
            if _BAD_NAME.search(new) or not new.strip():
                raise ValueError(f"Tên không hợp lệ: '{new}'")
            mapping[old] = new.strip()
    except (KeyError, IndexError, ValueError) as e:
        rep.failed, rep.failures = 1, [f"Mẫu đặt tên không hợp lệ: {e}"]
        return rep
    final = [mapping.get(t.name, t.name) for t in p.tests]
    if len(set(final)) != len(final):
        rep.failed, rep.failures = 1, ["Tên mới bị trùng - không đổi tên test nào."]
        return rep
    for t in p.tests:
        if t.name in mapping:
            t.name = mapping[t.name]
    for st in p.subtasks:
        st.test_names = [mapping.get(n, n) for n in st.test_names]
    for lst in session.history.values():
        for r in lst:
            if r.problem == code:
                for tr in r.test_results:
                    tr.test_name = mapping.get(tr.test_name, tr.test_name)
                fps = (r.compile_config or {}).get("test_fps")
                if isinstance(fps, dict):
                    r.compile_config["test_fps"] = {mapping.get(k, k): v for k, v in fps.items()}
    rep.ok = len(mapping)
    session.change_log.append({"id": rep.entry_id, "time": time.time(), "label": f"Đổi tên {len(mapping)} test của {code}",
                               "scope": code, "entity": "rename", "records": [], "undone": True})
    return rep


def duplicate_tests(session: JudgeSession, code: str, names: List[str], suffix: str = "_copy") -> ApplyReport:
    rep = ApplyReport(entry_id=new_id())
    p = _problem(session, code)
    if p is None:
        rep.failed, rep.failures = 1, ["Không tìm thấy bài"]
        return rep
    existing = {t.name for t in p.tests}
    for n in names:
        src = next((t for t in p.tests if t.name == n), None)
        if src is None:
            rep.failed += 1
            rep.failures.append(f"{n}: không tìm thấy")
            continue
        new = n + suffix
        k = 2
        while new in existing:
            new = f"{n}{suffix}{k}"
            k += 1
        dup = copy.deepcopy(src)
        dup.name = new
        dup.fingerprint = ""
        p.tests.append(dup)
        existing.add(new)
        for st in p.subtasks:
            if n in st.test_names:
                st.test_names.append(new)
        rep.ok += 1
    return rep
