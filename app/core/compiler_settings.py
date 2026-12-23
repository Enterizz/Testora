
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Tuple

SETTINGS_DIR = os.path.join(os.path.expanduser("~"), ".testgenx_judge")
SETTINGS_PATH = os.path.join(SETTINGS_DIR, "compiler.json")
SCHEMA_VERSION = 2
STANDARDS = ("c++11", "c++14", "c++17", "c++20", "c++23")
OPTIMIZATIONS = ("O0", "O1", "O2", "O3", "Os")


def _hidden_kwargs() -> dict:
    try:
        from .judge import hidden_process_kwargs
        return hidden_process_kwargs()
    except Exception:
        return {}


@dataclass
class CompilerSettings:
    path: str = ""
    standard: str = "c++17"
    optimization: str = "O2"
    extra_flags: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str = "C++ mặc định"
    language: str = "cpp"
    compiler_type: str = ""
    version: str = ""
    verification_status: str = "unverified"
    checked_at: float = 0.0

    def normalized(self) -> "CompilerSettings":
        standard = self.standard if self.standard in STANDARDS else "c++17"
        optimization = self.optimization if self.optimization in OPTIMIZATIONS else "O2"
        path = self.path.strip() if isinstance(self.path, str) else ""
        flags = self.extra_flags if isinstance(self.extra_flags, str) else ""
        try:
            parsed = shlex.split(flags, posix=True)
        except ValueError as exc:
            raise ValueError(f"Compiler flags có dấu nháy chưa đóng: {exc}") from exc
        forbidden = [flag for flag in parsed if flag.startswith("-std=") or flag.startswith("/std:")
                     or flag in {"-O0", "-O1", "-O2", "-O3", "-Os", "/Od", "/O1", "/O2", "/Ox"}]
        if forbidden:
            raise ValueError("Chuẩn C++ và tối ưu hóa được quản lý ở các trường riêng: " + ", ".join(forbidden))
        return CompilerSettings(path=path, standard=standard, optimization=optimization, extra_flags=flags.strip(),
                                id=self.id or uuid.uuid4().hex[:12], name=(self.name or "C++ mặc định").strip(),
                                language="cpp", compiler_type=(self.compiler_type or "").lower(),
                                version=self.version or "", verification_status=self.verification_status or "unverified",
                                checked_at=float(self.checked_at or 0))

    def argv_flags(self) -> List[str]:
        return build_compile_flags(self)

    def cache_key(self):
        clean = self.normalized()
        return (clean.id, clean.path, clean.standard, clean.optimization, clean.extra_flags)


def compiler_kind(path: str, version_text: str = "") -> str:
    text = f"{os.path.basename(path)} {version_text}".lower()
    if "clang" in text:
        return "clang"
    if os.path.basename(path).lower() in {"cl", "cl.exe"} or "microsoft" in text:
        return "msvc"
    if "g++" in text or "gcc" in text:
        return "gcc"
    return ""


def build_compile_flags(settings: CompilerSettings) -> List[str]:
    clean = settings.normalized()
    kind = clean.compiler_type or compiler_kind(clean.path, clean.version) or "gcc"
    if kind == "msvc":
        standard = {"c++11": "/std:c++14", "c++14": "/std:c++14", "c++17": "/std:c++17",
                    "c++20": "/std:c++20", "c++23": "/std:c++latest"}[clean.standard]
        optimization = {"O0": "/Od", "O1": "/O1", "O2": "/O2", "O3": "/Ox", "Os": "/O1"}[clean.optimization]
    else:
        standard, optimization = f"-std={clean.standard}", f"-{clean.optimization}"
    return [standard, optimization] + shlex.split(clean.extra_flags, posix=True)


