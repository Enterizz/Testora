from __future__ import annotations
import os, json, re
from typing import List, Dict, Optional
from ..models import TestCase, SubtaskConfig
from .models import JudgeProblem, JudgeTestCase, SubtaskDef, CheckerConfig


def library_root() -> str:
    root = os.path.join(os.path.expanduser("~"), ".testgenx_judge", "library")
    os.makedirs(root, exist_ok=True)
    return root


def _safe_code(name: str) -> str:
    code = re.sub(r"[^A-Za-z0-9_]+", "_", (name or "BAI").strip()).strip("_")
    return code.upper() or "BAI"


def save_testset(problem_code: str, tests: List[TestCase],
                  subtasks: Optional[List[SubtaskConfig]] = None,
                  time_limit: float = 1.0, memory_limit: int = 256,
                  checker: Optional[CheckerConfig] = None) -> str:
    code = _safe_code(problem_code)
    pdir = os.path.join(library_root(), code)
    os.makedirs(pdir, exist_ok=True)
    for entry in os.listdir(pdir):
        full = os.path.join(pdir, entry)
        if os.path.isdir(full) and re.match(r"^test\d+$", entry):
            import shutil
            shutil.rmtree(full, ignore_errors=True)

    meta_tests = []
    for i, tc in enumerate(tests, start=1):
        tname = f"test{i:02d}"
        tdir = os.path.join(pdir, tname)
        os.makedirs(tdir, exist_ok=True)
        with open(os.path.join(tdir, f"{code}.INP"), "w", encoding="utf-8", newline="\n") as f:
            f.write(tc.input_data)
        with open(os.path.join(tdir, f"{code}.OUT"), "w", encoding="utf-8", newline="\n") as f:
            f.write(tc.output_data or "")
        meta_tests.append({"name": tname, "subtask": tc.subtask_name or ""})

    subtask_defs = []
    if subtasks:
        for sk in subtasks:
            names = [mt["name"] for mt in meta_tests if mt["subtask"] == sk.name]
            subtask_defs.append({"name": sk.name, "score": sk.score, "test_names": names})

    meta = {
        "code": code,
        "time_limit": time_limit,
        "memory_limit": memory_limit,
        "checker": (checker or CheckerConfig()).to_dict(),
        "tests": meta_tests,
        "subtasks": subtask_defs,
        "max_score": sum(s["score"] for s in subtask_defs) if subtask_defs else 100.0,
    }
    with open(os.path.join(pdir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return code


def list_testsets() -> List[Dict]:
    out = []
    root = library_root()
    if not os.path.isdir(root):
        return out
    for code in sorted(os.listdir(root)):
        meta_path = os.path.join(root, code, "meta.json")
        if not os.path.isfile(meta_path):
            continue
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            out.append({
                "code": code, "num_tests": len(meta.get("tests", [])),
                "time_limit": meta.get("time_limit", 1.0),
                "memory_limit": meta.get("memory_limit", 256),
                "checker": meta.get("checker", {}).get("kind", "exact"),
                "max_score": meta.get("max_score", 100.0),
            })
        except Exception:
            continue
    return out


def load_testset(code: str) -> Optional[JudgeProblem]:
    code = _safe_code(code)
    pdir = os.path.join(library_root(), code)
    meta_path = os.path.join(pdir, "meta.json")
    if not os.path.isfile(meta_path):
        return None
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    tests: List[JudgeTestCase] = []
    for mt in meta.get("tests", []):
        tdir = os.path.join(pdir, mt["name"])
        inp_path = os.path.join(tdir, f"{code}.INP")
        out_path = os.path.join(tdir, f"{code}.OUT")
        if not os.path.isfile(inp_path):
            continue
        tests.append(JudgeTestCase(name=mt["name"], input_path=inp_path,
                                    expected_path=out_path if os.path.isfile(out_path) else "",
                                    subtask=mt.get("subtask", "")))

    subtasks = [SubtaskDef.from_dict(s) for s in meta.get("subtasks", [])]
    checker = CheckerConfig.from_dict(meta.get("checker", {}))
    return JudgeProblem(
        code=code, display_name=code, tests=tests, subtasks=subtasks,
        time_limit=meta.get("time_limit", 1.0), memory_limit=meta.get("memory_limit", 256),
        checker=checker, max_score=meta.get("max_score", 100.0),
        source_kind="existing", source_ref=code,
    )


def _read(path: str) -> Optional[str]:
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return None


def delete_testset(code: str) -> bool:
    import shutil
    code = _safe_code(code)
    pdir = os.path.join(library_root(), code)
    if os.path.isdir(pdir):
        shutil.rmtree(pdir, ignore_errors=True)
        return True
    return False
