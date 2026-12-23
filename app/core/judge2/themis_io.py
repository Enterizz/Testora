from __future__ import annotations
import os, re, zipfile, tempfile, shutil, json
from typing import Dict, List, Optional, Tuple
from .models import JudgeProblem, JudgeTestCase, SubtaskDef, CheckerConfig

_TEST_DIR_RE = re.compile(r"^test\d+$", re.IGNORECASE)


def export_themis_package(problems: List[JudgeProblem], out_path: str,
                           root_name: str = "TEST", as_zip: bool = True) -> str:
    root_name = _safe_name(root_name) or "TEST"

    def _iter_files():
        for prob in problems:
            code = _safe_name(prob.code)
            for i, tc in enumerate(prob.tests, start=1):
                tname = tc.name if _TEST_DIR_RE.match(tc.name) else f"test{i:02d}"
                base = f"{root_name}/{code}/{tname}"
                yield f"{base}/{code}.INP", tc.input_data
                yield f"{base}/{code}.OUT", tc.expected_data
            meta = {
                "code": code, "time_limit": prob.time_limit,
                "memory_limit": prob.memory_limit, "max_score": prob.max_score,
                "subtasks": [s.to_dict() for s in prob.subtasks],
                "input_filename": prob.input_filename, "output_filename": prob.output_filename,
                "use_stdin": prob.use_stdin, "use_stdout": prob.use_stdout,
            }
            yield f"{root_name}/{code}/problem.json", json.dumps(meta, ensure_ascii=False, indent=2)

    if as_zip:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, content in _iter_files():
                zf.writestr(rel, content)
        return out_path
    else:
        for rel, content in _iter_files():
            full = os.path.join(out_path, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
        return out_path


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]+", "_", (name or "").strip()).strip("_") or "X"


def import_test_package(path: str, *, lazy: bool = False,
                        retained_extract_dir: Optional[str] = None) -> Tuple[List[JudgeProblem], List[str]]:
    warnings: List[str] = []
    tmp_extract = None
    remove_extract = False
    lazy_mode = bool(lazy)
    try:
        if os.path.isfile(path) and path.lower().endswith(".zip"):
            if lazy and retained_extract_dir:
                tmp_extract = os.path.abspath(retained_extract_dir)
                os.makedirs(tmp_extract, exist_ok=True)
            else:


                lazy_mode = False
                tmp_extract = tempfile.mkdtemp(prefix="testgenx_judge_import_")
                remove_extract = True
            with zipfile.ZipFile(path, "r") as zf:
                _extract_zip_safely(zf, tmp_extract)
            scan_root = tmp_extract
        elif os.path.isdir(path):
            scan_root = path
        else:
            return [], [f"Đường dẫn không hợp lệ: {path}"]

        problem_dirs = _find_problem_dirs(scan_root, warnings)
        problems: List[JudgeProblem] = []
        for pdir, code in problem_dirs:
            prob = _load_problem_dir(pdir, code, warnings, lazy=lazy_mode)
            if prob is not None:
                problems.append(prob)
        if not problems:
            warnings.append("Không tìm thấy problem/test hợp lệ nào trong gói test.")
        return problems, warnings
    finally:
        if tmp_extract and remove_extract:
            shutil.rmtree(tmp_extract, ignore_errors=True)


def _extract_zip_safely(zf: zipfile.ZipFile, destination: str) -> None:
    root = os.path.abspath(destination)
    for member in zf.infolist():
        target = os.path.abspath(os.path.join(root, member.filename))
        if os.path.commonpath((root, target)) != root:
            raise ValueError(f"Đường dẫn không an toàn trong ZIP: {member.filename}")
    zf.extractall(root)


def _find_problem_dirs(scan_root: str, warnings: List[str]) -> List[Tuple[str, str]]:
    def has_test_subdirs(d: str) -> bool:
        try:
            return any(_TEST_DIR_RE.match(e) and os.path.isdir(os.path.join(d, e))
                       for e in os.listdir(d))
        except OSError:
            return False

    def children_dirs(d: str) -> List[str]:
        try:
            return [os.path.join(d, e) for e in sorted(os.listdir(d))
                    if os.path.isdir(os.path.join(d, e)) and not e.startswith("__MACOSX")]
        except OSError:
            return []

    if has_test_subdirs(scan_root):
        code = _safe_name(os.path.basename(os.path.normpath(scan_root))) or "PROBLEM"
        return [(scan_root, code)]

    level1 = children_dirs(scan_root)
    problem_dirs = [(d, _safe_name(os.path.basename(d))) for d in level1 if has_test_subdirs(d)]
    if problem_dirs:
        return problem_dirs

    if len(level1) == 1:
        inner = level1[0]
        inner_children = children_dirs(inner)
        problem_dirs = [(d, _safe_name(os.path.basename(d))) for d in inner_children
                         if has_test_subdirs(d)]
        if problem_dirs:
            warnings.append(f"Phát hiện 1 lớp thư mục bọc ngoài thừa ('{os.path.basename(inner)}') - đã tự bỏ qua.")
            return problem_dirs

    candidates = []
    seen_candidates = set()
    scan_issues = []
    for root in [scan_root] + level1:
        pairs, fmt, issues = _generic_test_pairs(root)
        scan_issues.extend(issues)
        if pairs:
            signature = tuple(sorted((os.path.normcase(os.path.abspath(p[1])),
                                      os.path.normcase(os.path.abspath(p[2]))) for p in pairs))
            if signature in seen_candidates:
                continue
            seen_candidates.add(signature)
            code = _safe_name(os.path.basename(os.path.normpath(root))) or "PROBLEM"
            candidates.append((root, code, fmt, issues))


    if candidates:
        chosen = candidates[0]
        warnings.extend(chosen[3])
        if len(candidates) > 1:
            warnings.append("Có nhiều thư mục có thể chứa bộ test; đã dùng "
                            f"'{os.path.basename(chosen[0]) or chosen[0]}'. Hãy chọn trực tiếp thư mục mong muốn.")
        warnings.append(f"Đã nhận diện bộ test dạng {chosen[2]}.")
        return [(chosen[0], chosen[1])]
    warnings.extend(scan_issues)
    return []


