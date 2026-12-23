from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from enum import Enum
import time
import uuid
import os
import threading


class JudgeVerdict(str, Enum):
    PENDING = "PENDING"
    AC  = "AC"
    PARTIAL = "PARTIAL"
    WA  = "WA"
    TLE = "TLE"
    MLE = "MLE"
    RE  = "RE"
    CE  = "CE"
    SE  = "SE"
    PE  = "PE"
    NA  = "N/A"


_VERDICT_PRIORITY = [
    JudgeVerdict.SE, JudgeVerdict.CE, JudgeVerdict.RE, JudgeVerdict.MLE,
    JudgeVerdict.TLE, JudgeVerdict.WA, JudgeVerdict.PE, JudgeVerdict.PARTIAL, JudgeVerdict.PENDING, JudgeVerdict.AC,
    JudgeVerdict.NA,
]

def worse_verdict(a: JudgeVerdict, b: JudgeVerdict) -> JudgeVerdict:

    ia = _VERDICT_PRIORITY.index(a) if a in _VERDICT_PRIORITY else 999
    ib = _VERDICT_PRIORITY.index(b) if b in _VERDICT_PRIORITY else 999
    return a if ia <= ib else b


class JudgeStatus(str, Enum):
    IDLE = "Idle"
    SCANNING = "Scanning"
    VALIDATING = "Validating"
    RUNNING = "Running"
    PAUSED = "Paused"
    STOPPING = "Stopping"
    COMPLETED = "Completed"
    STOPPED = "Stopped"
    ERROR = "Error"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass(init=False)
class JudgeTestCase:
    name: str
    score: float = 0.0
    subtask: str = ""
    time_limit: float = 0.0
    memory_limit: int = 0
    enabled: bool = True
    available: bool = True
    fingerprint: str = ""
    checker: Optional[dict] = None
    _input_data: str = field(default="", repr=False)
    _expected_data: str = field(default="", repr=False)
    input_path: str = field(default="", repr=False)
    expected_path: str = field(default="", repr=False)
    _input_signature: Optional[tuple] = field(default=None, repr=False)
    _expected_signature: Optional[tuple] = field(default=None, repr=False)

    def __init__(self, name: str, input_data: str = "", expected_data: str = "",
                 score: float = 0.0, subtask: str = "", time_limit: float = 0.0,
                 memory_limit: int = 0, enabled: bool = True, available: bool = True,
                 fingerprint: str = "", input_path: str = "", expected_path: str = "",
                 checker: Optional[dict] = None):
        self.name = name
        self._input_data, self._expected_data = input_data, expected_data
        self.input_path, self.expected_path = input_path, expected_path
        self._input_signature = self._file_signature(input_path)
        self._expected_signature = self._file_signature(expected_path)
        self.score, self.subtask = score, subtask
        self.time_limit, self.memory_limit = time_limit, memory_limit
        self.enabled, self.available, self.fingerprint = enabled, available, fingerprint
        self.checker = checker

    @staticmethod
    def _file_signature(path: str):
        if not path:
            return None
        try:
            stat = os.stat(path)
            return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
        except OSError:
            return None

    @staticmethod
    def _read_data(path: str, expected_signature, inline_data: str) -> str:
        if not path:
            return inline_data
        current = JudgeTestCase._file_signature(path)
        if current is None:
            raise OSError(f"Không đọc được test file (đã bị xóa hoặc không truy cập được): {path}")
        if expected_signature is not None and current != expected_signature:
            raise OSError(f"Test file đã thay đổi sau khi nạp; hãy cập nhật bộ test: {path}")
        with open(path, "r", encoding="utf-8", errors="replace") as source:
            return source.read()

    @property
    def input_data(self) -> str:
        return self._read_data(self.input_path, self._input_signature, self._input_data)

    @input_data.setter
    def input_data(self, value: str):
        self._input_data = value or ""
        self.input_path = ""
        self._input_signature = None

    @property
    def expected_data(self) -> str:
        return self._read_data(self.expected_path, self._expected_signature, self._expected_data)

    @expected_data.setter
    def expected_data(self, value: str):
        self._expected_data = value or ""
        self.expected_path = ""
        self._expected_signature = None

    def read_data(self):

        return (self._read_data(self.input_path, self._input_signature, self._input_data),
                self._read_data(self.expected_path, self._expected_signature, self._expected_data))

    def set_data_paths(self, input_path: str, expected_path: str):
        self._input_data = self._expected_data = ""
        self.input_path, self.expected_path = input_path or "", expected_path or ""
        self._input_signature = self._file_signature(self.input_path)
        self._expected_signature = self._file_signature(self.expected_path)

    def to_dict(self) -> Dict:
        return {"name": self.name, "score": self.score, "subtask": self.subtask,
                "time_limit": self.time_limit, "memory_limit": self.memory_limit,
                "enabled": self.enabled, "available": self.available,
                "fingerprint": self.fingerprint, "checker": self.checker}