def build_compile_command(settings: CompilerSettings, source_path: str, output_path: str,
                          extra_flags: List[str] | None = None) -> List[str]:
    clean = settings.normalized()
    compiler = clean.path or "<compiler>"
    args = build_compile_flags(clean)


    if extra_flags is None and (clean.compiler_type or compiler_kind(compiler, clean.version)) != "msvc":
        extra_flags = ["-static-libgcc", "-static-libstdc++", "-static"]
    if (clean.compiler_type or compiler_kind(compiler, clean.version)) == "msvc":
        return [compiler] + args + [source_path, f"/Fe:{output_path}"] + list(extra_flags or [])
    return [compiler] + args + ["-o", output_path, source_path, "-lm"] + list(extra_flags or [])


def format_command(argv: List[str]) -> str:
    return " ".join(shlex.quote(str(arg)) for arg in argv)


def _profile_from_dict(data: Dict) -> CompilerSettings:
    allowed = set(CompilerSettings.__dataclass_fields__)
    return CompilerSettings(**{key: value for key, value in (data or {}).items() if key in allowed}).normalized()


def load_profile_store() -> Tuple[List[CompilerSettings], str]:
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("invalid config")
        if isinstance(data.get("profiles"), list):
            profiles = [_profile_from_dict(item) for item in data["profiles"] if isinstance(item, dict)]
            default_id = str(data.get("default_profile_id", ""))
        else:
            profiles = [_profile_from_dict(data)]
            default_id = profiles[0].id
        return (profiles or [CompilerSettings()], default_id)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        profile = CompilerSettings()
        return [profile], profile.id


def save_profile_store(profiles: List[CompilerSettings], default_profile_id: str) -> List[CompilerSettings]:
    profiles = [profile.normalized() for profile in profiles] or [CompilerSettings()]
    if default_profile_id not in {profile.id for profile in profiles}:
        default_profile_id = profiles[0].id
    payload = {"schema_version": SCHEMA_VERSION, "default_profile_id": default_profile_id,
               "profiles": [asdict(profile) for profile in profiles]}
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="compiler-", suffix=".tmp", dir=SETTINGS_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush(); os.fsync(f.fileno())
        os.replace(temporary, SETTINGS_PATH)
    finally:
        try: os.unlink(temporary)
        except OSError: pass
    return profiles


def load_settings() -> CompilerSettings:
    profiles, default_id = load_profile_store()
    return next((profile for profile in profiles if profile.id == default_id), profiles[0])


def save_settings(settings: CompilerSettings) -> CompilerSettings:
    profiles, default_id = load_profile_store()
    settings = settings.normalized()
    replaced = False
    for index, profile in enumerate(profiles):
        if profile.id == settings.id or (len(profiles) == 1 and profile.name == "C++ mặc định"):
            settings.id = profile.id
            profiles[index] = settings
            replaced = True
            break
    if not replaced:
        profiles.append(settings)
    save_profile_store(profiles, settings.id if settings.id == default_id or not default_id else default_id)
    return settings


