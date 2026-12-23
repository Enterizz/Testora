






from __future__ import annotations
import os
import re
import struct
from dataclasses import dataclass
from typing import Optional

                                                                               
_SIGNAL_NAMES = {
    1: "SIGHUP", 2: "SIGINT", 3: "SIGQUIT", 4: "SIGILL", 6: "SIGABRT", 7: "SIGBUS",
    8: "SIGFPE", 9: "SIGKILL", 11: "SIGSEGV", 13: "SIGPIPE", 15: "SIGTERM", 24: "SIGXCPU",
    25: "SIGXFSZ",
}

                                                                                
_NTSTATUS = {
    0xC0000005: ("ACCESS_VIOLATION", "Truy cập vùng nhớ không hợp lệ (ngoài mảng / con trỏ sai)"),
    0xC00000FD: ("STACK_OVERFLOW", "Tràn stack (đệ quy sâu hoặc mảng cục bộ quá lớn)"),
    0xC0000017: ("NO_MEMORY", "Không cấp phát được bộ nhớ"),
    0xC0000409: ("STACK_BUFFER_OVERRUN", "Phát hiện ghi tràn bộ đệm / fast-fail"),
    0xC0000374: ("HEAP_CORRUPTION", "Hỏng heap (ghi ngoài vùng cấp phát)"),
    0xC0000094: ("INT_DIVIDE_BY_ZERO", "Chia cho 0"),
    0xC0000095: ("INT_OVERFLOW", "Tràn số nguyên"),
    0xC000001D: ("ILLEGAL_INSTRUCTION", "Lệnh không hợp lệ"),
    0xC0000142: ("DLL_INIT_FAILED", "Không khởi tạo được tiến trình (thiếu DLL hoặc thiếu bộ nhớ)"),
    0xC0000135: ("DLL_NOT_FOUND", "Thiếu DLL khi nạp chương trình"),
    0xC000012D: ("COMMITMENT_LIMIT", "Vượt giới hạn bộ nhớ commit của hệ thống"),
    0x40000015: ("FATAL_APP_EXIT", "Chương trình tự dừng khẩn cấp"),
}

_MEM_STDERR = re.compile(
    r"bad_alloc|Cannot allocate memory|out of memory|MemoryError|std::length_error|"
    r"allocator is out of memory|requested allocation size|failed to allocate|"
    r"Unable to allocate|memory allocation", re.IGNORECASE)
_STACK_STDERR = re.compile(r"stack overflow|stack-overflow|RecursionError|maximum recursion", re.IGNORECASE)


@dataclass
class ExitVerdict:
    kind: str                                                     
    reason: str = ""                                                 
    code_name: str = ""                                        


def normalize_code(exit_code: Optional[int]) -> Optional[int]:

    if exit_code is None:
        return None
    if os.name == "nt" or exit_code > 0x7FFFFFFF or exit_code < -0x7FFFFFFF:
        return exit_code & 0xFFFFFFFF
    return exit_code


def image_virtual_size_kb(path: str) -> int:



    try:
        with open(path, "rb") as f:
            head = f.read(64)
            if head[:4] == b"\x7fELF":
                is64 = head[4] == 2
                le = head[5] == 1
                e = "<" if le else ">"
                if is64:
                    phoff = struct.unpack(e + "Q", head[32:40])[0]
                    phentsize, phnum = struct.unpack(e + "HH", head[54:58])
                else:
                    phoff = struct.unpack(e + "I", head[28:32])[0]
                    phentsize, phnum = struct.unpack(e + "HH", head[42:46])
                total = 0
                for i in range(phnum):
                    f.seek(phoff + i * phentsize)
                    ph = f.read(phentsize)
                    if is64:
                        p_type = struct.unpack(e + "I", ph[0:4])[0]
                        p_memsz = struct.unpack(e + "Q", ph[40:48])[0]
                    else:
                        p_type = struct.unpack(e + "I", ph[0:4])[0]
                        p_memsz = struct.unpack(e + "I", ph[20:24])[0]
                    if p_type == 1:
                        total += p_memsz
                return total // 1024
            if head[:2] == b"MZ":
                pe_off = struct.unpack("<I", head[60:64])[0]
                f.seek(pe_off)
                if f.read(4) != b"PE\0\0":
                    return 0
                f.seek(pe_off + 24 + 56)                                      
                return struct.unpack("<I", f.read(4))[0] // 1024
    except (OSError, struct.error, IndexError):
        pass
    return 0