@dataclass
class SubtaskDef:
    name: str
    test_names: List[str] = field(default_factory=list)
    score: float = 0.0

    def to_dict(self) -> Dict:
        return {"name": self.name, "test_names": self.test_names, "score": self.score}

    @staticmethod
    def from_dict(d: Dict) -> "SubtaskDef":
        return SubtaskDef(name=d.get("name", ""), test_names=d.get("test_names", []),
                           score=d.get("score", 0.0))


@dataclass
class CheckerConfig:
    kind: str = "exact"
    float_eps: float = 1e-6
    options: Dict[str, Any] = field(default_factory=dict)
    case_sensitive: bool = True
    trim_trailing_ws: bool = True
    ignore_blank_lines: bool = False
    line_ignore_ws: bool = False
    float_mode: str = "combined"
    float_abs_eps: float = 1e-6
    float_rel_eps: float = 1e-6
    partial_mode: str = "line_ratio"
    partial_steps: List[List[float]] = field(default_factory=list)
    output_pattern: str = "{problem}_{test}.out"
    protocol: str = "legacy"
    arg_order: str = "input,output,answer"
    checker_memory_mb: int = 256
    score_regex: str = ""
    adapter: str = ""
    adapter_command: List[str] = field(default_factory=list)
    protocol_version: int = 1
    custom_source: str = ""
    custom_lang: str = "cpp"
    custom_path: str = ""
    timeout_s: float = 2.0

    def to_dict(self) -> Dict:
        return dict(kind=self.kind, float_eps=self.float_eps, options=self.options,
                    protocol_version=self.protocol_version,
                    custom_source=self.custom_source, custom_lang=self.custom_lang,
                    custom_path=self.custom_path,
                    timeout_s=self.timeout_s)

    @staticmethod
    def from_dict(d: Dict) -> "CheckerConfig":
        source = d or {}
        values = {k: v for k, v in source.items()
                  if k in CheckerConfig.__dataclass_fields__}

        if "protocol_version" not in values and values.get("kind") in ("custom", "custom_scoring"):
            values["protocol_version"] = 0
        return CheckerConfig(**values)


@dataclass
class JudgeProblem:

    code: str
    display_name: str = ""
    tests: List[JudgeTestCase] = field(default_factory=list)
    subtasks: List[SubtaskDef] = field(default_factory=list)
    time_limit: float = 1.0
    memory_limit: int = 256
    checker: CheckerConfig = field(default_factory=CheckerConfig)
    max_score: float = 100.0
    source_kind: str = "uploaded"
    source_ref: str = ""
    input_filename: str = ""
    output_filename: str = ""
    use_stdin: bool = False
    use_stdout: bool = False
    enabled: bool = True

    def __post_init__(self):
        if not self.display_name:
            self.display_name = self.code

    def get_input_filename(self) -> str:
        return self.input_filename.strip() or f"{self.code}.INP"

    def get_output_filename(self) -> str:
        return self.output_filename.strip() or f"{self.code}.OUT"

    def total_declared_score(self) -> float:
        return self.max_score

    def to_dict(self) -> Dict:
        return {
            "code": self.code, "display_name": self.display_name,
            "tests": [t.to_dict() for t in self.tests],
            "input_filename": self.input_filename, "output_filename": self.output_filename,
            "use_stdin": self.use_stdin, "use_stdout": self.use_stdout,
            "subtasks": [s.to_dict() for s in self.subtasks],
            "time_limit": self.time_limit, "memory_limit": self.memory_limit,
            "checker": self.checker.to_dict(), "max_score": self.max_score,
            "source_kind": self.source_kind, "source_ref": self.source_ref,
            "enabled": self.enabled,
        }


LANG_EXT_MAP = {
    ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp",
    ".py": "python",
}


@dataclass
class SubmissionFile:
    problem_code: str
    path: str
    lang: str = "cpp"
    ext: str = ""

    def to_dict(self) -> Dict:
        return dict(problem_code=self.problem_code, path=self.path,
                    lang=self.lang, ext=self.ext)

    @staticmethod
    def from_dict(d: Dict) -> "SubmissionFile":
        return SubmissionFile(**d)