def detect_compilers(saved_profiles: List[CompilerSettings] | None = None) -> List[Dict[str, str]]:
    candidates: List[Tuple[str, str]] = []
    for profile in saved_profiles or load_profile_store()[0]:
        if profile.path:
            candidates.append((profile.path, "Cấu hình đã lưu"))
    for name in ("g++", "g++.exe", "clang++", "clang++.exe", "cl.exe"):
        found = shutil.which(name)
        if found:
            candidates.append((found, "PATH"))
    if os.name == "nt":
        for name in ("g++.exe", "clang++.exe", "cl.exe"):
            try:
                result = subprocess.run(["where.exe", name], capture_output=True, text=True,
                                        encoding="utf-8", errors="replace", timeout=3,
                                        **_hidden_kwargs())
                candidates.extend((line.strip(), "where.exe") for line in result.stdout.splitlines() if line.strip())
            except (OSError, subprocess.SubprocessError):
                pass
        for root in filter(None, [os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")]):
            for relative in (r"LLVM\bin\clang++.exe", r"Microsoft Visual Studio\2022\BuildTools\VC\Tools\Llvm\bin\clang++.exe"):
                candidates.append((os.path.join(root, relative), "Vị trí cài đặt phổ biến"))
        for path in (r"C:\msys64\ucrt64\bin\g++.exe", r"C:\msys64\mingw64\bin\g++.exe",
                     r"C:\mingw64\bin\g++.exe", r"C:\MinGW\bin\g++.exe"):
            candidates.append((path, "Vị trí cài đặt phổ biến"))
    results, seen = [], set()
    for path, source in candidates:
        normal = os.path.normcase(os.path.abspath(path))
        if normal in seen or not os.path.isfile(path):
            continue
        seen.add(normal)
        info = inspect_compiler(path)
        if info["ok"]:
            results.append({"path": path, "source": source, "kind": str(info["kind"]), "version": str(info["version"])})
    return results


def inspect_compiler(path: str) -> Dict[str, str | bool]:
    if not path.strip():
        return {"ok": False, "error": "Chưa chọn compiler.", "kind": "", "version": ""}
    if not os.path.isfile(path):
        return {"ok": False, "error": f"Không tìm thấy file compiler: {path}", "kind": "", "version": ""}
    try:
        version_arg = "/?" if os.path.basename(path).lower() == "cl.exe" else "--version"
        result = subprocess.run([path, version_arg], capture_output=True, text=True, timeout=5,
                                encoding="utf-8", errors="replace", **_hidden_kwargs())
        output = (result.stdout or result.stderr or "").strip()
        if not output:
            return {"ok": False, "error": "Compiler không trả thông tin phiên bản.", "kind": "", "version": ""}
        return {"ok": True, "error": "", "kind": compiler_kind(path, output),
                "version": output.splitlines()[0].strip()[:180]}
    except PermissionError:
        return {"ok": False, "error": f"Không có quyền chạy compiler: {path}", "kind": "", "version": ""}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Compiler không phản hồi trong 5 giây.", "kind": "", "version": ""}
    except OSError as exc:
        return {"ok": False, "error": f"Không thể chạy compiler: {exc}", "kind": "", "version": ""}


def validate_profile(settings: CompilerSettings) -> Tuple[CompilerSettings, str]:
    settings = settings.normalized()
    info = inspect_compiler(settings.path)
    settings.checked_at = time.time()
    if not info["ok"]:
        settings.verification_status = "invalid"
        return settings, str(info["error"])
    settings.compiler_type, settings.version = str(info["kind"]), str(info["version"])


    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="testora_compiler_", dir=SETTINGS_DIR) as directory:
            source = os.path.join(directory, "verify.cpp")
            output = os.path.join(directory, "verify.exe" if os.name == "nt" else "verify")
            with open(source, "w", encoding="utf-8") as f:
                f.write('#include <iostream>\nint main(){ std::cout << "TESTORA_OK"; }\n')
            command = build_compile_command(settings, source, output)
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=30,
                                        encoding="utf-8", errors="replace", **_hidden_kwargs())
            except subprocess.TimeoutExpired:
                settings.verification_status = "invalid"; return settings, "Biên dịch thử quá thời gian (30 giây)."
            except OSError as exc:
                settings.verification_status = "invalid"; return settings, f"Không thể chạy compiler: {exc}"
            if result.returncode != 0:
                settings.verification_status = "invalid"
                detail = (result.stderr or result.stdout or "Không có thông báo lỗi")[:1100]
                return settings, "Compiler chạy được nhưng biên dịch thử thất bại: " + detail
            try:
                run = subprocess.run([output], capture_output=True, text=True, timeout=5,
                                     encoding="utf-8", errors="replace", **_hidden_kwargs())
            except (OSError, subprocess.SubprocessError) as exc:
                settings.verification_status = "invalid"; return settings, f"Biên dịch thử thành công nhưng không chạy được chương trình kiểm tra: {exc}"
            if run.returncode != 0 or run.stdout != "TESTORA_OK":
                settings.verification_status = "invalid"; return settings, "Biên dịch thử thành công nhưng chương trình kiểm tra trả kết quả sai."
    except OSError as exc:
        settings.verification_status = "invalid"
        return settings, f"Không tạo được thư mục kiểm tra compiler: {exc}"
    settings.verification_status = "valid"
    return settings, f"Hợp lệ: {settings.version}"
