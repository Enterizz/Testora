
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List
from .models import JudgeSession


@dataclass
class ValidationReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    num_students: int = 0
    num_problems: int = 0
    num_submissions: int = 0
    num_tests: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary_text(self) -> str:
        lines = [
            f"Students: {self.num_students}",
            f"Problems: {self.num_problems}",
            f"Submissions: {self.num_submissions}",
            f"Tests: {self.num_tests}",
            f"Errors: {len(self.errors)}",
            f"Warnings: {len(self.warnings)}",
        ]
        return "\n".join(lines)


def validate_session(session: JudgeSession) -> ValidationReport:
    rep = ValidationReport()
    rep.num_students = len(session.students)
    rep.num_problems = len(session.problems)

    if not session.students:
        rep.errors.append("Chưa có học sinh nào (chưa scan thư mục bài làm).")
    if not session.problems:
        rep.errors.append("Chưa có bài toán/test nào.")

    codes = [p.code for p in session.problems]
    dup = {c for c in codes if codes.count(c) > 1}
    for c in dup:
        rep.warnings.append(f"Problem code trùng lặp: {c}")

    for p in session.problems:
        active_tests = [tc for tc in p.tests if getattr(tc, "enabled", True) and getattr(tc, "available", True)]
        rep.num_tests += len(active_tests)
        if not active_tests:
            rep.errors.append(f"Problem '{p.code}' chưa có test nào.")
        for tc in active_tests:
            if not tc.input_data.strip():
                rep.errors.append(f"{p.code}/{tc.name}: thiếu dữ liệu input (.INP).")
            if not tc.expected_data.strip():
                rep.warnings.append(f"{p.code}/{tc.name}: thiếu expected output (.OUT).")
        if p.checker.kind in ("custom", "custom_scoring") and not p.checker.custom_source.strip():
            rep.errors.append(f"Problem '{p.code}' chọn Custom Checker nhưng chưa có source checker.")
        if p.checker.kind in ("custom", "custom_scoring") and p.checker.timeout_s <= 0:
            rep.errors.append(f"Problem '{p.code}': Checker timeout phải lớn hơn 0.")
        if p.time_limit <= 0:
            rep.errors.append(f"Problem '{p.code}': Time Limit không hợp lệ ({p.time_limit}).")
        if p.subtasks:
            declared = {t.name for t in p.tests}
            for st in p.subtasks:
                missing = [tn for tn in st.test_names if tn not in declared]
                if missing:
                    rep.warnings.append(f"Subtask '{st.name}' của {p.code} tham chiếu test không tồn tại: {missing}")

    for s in session.students:
        rep.num_submissions += len(s.files)
        if not s.files:
            rep.warnings.append(f"Học sinh '{s.name}' không có bài nộp nào.")
        for w in s.warnings:
            rep.warnings.append(f"{s.name}: {w}")

    if session.config.worker_count != 1:
        rep.errors.append("Testora chỉ chấm tuần tự, mỗi lần một học sinh và một bài.")

    return rep
