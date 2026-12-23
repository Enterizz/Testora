
from __future__ import annotations
import os
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import List, Optional

from .compile_config import (CompileConfig, validate_config, resolve_compiler, build_compile_argv,
                             _compiler_env, _hidden_kwargs)
from .judge import python_command

COMPILE_TIMEOUT_S = 60
MAX_MSG = 4000


@dataclass
class CompileOutcome:
    ok: bool
    exe: str = ""
    error: str = ""                                                         
    config_error: bool = False                                                                   
    command: List[str] = field(default_factory=list)
    compiler: str = ""
    warnings: str = ""                                                              

    def command_text(self) -> str:
        return subprocess.list2cmdline(self.command) if self.command else ""


def _looks_like_config_error(stderr: str) -> bool:
    low = stderr.lower()
    return any(m in low for m in (
        "unrecognized command-line option", "unrecognized command line option", "unknown argument:",
        "invalid value", "invalid standard", "invalid argument '", "cannot find -lasan",
        "cannot find -lubsan", "unsupported option"))


def compile_source(code: str, cfg: CompileConfig, extra_flags: Optional[List[str]] = None,
                   check_cfg: bool = True) -> CompileOutcome:

    if check_cfg:
        rep = validate_config(cfg, probe=True)
        if not rep.ok:
            return CompileOutcome(False, error="[Cấu hình biên dịch] " + "; ".join(rep.errors),
                                  config_error=True)
    info, err = resolve_compiler(cfg)
    if info is None:
        return CompileOutcome(False, error=f"[Cấu hình biên dịch] {err}", config_error=True)

    tmp_dir = tempfile.gettempdir()
    tag = uuid.uuid4().hex[:8]
    if cfg.language == "python":
        src = os.path.join(tmp_dir, f"hsg_src_{tag}.py")
        try:
            with open(src, "w", encoding="utf-8") as f:
                f.write(code)
        except OSError as e:
            return CompileOutcome(False, error=f"Không ghi được file nguồn: {e}")
        if cfg.python_check_syntax:
            try:
                compile(code, src, "exec")
            except (SyntaxError, ValueError, TypeError) as e:
                try:
                    os.unlink(src)
                except OSError:
                    pass
                return CompileOutcome(False, error=str(e)[:MAX_MSG],
                                      compiler=info.version)
        return CompileOutcome(True, exe=src, compiler=info.version, command=python_command(src))

    ext = ".cpp" if cfg.language == "cpp" else ".c"
    src = os.path.join(tmp_dir, f"hsg_src_{tag}{ext}")
    exe = os.path.join(tmp_dir, f"hsg_exe_{tag}" + (".exe" if os.name == "nt" else ""))
    try:
        with open(src, "w", encoding="utf-8") as f:
            f.write(code)
    except OSError as e:
        return CompileOutcome(False, error=f"Không ghi được file nguồn: {e}")

    def _run(c: CompileConfig):
        argv = build_compile_argv(c, info.path, src, exe, extra_flags)
        try:
            p = subprocess.run(argv, capture_output=True, text=True, timeout=COMPILE_TIMEOUT_S,
                               encoding="utf-8", errors="replace", env=_compiler_env(), **_hidden_kwargs())
            return argv, p.returncode, p.stderr or ""
        except subprocess.TimeoutExpired:
            return argv, -1, f"Biên dịch quá thời gian (>{COMPILE_TIMEOUT_S}s)"
        except FileNotFoundError:
            return argv, -1, f"Không tìm thấy compiler: {info.path}"
        except Exception as e:                    
            return argv, -1, str(e)

    argv, rc, stderr = _run(cfg)
    if rc != 0 and cfg.static_link and not cfg.sanitizers and (
            "cannot find -l" in stderr or "-static" in stderr.lower() or "does not support" in stderr.lower()):
        c2 = cfg.copy()
        c2.static_link = False
        argv, rc, stderr = _run(c2)
    try:
        os.unlink(src)
    except OSError:
        pass
    if rc == 0:
        return CompileOutcome(True, exe=exe, command=argv, compiler=info.version, warnings=stderr[:MAX_MSG])
    try:
        os.unlink(exe)
    except OSError:
        pass
    config_err = _looks_like_config_error(stderr)
    msg = stderr[:MAX_MSG] or "Lỗi biên dịch không xác định"
    if config_err:
        msg = "[Cấu hình biên dịch] " + msg
    return CompileOutcome(False, error=msg, config_error=config_err, command=argv, compiler=info.version)
