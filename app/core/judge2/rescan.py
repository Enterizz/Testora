
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple
from .models import Student, JudgeProblem


@dataclass
class StudentDiff:
    added: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    changed: List[str] = field(default_factory=list)
    unchanged: List[str] = field(default_factory=list)
    mismatched: List[str] = field(default_factory=list)                                            

    def summary(self) -> str:
        return (f"thêm {len(self.added)}, bỏ {len(self.removed)}, thay đổi {len(self.changed)}, "
                f"giữ nguyên {len(self.unchanged)}")


def name_mismatch_warnings(students: Sequence[Student], problem_codes: Sequence[str]) -> List[str]:

    known = {c.upper() for c in problem_codes}
    out = []
    if not known:
        return out
    for s in students:
        for f in s.files:
            if f.problem_code.upper() not in known:
                out.append(f"{s.name}: file '{f.path.replace(chr(92), '/').split('/')[-1]}' không khớp bài nào "
                           f"({', '.join(sorted(known))}).")
    return out


def diff_students(old: Sequence[Student], fresh: Sequence[Student],
                  problem_codes: Sequence[str] = ()) -> StudentDiff:
    d = StudentDiff()
    old_by = {s.name: s for s in old}
    fresh_by = {s.name: s for s in fresh}
    for n, fs in fresh_by.items():
        o = old_by.get(n)
        if o is None:
            d.added.append(n)
        elif o.fingerprint and fs.fingerprint and o.fingerprint != fs.fingerprint:
            d.changed.append(n)
        else:
            d.unchanged.append(n)
    d.removed = [n for n in old_by if n not in fresh_by]
    d.mismatched = name_mismatch_warnings(fresh, problem_codes)
    return d


def apply_student_diff(current: Sequence[Student], fresh: Sequence[Student]) -> Tuple[List[Student], StudentDiff]:


    diff = diff_students(current, fresh)
    old_by = {s.name: s for s in current}
    merged: List[Student] = []
    for fs in fresh:
        o = old_by.get(fs.name)
        if o is None:
            merged.append(fs)
            continue
        o.files, o.outputs = fs.files, fs.outputs
        o.warnings = fs.warnings + [w for w in o.warnings if w.startswith("Đã thay đổi")]
        if fs.name in diff.changed:
            o.warnings.append("Đã thay đổi kể từ lần chấm trước — hãy chấm lại khi cần.")
        o.fingerprint = fs.fingerprint
        o.available = True
        merged.append(o)
    for n in diff.removed:
        s = old_by[n]
        s.available = False
        merged.append(s)
    return merged, diff


@dataclass
class ProblemDiff:
    added: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    tests_added: Dict[str, List[str]] = field(default_factory=dict)
    tests_removed: Dict[str, List[str]] = field(default_factory=dict)
    tests_changed: Dict[str, List[str]] = field(default_factory=dict)


def diff_problems(old: Sequence[JudgeProblem], fresh: Sequence[JudgeProblem]) -> ProblemDiff:
    d = ProblemDiff()
    ob = {p.code: p for p in old}
    fb = {p.code: p for p in fresh}
    d.added = [c for c in fb if c not in ob]
    d.removed = [c for c in ob if c not in fb]
    for c, fp in fb.items():
        op = ob.get(c)
        if op is None:
            continue
        ot = {t.name: t for t in op.tests}
        ft = {t.name: t for t in fp.tests}
        a = [n for n in ft if n not in ot]
        r = [n for n in ot if n not in ft]
        ch = [n for n in ft if n in ot and ot[n].fingerprint and ft[n].fingerprint
              and ot[n].fingerprint != ft[n].fingerprint]
        if a: d.tests_added[c] = a
        if r: d.tests_removed[c] = r
        if ch: d.tests_changed[c] = ch
    return d
