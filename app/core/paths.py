from __future__ import annotations
import os
import sys
import shutil
from typing import Optional


def get_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


BASE_DIR = get_base_dir()
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
CONFIG_DIR = os.path.join(BASE_DIR, "config")
COMPILER_DIR = os.path.join(BASE_DIR, "compiler", "ucrt64")
COMPILER_BIN_DIR = os.path.join(COMPILER_DIR, "bin")


def asset_path(*parts: str) -> str:
    return os.path.join(ASSETS_DIR, *parts)


def get_bundled_gxx() -> Optional[str]:
    if os.name != "nt":
        return None
    candidate = os.path.join(COMPILER_BIN_DIR, "g++.exe")
    if os.path.isfile(candidate):
        return candidate
    return None


def get_bundled_gcc() -> Optional[str]:
    if os.name != "nt":
        return None
    candidate = os.path.join(COMPILER_BIN_DIR, "gcc.exe")
    if os.path.isfile(candidate):
        return candidate
    return None


def get_bundled_gdb() -> Optional[str]:
    if os.name != "nt":
        return None
    candidate = os.path.join(COMPILER_BIN_DIR, "gdb.exe")
    return candidate if os.path.isfile(candidate) else None


def bundled_compiler_missing_reason() -> Optional[str]:
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return None
    if not os.path.isdir(COMPILER_BIN_DIR):
        return (
            f"Thiếu thư mục compiler bundled: {COMPILER_BIN_DIR}\n"
            "Bản cài đặt có thể bị lỗi hoặc thiếu file. Hãy gỡ cài đặt và "
            "cài lại Testora bằng bộ cài chính thức."
        )
    if not os.path.isfile(os.path.join(COMPILER_BIN_DIR, "g++.exe")):
        return (
            f"Thiếu file g++.exe trong: {COMPILER_BIN_DIR}\n"
            "Bản cài đặt có thể bị lỗi hoặc thiếu file. Hãy gỡ cài đặt và "
            "cài lại Testora bằng bộ cài chính thức."
        )
    return None
