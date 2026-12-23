







from __future__ import annotations
import re
from typing import Dict, List, Optional, Tuple

from .models import TokenType

_INT_WORDS = {"int", "long", "short", "unsigned", "signed", "bool", "size_t", "__int128",
              "__int64", "int64_t", "uint64_t", "int32_t", "uint32_t", "int16_t", "uint16_t",
              "int8_t", "uint8_t", "ll", "LL", "ull", "ULL", "lld", "i64", "I64"}
_CONTAINERS = ("vector", "deque", "array", "valarray")
_QUALIFIERS = re.compile(r"\b(?:const|static|volatile|mutable|register|inline|constexpr|struct|class|typename)\b")
_TYPE_RE = re.compile(
    r"^\s*((?:std::)?[A-Za-z_]\w*(?:\s*<.*>)?(?:\s+(?:long|int|double|char|short))*)\s*([*&]*)\s*(.+)$", re.S)
_NOT_TYPES = {"return", "else", "case", "goto", "delete", "new", "throw", "using", "typedef",
              "namespace", "cout", "cin", "cerr", "printf", "scanf", "if", "for", "while", "do",
              "switch", "sizeof", "template", "public", "private", "protected", "operator"}


def strip_comments_and_literals(code: str) -> str:
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.S)
    code = re.sub(r"//[^\n]*", " ", code)
    code = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', code)
    code = re.sub(r"'(?:\\.|[^'\\\n])*'", "''", code)
    return code


def split_top(s: str, sep: str = ",") -> List[str]:

    out, depth, cur = [], 0, []
    for ch in s:
        if ch in "<([{":
            depth += 1
        elif ch in ">)]}":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            out.append("".join(cur)); cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def _template_args(t: str) -> Tuple[str, List[str]]:
    i = t.find("<")
    if i < 0 or not t.endswith(">"):
        return t.strip(), []
    return t[:i].strip(), [a.strip() for a in split_top(t[i + 1:-1])]