@dataclass
class Student:
    name: str
    folder: str
    files: List[SubmissionFile] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    enabled: bool = True
    available: bool = True
    fingerprint: str = ""

    def to_dict(self) -> Dict:
        return dict(name=self.name, folder=self.folder,
                    files=[f.to_dict() for f in self.files], warnings=self.warnings,
                    enabled=self.enabled, available=self.available, fingerprint=self.fingerprint)

    @staticmethod
    def from_dict(d: Dict) -> "Student":
        return Student(name=d["name"], folder=d["folder"],
                        files=[SubmissionFile.from_dict(x) for x in d.get("files", [])],
                        warnings=d.get("warnings", []),
                        enabled=d.get("enabled", True), available=d.get("available", True),
                        fingerprint=d.get("fingerprint", ""))


@dataclass
class TestResult:
    test_name: str
    verdict: JudgeVerdict = JudgeVerdict.PENDING
    time_ms: float = 0.0
    memory_kb: int = 0
    score: float = 0.0
    max_score: float = 0.0
    score_ratio: Optional[float] = None
    message: str = ""
    stderr: str = ""
    checker_runtime_ms: float = 0.0
    checker_exit_code: Optional[int] = None

    def to_dict(self) -> Dict:
        return dict(test_name=self.test_name, verdict=self.verdict.value,
                     time_ms=round(self.time_ms, 2), memory_kb=self.memory_kb,
                     score=self.score, max_score=self.max_score, score_ratio=self.score_ratio,
                     message=self.message[:2000], stderr=self.stderr[:2000],
                     checker_runtime_ms=round(self.checker_runtime_ms, 2),
                     checker_exit_code=self.checker_exit_code)

    @staticmethod
    def from_dict(d: Dict) -> "TestResult":
        return TestResult(test_name=d["test_name"], verdict=JudgeVerdict(d.get("verdict", "PENDING")),
                           time_ms=d.get("time_ms", 0.0), memory_kb=d.get("memory_kb", 0),
                           score=d.get("score", 0.0), max_score=d.get("max_score", 0.0),
                           score_ratio=d.get("score_ratio"),
                           message=d.get("message", ""), stderr=d.get("stderr", ""),
                           checker_runtime_ms=d.get("checker_runtime_ms", 0.0),
                           checker_exit_code=d.get("checker_exit_code"))


@dataclass
class SubmissionResult:

    id: str = field(default_factory=new_id)
    student: str = ""
    problem: str = ""
    source_path: str = ""
    lang: str = "cpp"
    timestamp: float = field(default_factory=time.time)
    verdict: JudgeVerdict = JudgeVerdict.PENDING
    score: float = 0.0
    max_score: float = 0.0
    compile_ok: bool = True
    compile_error: str = ""
    total_time_ms: float = 0.0
    max_memory_kb: int = 0
    test_results: List[TestResult] = field(default_factory=list)
    subtask_scores: Dict[str, float] = field(default_factory=dict)
    is_latest: bool = True

    def to_dict(self) -> Dict:
        return dict(
            id=self.id, student=self.student, problem=self.problem,
            source_path=self.source_path, lang=self.lang, timestamp=self.timestamp,
            verdict=self.verdict.value, score=self.score, max_score=self.max_score,
            compile_ok=self.compile_ok, compile_error=self.compile_error[:4000],
            total_time_ms=round(self.total_time_ms, 2), max_memory_kb=self.max_memory_kb,
            test_results=[t.to_dict() for t in self.test_results],
            subtask_scores=self.subtask_scores, is_latest=self.is_latest,
        )

    @staticmethod
    def from_dict(d: Dict) -> "SubmissionResult":
        return SubmissionResult(
            id=d.get("id", new_id()), student=d.get("student", ""), problem=d.get("problem", ""),
            source_path=d.get("source_path", ""), lang=d.get("lang", "cpp"),
            timestamp=d.get("timestamp", time.time()),
            verdict=JudgeVerdict(d.get("verdict", "PENDING")),
            score=d.get("score", 0.0), max_score=d.get("max_score", 0.0),
            compile_ok=d.get("compile_ok", True), compile_error=d.get("compile_error", ""),
            total_time_ms=d.get("total_time_ms", 0.0), max_memory_kb=d.get("max_memory_kb", 0),
            test_results=[TestResult.from_dict(t) for t in d.get("test_results", [])],
            subtask_scores=d.get("subtask_scores", {}), is_latest=d.get("is_latest", True),
        )


