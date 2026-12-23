






from __future__ import annotations
import hashlib, os, shutil, time
from dataclasses import dataclass, field, asdict
from typing import Callable, Dict, List, Optional, Sequence
from .models import LANG_EXT_MAP


@dataclass
class SubmissionEvent:
    kind: str                                                                               
    student: str = ""
    problem_code: str = ""
    path: str = ""
    lang: str = ""
    ext: str = ""
    sha256: str = ""
    size: int = 0
    version: int = 0
    reason: str = ""
    archive_path: str = ""
    seen_at: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def assert_safe_root(root: str, protected_paths: Sequence[str]) -> None:
    r = os.path.realpath(root)
    for p in protected_paths:
        if not p:
            continue
        q = os.path.realpath(p)
        if r == q or r.startswith(q + os.sep) or q.startswith(r + os.sep):
            raise ValueError(f"Thư mục theo dõi '{root}' chứa hoặc nằm trong thư mục được bảo vệ '{p}'. "
                             "Hãy chọn thư mục nộp bài riêng, tách khỏi đáp án/bộ test.")


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class SubmissionWatcher:
    def __init__(self, root: str, settle_seconds: float = 2.0, archive_dir: Optional[str] = None,
                 priority: Optional[List[str]] = None, max_bytes: int = 2 * 1024 * 1024,
                 clock: Callable[[], float] = time.monotonic):
        self.root = os.path.abspath(root)
        self.settle = settle_seconds
        self.archive_dir = os.path.abspath(archive_dir or os.path.join(os.path.dirname(self.root), ".testora_submissions"))
        ar = os.path.realpath(self.archive_dir)
        rr = os.path.realpath(self.root)
        if ar == rr or ar.startswith(rr + os.sep):
            raise ValueError("Thư mục lưu trữ bài nộp không được nằm trong thư mục nộp bài.")
        self.priority = [e.lower() for e in (priority or [".cpp", ".cc", ".cxx", ".c", ".py"])]
        self.max_bytes = max_bytes
        self.clock = clock
        self._pending: Dict[str, tuple] = {}                                                              
        self._seen: Dict[str, str] = {}                                          
        self._versions: Dict[str, List[str]] = {}                                    
        self._reported_invalid: Dict[str, tuple] = {}
        self._root_down = False

                                        
    def state(self) -> dict:
        return {"seen": self._seen, "versions": self._versions}

    def restore(self, st: dict) -> None:
        self._seen = dict(st.get("seen", {}))
        self._versions = {k: list(v) for k, v in st.get("versions", {}).items()}

                  
    def poll(self) -> List[SubmissionEvent]:
        now = self.clock()
        events: List[SubmissionEvent] = []
        try:
            students = sorted(e for e in os.listdir(self.root)
                              if os.path.isdir(os.path.join(self.root, e)) and not e.startswith("."))
        except OSError as e:
            if not self._root_down:
                self._root_down = True
                events.append(SubmissionEvent("root_unavailable", reason=f"Không truy cập được thư mục nộp bài: {e}",
                                              seen_at=time.time()))
            return events
        self._root_down = False
        for stu in students:
            events += self._poll_student(stu, now)
        return events

    def _poll_student(self, stu: str, now: float) -> List[SubmissionEvent]:
        out: List[SubmissionEvent] = []
        sdir = os.path.join(self.root, stu)
        try:
            names = sorted(os.listdir(sdir))
        except OSError:
            return out
        by_code: Dict[str, List[str]] = {}
        for fn in names:
            full = os.path.join(sdir, fn)
            if os.path.islink(full) and not os.path.realpath(full).startswith(os.path.realpath(self.root) + os.sep):
                continue                                                                        
            if not os.path.isfile(full):
                continue
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in LANG_EXT_MAP:
                continue
            by_code.setdefault(stem.strip().upper(), []).append(fn)
        for code, files in by_code.items():
            if not code:
                continue
            files.sort(key=lambda f: (self.priority.index(os.path.splitext(f)[1].lower())
                                      if os.path.splitext(f)[1].lower() in self.priority else 99, f))
            chosen = files[0]
            reason = ""
            if len(files) > 1:
                reason = (f"Có nhiều file cho bài {code}: chọn '{chosen}' theo thứ tự ưu tiên "
                          f"{' > '.join(self.priority)}; bỏ qua {', '.join(files[1:])}.")
            ev = self._consider(stu, code, os.path.join(sdir, chosen), now, reason)
            if ev:
                out.append(ev)
        return out

    def _consider(self, stu: str, code: str, path: str, now: float, reason: str) -> Optional[SubmissionEvent]:
        ext = os.path.splitext(path)[1].lower()
        try:
            st = os.stat(path)
        except OSError:
            return None
        sig = (st.st_size, st.st_mtime_ns)
        prev = self._pending.get(path)
        if prev is None or prev[:2] != sig:
            self._pending[path] = (sig[0], sig[1], now)                                   
            return None
        if now - prev[2] < self.settle:
            return None
        try:                                                                                    
            with open(path, "rb") as f:
                head = f.read(min(self.max_bytes + 1, 1 << 20))
        except OSError:
            return None
        base = dict(student=stu, problem_code=code, path=path, lang=LANG_EXT_MAP[ext], ext=ext,
                    size=st.st_size, seen_at=time.time())
        if sig[0] == 0:
            return self._invalid(path, sig, SubmissionEvent("invalid", reason="File rỗng", **base))
        if sig[0] > self.max_bytes:
            return self._invalid(path, sig, SubmissionEvent("invalid", reason=f"File quá lớn (> {self.max_bytes} byte)", **base))
        if b"\x00" in head:
            return self._invalid(path, sig, SubmissionEvent("invalid", reason="File chứa byte NUL (không phải mã nguồn)", **base))
        try:
            sha = _sha(path)
        except OSError:
            return None
        if self._seen.get(path) == sha:
            return None
        key = f"{stu}::{code}"
        vers = self._versions.setdefault(key, [])
        if sha in vers:
            self._seen[path] = sha
            return SubmissionEvent("duplicate", sha256=sha, version=vers.index(sha) + 1,
                                   reason="Nội dung trùng với bản đã nộp trước đó", **base)
        kind = "new" if not vers else "changed"
        vers.append(sha)
        n = len(vers)
        adir = os.path.join(self.archive_dir, stu, code)
        arch = ""
        try:
            os.makedirs(adir, exist_ok=True)
            arch = os.path.join(adir, f"v{n}_{time.strftime('%Y%m%d-%H%M%S')}_{os.path.basename(path)}")
            shutil.copy2(path, arch)
        except OSError as e:
            reason = (reason + " " if reason else "") + f"Không lưu trữ được bản nộp: {e}"
        self._seen[path] = sha
        return SubmissionEvent(kind, sha256=sha, version=n, archive_path=arch, reason=reason, **base)

    def _invalid(self, path, sig, ev):
        if self._reported_invalid.get(path) == sig:
            return None
        self._reported_invalid[path] = sig
        return ev
