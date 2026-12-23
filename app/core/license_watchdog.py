
from __future__ import annotations

import queue
import threading
from typing import Callable, Optional

from .license_manager import validate_online_status


class LicenseWatchdog:







    def __init__(self, root, on_revoked: Callable[[str], None],
                 interval: float = 10.0, timeout: float = 4.0):
        self._root = root
        self._on_revoked = on_revoked
        self._interval = max(1.0, float(interval))
        self._timeout = max(1.0, float(timeout))
        self._stop = threading.Event()
        self._result: queue.Queue[str] = queue.Queue(maxsize=1)
        self._after_id: Optional[str] = None
        self._thread = threading.Thread(target=self._poll, name="TestoraLicenseWatchdog", daemon=True)
        self._root.bind("<Destroy>", self._on_root_destroyed, add="+")
        self._thread.start()
        self._schedule_delivery()

    def _poll(self) -> None:
        while not self._stop.is_set():
            try:
                active, reason = validate_online_status(timeout=self._timeout)
            except Exception:
                                                                           
                                                 
                active, reason = None, "License status could not be checked"
            if active is False:
                try:
                    self._result.put_nowait(reason or "License is no longer active")
                except queue.Full:
                    pass
                return
            if self._stop.wait(self._interval):
                return

    def _schedule_delivery(self) -> None:
        if self._stop.is_set():
            return
        try:
            self._after_id = self._root.after(250, self._deliver)
        except Exception:
            self.stop()

    def _deliver(self) -> None:
        self._after_id = None
        if self._stop.is_set():
            return
        try:
            reason = self._result.get_nowait()
        except queue.Empty:
            self._schedule_delivery()
            return
        self.stop()
        self._on_revoked(reason)

    def _on_root_destroyed(self, event) -> None:
        if event.widget is self._root:
            self.stop()

    def stop(self) -> None:
        if self._stop.is_set():
            return
        self._stop.set()
        if self._after_id is not None:
            try:
                self._root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