def result_cell_label(result: Optional[SubmissionResult]) -> str:

    if result is None or result.verdict == JudgeVerdict.PENDING:
        return "Chưa chấm"
    if result.verdict == JudgeVerdict.NA:
        return "Không nộp"

    messages = [test.message for test in result.test_results]
    if any(message.startswith("Lỗi tệp I/O") for message in messages):
        return "Lỗi tệp I/O"

    if result.score <= 1e-9 and result.verdict in (
        JudgeVerdict.WA, JudgeVerdict.TLE, JudgeVerdict.MLE,
    ):
        return "0"
    if result.score > 0:
        return f"{result.score:g}"
    return result.verdict.value


@dataclass
class JudgeSessionConfig:
    submission_root: str = ""


    worker_count: int = 1
    keep_debug_files: bool = False
    ranking_by: str = "score_desc_time_asc"

    def __post_init__(self):
        self.worker_count = 1

    def to_dict(self) -> Dict:
        return dict(submission_root=self.submission_root, worker_count=1,
                    keep_debug_files=self.keep_debug_files, ranking_by=self.ranking_by)

    @staticmethod
    def from_dict(d: Dict) -> "JudgeSessionConfig":
        return JudgeSessionConfig(**{k: v for k, v in (d or {}).items()
                                      if k in ("submission_root", "worker_count",
                                               "keep_debug_files", "ranking_by")})


@dataclass
class JudgeSession:
    session_id: str = field(default_factory=new_id)
    name: str = "Judge Session"
    created_at: float = field(default_factory=time.time)
    config: JudgeSessionConfig = field(default_factory=JudgeSessionConfig)
    problems: List[JudgeProblem] = field(default_factory=list)
    students: List[Student] = field(default_factory=list)
    history: Dict[str, List[SubmissionResult]] = field(default_factory=dict)
    status: JudgeStatus = JudgeStatus.IDLE
    history_lock: Any = field(default_factory=threading.RLock, repr=False, compare=False)

    @staticmethod
    def hkey(student: str, problem: str) -> str:
        return f"{student}::{problem}"

    def latest_result(self, student: str, problem: str) -> Optional[SubmissionResult]:
        with self.history_lock:
            lst = self.history.get(self.hkey(student, problem))
            return lst[-1] if lst else None

    def add_result(self, res: SubmissionResult):
        with self.history_lock:
            k = self.hkey(res.student, res.problem)
            lst = self.history.setdefault(k, [])
            for old in lst:
                old.is_latest = False
            res.is_latest = True
            lst.append(res)

    def to_dict(self) -> Dict:
        with self.history_lock:
            history = {k: [r.to_dict() for r in v] for k, v in self.history.items()}
        return {
            "session_id": self.session_id, "name": self.name, "created_at": self.created_at,
            "config": self.config.to_dict(),
            "problems": [p.to_dict() for p in self.problems],
            "students": [s.to_dict() for s in self.students],
            "history": history,
            "status": self.status.value,
        }

    @staticmethod
    def from_dict(d: Dict) -> "JudgeSession":
        problems = []
        for pd in d.get("problems", []):
            checker = CheckerConfig.from_dict(pd.get("checker", {}))
            tests = [JudgeTestCase(name=t["name"], score=t.get("score", 0.0),
                                    subtask=t.get("subtask", ""),
                                    time_limit=t.get("time_limit", 0.0),
                                    memory_limit=t.get("memory_limit", 0),
                                    enabled=t.get("enabled", True),
                                    available=t.get("available", True),
                                    fingerprint=t.get("fingerprint", ""),
                                    checker=t.get("checker")) for t in pd.get("tests", [])]
            subtasks = [SubtaskDef.from_dict(s) for s in pd.get("subtasks", [])]
            problems.append(JudgeProblem(
                code=pd["code"], display_name=pd.get("display_name", pd["code"]),
                tests=tests, subtasks=subtasks,
                time_limit=pd.get("time_limit", 1.0), memory_limit=pd.get("memory_limit", 256),
                checker=checker, max_score=pd.get("max_score", 100.0),
                source_kind=pd.get("source_kind", "uploaded"), source_ref=pd.get("source_ref", ""),
                input_filename=pd.get("input_filename", ""), output_filename=pd.get("output_filename", ""),
                use_stdin=pd.get("use_stdin", False), use_stdout=pd.get("use_stdout", False),
                enabled=pd.get("enabled", True),
            ))
        sess = JudgeSession(
            session_id=d.get("session_id", new_id()), name=d.get("name", "Judge Session"),
            created_at=d.get("created_at", time.time()),
            config=JudgeSessionConfig.from_dict(d.get("config", {})),
            problems=problems,
            students=[Student.from_dict(s) for s in d.get("students", [])],
            history={k: [SubmissionResult.from_dict(r) for r in v]
                     for k, v in d.get("history", {}).items()},
            status=JudgeStatus(d.get("status", "Idle")),
        )
        return sess