def _match_brace(code: str, open_pos: int) -> int:
    depth = 0
    for i in range(open_pos, len(code)):
        if code[i] == "{":
            depth += 1
        elif code[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1


class CppTypes:
    def __init__(self, code: str = ""):
        self.aliases: Dict[str, str] = {}
        self.structs: Dict[str, Dict[str, Tuple[str, int]]] = {}
        self.var_types: Dict[str, Tuple[str, int]] = {}
        self._pending_struct_vars: List[Tuple[str, str, int]] = []
        if code:
            self._scan(code)


    def _scan(self, code: str):
        for m in re.finditer(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)[ \t]+([^\n(]+?)[ \t]*$", code, re.M):
            name, val = m.group(1), m.group(2).strip()
            if self._looks_like_type(val):
                self.aliases[name] = val
        clean = strip_comments_and_literals(code)
        clean = re.sub(r"^[ \t]*#[^\n]*", " ", clean, flags=re.M)
        for m in re.finditer(r"\btypedef\s+(?!struct\b|class\b)([^;{}]+?)\s+([A-Za-z_]\w*)\s*;", clean):
            self.aliases[m.group(2)] = m.group(1).strip()
        for m in re.finditer(r"\busing\s+([A-Za-z_]\w*)\s*=\s*([^;{}]+);", clean):
            self.aliases[m.group(1)] = m.group(2).strip()
        self._scan_structs(clean)
        self._scan_vars(clean)

    @staticmethod
    def _looks_like_type(val: str) -> bool:
        words = re.findall(r"[A-Za-z_]\w*", val)
        return bool(words) and not re.search(r"[;{}=+\-/%!|]", val) and all(
            w in _INT_WORDS or w in ("char", "double", "float", "string", "std", "pair", "vector",
                                     "deque", "array", "long", "tuple", "map", "set")
            or w[0].isupper() or len(w) <= 3 for w in words)

    def _scan_structs(self, clean: str):
        for m in re.finditer(r"\b(?:struct|class)\s+([A-Za-z_]\w*)?\s*(?::[^{;]*)?\{", clean):
            end = _match_brace(clean, m.end() - 1)
            if end < 0:
                continue
            body = clean[m.end():end]
            name = m.group(1)
            typedef = clean[max(0, m.start() - 12):m.start()].rstrip().endswith("typedef")
            tail = re.match(r"\s*([^;{}()]*);", clean[end + 1:])
            decls = tail.group(1).strip() if tail else ""
            if typedef:
                if not decls:
                    continue
                alias = re.match(r"[A-Za-z_]\w*", decls)
                if not alias:
                    continue
                if name:
                    self.aliases[alias.group(0)] = name
                else:
                    name = alias.group(0)
                decls = ""
            if not name:
                name = f"__anon{m.start()}"
            self.structs[name] = self._parse_fields(body)

            if decls:
                self._pending_struct_vars.extend(
                    (nm, name, dims) for nm, _t, dims in self._parse_decl(f"{name} {decls}"))

    def _parse_fields(self, body: str) -> Dict[str, Tuple[str, int]]:

        while True:
            i = body.find("{")
            if i < 0:
                break
            j = _match_brace(body, i)
            if j < 0:
                break
            body = body[:i] + ";" + body[j + 1:]
        body = re.sub(r"\b(?:public|private|protected)\s*:", ";", body)
        fields: Dict[str, Tuple[str, int]] = {}
        for stmt in body.split(";"):
            if "(" in stmt and "=" not in stmt.split("(")[0]:
                continue
            for name, t, dims in self._parse_decl(stmt):
                fields[name] = (t, dims)
        return fields

    def _parse_decl(self, stmt: str) -> List[Tuple[str, str, int]]:
        stmt = _QUALIFIERS.sub(" ", stmt).strip()
        m = _TYPE_RE.match(stmt)
        if not m:
            return []
        t = m.group(1).strip()
        first = re.match(r"(?:std::)?([A-Za-z_]\w*)", t).group(1)
        if first in _NOT_TYPES or self.category(t) is None:
            return []
        out = []
        for d in split_top(m.group(3)):
            d = d.strip().lstrip("*&").strip()
            dm = re.match(r"([A-Za-z_]\w*)\s*((?:\[[^\]]*\]\s*)*)", d)
            if not dm:
                continue
            rest = d[dm.end():].lstrip()
            if rest and rest[0] not in "=({":
                continue
            out.append((dm.group(1), t, dm.group(2).count("[")))
        return out

    def _scan_vars(self, clean: str):
        for nm, t, dims in self._pending_struct_vars:
            self.var_types[nm] = (t, dims)
        parts = re.split(r"([;{}()])", clean)
        for i in range(0, len(parts) - 1, 2):
            piece, delim = parts[i], parts[i + 1]
            if delim not in (";", "("):
                continue
            for name, t, dims in self._parse_decl(piece):
                self.var_types[name] = (t, dims)

        for m in re.finditer(r"\bfor\s*\(\s*(?:const\s+)?[\w:<>, ]+?[&*\s]\s*([A-Za-z_]\w*)\s*:\s*([A-Za-z_]\w*)\s*\)", clean):
            elem = self.element_of(m.group(2))
            if elem is not None:
                self.var_types[m.group(1)] = elem

    def declare(self, name: str, type_text: str, dims: int):

        m = re.match(r"\s*(?:struct|class)\s+([A-Za-z_]\w*)\s*(?::[^{]*)?\{", type_text or "")
        if m:
            type_text = m.group(1)
        elif re.match(r"\s*(?:struct|class)\s*\{", type_text or ""):
            return
        if self.category(type_text) not in (None, "auto"):
            self.var_types[name] = (type_text, dims)


    def normalize(self, t: str) -> str:
        t = _QUALIFIERS.sub(" ", t or "").replace("std::", "")
        t = re.sub(r"[*&]", " ", t)
        t = re.sub(r"\s+", " ", t).strip()
        t = re.sub(r"\s*([<>,])\s*", r"\1", t)
        for _ in range(6):
            new = re.sub(r"\b[A-Za-z_]\w*\b",
                         lambda mm: self.aliases.get(mm.group(0), mm.group(0))
                         if mm.group(0) in self.aliases and mm.group(0) != self.aliases[mm.group(0)]
                         else mm.group(0), t)
            new = re.sub(r"\s+", " ", new).strip()
            if new == t:
                break
            t = new
        return t

    def category(self, t: str) -> Optional[str]:
        n = self.normalize(t)
        base, _args = _template_args(n)
        if base in self.structs or n in self.structs:
            return "struct"
        if base in _CONTAINERS:
            return "container"
        if base == "pair":
            return "pair"
        if n in ("string", "wstring"):
            return "string"
        words = n.split()
        if words and words[-1] == "char":
            return "char"
        if "double" in words or "float" in words:
            return "float"
        if words and all(w in _INT_WORDS for w in words):
            return "int"
        if n == "auto":
            return "auto"
        return None

    def _index(self, t: str, dims: int) -> Optional[Tuple[str, int]]:
        if dims > 0:
            return t, dims - 1
        cat = self.category(t)
        if cat == "container":
            _b, args = _template_args(self.normalize(t))
            return (args[0], 0) if args else None
        if cat == "string":
            return "char", 0
        return None

    def element_of(self, var: str) -> Optional[Tuple[str, int]]:
        vt = self.var_types.get(var)
        return self._index(*vt) if vt else None

    def _field(self, t: str, dims: int, field: str) -> Optional[Tuple[str, int]]:

        guard = 0
        while guard < 8 and (dims > 0 or self.category(t) == "container"):
            nxt = self._index(t, dims)
            if nxt is None:
                return None
            t, dims = nxt
            guard += 1
        n = self.normalize(t)
        base, args = _template_args(n)
        if base == "pair" and len(args) == 2:
            return {"first": (args[0], 0), "second": (args[1], 0)}.get(field)
        fields = self.structs.get(base) or self.structs.get(n)
        if fields and field in fields:
            return fields[field]
        return None

    def resolve_key(self, key: str, subscripts: int = 0) -> Optional[Tuple[str, int]]:


        parts = key.replace("->", ".").split(".")
        cur = self.var_types.get(parts[0])
        if cur is None:
            return None
        t, dims = cur
        left = subscripts
        if len(parts) > 1:
            while left and (dims > 0 or self.category(t) == "container"):
                nxt = self._index(t, dims)
                if nxt is None:
                    break
                t, dims = nxt
                left -= 1
            for f in parts[1:]:
                nxt = self._field(t, dims, f)
                if nxt is None:
                    return None
                t, dims = nxt
        while left:
            nxt = self._index(t, dims)
            if nxt is None:
                break
            t, dims = nxt
            left -= 1
        return t, dims

    def tok_type(self, key: str, subscripts: int = 0) -> Optional[TokenType]:
        r = self.resolve_key(key, subscripts)
        if r is None:
            return None
        t, dims = r
        cat = self.category(t)
        if cat == "char":
            return TokenType.STRING if dims >= 1 else TokenType.CHAR
        if dims >= 1:
            return None
        return {"string": TokenType.STRING, "float": TokenType.FLOAT,
                "int": TokenType.INT}.get(cat)


def operand_key(raw: str) -> Tuple[str, int]:

    raw = raw.strip().lstrip("&(").rstrip(")").strip().replace("->", ".")
    subs = raw.count("[")
    key = re.sub(r"\[[^\[\]]*\]", "", raw)
    key = re.sub(r"\[[^\[\]]*\]", "", key)
    key = key.split("[")[0].strip()
    return key, subs
