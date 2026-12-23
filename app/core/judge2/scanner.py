from __future__ import annotations
import os
from typing import List, Tuple
from .models import Student, SubmissionFile, LANG_EXT_MAP

SUPPORTED_EXTS = tuple(LANG_EXT_MAP.keys())


def scan_submission_root(root: str) -> Tuple[List[Student], List[str]]:
    warnings: List[str] = []
    students: List[Student] = []
    if not root or not os.path.isdir(root):
        return [], [f"Thư mục không tồn tại: {root}"]

    try:
        entries = sorted(os.listdir(root))
    except OSError as e:
        return [], [f"Không đọc được thư mục gốc: {e}"]

    for entry in entries:
        full = os.path.join(root, entry)
        if not os.path.isdir(full):
            continue
        if entry.startswith(".") or entry.lower() in ("__macosx",):
            continue
        student = Student(name=entry, folder=full)
        seen_codes = {}
        try:
            files = sorted(os.listdir(full))
        except OSError as e:
            student.warnings.append(f"Không đọc được thư mục học sinh: {e}")
            students.append(student)
            continue

        for fname in files:
            fpath = os.path.join(full, fname)
            if not os.path.isfile(fpath):
                continue
            stem, ext = os.path.splitext(fname)
            ext_l = ext.lower()
            if ext_l not in LANG_EXT_MAP:
                student.warnings.append(f"Bỏ qua file không hỗ trợ: {fname}")
                continue
            try:
                if os.path.getsize(fpath) == 0:
                    student.warnings.append(f"File rỗng: {fname}")
                    continue
            except OSError:
                pass
            code = stem.strip().upper()
            if not code:
                student.warnings.append(f"Tên file không hợp lệ: {fname}")
                continue
            if code in seen_codes:
                student.warnings.append(
                    f"Trùng problem '{code}': {seen_codes[code]} và {fname} - lấy file đầu tiên.")
                continue
            seen_codes[code] = fname
            student.files.append(SubmissionFile(problem_code=code, path=fpath,
                                                 lang=LANG_EXT_MAP[ext_l], ext=ext_l))
        if not student.files:
            student.warnings.append("Không tìm thấy source file hợp lệ nào.")
        students.append(student)

    if not students:
        warnings.append("Không tìm thấy thư mục học sinh nào trong root đã chọn.")
    return students, warnings


def infer_problem_codes(students: List[Student]) -> List[str]:
    codes = set()
    for s in students:
        for f in s.files:
            codes.add(f.problem_code)
    return sorted(codes)
