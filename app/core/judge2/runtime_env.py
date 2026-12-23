






from __future__ import annotations
import json
import os
import threading
from dataclasses import dataclass, asdict, fields
from typing import Optional

MIN_MEMORY_MB = 4
HARD_MAX_MEMORY_MB = 8192                                                                      


def _config_path() -> str:
    root = os.path.join(os.path.expanduser("~"), ".testgenx_judge")
    os.makedirs(root, exist_ok=True)
    return os.path.join(root, "runtime_env.json")


@dataclass
class RuntimeEnv:
                                                                             
    max_memory_mb: int = 2048
                                                                         
                                                                
    enforce_os_limit: bool = True
                                                                            
                                                                                     
    os_limit_slack_mb: int = 32
                                                                       
    stack_limit_mb: int = 0
                                                                                 
                                                                                   
                                   
    count_static_memory: bool = True
                                                                               
    max_output_mb: int = 64

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: Optional[dict]) -> "RuntimeEnv":
        names = {f.name for f in fields(RuntimeEnv)}
        env = RuntimeEnv(**{k: v for k, v in (d or {}).items() if k in names})
        return env.sanitized()

    def sanitized(self) -> "RuntimeEnv":
        def _int(v, lo, hi, default):
            try:
                v = int(v)
            except (TypeError, ValueError):
                return default
            return max(lo, min(hi, v))
        self.max_memory_mb = _int(self.max_memory_mb, MIN_MEMORY_MB, HARD_MAX_MEMORY_MB, 2048)
        self.os_limit_slack_mb = _int(self.os_limit_slack_mb, 0, 512, 32)
        self.stack_limit_mb = _int(self.stack_limit_mb, 0, HARD_MAX_MEMORY_MB, 0)
        self.max_output_mb = _int(self.max_output_mb, 1, 1024, 64)
        self.enforce_os_limit = bool(self.enforce_os_limit)
        self.count_static_memory = bool(self.count_static_memory)
        return self

    def clamp_memory_limit(self, mb: float) -> int:

        try:
            mb = int(mb)
        except (TypeError, ValueError):
            mb = 256
        if mb <= 0:
            return 0                                                                    
        return max(MIN_MEMORY_MB, min(self.max_memory_mb, mb))


_lock = threading.Lock()
_cached: Optional[RuntimeEnv] = None


def load_runtime_env(force: bool = False) -> RuntimeEnv:
    global _cached
    with _lock:
        if _cached is not None and not force:
            return _cached
        try:
            with open(_config_path(), "r", encoding="utf-8") as f:
                _cached = RuntimeEnv.from_dict(json.load(f))
        except (OSError, ValueError):
            _cached = RuntimeEnv()
        return _cached


def save_runtime_env(env: RuntimeEnv) -> None:
    global _cached
    env = env.sanitized()
    tmp = _config_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(env.to_dict(), f, ensure_ascii=False, indent=2)
    os.replace(tmp, _config_path())
    with _lock:
        _cached = env
