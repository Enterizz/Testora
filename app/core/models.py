
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from enum import Enum
import uuid


class NodeKind(str, Enum):
    SCALAR   = "scalar"
    LINE     = "line"
    ARRAY    = "array"
    ARRAY_NL = "array_nl"
    MATRIX   = "matrix"
    GRAPH    = "graph"
    TREE     = "tree"
    STRING   = "string"
    REPEAT   = "repeat"
    BRANCH   = "branch"
    QUERY    = "query"
    ROOT     = "root"

class TokenType(str, Enum):
    INT    = "int"
    FLOAT  = "float"
    CHAR   = "char"
    STRING = "string"

class Verdict(str, Enum):
    AC  = "AC"
    WA  = "WA"
    TLE = "TLE"
    MLE = "MLE"
    RE  = "RE"
    CE  = "CE"
    SK  = "SK"
    PE  = "PE"
    PENDING = "..."

class Lang(str, Enum):
    CPP    = "cpp"
    PYTHON = "python"

class SchemaSource(str, Enum):
    AUTO     = "auto"
    MANUAL   = "manual"
    DESCRIBE = "describe"
    LEARNED  = "learned"


@dataclass
class Constraint:

    lo: str = "1"
    hi: str = "1000"
    len_lo: str = "1"
    len_hi: str = "20"
    charset: str = "lower"
    charset_custom: str = ""
    palindrome: bool = False
    sorted_asc:  bool = False
    sorted_desc: bool = False
    distinct:    bool = False
    permutation: bool = False
    connected:   bool = False
    weighted:    bool = False
    weight_lo:   str = "1"
    weight_hi:   str = "1000"
    self_loop:   bool = False
    multi_edge:  bool = False
    dag:         bool = False
    decimals: int = 6

    def clone(self) -> "Constraint":
        import copy
        return copy.deepcopy(self)


@dataclass
class SchemaNode:

    id:       str      = field(default_factory=lambda: str(uuid.uuid4())[:8])
    kind:     NodeKind = NodeKind.SCALAR
    name:     str      = ""
    tok_type: TokenType = TokenType.INT
    constraint: Constraint = field(default_factory=Constraint)

    children: List["SchemaNode"] = field(default_factory=list)

    count_expr: str = "n"
    count_expr2: str = "m"

    branches: List[Tuple[str, List["SchemaNode"]]] = field(default_factory=list)
    branch_var: str = "type"

    comment: str = ""
    optional: bool = False

    def clone(self) -> "SchemaNode":
        import copy
        return copy.deepcopy(self)

    def to_dict(self) -> Dict:
        return {
            "id": self.id, "kind": self.kind.value, "name": self.name,
            "tok_type": self.tok_type.value, "constraint": self.constraint.__dict__.copy(),
            "children": [c.to_dict() for c in self.children],
            "count_expr": self.count_expr, "count_expr2": self.count_expr2,
            "branches": [(cond, [n.to_dict() for n in nodes]) for cond, nodes in self.branches],
            "branch_var": self.branch_var, "comment": self.comment, "optional": self.optional,
        }

    @staticmethod
    def from_dict(d: Dict) -> "SchemaNode":
        c_d = d.get("constraint", {})
        con = Constraint(**{k: v for k, v in c_d.items() if hasattr(Constraint, k)})
        node = SchemaNode(
            id=d.get("id", str(uuid.uuid4())[:8]),
            kind=NodeKind(d.get("kind","scalar")),
            name=d.get("name",""),
            tok_type=TokenType(d.get("tok_type","int")),
            constraint=con,
            children=[SchemaNode.from_dict(c) for c in d.get("children",[])],
            count_expr=d.get("count_expr","n"),
            count_expr2=d.get("count_expr2","m"),
            branches=[(cond,[SchemaNode.from_dict(n) for n in nodes])
                      for cond,nodes in d.get("branches",[])],
            branch_var=d.get("branch_var","type"),
            comment=d.get("comment",""),
            optional=d.get("optional",False),
        )
        return node


@dataclass
class InputSchema:

    source:     SchemaSource = SchemaSource.AUTO
    has_T:      bool  = False
    T_range:    Tuple[int,int] = (1, 10)
    T_var:      str   = "T"
    root:       SchemaNode = field(default_factory=lambda: SchemaNode(kind=NodeKind.ROOT))
    confidence: float = 1.0
    issues:     List[str] = field(default_factory=list)
    warnings:   List[str] = field(default_factory=list)
    file_in:    Optional[str] = None
    file_out:   Optional[str] = None
    lang:       Lang = Lang.CPP

    def to_dict(self) -> Dict:
        return {
            "source": self.source.value, "has_T": self.has_T,
            "T_range": list(self.T_range), "T_var": self.T_var,
            "root": self.root.to_dict(), "confidence": self.confidence,
            "issues": self.issues, "warnings": self.warnings,
            "file_in": self.file_in, "file_out": self.file_out,
            "lang": self.lang.value,
        }

    @staticmethod
    def from_dict(d: Dict) -> "InputSchema":
        return InputSchema(
            source=SchemaSource(d.get("source","auto")),
            has_T=d.get("has_T",False),
            T_range=tuple(d.get("T_range",[1,10])),
            T_var=d.get("T_var","T"),
            root=SchemaNode.from_dict(d.get("root",{})),
            confidence=d.get("confidence",1.0),
            issues=d.get("issues",[]),
            warnings=d.get("warnings",[]),
            file_in=d.get("file_in"),
            file_out=d.get("file_out"),
            lang=Lang(d.get("lang","cpp")),
        )


@dataclass
class SubtaskConfig:
    name:         str   = "Subtask 1"
    score:        int   = 100
    num_tests:    int   = 10
    time_limit:   float = 1.0
    memory_limit: int   = 256
    constraints:  Dict[str, Constraint] = field(default_factory=dict)
    edge_min:     int   = 1
    edge_max:     int   = 1
    edge_special: int   = 0
    ensure_sorted:    bool = False
    ensure_connected: bool = False

    def total_tests(self) -> int:
        return self.num_tests + self.edge_min + self.edge_max + self.edge_special


@dataclass
class Problem:
    name:      str  = "Bài toán"
    code:      str  = ""
    lang:      Lang = Lang.CPP
    brute:     str  = ""
    brute_lang: Lang = Lang.PYTHON
    schema:    Optional[InputSchema] = None
    subtasks:  List[SubtaskConfig] = field(default_factory=list)
    compare_mode: str = "exact"
    float_eps: float  = 1e-6
    special_judge_code: str = ""


def has_text(s: Optional[str]) -> bool:


    return bool(s) and not s.isspace()


@dataclass
class TestCase:
    test_id:     int
    subtask_id:  int
    subtask_name: str
    input_data:  str
    output_data: str = ""
    is_edge:     bool = False
    edge_kind:   str  = ""
    gen_time_ms: float = 0.0
    error:       str  = ""
    input_only:  bool = False

@dataclass
class JudgeResult:
    test_id:       int
    subtask_id:    int
    subtask_name:  str
    verdict:       Verdict = Verdict.PENDING
    time_ms:       float   = 0.0
    memory_kb:     int     = 0
    expected_out:  str     = ""
    actual_out:    str     = ""
    stderr:        str     = ""
    diff:          str     = ""

    @property
    def passed(self) -> bool:
        return self.verdict == Verdict.AC
