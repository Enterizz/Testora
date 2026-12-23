
from __future__ import annotations
import random, string, math, statistics
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass, field


def _is_int(s: str) -> bool:
    try: int(s); return True
    except: return False

def _is_float(s: str) -> bool:
    try: float(s); return True
    except: return False

def _tok_kind(s: str) -> str:
    if len(s) > 1 and s[0] == "0" and s.lstrip("-").isdigit():
        return "str"
    if _is_int(s): return "int"
    if _is_float(s): return "float"
    if len(s) == 1: return "char"
    return "str"

def _detect_charset(samples: List[str]) -> str:
    chars = set("".join(samples))
    if chars <= set("01"):           return "binary"
    if chars <= set("()[]{}"):       return "brackets"
    has_lo = any(c.islower() for c in chars)
    has_up = any(c.isupper() for c in chars)
    has_dg = any(c.isdigit() for c in chars)
    if has_lo and has_up and has_dg: return "alpha_num"
    if has_lo and has_up:            return "mixed"
    if has_lo:                       return "lower"
    if has_up:                       return "upper"
    if has_dg:                       return "digits"
    return "lower"

def _charset_str(cs: str) -> str:
    return {
        "lower": string.ascii_lowercase, "upper": string.ascii_uppercase,
        "mixed": string.ascii_letters, "digits": string.digits,
        "alpha_num": string.ascii_letters + string.digits,
        "binary": "01", "brackets": "()", "lower": string.ascii_lowercase,
    }.get(cs, string.ascii_lowercase)


@dataclass
class TokStat:
    kind: str = "int"
    imin: int  = 10**18; imax: int  = -(10**18)
    fmin: float = 1e18;  fmax: float = -1e18
    slen_min: int = 10**6; slen_max: int = 0
    charset: str = "lower"
    decimals: int = 0
    values: List = field(default_factory=list)

    def feed(self, s: str):
        self.values.append(s)
        k = _tok_kind(s)
        rank = {"int":0,"float":1,"char":2,"str":3}
        if rank.get(k,3) > rank.get(self.kind,0): self.kind = k
        if k == "int":
            v = int(s); self.imin = min(self.imin,v); self.imax = max(self.imax,v)
        elif k == "float":
            v = float(s); self.fmin = min(self.fmin,v); self.fmax = max(self.fmax,v)
            if "." in s: self.decimals = max(self.decimals, len(s.split(".")[1]))
        self.slen_min = min(self.slen_min, len(s))
        self.slen_max = max(self.slen_max, len(s))

    def finalize(self):
        if self.imin > self.imax: self.imin, self.imax = 0, 10**9
        if self.fmin > self.fmax: self.fmin, self.fmax = 0.0, 1e9
        if self.slen_min > self.slen_max: self.slen_min, self.slen_max = 1, 20
        if self.kind in ("str","char"):
            self.charset = _detect_charset([v for v in self.values if v])

    def gen(self, ov: Dict = None) -> str:
        o = ov or {}
        if self.kind == "int":
            lo = int(o.get("min", self.imin)); hi = int(o.get("max", self.imax))
            if lo > hi: lo, hi = hi, lo
            return str(random.randint(lo, hi))
        if self.kind == "float":
            lo = float(o.get("min", self.fmin)); hi = float(o.get("max", self.fmax))
            if lo > hi: lo, hi = hi, lo
            dec = int(o.get("decimals", self.decimals)) or 2
            return f"{random.uniform(lo, hi):.{dec}f}"
        if self.kind == "char":
            cs = _charset_str(o.get("charset", self.charset))
            return random.choice(cs)
        lo = int(o.get("len_min", self.slen_min))
        hi = int(o.get("len_max", self.slen_max))
        if lo > hi: lo, hi = hi, lo
        n = random.randint(lo, hi)
        cs_name = o.get("charset", self.charset)
        cs = _charset_str(cs_name)
        if cs_name == "binary": return "".join(random.choices("01", k=n))
        if cs_name == "brackets": return _gen_brackets(n)
        if o.get("palindrome") or self._is_palindrome():
            h = n//2; left = "".join(random.choices(cs, k=h))
            return left + (random.choice(cs) if n%2 else "") + left[::-1]
        return "".join(random.choices(cs, k=n))

    def _is_palindrome(self):
        return len(self.values) >= 2 and all(s == s[::-1] for s in self.values)