def _generic_test_pairs(root: str):

    in_exts = {".inp", ".in", ".txt"}
    out_exts = {".out", ".ans", ".a", ".txt"}
    issues = []
    try:
        entries = sorted(os.listdir(root), key=_natural_key)
    except OSError as exc:
        return [], "", [f"Không đọc được thư mục test '{root}': {exc}"]

    def ext(path): return os.path.splitext(path)[1].lower()

    def pair_files(folder):
        try:
            files = [f for f in sorted(os.listdir(folder), key=_natural_key)
                     if os.path.isfile(os.path.join(folder, f))]
        except OSError:
            return [], []
        ins, outs = {}, {}
        for f in files:
            stem = os.path.splitext(f)[0].casefold()
            suffix = ext(f)
            if suffix in in_exts and (suffix != ".txt" or stem not in {"output", "expected"}):

                if stem not in {"input", "output", "expected"}:
                    ins.setdefault(stem, []).append(f)
            if suffix in out_exts and (suffix != ".txt" or stem in {"output", "expected"}):
                if stem not in {"input"}:
                    outs.setdefault(stem, []).append(f)
        pairs, orphan = [], []
        for stem in sorted(set(ins) | set(outs), key=_natural_key):
            if len(ins.get(stem, [])) == len(outs.get(stem, [])) == 1:
                display_name = os.path.splitext(ins[stem][0])[0]
                pairs.append((display_name, os.path.join(folder, ins[stem][0]), os.path.join(folder, outs[stem][0])))
            else:
                missing = "output" if ins.get(stem) else "input"
                orphan.append(f"{os.path.relpath(folder, root)}: '{stem}' thiếu hoặc trùng file {missing}.")
        return pairs, orphan

    flat, flat_issues = pair_files(root)
    if flat:
        return flat, "cặp file theo tên (flat)", flat_issues

    dir_pairs = []
    for entry in entries:
        folder = os.path.join(root, entry)
        if not os.path.isdir(folder) or entry.startswith("."):
            continue
        try:
            files = os.listdir(folder)
        except OSError as exc:
            issues.append(f"{entry}: không đọc được thư mục: {exc}")
            continue
        inp = next((f for f in files if os.path.splitext(f)[0].casefold() in ("input", "in")
                    and ext(f) in in_exts), None)
        out = next((f for f in files if os.path.splitext(f)[0].casefold() in ("output", "out", "expected", "ans")
                    and ext(f) in out_exts), None)
        if inp and out:
            dir_pairs.append((entry, os.path.join(folder, inp), os.path.join(folder, out)))
        elif inp or out:
            issues.append(f"{entry}: thiếu file {'output' if inp else 'input'}.")
        else:
            pairs, orphan = pair_files(folder)
            dir_pairs.extend((name if entry.casefold() in ("test", "tests", "data") else entry + "/" + name,
                              in_path, out_path)
                             for name, in_path, out_path in pairs)
            issues.extend(orphan)
    if dir_pairs:
        return dir_pairs, "cặp input/output trong thư mục con", issues
    return [], "", issues + flat_issues


def _natural_key(value: str):
    return [(0, int(part)) if part.isdigit() else (1, part.casefold())
            for part in re.split(r"(\d+)", value)]


