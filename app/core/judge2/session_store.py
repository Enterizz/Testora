from __future__ import annotations
import os, json, shutil
from typing import Optional
from .models import JudgeSession, JudgeProblem, JudgeTestCase
from . import testset_store


def sessions_root() -> str:
    root = os.path.join(os.path.expanduser("~"), ".testgenx_judge", "sessions")
    os.makedirs(root, exist_ok=True)
    return root


def _session_dir(session_id: str) -> str:
    d = os.path.join(sessions_root(), session_id)
    os.makedirs(d, exist_ok=True)
    return d


def list_sessions() -> list:
    out = []
    root = sessions_root()
    if not os.path.isdir(root):
        return out
    for sid in sorted(os.listdir(root)):
        meta_path = os.path.join(root, sid, "session.json")
        if os.path.isfile(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    d = json.load(f)
                out.append({"session_id": sid, "name": d.get("name", sid),
                            "created_at": d.get("created_at", 0)})
            except Exception:
                continue
    return out


def save_session(session: JudgeSession) -> str:
    sdir = _session_dir(session.session_id)
    tests_dir = os.path.join(sdir, "tests")
    os.makedirs(tests_dir, exist_ok=True)

    for problem in session.problems:
        if problem.source_kind == "existing":
            continue
        pdir = os.path.join(tests_dir, problem.code)
        os.makedirs(pdir, exist_ok=True)
        for tc in problem.tests:
            tdir = os.path.join(pdir, tc.name)
            os.makedirs(tdir, exist_ok=True)
            inp_path = os.path.join(tdir, f"{problem.code}.INP")
            out_path = os.path.join(tdir, f"{problem.code}.OUT")
            with open(inp_path, "w",
                      encoding="utf-8", newline="\n") as f:
                f.write(tc.input_data)
            with open(out_path, "w",
                      encoding="utf-8", newline="\n") as f:
                f.write(tc.expected_data or "")
            tc.set_data_paths(inp_path, out_path)

    with open(os.path.join(sdir, "session.json"), "w", encoding="utf-8") as f:
        json.dump(session.to_dict(), f, ensure_ascii=False, indent=2)
    return sdir


def load_session(session_id: str) -> Optional[JudgeSession]:
    sdir = os.path.join(sessions_root(), session_id)
    meta_path = os.path.join(sdir, "session.json")
    if not os.path.isfile(meta_path):
        return None
    with open(meta_path, "r", encoding="utf-8") as f:
        d = json.load(f)
    session = JudgeSession.from_dict(d)

    tests_dir = os.path.join(sdir, "tests")
    rehydrated_problems = []
    for problem in session.problems:
        if problem.source_kind == "existing" and problem.source_ref:
            fresh = testset_store.load_testset(problem.source_ref)
            if fresh is not None:
                fresh.subtasks = problem.subtasks or fresh.subtasks
                fresh.time_limit = problem.time_limit
                fresh.memory_limit = problem.memory_limit
                fresh.checker = problem.checker
                fresh.max_score = problem.max_score
                rehydrated_problems.append(fresh)
                continue
            rehydrated_problems.append(problem)
            continue

        pdir = os.path.join(tests_dir, problem.code)
        for tc in problem.tests:
            inp_p = os.path.join(pdir, tc.name, f"{problem.code}.INP")
            out_p = os.path.join(pdir, tc.name, f"{problem.code}.OUT")
            input_exists = os.path.isfile(inp_p)
            tc.available = tc.available and input_exists
            tc.set_data_paths(inp_p if input_exists else "",
                              out_p if os.path.isfile(out_p) else "")
        rehydrated_problems.append(problem)

    session.problems = rehydrated_problems
    return session


def delete_session(session_id: str):
    sdir = os.path.join(sessions_root(), session_id)
    shutil.rmtree(sdir, ignore_errors=True)


def _read(path: str) -> str:
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""