def _gen_brackets(n: int) -> str:
    n = max(2, (n//2)*2); stk = 0; res = []
    for i in range(n):
        rem = n - i
        can_open = stk < rem; can_close = stk > 0
        if can_open and can_close:
            if random.random() < 0.5: res.append("("); stk += 1
            else: res.append(")"); stk -= 1
        elif can_open: res.append("("); stk += 1
        elif can_close: res.append(")"); stk -= 1
    while stk > 0: res.append(")"); stk -= 1
    return "".join(res)


@dataclass
class LearnedPattern:
    schema:       str = "unknown"
    has_t:        bool = False
    t_range:      Tuple[int,int] = (1, 5)
    body_schema:  str = "fixed"
    tok_n:        Optional[TokStat] = None
    tok_m:        Optional[TokStat] = None
    tok_q:        Optional[TokStat] = None
    tok_vals:     Optional[TokStat] = None
    tok_u:        Optional[TokStat] = None
    tok_v:        Optional[TokStat] = None
    tok_w:        Optional[TokStat] = None
    line_templates: List[List[TokStat]] = field(default_factory=list)
    row_toks:     List[TokStat] = field(default_factory=list)
    q_toks:       List[TokStat] = field(default_factory=list)
    is_sorted:    bool = False
    is_perm:      bool = False
    is_distinct:  bool = False
    warnings:     List[str] = field(default_factory=list)


def _parse(text: str) -> List[List[str]]:
    lines = []
    for raw in text.strip().splitlines():
        toks = raw.split()
        if toks: lines.append(toks)
    return lines

def _arr_sorted(v: List[int]) -> bool:
    return all(v[i] <= v[i+1] for i in range(len(v)-1))

def _arr_perm(v: List[int], n: int) -> bool:
    return sorted(v) == list(range(1, n+1))

def _arr_distinct(v: List[int]) -> bool:
    return len(set(v)) == len(v)


def _detect_body_schema(lines: List[List[str]]) -> str:
    if not lines: return "empty"
    first = lines[0]; n0 = len(first); rest = lines[1:]

    if n0 == 1 and _is_int(first[0]):
        N = int(first[0]); n_rest = len(rest)

        if n_rest == N - 1 and N >= 2 and all(
                len(r) in (2,3) and all(_is_int(x) for x in r[:2]) for r in rest):
            return "tree" if all(len(r)==2 for r in rest) else "tree_w"

        if n_rest == 1 and len(rest[0]) == N:
            return "n_array"

        if n_rest >= 3 and len(rest[0]) == N and len(rest[1]) == 1 and _is_int(rest[1][0]):
            Q = int(rest[1][0])
            if n_rest == Q + 2: return "n_array_q"

        if n_rest == N:
            all_single = all(len(r)==1 for r in rest)
            all_str    = all(not _is_int(r[0]) and not _is_float(r[0]) for r in rest if r)
            if all_single and all_str: return "n_strings"
            return "n_rows"

        if n_rest > N > 0:
            after = rest[N:]
            if (len(after) >= 2 and len(after[0]) == 1 and _is_int(after[0][0])
                    and int(after[0][0]) == len(after) - 1):
                return "n_rows_q"

        return "line_controlled"

    if n0 == 2 and _is_int(first[0]) and _is_int(first[1]):
        N, M = int(first[0]), int(first[1]); n_rest = len(rest)
        if n_rest == M:
            e2 = all(len(r)==2 and all(_is_int(x) for x in r) for r in rest)
            e3 = all(len(r)==3 and all(_is_int(x) for x in r) for r in rest)
            if e2: return "graph"
            if e3: return "graph_w"
        if n_rest == N and all(len(r)==M for r in rest): return "nm_matrix"
        if n_rest == N: return "n_rows"
        return "line_controlled"

    counts = [len(l) for l in lines]
    if len(set(counts)) == 1: return "fixed"
    return "line_controlled"

def _detect_t_wrapper(parsed_list: List[List[List[str]]]) -> Tuple[bool, int, int]:
    if not parsed_list: return False, 1, 1
    t_vals = []
    for lines in parsed_list:
        if lines and len(lines[0]) == 1 and _is_int(lines[0][0]):
            t = int(lines[0][0])
            if 1 <= t <= 50: t_vals.append(t)
    if len(t_vals) < len(parsed_list) // 2 + 1: return False, 1, 1

    if len(set(t_vals)) == 1:
        t = t_vals[0]
        all_n_array = all(len(lines) == 2 and len(lines[1]) == t for lines in parsed_list)
        if all_n_array: return False, 1, 1

    return True, min(t_vals), max(t_vals)

def _split_t_body(lines: List[List[str]], t: int) -> List[List[List[str]]]:
    rest = lines[1:]
    if not rest: return []
    if len(rest) % t == 0:
        bs = len(rest) // t
        return [rest[i*bs:(i+1)*bs] for i in range(t)]
    blocks = []; i = 0
    for _ in range(t):
        if i >= len(rest): break
        block = [rest[i]]; i += 1
        fl = rest[i-1]
        if len(fl) == 1 and _is_int(fl[0]):
            N = int(fl[0])
            for _ in range(N):
                if i < len(rest): block.append(rest[i]); i += 1
        elif len(fl) == 2 and all(_is_int(x) for x in fl):
            N = int(fl[0])
            for _ in range(N):
                if i < len(rest): block.append(rest[i]); i += 1
        blocks.append(block)
    return [b for b in blocks if b]


class PatternLearner:

    def learn(self, samples: List[str]) -> LearnedPattern:
        parsed = [_parse(s) for s in samples if s.strip()]
        parsed = [p for p in parsed if p]
        if not parsed:
            return LearnedPattern(schema="unknown", warnings=["Không có sample hợp lệ"])
        pat = LearnedPattern()

        has_t, t_min, t_max = _detect_t_wrapper(parsed)
        non_t_schemas = [_detect_body_schema(lines) for lines in parsed]
        majority = max(set(non_t_schemas), key=non_t_schemas.count)
        if majority not in ("line_controlled","unknown") and non_t_schemas.count(majority) >= len(parsed)//2+1:
            has_t = False

        if has_t:
            pat.has_t = True; pat.t_range = (t_min, t_max)
            body_samples = []
            for lines in parsed:
                t = int(lines[0][0])
                blocks = _split_t_body(lines, t)
                body_samples.extend(blocks)
            schemas = [_detect_body_schema(b) for b in body_samples if b]
            pat.body_schema = max(set(schemas), key=schemas.count) if schemas else "fixed"
            pat.schema = f"t_{pat.body_schema}"
            self._learn_body(pat, pat.body_schema, body_samples)
        else:
            pat.has_t = False; pat.schema = majority; pat.body_schema = majority
            self._learn_body(pat, majority, parsed)
        return pat

    def _learn_body(self, pat, schema, samples):
        m = {
            "n_array":     self._learn_n_array,
            "n_array_q":   self._learn_n_array_q,
            "n_rows":      self._learn_n_rows,
            "n_rows_q":    self._learn_n_rows_q,
            "n_strings":   self._learn_n_strings,
            "nm_matrix":   self._learn_nm_matrix,
            "graph":       lambda p,s: self._learn_graph(p,s,False),
            "graph_w":     lambda p,s: self._learn_graph(p,s,True),
            "tree":        lambda p,s: self._learn_tree(p,s,False),
            "tree_w":      lambda p,s: self._learn_tree(p,s,True),
        }
        m.get(schema, self._learn_line_controlled)(pat, samples)

    def _learn_n_array(self, pat, samples):
        ns = TokStat(); vs = TokStat(); arrs = []
        for lines in samples:
            if len(lines)<2: continue
            ns.feed(lines[0][0])
            n = int(lines[0][0]); row = lines[1]
            arrs.append([int(x) for x in row if _is_int(x)])
            for tok in row: vs.feed(tok)
        ns.finalize(); vs.finalize()
        pat.tok_n = ns; pat.tok_vals = vs
        if arrs:
            pat.is_sorted   = all(_arr_sorted(a) for a in arrs if len(a)>1)
            pat.is_perm     = all(_arr_perm(a, len(a)) for a in arrs)
            pat.is_distinct = all(_arr_distinct(a) for a in arrs)

    def _learn_n_array_q(self, pat, samples):
        self._learn_n_array(pat, samples)
        qs = TokStat(); q_toks: List[TokStat] = []
        for lines in samples:
            if len(lines)<3: continue
            after = lines[2:]
            if after and len(after[0])==1 and _is_int(after[0][0]):
                qs.feed(after[0][0])
                for ql in after[1:]:
                    while len(q_toks) < len(ql): q_toks.append(TokStat())
                    for i,tok in enumerate(ql): q_toks[i].feed(tok)
        qs.finalize()
        for qt in q_toks: qt.finalize()
        pat.tok_q = qs; pat.q_toks = q_toks

    def _learn_n_rows(self, pat, samples):
        ns = TokStat(); row_toks: List[TokStat] = []
        for lines in samples:
            if len(lines)<2: continue
            ns.feed(lines[0][0])
            for row in lines[1:]:
                while len(row_toks) < len(row): row_toks.append(TokStat())
                for i,tok in enumerate(row): row_toks[i].feed(tok)
        ns.finalize()
        for rt in row_toks: rt.finalize()
        pat.tok_n = ns; pat.row_toks = row_toks

    def _learn_n_rows_q(self, pat, samples):
        self._learn_n_rows(pat, samples)
        qs = TokStat(); q_toks: List[TokStat] = []
        for lines in samples:
            if len(lines)<2: continue
            n = int(lines[0][0]); after = lines[1+n:]
            if after and len(after[0])==1 and _is_int(after[0][0]):
                qs.feed(after[0][0])
                for ql in after[1:]:
                    while len(q_toks) < len(ql): q_toks.append(TokStat())
                    for i,tok in enumerate(ql): q_toks[i].feed(tok)
        qs.finalize()
        for qt in q_toks: qt.finalize()
        pat.tok_q = qs; pat.q_toks = q_toks

    def _learn_n_strings(self, pat, samples):
        ns = TokStat(); sv = TokStat()
        for lines in samples:
            if len(lines)<2: continue
            ns.feed(lines[0][0])
            for row in lines[1:]:
                if row: sv.feed(" ".join(row))
        ns.finalize(); sv.finalize()
        pat.tok_n = ns; pat.tok_vals = sv

    def _learn_nm_matrix(self, pat, samples):
        ns = TokStat(); ms = TokStat(); vs = TokStat()
        for lines in samples:
            if len(lines)<2: continue
            ns.feed(lines[0][0]); ms.feed(lines[0][1])
            for row in lines[1:]:
                for tok in row: vs.feed(tok)
        ns.finalize(); ms.finalize(); vs.finalize()
        pat.tok_n = ns; pat.tok_m = ms; pat.tok_vals = vs

    def _learn_graph(self, pat, samples, weighted):
        ns = TokStat(); ms = TokStat(); us = TokStat(); vs2 = TokStat()
        ws = TokStat() if weighted else None
        for lines in samples:
            if len(lines)<2: continue
            ns.feed(lines[0][0]); ms.feed(lines[0][1])
            for row in lines[1:]:
                if len(row)>=2: us.feed(row[0]); vs2.feed(row[1])
                if weighted and len(row)>=3: ws.feed(row[2])
        ns.finalize(); ms.finalize(); us.finalize(); vs2.finalize()
        if ws: ws.finalize()
        pat.tok_n=ns; pat.tok_m=ms; pat.tok_u=us; pat.tok_v=vs2; pat.tok_w=ws

    def _learn_tree(self, pat, samples, weighted):
        ns = TokStat(); us = TokStat(); vs2 = TokStat()
        ws = TokStat() if weighted else None
        for lines in samples:
            if len(lines)<2: continue
            ns.feed(lines[0][0])
            for row in lines[1:]:
                if len(row)>=2: us.feed(row[0]); vs2.feed(row[1])
                if weighted and len(row)>=3: ws.feed(row[2])
        ns.finalize(); us.finalize(); vs2.finalize()
        if ws: ws.finalize()
        pat.tok_n=ns; pat.tok_u=us; pat.tok_v=vs2; pat.tok_w=ws

    def _learn_line_controlled(self, pat, samples):
        max_lines = max((len(lines) for lines in samples), default=0)
        line_tmpl: List[Optional[List[TokStat]]] = [None]*max_lines
        for lines in samples:
            for li, row in enumerate(lines):
                if li >= max_lines: break
                if line_tmpl[li] is None:
                    line_tmpl[li] = [TokStat() for _ in row]
                cur = line_tmpl[li]
                while len(cur) < len(row): cur.append(TokStat())
                for i,tok in enumerate(row): cur[i].feed(tok)
        for tmpl in line_tmpl:
            if tmpl:
                for s in tmpl: s.finalize()
        pat.line_templates = [t for t in line_tmpl if t]


    def generate(self, pat: LearnedPattern, n_tests: int,
                 overrides: Dict[str, Any] = None) -> List[str]:
        ov = overrides or {}
        results = []
        for i in range(n_tests):
            try:
                results.append(self._gen_one(pat, ov))
            except Exception as e:
                results.append(f"# error: {e}\n1\n")
        return results

    def _gen_one(self, pat: LearnedPattern, ov: Dict) -> str:
        lines = []
        if pat.has_t:
            lo = int(ov.get("t_min", pat.t_range[0]))
            hi = int(ov.get("t_max", pat.t_range[1]))
            T = random.randint(lo, hi)
            lines.append(str(T))
            for _ in range(T): lines.extend(self._gen_body(pat, ov))
        else:
            lines.extend(self._gen_body(pat, ov))
        return "\n".join(lines) + "\n"

    def _gen_body(self, pat: LearnedPattern, ov: Dict) -> List[str]:
        s = pat.body_schema
        if s == "n_array":    return self._gen_n_array(pat, ov)
        if s == "n_array_q":  return self._gen_n_array_q(pat, ov)
        if s == "n_rows":     return self._gen_n_rows(pat, ov)
        if s == "n_rows_q":   return self._gen_n_rows_q(pat, ov)
        if s == "n_strings":  return self._gen_n_strings(pat, ov)
        if s == "nm_matrix":  return self._gen_nm_matrix(pat, ov)
        if s in ("graph","graph_w"):
            return self._gen_graph(pat, ov, weighted=(s=="graph_w"))
        if s in ("tree","tree_w"):
            return self._gen_tree(pat, ov, weighted=(s=="tree_w"))
        return self._gen_line_controlled(pat, ov)

    def _cnt(self, stat: Optional[TokStat], ov: Dict, key: str) -> int:
        if stat is None:
            return random.randint(int(ov.get(f"{key}_min",1)), int(ov.get(f"{key}_max",10)))
        lo = int(ov.get(f"{key}_min", stat.imin)); hi = int(ov.get(f"{key}_max", stat.imax))
        if lo > hi: lo, hi = hi, lo
        return max(1, random.randint(lo, hi))

    def _arr(self, stat: Optional[TokStat], N: int, ov: Dict, pat: LearnedPattern) -> List:
        if stat is None: return [random.randint(1,100) for _ in range(N)]
        vals = []
        try:
            lo = int(ov.get("min", stat.imin)); hi = int(ov.get("max", stat.imax))
            if lo > hi: lo, hi = hi, lo
            if pat.is_perm:
                vals = random.sample(range(1, N+1), N)
            elif pat.is_distinct:
                pool = list(range(max(lo,stat.imin), min(hi,stat.imax)+1))
                if len(pool) >= N: vals = random.sample(pool, N)
                else: vals = [random.randint(lo,hi) for _ in range(N)]
            else:
                vals = [random.randint(lo,hi) for _ in range(N)]
            if pat.is_sorted: vals.sort()
        except: vals = [random.randint(1,100) for _ in range(N)]
        return vals

    def _gen_n_array(self, pat, ov):
        N = self._cnt(pat.tok_n, ov, "n")
        vals = self._arr(pat.tok_vals, N, ov, pat)
        return [str(N), " ".join(map(str, vals))]

    def _gen_n_array_q(self, pat, ov):
        out = self._gen_n_array(pat, ov)
        N = int(out[0])
        Q = self._cnt(pat.tok_q, ov, "q") if pat.tok_q else random.randint(1,5)
        out.append(str(Q))
        for _ in range(Q):
            if pat.q_toks: out.append(" ".join(qt.gen(ov) for qt in pat.q_toks))
            else:
                l = random.randint(1,N); r = random.randint(l,N)
                out.append(f"{l} {r}")
        return out

    def _gen_n_rows(self, pat, ov):
        N = self._cnt(pat.tok_n, ov, "n")
        out = [str(N)]
        for _ in range(N):
            if pat.row_toks: out.append(" ".join(rt.gen(ov) for rt in pat.row_toks))
            else: out.append(str(random.randint(1,100)))
        return out

    def _gen_n_rows_q(self, pat, ov):
        out = self._gen_n_rows(pat, ov)
        Q = self._cnt(pat.tok_q, ov, "q") if pat.tok_q else random.randint(1,5)
        out.append(str(Q))
        for _ in range(Q):
            if pat.q_toks: out.append(" ".join(qt.gen(ov) for qt in pat.q_toks))
            else: out.append(f"{random.randint(1,10)} {random.randint(1,10)}")
        return out

    def _gen_n_strings(self, pat, ov):
        N = self._cnt(pat.tok_n, ov, "n"); out = [str(N)]
        for _ in range(N):
            out.append(pat.tok_vals.gen(ov) if pat.tok_vals else "abc")
        return out

    def _gen_nm_matrix(self, pat, ov):
        N = self._cnt(pat.tok_n, ov, "n"); M = self._cnt(pat.tok_m, ov, "m")
        out = [f"{N} {M}"]
        for _ in range(N):
            row = [pat.tok_vals.gen(ov) if pat.tok_vals else str(random.randint(0,9))
                   for _ in range(M)]
            out.append(" ".join(row))
        return out

    def _gen_graph(self, pat, ov, weighted=False):
        N = self._cnt(pat.tok_n, ov, "n"); M = self._cnt(pat.tok_m, ov, "m")
        M = min(M, N*(N-1)//2 + 1)
        out = [f"{N} {M}"]; edges = set(); attempts = 0
        while len(edges) < M and attempts < M*10:
            u = random.randint(1,max(1,N)); v = random.randint(1,max(1,N))
            if u != v and (u,v) not in edges and (v,u) not in edges:
                edges.add((u,v))
            attempts += 1
        for (u,v) in list(edges):
            if weighted and pat.tok_w: out.append(f"{u} {v} {pat.tok_w.gen(ov)}")
            else: out.append(f"{u} {v}")
        while len(out)-1 < M: out.append(f"1 {max(2,random.randint(2,N))}")
        return out

    def _gen_tree(self, pat, ov, weighted=False):
        N = self._cnt(pat.tok_n, ov, "n"); out = [str(N)]
        for i in range(2, N+1):
            p = random.randint(1, i-1)
            if weighted and pat.tok_w: out.append(f"{i} {p} {pat.tok_w.gen(ov)}")
            else: out.append(f"{i} {p}")
        return out

    def _gen_line_controlled(self, pat, ov):
        out = []
        for tmpl in pat.line_templates:
            if tmpl: out.append(" ".join(tok.gen(ov) for tok in tmpl))
        return out or ["1"]


def learn_pattern(samples: List[str]) -> LearnedPattern:
    return PatternLearner().learn(samples)

def generate_from_pattern(pat: LearnedPattern, n: int,
                           overrides: Dict[str,Any] = None) -> List[str]:
    return PatternLearner().generate(pat, n, overrides)

def describe_pattern(pat: LearnedPattern) -> str:
    NAMES = {
        "fixed": "Cố định (dòng và token không đổi)",
        "n_array": "N kèm mảng N phần tử", "n_array_q": "N kèm mảng N và Q truy vấn",
        "n_rows": "N dòng dữ liệu", "n_rows_q": "N dòng dữ liệu và Q truy vấn",
        "n_strings": "N chuỗi", "nm_matrix": "N M kèm ma trận N×M",
        "graph": "N M kèm M cạnh đồ thị (u v)", "graph_w": "N M kèm M cạnh có trọng số",
        "tree": "N kèm N-1 cạnh cây", "tree_w": "N kèm N-1 cạnh cây có trọng số",
        "line_controlled": "Học từng dòng (heuristic)", "unknown": "Chưa xác định",
    }
    lines = []
    if pat.has_t:
        lines.append(f"🔄 T test case: [{pat.t_range[0]}, {pat.t_range[1]}]")
        lines.append(f"   Mỗi test: {NAMES.get(pat.body_schema, pat.body_schema)}")
    else:
        lines.append(f"📐 Schema: {NAMES.get(pat.body_schema, pat.body_schema)}")
    if pat.tok_n: lines.append(f"   N ∈ [{pat.tok_n.imin}, {pat.tok_n.imax}]")
    if pat.tok_m: lines.append(f"   M ∈ [{pat.tok_m.imin}, {pat.tok_m.imax}]")
    if pat.tok_vals and pat.tok_vals.kind == "int":
        lines.append(f"   Giá trị ∈ [{pat.tok_vals.imin}, {pat.tok_vals.imax}]")
    elif pat.tok_vals and pat.tok_vals.kind == "str":
        lines.append(f"   Chuỗi len=[{pat.tok_vals.slen_min},{pat.tok_vals.slen_max}] "
                     f"charset={pat.tok_vals.charset}")
    if pat.tok_q: lines.append(f"   Q ∈ [{pat.tok_q.imin}, {pat.tok_q.imax}]")
    if pat.is_sorted:   lines.append("   ✓ Mảng sorted tăng dần")
    if pat.is_perm:     lines.append("   ✓ Hoán vị 1..N")
    if pat.is_distinct: lines.append("   ✓ Phần tử phân biệt")
    for w in pat.warnings: lines.append(f"   ⚠ {w}")
    return "\n".join(lines)
