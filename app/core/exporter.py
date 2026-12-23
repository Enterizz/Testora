
from __future__ import annotations
import os, re, zipfile, json
from dataclasses import dataclass
from typing import List, Optional
from .models import TestCase, SubtaskConfig, has_text


_WRITE_CHUNK = 4 * 1024 * 1024


def _write_text_chunked(fh, content: str) -> None:
    n = len(content)
    if n <= _WRITE_CHUNK:
        fh.write(content.encode("utf-8"))
        return
    for i in range(0, n, _WRITE_CHUNK):
        fh.write(content[i:i + _WRITE_CHUNK].encode("utf-8"))


@dataclass
class ExportConfig:
    format:        str   = "vnoj"
    problem_name:  str   = "bai"
    output_dir:    str   = ""
    zip_output:    bool  = True
    input_prefix:  str   = ""
    output_prefix: str   = ""
    input_ext:     str   = ".inp"
    output_ext:    str   = ".out"
    zero_pad:      int   = 2
    group_by_subtask: bool = False
    themis_time_limit:   float = 1.0
    themis_memory_limit: int   = 256


FORMAT_PRESETS = {
    "vnoj":       {"name":"VNOJ / VOJ Online Judge",    "input_prefix":"",    "output_prefix":"",    "input_ext":".inp", "output_ext":".out", "zero_pad":2, "group_by_subtask":False},
    "themis":     {"name":"Themis (HSG Quốc gia VN)",   "input_prefix":"",    "output_prefix":"",    "input_ext":".INP", "output_ext":".OUT", "zero_pad":2, "group_by_subtask":False},
    "codeforces": {"name":"Codeforces Polygon",          "input_prefix":"",    "output_prefix":"",    "input_ext":"",     "output_ext":".a",   "zero_pad":2, "group_by_subtask":False},
    "icpc":       {"name":"ICPC / Kattis",               "input_prefix":"",    "output_prefix":"",    "input_ext":".in",  "output_ext":".ans", "zero_pad":2, "group_by_subtask":False},
    "custom":     {"name":"⚙️ Tự chọn (Custom)",         "input_prefix":"",    "output_prefix":"",    "input_ext":".inp", "output_ext":".out", "zero_pad":2, "group_by_subtask":False},
}


class Exporter:


    def export(self, tests: List[TestCase], cfg: ExportConfig) -> str:

        os.makedirs(cfg.output_dir, exist_ok=True)
        files = {}

        if cfg.format == "themis":
            files.update(self._export_themis(tests, cfg))
        elif cfg.format == "codeforces":
            files.update(self._export_cf(tests, cfg))
        else:
            files.update(self._export_generic(tests, cfg))

        if cfg.zip_output:
            zip_path = os.path.join(cfg.output_dir, f"{cfg.problem_name}_tests.zip")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for rel, content in files.items():
                    with zf.open(rel, "w") as entry:
                        _write_text_chunked(entry, content)
            return zip_path
        else:
            for rel, content in files.items():
                full = os.path.join(cfg.output_dir, rel)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "wb") as f:
                    _write_text_chunked(f, content)
            return cfg.output_dir

    def _name(self, tid: int, cfg: ExportConfig, is_out: bool, subtask_name: str = "") -> str:
        pad = str(tid).zfill(cfg.zero_pad)
        ext = cfg.output_ext if is_out else cfg.input_ext
        pfx = cfg.output_prefix if is_out else cfg.input_prefix
        if cfg.format == "custom" and (pfx or not cfg.problem_name):
            name = f"{pfx}{pad}{ext}"
        else:
            name = f"{pfx}{cfg.problem_name}{pad}{ext}"
        if cfg.group_by_subtask and subtask_name:
            safe = subtask_name.replace(" ","_").replace("/","_")[:20]
            return f"{safe}/{name}"
        return name

    def _export_generic(self, tests, cfg):
        files = {}
        for tc in tests:
            if tc.error and not has_text(tc.input_data): continue
            files[self._name(tc.test_id, cfg, False, tc.subtask_name)] = tc.input_data
            if has_text(tc.output_data):
                files[self._name(tc.test_id, cfg, True, tc.subtask_name)] = tc.output_data
        return files

    def _export_themis(self, tests, cfg):
        files = {}
        valid = [tc for tc in tests if not (tc.error and not has_text(tc.input_data))]
        if not valid:
            return files
        code = re.sub(r"[^A-Za-z0-9_]+", "", (cfg.problem_name or "BAI").strip()).upper() or "BAI"

        def crlf(s: str) -> str:
            s = (s or "").replace("\r\n", "\n").replace("\r", "\n")
            return s.replace("\n", "\r\n")

        first = valid[0]
        files[f"{code}/test/{code}.INP"] = crlf(first.input_data)

        pad = max(2, cfg.zero_pad)
        for i, tc in enumerate(valid, start=1):
            num = str(i).zfill(pad)
            files[f"{code}/test{num}/{code}.INP"] = crlf(tc.input_data)
            if has_text(tc.output_data):
                files[f"{code}/test{num}/{code}.OUT"] = crlf(tc.output_data)
        return files

    def _export_cf(self, tests, cfg):
        files = {}
        for tc in tests:
            num = str(tc.test_id).zfill(cfg.zero_pad)
            files[f"{num}"] = tc.input_data
            if has_text(tc.output_data):
                files[f"{num}.a"] = tc.output_data
        return files

    def preview_structure(self, tests: List[TestCase], cfg: ExportConfig) -> str:
        if cfg.format == "themis":
            return self._preview_themis(tests, cfg)
        lines = []
        for tc in tests[:20]:
            inp_name = self._name(tc.test_id, cfg, False, tc.subtask_name)
            out_name = self._name(tc.test_id, cfg, True, tc.subtask_name)
            has_out  = "✓" if tc.output_data.strip() else "-"
            edge     = f" [{tc.edge_kind}]" if tc.is_edge else ""
            lines.append(f"  {inp_name}  /  {out_name}  {has_out}{edge}")
        if len(tests) > 20:
            lines.append(f"  ... và {len(tests)-20} tests nữa")
        return "\n".join(lines)

    def _preview_themis(self, tests: List[TestCase], cfg: ExportConfig) -> str:
        valid = [tc for tc in tests if not (tc.error and not tc.input_data.strip())]
        if not valid:
            return "  (chưa có test hợp lệ để xem trước)"
        code = re.sub(r"[^A-Za-z0-9_]+", "", (cfg.problem_name or "BAI").strip()).upper() or "BAI"
        pad = max(2, cfg.zero_pad)
        lines = [f"{code}/", "  test/         (test mẫu hiển thị trong đề)",
                 f"    {code}.INP"]
        shown = valid[:20]
        for i, tc in enumerate(shown, start=1):
            num = str(i).zfill(pad)
            has_out = "✓" if tc.output_data.strip() else "✗ (thiếu OUT)"
            lines.append(f"  test{num}/")
            lines.append(f"    {code}.INP")
            lines.append(f"    {code}.OUT   {has_out}")
        if len(valid) > 20:
            lines.append(f"  ... và {len(valid)-20} test nữa")
        return "\n".join(lines)

    def export_checker_config(self, subtasks: List[SubtaskConfig],
                               problem_name: str, output_dir: str) -> str:

        config = {
            "problem": problem_name,
            "subtasks": [
                {"name": sk.name, "score": sk.score,
                 "time_limit": sk.time_limit, "memory_limit": sk.memory_limit,
                 "tests": sk.total_tests()}
                for sk in subtasks
            ]
        }
        path = os.path.join(output_dir, "judge_config.json")
        os.makedirs(output_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        return path