def _load_problem_dir(pdir: str, code: str, warnings: List[str], *,
                      lazy: bool = False) -> Optional[JudgeProblem]:
    test_dirs = sorted([e for e in os.listdir(pdir) if _TEST_DIR_RE.match(e)
                         and os.path.isdir(os.path.join(pdir, e))],
                        key=lambda s: int(re.sub(r"\D", "", s) or 0))
    tests: List[JudgeTestCase] = []
    if not test_dirs:
        pairs, fmt, issues = _generic_test_pairs(pdir)
        warnings.extend(issues)
        for i, (name, input_path, output_path) in enumerate(sorted(pairs, key=lambda pair: _natural_key(pair[0])), 1):
            if lazy:
                inp_size, inp_error = _inspect_text_file(input_path)
                out_size, out_error = _inspect_text_file(output_path)
                if inp_error or out_error:
                    warnings.append(f"{name}: không đọc được file test: {inp_error or out_error}")
                if inp_size == 0 or out_size == 0:
                    warnings.append(f"{name}: input hoặc output rỗng (được giữ nguyên, kiểm tra nếu không mong đợi).")
                tests.append(JudgeTestCase(name=name or f"test{i:02d}",
                                           input_path=input_path, expected_path=output_path,
                                           available=not bool(inp_error or out_error)))
                continue
            inp, inp_error = _read_text_result(input_path)
            out, out_error = _read_text_result(output_path)
            if inp_error or out_error:
                warnings.append(f"{name}: không đọc được file test: {inp_error or out_error}")
            if inp == "" or out == "":
                warnings.append(f"{name}: input hoặc output rỗng (được giữ nguyên, kiểm tra nếu không mong đợi).")
            tests.append(JudgeTestCase(name=name or f"test{i:02d}", input_data=inp,
                                       expected_data=out, available=not bool(inp_error or out_error)))
        if tests:
            warnings.append(f"{code}: đã nạp {len(tests)} test từ dạng {fmt}.")
            return JudgeProblem(code=code, display_name=code, tests=tests, source_kind="uploaded")
    for tname in test_dirs:
        tdir = os.path.join(pdir, tname)
        files = os.listdir(tdir)
        inp_file = _match_io_file(files, code, want_input=True)
        out_file = _match_io_file(files, code, want_input=False)
        if not inp_file:
            warnings.append(f"{code}/{tname}: thiếu file .INP - bỏ qua test này.")
            continue
        if not out_file:
            warnings.append(f"{code}/{tname}: thiếu file .OUT - test không được chấm cho đến khi bổ sung output.")
        inp_path = os.path.join(tdir, inp_file)
        out_path = os.path.join(tdir, out_file) if out_file else ""
        if lazy:
            inp_size, inp_error = _inspect_text_file(inp_path)
            out_size, out_error = _inspect_text_file(out_path) if out_path else (0, "")
            if inp_error or out_error:
                warnings.append(f"{code}/{tname}: không đọc được file test: {inp_error or out_error}")
            tests.append(JudgeTestCase(name=tname, input_path=inp_path, expected_path=out_path,
                                       available=bool(out_file) and not bool(inp_error or out_error)))
            if inp_size == 0 or (out_path and out_size == 0):
                warnings.append(f"{code}/{tname}: input hoặc output rỗng (được giữ nguyên, kiểm tra nếu không mong đợi).")
            continue
        inp_data, inp_error = _read_text_result(inp_path)
        out_data, out_error = _read_text_result(out_path) if out_path else ("", "")
        if inp_error or out_error:
            warnings.append(f"{code}/{tname}: không đọc được file test: {inp_error or out_error}")
        tests.append(JudgeTestCase(name=tname, input_data=inp_data, expected_data=out_data,
                                   available=bool(out_file) and not bool(inp_error or out_error)))

    if not tests:
        return None

    meta_path = os.path.join(pdir, "problem.json")
    time_limit, memory_limit, max_score, subtasks = 1.0, 256, 100.0, []
    input_filename, output_filename, use_stdin, use_stdout = "", "", False, False
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            time_limit = meta.get("time_limit", 1.0)
            memory_limit = meta.get("memory_limit", 256)
            max_score = meta.get("max_score", 100.0)
            subtasks = [SubtaskDef.from_dict(s) for s in meta.get("subtasks", [])]
            input_filename = meta.get("input_filename", "")
            output_filename = meta.get("output_filename", "")
            use_stdin = meta.get("use_stdin", False)
            use_stdout = meta.get("use_stdout", False)
        except Exception:
            warnings.append(f"{code}: problem.json lỗi định dạng, dùng cấu hình mặc định.")

    return JudgeProblem(code=code, display_name=code, tests=tests, subtasks=subtasks,
                         time_limit=time_limit, memory_limit=memory_limit,
                         max_score=max_score, source_kind="uploaded", source_ref="",
                         input_filename=input_filename, output_filename=output_filename,
                         use_stdin=use_stdin, use_stdout=use_stdout)


def _match_io_file(files: List[str], code: str, want_input: bool) -> Optional[str]:
    exts = (".inp", ".in") if want_input else (".out", ".ans", ".a")
    exact = f"{code}{exts[0]}"
    for f in files:
        if f.lower() == exact.lower():
            return f
    cands = [f for f in files if os.path.splitext(f)[1].lower() in exts]
    if len(cands) == 1:
        return cands[0]
    return None


def _read_text(path: str) -> str:
    return _read_text_result(path)[0]


def _read_text_result(path: str):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(), ""
    except OSError as exc:
        return "", f"{path}: {exc}"


def _inspect_text_file(path: str):
    if not path:
        return 0, ""
    try:
        return os.stat(path).st_size, ""
    except OSError as exc:
        return 0, f"{path}: {exc}"
