











from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field, asdict, fields
from typing import Dict, List, Optional, Tuple

                                                                              
                             
                                                                              
LANGUAGES = [("cpp", "C++"), ("c", "C"), ("python", "Python")]
CPP_STDS = ["c++11", "c++14", "c++17", "c++20", "c++23"]
C_STDS = ["c11", "c17", "c2x"]
OPT_LEVELS = ["-O0", "-O1", "-O2", "-O3", "-Os", "-Og"]
COMMON_WARNINGS = ["-Wall", "-Wextra", "-Wshadow", "-Wconversion", "-Wpedantic",
                   "-Wfloat-equal", "-Wformat=2", "-Wcast-qual", "-Werror"]
SANITIZERS = [("address", "AddressSanitizer (ASan)"), ("undefined", "UndefinedBehaviorSanitizer (UBSan)")]
APPLY_TO = [("all", "Lời giải mẫu và bài học sinh"), ("students", "Chỉ bài của học sinh"),
            ("solution", "Chỉ lời giải mẫu (sinh test)")]
PROFILES = [("official", "Chấm chính thức"), ("debug", "Kiểm tra lỗi (phát triển)")]

MAX_FLAGS = 40
MAX_FLAG_LEN = 120

_FLAG_DENY_PREFIX = (
    "-o", "-c", "-S", "-E", "-x", "-M", "-save-temps", "-dump", "-print", "-wrapper",
    "-B", "-specs", "-I", "-L", "-l", "-include", "-isystem", "-iquote", "-idirafter",
    "-imacros", "-iprefix", "-iwithprefix", "-Xlinker", "-Xassembler", "-Xpreprocessor",
    "-Wl,", "-Wa,", "-Wp,", "-fplugin", "-fdump", "-fprofile", "-fsave", "-ftime-report",
    "-fuse-ld", "-fuse-linker", "-std=", "-O", "-fsanitize", "-fno-sanitize",
    "-fopenmp-", "-fcrash", "-fdiagnostics-", "--", "-pipe", "-v", "-###", "-time",
    "-nostdlib", "-nostartfiles", "-nodefaultlibs",
)
_FLAG_ALLOW = [
    re.compile(r"^-W[A-Za-z0-9_+\-=,]*$"),                    
    re.compile(r"^-w$"),
    re.compile(r"^-pedantic(-errors)?$"),
    re.compile(r"^-f[a-z0-9][a-z0-9_+\-]*(=[A-Za-z0-9_+\-.,]+)?$"),                           
    re.compile(r"^-m[a-z0-9][a-z0-9_+\-]*(=[A-Za-z0-9_+\-.,]+)?$"),                              
    re.compile(r"^-D[A-Za-z_][A-Za-z0-9_]*(=[A-Za-z0-9_+\-.]*)?$"),                   
    re.compile(r"^-U[A-Za-z_][A-Za-z0-9_]*$"),
    re.compile(r"^-g[0-9]?$"),
    re.compile(r"^-pthread$"),
    re.compile(r"^-static(-libgcc|-libstdc\+\+)?$"),
]
_FLAG_FORBID_SUBSTR = ("plugin", "dump", "profile-", "save-", "use-ld", "sanitize")


def validate_flag(flag: str) -> Optional[str]:

    if not isinstance(flag, str) or not flag.strip():
        return "Flag rỗng"
    if flag != flag.strip() or re.search(r"\s", flag):
        return f"Flag '{flag}' không được chứa khoảng trắng (mỗi flag một ô)"
    if len(flag) > MAX_FLAG_LEN:
        return f"Flag quá dài: {flag[:30]}..."
    if not flag.startswith("-"):
        return f"Flag '{flag}' phải bắt đầu bằng '-'"
    if re.search(r"[;&|`$<>(){}\\\"'*?!#~\n\r\x00]", flag):
        return f"Flag '{flag}' chứa ký tự không được phép"
                                                                                  
    if flag.startswith("-D") or flag.startswith("-U"):
        pass
    else:
        for pref in _FLAG_DENY_PREFIX:
            if flag.startswith(pref):
                if pref in ("-O", "-std=", "-fsanitize", "-fno-sanitize"):
                    return f"'{flag}': hãy dùng ô chọn riêng cho mục này"
                return f"Flag '{flag}' không được phép (có thể đọc/ghi file hoặc chạy chương trình khác)"
        low = flag.lower()
        for sub in _FLAG_FORBID_SUBSTR:
            if sub in low:
                return f"Flag '{flag}' không được phép"
    for rx in _FLAG_ALLOW:
        if rx.match(flag):
            return None
    return f"Flag '{flag}' không nằm trong danh sách cho phép"


                                                                              
                  
                                                                              
