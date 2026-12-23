


















from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from .models import JudgeSession, JudgeStatus

FORMAT_NAME = "testora-exam"
FORMAT_VERSION = 1
MIN_READER_VERSION = 1
PACKAGE_EXT = ".tgxexam"

MANIFEST_NAME = "manifest.json"
SESSION_NAME = "session.json"
PORTABLE_PREFIX = "portable:"

                                            
MAX_ENTRIES = 200_000
MAX_ENTRY_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024 * 1024
MAX_JSON_BYTES = 256 * 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024 * 1024
MAX_RATIO = 2000                                                         
RATIO_MIN_SIZE = 50 * 1024 * 1024
                       
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_CHECKER_BYTES = 64 * 1024 * 1024

_CHUNK = 1024 * 1024


                                                                              
               
                                                                              
class ExamPackageError(Exception):
    pass


class PackageExists(ExamPackageError, FileExistsError):
    pass


@dataclass
class SaveReport:
    path: str = ""
    files: int = 0
    bytes: int = 0
    warnings: List[str] = field(default_factory=list)
    include_sources: bool = True
    include_results: bool = True
    skipped: List[str] = field(default_factory=list)                                

    def summary(self) -> str:
        s = f"Đã lưu gói kỳ thi: {self.path} ({self.files} tệp, {self.bytes:,} byte)"
        if self.warnings:
            s += f" - {len(self.warnings)} cảnh báo"
        return s


@dataclass
class OpenReport:
    path: str = ""
    session: Optional[JudgeSession] = None
    errors: List[str] = field(default_factory=list)                                               
    warnings: List[str] = field(default_factory=list)
    integrity_ok: bool = False
    corrupt_files: List[str] = field(default_factory=list)
    missing_files: List[str] = field(default_factory=list)
    extra_files: List[str] = field(default_factory=list)
    manifest: Dict[str, Any] = field(default_factory=dict)
    extract_dir: str = ""
    version: int = 0
    files_checked: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        if self.errors:
            return "Không mở được gói kỳ thi: " + "; ".join(self.errors)
        s = "Gói kỳ thi toàn vẹn." if self.integrity_ok else "Gói kỳ thi có tệp bị lỗi hoặc thiếu."
        if self.warnings:
            s += f" ({len(self.warnings)} cảnh báo)"
        return s


                                                                              
                    
                                                                              
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))}
_ABS_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")


def safe_component(name: str, fallback: str = "_", maxlen: int = 80) -> str:

    s = unicodedata.normalize("NFC", str(name if name is not None else ""))
    s = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", s).strip().rstrip(". ")
    if not s or s in (".", ".."):
        s = fallback
    if s.split(".")[0].upper() in _WIN_RESERVED:
        s = "_" + s
    s = s[:maxlen].rstrip(". ")
    return s or fallback


def _unique(used: set, name: str) -> str:

    base, ext = os.path.splitext(name)
    cand, i = name, 1
    while cand.lower() in used:
        i += 1
        cand = f"{base}~{i}{ext}"
    used.add(cand.lower())
    return cand


def _split_any(s: str) -> List[str]:
    return [p for p in re.split(r"[\\/]", s or "") if p]


def _basename_any(s: str) -> str:
    parts = _split_any(s)
    return parts[-1] if parts else ""


def _looks_abs(s: str) -> bool:
    return (isinstance(s, str) and 0 < len(s) < 1024 and "\n" not in s
            and bool(_ABS_RE.match(s)) and not s.startswith("//"))


def _portable_marker(s: str) -> str:
    b = _basename_any(s)
    return PORTABLE_PREFIX + b if b else ""