def classify_exit(exit_code: Optional[int], stderr: str, peak_kb: int,
                  limit_mb: int, os_limit_enforced: bool, image_kb: int = 0,
                  lang: str = "cpp") -> ExitVerdict:

    code = normalize_code(exit_code)
    if code in (0, None):
        return ExitVerdict("OK")
    limit_kb = limit_mb * 1024 if limit_mb > 0 else 0
    mem_hint = bool(_MEM_STDERR.search(stderr or ""))
    over_static = bool(limit_kb and image_kb > limit_kb)

    name, desc = "", ""
    if code < 0:                                                                    
        sig = -code
        name = _SIGNAL_NAMES.get(sig, f"signal {sig}")
        desc = f"Chương trình bị dừng bởi {name}"
        if sig == 24:
            return ExitVerdict("TLE", "Vượt giới hạn CPU (SIGXCPU)", name)
        if mem_hint:
            return ExitVerdict("MLE", f"Cấp phát bộ nhớ thất bại (std::bad_alloc / hết bộ nhớ), {name}", name)
        if over_static and sig in (11, 7, 6, 9):
            return ExitVerdict(
                "MLE", f"Chương trình khai báo bộ nhớ tĩnh ≈ {image_kb // 1024} MB (mảng toàn cục/.bss) "
                       f"lớn hơn giới hạn {limit_mb} MB nên không nạp được ({name})", name)
        if sig == 9 and limit_kb and peak_kb >= limit_kb * 0.9:
            return ExitVerdict("MLE", f"Bị hệ điều hành kết thúc khi dùng ≈ {peak_kb // 1024} MB "
                                      f"(giới hạn {limit_mb} MB)", name)
        if sig == 9:
            return ExitVerdict("RE", f"{desc} (không có bằng chứng vượt bộ nhớ: đỉnh đo được "
                                     f"{peak_kb // 1024} MB)", name)
        if sig == 11:
            return ExitVerdict("RE", f"{desc}: truy cập sai vùng nhớ hoặc tràn stack "
                                     f"(mảng cục bộ lớn / đệ quy sâu)", name)
        if sig == 6:
            return ExitVerdict("RE", f"{desc}: chương trình gọi abort() (assert/exception không bắt)", name)
        if sig == 8:
            return ExitVerdict("RE", f"{desc}: lỗi số học (chia cho 0)", name)
        return ExitVerdict("RE", desc, name)

    if code in _NTSTATUS or code >= 0xC0000000:                               
        name, desc = _NTSTATUS.get(code, (f"0x{code:08X}", f"Mã lỗi hệ thống 0x{code:08X}"))
        if code in (0xC0000017, 0xC000012D) or mem_hint:
            return ExitVerdict("MLE", f"{desc} ({name})", name)
        if over_static and code in (0xC0000005, 0xC0000142, 0xC00000FD, 0xC0000017):
            return ExitVerdict(
                "MLE", f"Chương trình khai báo bộ nhớ tĩnh ≈ {image_kb // 1024} MB (mảng toàn cục/.bss) "
                       f"lớn hơn giới hạn {limit_mb} MB nên không nạp được ({name})", name)
        return ExitVerdict("RE", f"{desc} ({name})", name)

                                                                                                    
    if mem_hint:
        return ExitVerdict("MLE", "Cấp phát bộ nhớ thất bại (std::bad_alloc / MemoryError) "
                                  f"- exit code {code}", f"exit {code}")
    if _STACK_STDERR.search(stderr or ""):
        return ExitVerdict("RE", f"Tràn stack / đệ quy quá sâu - exit code {code}", f"exit {code}")
    if code == 3 and os.name == "nt" and lang == "cpp":
        return ExitVerdict("RE", "Chương trình gọi abort() (exit code 3)", "abort")
    return ExitVerdict("RE", f"Chương trình kết thúc với exit code {code}", f"exit {code}")