@dataclass
class CompileConfig:
    language: str = "cpp"                             
    compiler: str = "auto"                                                                 
    std: str = "c++17"
    opt: str = "-O2"
    warnings: List[str] = field(default_factory=list)
    sanitizers: List[str] = field(default_factory=list)                           
    extra_flags: List[str] = field(default_factory=list)
    static_link: bool = True
    profile: str = "official"                         
    apply_to: str = "all"                                      
    python_check_syntax: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: Optional[dict]) -> "CompileConfig":
        names = {f.name for f in fields(CompileConfig)}
        raw = {k: v for k, v in (d or {}).items() if k in names}
        cfg = CompileConfig(**raw)
        for key in ("warnings", "sanitizers", "extra_flags"):
            v = getattr(cfg, key)
            setattr(cfg, key, [str(x) for x in v] if isinstance(v, (list, tuple)) else [])
        return cfg

    def copy(self) -> "CompileConfig":
        return CompileConfig.from_dict(self.to_dict())

    def signature(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    def applies_to(self, role: str) -> bool:

        return self.apply_to in ("all", role)


def default_config() -> CompileConfig:


    return CompileConfig()


def debug_config() -> CompileConfig:

    c = CompileConfig(opt="-O1", warnings=["-Wall", "-Wextra", "-Wshadow"],
                      sanitizers=["address", "undefined"], static_link=False, profile="debug")
    return c


                                                                              
                    
                                                                              
@dataclass
class CompilerInfo:
    id: str                                                       
    language: str
    path: str
    version: str
    full_version: str = ""

    def label(self) -> str:
        return f"{self.version}  ({self.path})"


_probe_lock = threading.Lock()
_info_cache: Dict[str, Optional[CompilerInfo]] = {}
_support_cache: Dict[Tuple[str, str], bool] = {}


def _hidden_kwargs() -> dict:
    try:
        from .judge import hidden_process_kwargs
        return hidden_process_kwargs()
    except Exception:
        return {}


def _compiler_env() -> dict:
    env = os.environ.copy()
    try:
        from . import paths as _paths
        if os.path.isdir(_paths.COMPILER_BIN_DIR):
            env["PATH"] = _paths.COMPILER_BIN_DIR + os.pathsep + env.get("PATH", "")
    except Exception:
        pass
    return env


def _find_exe(names: List[str]) -> Optional[str]:
    try:
        from . import paths as _paths
        if os.path.isdir(_paths.COMPILER_BIN_DIR):
            for n in names:
                for ext in ("", ".exe"):
                    p = os.path.join(_paths.COMPILER_BIN_DIR, n + ext)
                    if os.path.isfile(p):
                        return p
    except Exception:
        pass
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


_NAMES = {
    "g++": ["g++", "g++-14", "g++-13", "g++-12", "g++-11", "g++-10"],
    "clang++": ["clang++", "clang++-18", "clang++-17", "clang++-16", "clang++-15", "clang++-14"],
    "gcc": ["gcc", "gcc-14", "gcc-13", "gcc-12", "gcc-11", "gcc-10"],
    "clang": ["clang", "clang-18", "clang-17", "clang-16", "clang-15", "clang-14"],
}
_LANG_OF = {"g++": "cpp", "clang++": "cpp", "gcc": "c", "clang": "c", "python": "python"}


def find_compiler_info(cid: str, force: bool = False) -> Optional[CompilerInfo]:

    with _probe_lock:
        if not force and cid in _info_cache:
            return _info_cache[cid]
    info: Optional[CompilerInfo] = None
    if cid == "python":
        import sys
        py = sys.executable or shutil.which("python3") or shutil.which("python")
        if py:
            ver = sys.version.splitlines()[0] if getattr(sys, "frozen", False) else ""
            if not getattr(sys, "frozen", False):
                try:
                    p = subprocess.run([py, "--version"], capture_output=True, text=True,
                                       encoding="utf-8", errors="replace", timeout=5,
                                       **_hidden_kwargs())
                    ver = (p.stdout or p.stderr).strip()
                except Exception:
                    pass
            info = CompilerInfo("python", "python", py, ver or "Python")
    elif cid in _NAMES:
        path = _find_exe(_NAMES[cid])
        if path:
            try:
                p = subprocess.run([path, "--version"], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=8,
                                   env=_compiler_env(), **_hidden_kwargs())
                full = (p.stdout or p.stderr or "").strip()
                first = full.splitlines()[0] if full else ""
                m = re.search(r"(\d+\.\d+(?:\.\d+)?)", first)
                real = "clang" if "clang" in first.lower() else "gcc"
                ver = f"{cid} {m.group(1)}" if m else first[:50]
                if real == "clang" and cid in ("g++", "gcc"):
                    ver += " (clang giả danh gcc)"
                info = CompilerInfo(cid, _LANG_OF[cid], path, ver, full)
            except Exception:
                info = None
    with _probe_lock:
        _info_cache[cid] = info
    return info


def installed_compilers(language: Optional[str] = None, force: bool = False) -> List[CompilerInfo]:
    out = []
    for cid in ("g++", "clang++", "gcc", "clang", "python"):
        if language and _LANG_OF[cid] != language:
            continue
        info = find_compiler_info(cid, force=force)
        if info:
            out.append(info)
    return out


def resolve_compiler(cfg: CompileConfig) -> Tuple[Optional[CompilerInfo], str]:

    lang = cfg.language
    if lang == "python":
        info = find_compiler_info("python")
        return (info, "") if info else (None, "Không tìm thấy Python để chạy bài.")
    candidates = {"cpp": ["g++", "clang++"], "c": ["gcc", "clang"]}.get(lang)
    if candidates is None:
        return None, f"Ngôn ngữ không được hỗ trợ: {lang}"
    if cfg.compiler != "auto":
        if cfg.compiler not in candidates:
            return None, f"Compiler '{cfg.compiler}' không dùng được cho {lang.upper()} (chọn: {', '.join(candidates)})."
        info = find_compiler_info(cfg.compiler)
        if not info:
            return None, f"Compiler '{cfg.compiler}' chưa được cài trên máy này."
        return info, ""
                                                                           
    for cid in candidates:
        info = find_compiler_info(cid)
        if info:
            return info, ""
    return None, ("Không tìm thấy trình biên dịch. Cài MinGW (Windows) hoặc g++/clang++ (Linux)."
                  if lang == "cpp" else "Không tìm thấy gcc/clang để biên dịch C.")


def std_supported(info: CompilerInfo, std: str) -> bool:

    key = (info.path, std)
    with _probe_lock:
        if key in _support_cache:
            return _support_cache[key]
    ok = _probe(info, [f"-std={std}"], info.language)
    with _probe_lock:
        _support_cache[key] = ok
    return ok


def sanitizer_supported(info: CompilerInfo, name: str) -> bool:
    key = (info.path, "san:" + name)
    with _probe_lock:
        if key in _support_cache:
            return _support_cache[key]
    ok = _probe(info, [f"-fsanitize={name}"], info.language, link=True)
    with _probe_lock:
        _support_cache[key] = ok
    return ok


def _probe(info: CompilerInfo, flags: List[str], language: str, link: bool = False) -> bool:
    src = "int main(){return 0;}\n"
    lang_x = "c++" if language == "cpp" else "c"
    tmpdir = tempfile.mkdtemp(prefix="tgx_probe_")
    try:
        out = os.path.join(tmpdir, "probe.o" if not link else "probe.bin")
        cmd = [info.path] + flags + ["-x", lang_x, "-", "-o", out] + ([] if link else ["-c"])
        p = subprocess.run(cmd, input=src, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30,
                           env=_compiler_env(), **_hidden_kwargs())
        return p.returncode == 0
    except Exception:
        return False
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def supported_stds(info: CompilerInfo) -> List[str]:
    cands = CPP_STDS if info.language == "cpp" else C_STDS
    return [s for s in cands if std_supported(info, s)]


                                                                              
                      
                                                                              
@dataclass
class ConfigReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    compiler: Optional[CompilerInfo] = None
    command: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def command_text(self) -> str:
        return subprocess.list2cmdline(self.command) if self.command else ""


def validate_config(cfg: CompileConfig, probe: bool = True) -> ConfigReport:
    rep = ConfigReport()
    if cfg.language not in ("cpp", "c", "python"):
        rep.errors.append(f"Ngôn ngữ không hợp lệ: {cfg.language}")
        return rep
    if cfg.apply_to not in ("all", "students", "solution"):
        rep.errors.append(f"Phạm vi áp dụng không hợp lệ: {cfg.apply_to}")
    if cfg.profile not in ("official", "debug"):
        rep.errors.append(f"Chế độ không hợp lệ: {cfg.profile}")
    if cfg.language == "python":
        info, err = resolve_compiler(cfg)
        rep.compiler = info
        if err:
            rep.errors.append(err)
        return rep
    stds = CPP_STDS if cfg.language == "cpp" else C_STDS
    if cfg.std not in stds:
        rep.errors.append(f"Chuẩn '{cfg.std}' không hợp lệ cho {cfg.language.upper()} (chọn: {', '.join(stds)}).")
    if cfg.opt not in OPT_LEVELS:
        rep.errors.append(f"Mức tối ưu '{cfg.opt}' không hợp lệ.")
    for w in cfg.warnings:
        if w not in COMMON_WARNINGS and validate_flag(w):
            rep.errors.append(validate_flag(w) or "")
    for s in cfg.sanitizers:
        if s not in dict(SANITIZERS):
            rep.errors.append(f"Sanitizer không hỗ trợ: {s}")
    if len(cfg.extra_flags) > MAX_FLAGS:
        rep.errors.append(f"Quá nhiều flag (tối đa {MAX_FLAGS}).")
    for fl in cfg.extra_flags:
        e = validate_flag(fl)
        if e:
            rep.errors.append(e)
    if rep.errors:
        return rep
    info, err = resolve_compiler(cfg)
    rep.compiler = info
    if err:
        rep.errors.append(err)
        return rep
    if probe and info:
        if cfg.std in stds and not std_supported(info, cfg.std):
            rep.errors.append(f"{info.version} không hỗ trợ -std={cfg.std}. "
                              f"Chuẩn dùng được: {', '.join(supported_stds(info)) or 'không xác định'}.")
        for s in cfg.sanitizers:
            if not sanitizer_supported(info, s):
                rep.errors.append(f"{info.version} chưa hỗ trợ sanitizer '{s}' trên máy này "
                                  "(thiếu thư viện libasan/libubsan hoặc hệ điều hành không hỗ trợ).")
    if "-Werror" in cfg.warnings or "-Werror" in cfg.extra_flags:
        rep.warnings.append("-Werror biến mọi cảnh báo thành lỗi biên dịch: bài đúng nhưng có cảnh báo vẫn bị CE. "
                            "Chỉ nên dùng khi kiểm tra, không nên dùng chấm chính thức.")
    if cfg.sanitizers and cfg.profile == "official":
        rep.warnings.append("Sanitizer làm chương trình chậm và tốn thêm bộ nhớ nhiều lần; "
                            "dễ gây TLE/MLE sai khi chấm chính thức. Hãy chuyển sang chế độ 'Kiểm tra lỗi'.")
    if cfg.sanitizers and cfg.static_link:
        rep.warnings.append("Sanitizer không dùng được với liên kết tĩnh; Testora sẽ tự bỏ -static.")
    if cfg.opt == "-O0":
        rep.warnings.append("-O0 không tối ưu: chương trình chậm hơn, dễ TLE hơn so với -O2 khi chấm.")
    if rep.errors:
        return rep
    if info:
        rep.command = build_compile_argv(cfg, info.path, "<source>", "<output>")
    return rep


def build_compile_argv(cfg: CompileConfig, compiler_path: str, src: str, out: str,
                       extra_flags: Optional[List[str]] = None) -> List[str]:


    argv = [compiler_path, f"-std={cfg.std}", cfg.opt]
    argv += list(cfg.warnings)
    use_san = bool(cfg.sanitizers)
    if use_san:
        argv.append("-fsanitize=" + ",".join(cfg.sanitizers))
        argv.append("-fno-omit-frame-pointer")
        if "undefined" in cfg.sanitizers:
            argv.append("-fno-sanitize-recover=undefined")
    elif cfg.static_link:
        argv += ["-static-libgcc", "-static-libstdc++", "-static"] if cfg.language == "cpp" else ["-static"]
    argv += list(cfg.extra_flags)
    argv += list(extra_flags or [])
    argv += ["-o", out, src]
    if cfg.language == "cpp" or cfg.language == "c":
        argv.append("-lm")
    return argv


                                                                              
                           
                                                                              
def _app_config_path() -> str:
    root = os.path.join(os.path.expanduser("~"), ".testgenx_judge")
    os.makedirs(root, exist_ok=True)
    return os.path.join(root, "compile_config.json")


def load_app_config() -> CompileConfig:
    try:
        with open(_app_config_path(), "r", encoding="utf-8") as f:
            return CompileConfig.from_dict(json.load(f))
    except (OSError, ValueError):
        return default_config()


def save_app_config(cfg: CompileConfig) -> None:
    tmp = _app_config_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg.to_dict(), f, ensure_ascii=False, indent=2)
    os.replace(tmp, _app_config_path())


def reset_app_config() -> CompileConfig:
    cfg = default_config()
    save_app_config(cfg)
    return cfg