def _scrub(v: Any) -> Any:

    if isinstance(v, str):
        return _portable_marker(v) if _looks_abs(v) else v
    if isinstance(v, dict):
        return {k: _scrub(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_scrub(x) for x in v]
    return v


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


def _safe_member(name: str) -> Optional[str]:

    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        return None
    if name.startswith("/") or _ABS_RE.match(name):
        return None
    parts = name.split("/")
    if parts and parts[-1] == "":                    
        parts = parts[:-1]
    if not parts:
        return None
    for p in parts:
        if p in ("", ".", "..") or ":" in p:                                    
            return None
    return "/".join(parts)


def _within(base: str, target: str) -> bool:
    b, t = _norm(base), _norm(target)
    try:
        return os.path.commonpath([b, t]) == b
    except ValueError:                  
        return False


def _date_time(mtime: float) -> Tuple[int, int, int, int, int, int]:
    try:
        t = time.localtime(mtime)[:6]
        return t if t[0] >= 1980 else (1980, 1, 1, 0, 0, 0)
    except (OverflowError, OSError, ValueError):
        return (1980, 1, 1, 0, 0, 0)


                                                                              
         
                                                                              
class _Writer:
    def __init__(self, zf: zipfile.ZipFile):
        self.zf = zf
        self.files: List[Dict[str, Any]] = []
        self.total = 0

    def add_bytes(self, arc: str, data: bytes, mtime: Optional[float] = None) -> None:
        zi = zipfile.ZipInfo(arc, _date_time(mtime if mtime is not None else time.time()))
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.external_attr = 0o644 << 16
        self.zf.writestr(zi, data)
        self.files.append({"path": arc, "sha256": hashlib.sha256(data).hexdigest(),
                           "size": len(data), "mtime": mtime if mtime is not None else time.time()})
        self.total += len(data)

    def add_file(self, arc: str, src: str, max_bytes: int) -> Optional[str]:

        try:
            st = os.stat(src)
            if not os.path.isfile(src):
                return "không phải tệp"
            if st.st_size > max_bytes:
                return f"quá lớn ({st.st_size:,} byte)"
            h = hashlib.sha256()
            size = 0
            zi = zipfile.ZipInfo(arc, _date_time(st.st_mtime))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            with open(src, "rb") as fin:
                chunk = fin.read(_CHUNK)
                                                               
                with self.zf.open(zi, "w") as fout:
                    while chunk:
                        size += len(chunk)
                        if size > max_bytes:
                            raise OSError("tệp phình to khi đang đọc")
                        h.update(chunk)
                        fout.write(chunk)
                        chunk = fin.read(_CHUNK)
        except PermissionError:
            return "đang bị khoá / không có quyền đọc"
        except FileNotFoundError:
            return "không tồn tại"
        except OSError as e:
            return f"lỗi đọc: {e}"
        self.files.append({"path": arc, "sha256": h.hexdigest(), "size": size,
                           "mtime": st.st_mtime})
        self.total += size
        return None


def _ensure_ext(path: str) -> str:
    return path if path.lower().endswith(PACKAGE_EXT) else path + PACKAGE_EXT


def _build_portable(session: JudgeSession, include_sources: bool, include_results: bool,
                    writer: _Writer, warnings: List[str], skipped: List[str],
                    out_norm: str) -> Dict[str, Any]:

    d = session.to_dict()
    pathmap: Dict[str, str] = {}                                                 
    written: Dict[str, bool] = {}                                
    used_arcs: set = set()

    def try_add(src: str, arc: str, limit: int, what: str) -> bool:
        reason = writer.add_file(arc, src, limit)
        if reason:
            msg = f"Bỏ qua {what} '{os.path.basename(src)}': {reason}"
            warnings.append(msg)
            skipped.append(src)
            return False
        return True

                     
    used_codes: set = set()
    for p, pd in zip(session.problems, d["problems"]):
        pcode = _unique(used_codes, safe_component(p.code, "BAI"))
        pd["pkg_code"] = pcode
        used_t: set = set()
        for tc, td in zip(p.tests, pd["tests"]):
            tdir = _unique(used_t, safe_component(tc.name, "test"))
            td["pkg_dir"] = tdir
            base = f"tests/{pcode}/{tdir}/{pcode}"
            writer.add_bytes(base + ".INP", (tc.input_data or "").encode("utf-8"))
            writer.add_bytes(base + ".OUT", (tc.expected_data or "").encode("utf-8"))
                                                                                            
        if pd.get("source_kind") == "existing":
            pd["source_kind"] = "uploaded"
        pd["source_ref"] = ""

                                             
        used_ck: set = set()
        holders = [("problem", pd["checker"], p.checker)]
        for tc, td in zip(p.tests, pd["tests"]):
            if td.get("checker"):
                holders.append((td["pkg_dir"], td["checker"], tc.checker))
        for tag, cd, _cobj in holders:
            cp = cd.get("custom_path") or ""
            if not cp:
                continue
            key = _norm(cp)
            if key not in pathmap:
                arc = f"checkers/{pcode}/{safe_component(tag)}/" + _unique(
                    used_ck, safe_component(os.path.basename(cp), "checker"))
                if os.path.isfile(cp) and try_add(cp, arc, MAX_CHECKER_BYTES, "tệp checker"):
                    pathmap[key] = arc
                else:
                    pathmap[key] = ""
                    if not cd.get("custom_source"):
                        warnings.append(f"Bài {p.code}: không đóng gói được tệp checker "
                                        f"'{os.path.basename(cp)}' và không có mã nguồn checker.")
            cd["custom_path"] = pathmap[key]

                              
    d["config"]["submission_root"] = "sources" if include_sources else ""

                       
    used_dirs: set = set()
    student_arc: Dict[str, str] = {}
    for s, sd in zip(session.students, d["students"]):
        sdir = _unique(used_dirs, safe_component(s.name, "student"))
        student_arc[s.name] = sdir
        sd["folder"] = f"sources/{sdir}" if include_sources else ""
        used_f: set = set()
        for coll, key in ((s.files, "files"), (s.outputs, "outputs")):
            for sf, fd in zip(coll, sd[key]):
                src = sf.path or ""
                nk = _norm(src) if src else ""
                if not src:
                    fd["path"] = ""
                    continue
                if nk in pathmap:
                    fd["path"] = pathmap[nk] if pathmap[nk] else _portable_marker(src)
                    continue
                if include_sources:
                    if out_norm == nk:
                        warnings.append(f"Bỏ qua '{os.path.basename(src)}': trùng với tệp gói đang ghi.")
                        pathmap[nk] = ""
                    else:
                        arc = f"sources/{sdir}/" + _unique(used_f, safe_component(
                            os.path.basename(src), "file"))
                        pathmap[nk] = arc if try_add(src, arc, MAX_SOURCE_BYTES,
                                                     f"bài nộp của {s.name}: ") else ""
                else:
                    pathmap[nk] = ""
                fd["path"] = pathmap[nk] if pathmap[nk] else _portable_marker(src)

                       
    if include_results:
        lost = 0
        for lst in d["history"].values():
            for rd in lst:
                sp = rd.get("source_path") or ""
                if not sp:
                    continue
                arc = pathmap.get(_norm(sp), None)
                if arc:
                    rd["source_path"] = arc
                else:
                    rd["source_path"] = _portable_marker(sp)
                    lost += 1
                rd["compile_config"] = _scrub(rd.get("compile_config", {}))
        if lost and include_sources:
            warnings.append(f"{lost} kết quả chấm cũ tham chiếu bản nộp không còn là bài hiện tại; "
                            "chỉ giữ tên tệp.")
    else:
        d["history"] = {}

                                  
    d["submit_history"] = _scrub(d.get("submit_history", []))
    d["change_log"] = _scrub(d.get("change_log", []))
    d["problem_defaults"] = _scrub(d.get("problem_defaults", {}))
    d["status"] = JudgeStatus.IDLE.value
    return d


def save_exam(session: JudgeSession, out_path: str, include_sources: bool = True,
              include_results: bool = True, overwrite: bool = False,
              app_version: str = "") -> SaveReport:

    if not out_path:
        raise ExamPackageError("Chưa chọn nơi lưu gói kỳ thi.")
    out_path = _ensure_ext(os.path.abspath(out_path))
    if os.path.isdir(out_path):
        raise ExamPackageError(f"'{out_path}' là một thư mục, không phải tệp gói.")
    if os.path.exists(out_path) and not overwrite:
        raise PackageExists(f"Tệp đã tồn tại: {out_path}. Hãy chọn tên khác hoặc cho phép ghi đè.")
    out_dir = os.path.dirname(out_path)
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        raise ExamPackageError(f"Không tạo được thư mục đích '{out_dir}': {e}")

    report = SaveReport(path=out_path, include_sources=include_sources,
                        include_results=include_results)
    tmp = os.path.join(out_dir, f".{os.path.basename(out_path)}.{secrets.token_hex(4)}.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            w = _Writer(zf)
            sd = _build_portable(session, include_sources, include_results, w,
                                 report.warnings, report.skipped, _norm(out_path))
            sbytes = json.dumps(sd, ensure_ascii=False, indent=1).encode("utf-8")
            w.add_bytes(SESSION_NAME, sbytes)
            manifest = {
                "format": FORMAT_NAME, "version": FORMAT_VERSION,
                "min_reader_version": MIN_READER_VERSION,
                "created_at": time.time(),
                "created_at_text": time.strftime("%Y-%m-%d %H:%M:%S"),
                "app_version": app_version or "",
                "session_name": session.name,
                "options": {"include_sources": bool(include_sources),
                            "include_results": bool(include_results)},
                "stats": {"problems": len(session.problems), "students": len(session.students)},
                "files": w.files,
            }
            mbytes = json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8")
            zi = zipfile.ZipInfo(MANIFEST_NAME, _date_time(time.time()))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, mbytes)
            report.files = len(w.files) + 1
            report.bytes = w.total + len(mbytes)
        try:
            with open(tmp, "rb") as f:
                os.fsync(f.fileno())
        except OSError:
            pass
        _publish(tmp, out_path, overwrite)
        tmp = ""
    except ExamPackageError:
        raise
    except OSError as e:
        raise ExamPackageError(f"Không ghi được gói kỳ thi: {e}")
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    try:
        report.bytes = os.path.getsize(out_path)
    except OSError:
        pass
    return report


def _publish(tmp: str, dest: str, overwrite: bool) -> None:
    if not overwrite:
                                                                                
        try:
            os.link(tmp, dest)
            os.remove(tmp)
            return
        except FileExistsError:
            raise PackageExists(f"Tệp đã tồn tại: {dest}.")
        except (OSError, NotImplementedError, AttributeError):
            if os.path.exists(dest):
                raise PackageExists(f"Tệp đã tồn tại: {dest}.")
    last: Optional[Exception] = None
    for _ in range(8):                                                     
        try:
            os.replace(tmp, dest)
            return
        except PermissionError as e:
            last = e
            time.sleep(0.25)
    raise ExamPackageError(
        f"Không thể ghi đè '{dest}': tệp đang được chương trình khác mở hoặc không có quyền ghi ({last}).")


                                                                              
         
                                                                              
def make_extract_dir(base: str) -> str:

    os.makedirs(base, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    for _ in range(100):
        d = os.path.join(base, f"exam_{stamp}_{secrets.token_hex(3)}")
        try:
            os.mkdir(d)
            return d
        except FileExistsError:
            continue
    raise ExamPackageError(f"Không tạo được thư mục giải nén trong '{base}'.")


def _migrate(manifest: Dict[str, Any], session_dict: Dict[str, Any]
             ) -> Tuple[Dict[str, Any], Dict[str, Any]]:

    v = int(manifest.get("version", 1))
    while v < FORMAT_VERSION:
        fn = _MIGRATIONS.get(v)
        if fn is None:
            raise ExamPackageError(f"Không có bộ chuyển đổi gói kỳ thi từ định dạng v{v} lên v{v + 1}.")
        res = fn(manifest, session_dict)
        if res is not None:
            manifest, session_dict = res
        v += 1
        manifest["version"] = v
    return manifest, session_dict


                                                                                                 
_MIGRATIONS: Dict[int, Callable[[Dict[str, Any], Dict[str, Any]], Any]] = {}


def _read_limited(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    out = bytearray()
    with zf.open(info) as f:
        while True:
            chunk = f.read(_CHUNK)
            if not chunk:
                break
            out += chunk
            if len(out) > limit:
                raise ExamPackageError(f"Mục '{info.filename}' lớn bất thường.")
    return bytes(out)


_ZIP_READ_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError,
                    RuntimeError, ValueError)


def _inspect(path: str, extract_dir: Optional[str], load_session: bool,
             new_session_id: bool = False) -> OpenReport:
    rep = OpenReport(path=path)
    if not path or not os.path.isfile(path):
        rep.errors.append(f"Không tìm thấy tệp gói kỳ thi: {path}")
        return rep
    if extract_dir is not None:
        if os.path.exists(extract_dir):
            if not os.path.isdir(extract_dir):
                rep.errors.append(f"Đích giải nén '{extract_dir}' không phải thư mục.")
                return rep
            try:
                if os.listdir(extract_dir):
                    rep.errors.append("Thư mục giải nén không rỗng; để tránh ghi đè dữ liệu cũ, "
                                      "hãy dùng thư mục mới (make_extract_dir).")
                    return rep
            except OSError as e:
                rep.errors.append(f"Không đọc được thư mục giải nén: {e}")
                return rep
        if _within(extract_dir, path):
            rep.errors.append("Không thể giải nén gói vào thư mục chứa chính nó.")
            return rep
        rep.extract_dir = extract_dir

    try:
        zf = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, OSError) as e:
        rep.errors.append(f"Tệp không phải gói kỳ thi hợp lệ hoặc đã hỏng ({e}).")
        return rep

    with zf:
        try:
            _inspect_zip(zf, rep, extract_dir, load_session, new_session_id)
        except ExamPackageError as e:
            rep.errors.append(str(e))
        except _ZIP_READ_ERRORS as e:
            rep.errors.append(f"Gói kỳ thi bị hỏng: {e}")
    if rep.errors:
        rep.session = None
        rep.integrity_ok = False
    return rep


def _inspect_zip(zf: zipfile.ZipFile, rep: OpenReport, extract_dir: Optional[str],
                 load_session: bool, new_session_id: bool) -> None:
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise ExamPackageError(f"Gói có quá nhiều mục ({len(infos)}).")
    total = 0
    names: Dict[str, zipfile.ZipInfo] = {}
    for zi in infos:
        norm = _safe_member(zi.filename)
        if norm is None:
            raise ExamPackageError(
                f"Gói bị từ chối vì chứa đường dẫn không an toàn: {zi.filename!r} (nghi ngờ zip-slip).")
        if zi.filename.endswith("/"):
            continue
        key = norm.lower()
        if key in names:
            raise ExamPackageError(f"Gói chứa mục trùng tên: {zi.filename!r}.")
        names[key] = zi
        if zi.file_size > MAX_ENTRY_BYTES:
            raise ExamPackageError(f"Mục '{zi.filename}' quá lớn ({zi.file_size:,} byte).")
        if (zi.file_size > RATIO_MIN_SIZE
                and zi.file_size > MAX_RATIO * max(1, zi.compress_size)):
            raise ExamPackageError(f"Mục '{zi.filename}' có tỉ lệ nén bất thường (nghi ngờ zip bomb).")
        total += zi.file_size
    if total > MAX_TOTAL_BYTES:
        raise ExamPackageError("Tổng dung lượng giải nén của gói vượt giới hạn cho phép.")

                        
    mi = names.get(MANIFEST_NAME)
    if mi is None:
        raise ExamPackageError("Thiếu manifest.json: đây không phải gói kỳ thi Testora.")
    try:
        manifest = json.loads(_read_limited(zf, mi, MAX_MANIFEST_BYTES).decode("utf-8"))
    except _ZIP_READ_ERRORS + (UnicodeDecodeError,) as e:
        if isinstance(e, ExamPackageError):
            raise
        raise ExamPackageError(f"manifest.json bị hỏng: {e}")
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT_NAME:
        raise ExamPackageError("Tệp này không phải gói kỳ thi Testora (sai định dạng).")
    ver = manifest.get("version")
    if not isinstance(ver, int) or isinstance(ver, bool) or ver < 1:
        raise ExamPackageError("manifest.json có số phiên bản không hợp lệ.")
    rep.manifest = manifest
    rep.version = ver
    minr = manifest.get("min_reader_version", ver)
    if ver > FORMAT_VERSION or (isinstance(minr, int) and minr > FORMAT_VERSION):
        raise ExamPackageError(
            f"Gói kỳ thi này được tạo bởi phiên bản Testora mới hơn (định dạng v{ver}"
            f"{', tạo bởi ' + str(manifest.get('app_version')) if manifest.get('app_version') else ''}"
            f"; bản hiện tại chỉ đọc được đến v{FORMAT_VERSION}). Vui lòng cập nhật Testora.")

    opts = manifest.get("options") or {}
    has_sources = bool(opts.get("include_sources", False))

    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise ExamPackageError("manifest.json thiếu danh sách tệp.")
    listed: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        p = e.get("path") if isinstance(e, dict) else None
        norm = _safe_member(p) if isinstance(p, str) else None
        if norm is None:
            raise ExamPackageError(f"manifest.json chứa đường dẫn không an toàn: {p!r}.")
        listed[norm] = e

    for key, zi in names.items():
        if key != MANIFEST_NAME and zi.filename not in listed:
            rep.extra_files.append(zi.filename)
            rep.warnings.append(f"Gói chứa tệp không có trong manifest (bị bỏ qua): {zi.filename}")

                                            
    tests_data: Dict[str, bytes] = {}
    session_bytes: Optional[bytes] = None
    corrupt: set = set()
    for path, e in listed.items():
        zi = names.get(path.lower())
        if zi is None or zi.filename != path:
            rep.missing_files.append(path)
            rep.warnings.append(f"Thiếu tệp liệt kê trong manifest: {path}")
            continue
        rep.files_checked += 1
        want_keep = path == SESSION_NAME or (load_session and path.startswith("tests/"))
        extract_it = (extract_dir is not None and load_session
                      and (path.startswith("sources/") or path.startswith("checkers/")))
        try:
            h = hashlib.sha256()
            size = 0
            buf = bytearray() if want_keep else None
            dest = None
            fout = None
            if extract_it:
                dest = os.path.join(extract_dir, *path.split("/"))
                if not _within(extract_dir, dest):
                    raise ExamPackageError(f"Đường dẫn giải nén vượt ra ngoài thư mục đích: {path}")
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                fout = open(dest, "wb")
            try:
                with zf.open(zi) as fin:
                    while True:
                        chunk = fin.read(_CHUNK)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > MAX_ENTRY_BYTES:
                            raise ExamPackageError(f"Mục '{path}' lớn bất thường.")
                        h.update(chunk)
                        if buf is not None:
                            buf += chunk
                        if fout:
                            fout.write(chunk)
            finally:
                if fout:
                    fout.close()
            bad = (h.hexdigest() != e.get("sha256")
                   or (isinstance(e.get("size"), int) and size != e.get("size")))
            if bad:
                rep.corrupt_files.append(path)
                corrupt.add(path)
                rep.warnings.append(f"Tệp bị hỏng (sai mã băm sha256): {path}")
                if dest and os.path.exists(dest):
                    os.remove(dest)
            else:
                if dest:
                    mt = e.get("mtime")
                    if isinstance(mt, (int, float)):
                        try:
                            os.utime(dest, (mt, mt))
                        except (OSError, OverflowError, ValueError):
                            pass
                if path == SESSION_NAME:
                    session_bytes = bytes(buf)
                elif buf is not None:
                    tests_data[path] = bytes(buf)
        except ExamPackageError:
            raise
        except _ZIP_READ_ERRORS as ex:
            rep.corrupt_files.append(path)
            corrupt.add(path)
            rep.warnings.append(f"Tệp bị hỏng (không giải nén được): {path} ({ex})")
            if extract_it and dest and os.path.exists(dest):
                try:
                    os.remove(dest)
                except OSError:
                    pass
            if path.startswith("tests/") and buf is not None and False:
                pass

    rep.integrity_ok = not rep.corrupt_files and not rep.missing_files

    if not load_session:
        return
    if SESSION_NAME in corrupt or session_bytes is None:
        raise ExamPackageError("Không đọc được session.json (thiếu hoặc bị hỏng); không thể khôi phục kỳ thi.")
    try:
        sdict = json.loads(session_bytes.decode("utf-8"))
        if not isinstance(sdict, dict):
            raise ValueError("không phải đối tượng JSON")
    except (ValueError, UnicodeDecodeError) as ex:
        raise ExamPackageError(f"session.json không hợp lệ: {ex}")

    old_v = ver
    manifest, sdict = _migrate(manifest, sdict)
    if manifest.get("version") != old_v:
        rep.warnings.append(f"Gói được nâng cấp từ định dạng v{old_v} lên v{manifest['version']}.")
        rep.version = manifest["version"]
        rep.manifest = manifest
    _rebuild_session(rep, sdict, tests_data, corrupt, extract_dir, has_sources, new_session_id)


def _rebuild_session(rep: OpenReport, sdict: Dict[str, Any], tests_data: Dict[str, bytes],
                     corrupt: set, extract_dir: Optional[str], has_sources: bool,
                     new_session_id: bool) -> None:
    def resolve(p: Any) -> str:

        if not isinstance(p, str) or not p:
            return ""
        if p.startswith(PORTABLE_PREFIX):
            return p
        norm = _safe_member(p)
        if (norm is not None and extract_dir is not None
                and (norm.startswith("sources/") or norm.startswith("checkers/"))):
            return os.path.join(extract_dir, *norm.split("/"))
        rep.warnings.append(f"Đường dẫn không di động trong gói đã bị vô hiệu hoá: {p[:80]}")
        return _portable_marker(p)

    def exists_or_warn(path: str) -> bool:
        return bool(path) and not path.startswith(PORTABLE_PREFIX) and os.path.isfile(path)

    cfg = sdict.get("config") or {}
    cfg["submission_root"] = (os.path.join(extract_dir, "sources")
                              if (has_sources and extract_dir) else "")
    sdict["config"] = cfg

    for sd in sdict.get("students", []):
        sd["folder"] = resolve(sd.get("folder", "")) if has_sources else ""
        for key in ("files", "outputs"):
            for fd in sd.get(key, []):
                fd["path"] = resolve(fd.get("path", ""))
    for lst in (sdict.get("history") or {}).values():
        for rd in lst:
            rd["source_path"] = resolve(rd.get("source_path", ""))

    raw_problems = sdict.get("problems", [])
    for pd in raw_problems:
        ck = pd.get("checker") or {}
        ck["custom_path"] = resolve(ck.get("custom_path", ""))
        for td in pd.get("tests", []):
            if td.get("checker"):
                td["checker"]["custom_path"] = resolve(td["checker"].get("custom_path", ""))

    try:
        sess = JudgeSession.from_dict(sdict)
    except (KeyError, TypeError, ValueError, AttributeError) as ex:
        raise ExamPackageError(f"Cấu trúc session.json không hợp lệ: {ex}")

                      
    for p, pd in zip(sess.problems, raw_problems):
        pcode = pd.get("pkg_code") or safe_component(p.code, "BAI")
        for tc, td in zip(p.tests, pd.get("tests", [])):
            tdir = td.get("pkg_dir") or safe_component(tc.name, "test")
            base = f"tests/{pcode}/{tdir}/{pcode}"
            inp, out = tests_data.get(base + ".INP"), tests_data.get(base + ".OUT")
            if inp is None or out is None or base + ".INP" in corrupt or base + ".OUT" in corrupt:
                tc.available = False
                bad = "bị hỏng" if (base + ".INP" in corrupt or base + ".OUT" in corrupt) else "thiếu"
                rep.warnings.append(f"Bài {p.code}, test {tc.name}: dữ liệu test {bad}; "
                                    "test bị đánh dấu không khả dụng.")
            tc.input_data = (inp or b"").decode("utf-8", errors="replace")
            tc.expected_data = (out or b"").decode("utf-8", errors="replace")
        p.source_kind = "uploaded" if p.source_kind == "existing" else p.source_kind

                             
    for s in sess.students:
        if not has_sources:
            s.available = False
            continue
        if s.folder and extract_dir and not s.folder.startswith(PORTABLE_PREFIX):
            try:
                os.makedirs(s.folder, exist_ok=True)
            except OSError:
                pass
        miss = [os.path.basename(f.path) for f in s.files if not exists_or_warn(f.path)]
        if miss:
            msg = "Thiếu tệp nộp trong gói: " + ", ".join(miss)
            if msg not in s.warnings:
                s.warnings.append(msg)
            if len(miss) == len(s.files) and s.files:
                s.available = False
    if sess.status in (JudgeStatus.RUNNING, JudgeStatus.SCANNING, JudgeStatus.VALIDATING,
                       JudgeStatus.PAUSED, JudgeStatus.STOPPING):
        sess.status = JudgeStatus.IDLE
    if new_session_id:
        from .models import new_id
        sess.session_id = new_id()
    rep.session = sess


def open_exam(path: str, extract_dir: str, new_session_id: bool = False) -> OpenReport:



    if not extract_dir:
        r = OpenReport(path=path)
        r.errors.append("Chưa chỉ định thư mục giải nén.")
        return r
    rep = _inspect(path, os.path.abspath(extract_dir), True, new_session_id)
    return rep


def verify_package(path: str) -> OpenReport:

    return _inspect(path, None, False)


                                                                              
               
                                                                              
BACKUP_PREFIX = "backup_"


def backup_session(session: JudgeSession, backup_dir: str, label: str = "") -> str:

    os.makedirs(backup_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    tag = safe_component(label, "", 40) if label else ""
    base = f"{BACKUP_PREFIX}{safe_component(session.name, 'phien', 40)}_{stamp}"
    if tag:
        base += f"_{tag}"
    for i in range(1, 1000):
        out = os.path.join(backup_dir, base + ("" if i == 1 else f"-{i}") + PACKAGE_EXT)
        try:
            save_exam(session, out, include_sources=False, include_results=True, overwrite=False)
            return out
        except PackageExists:
            continue
    raise ExamPackageError("Không tạo được tên tệp sao lưu duy nhất.")


def prune_backups(backup_dir: str, keep: int = 10) -> List[str]:

    removed: List[str] = []
    try:
        names = [n for n in os.listdir(backup_dir)
                 if n.startswith(BACKUP_PREFIX) and n.lower().endswith(PACKAGE_EXT)]
    except OSError:
        return removed
    items = []
    for n in names:
        fp = os.path.join(backup_dir, n)
        try:
            items.append((os.path.getmtime(fp), n, fp))
        except OSError:
            continue
    items.sort(reverse=True)
    for _mt, _n, fp in items[max(0, keep):]:
        try:
            os.remove(fp)
            removed.append(fp)
        except OSError:
            pass                                            
    return removed
