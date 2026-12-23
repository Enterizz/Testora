import sys, os


def _run_python_child() -> bool:
    if len(sys.argv) < 3 or sys.argv[1] != "--testora-run-python":
        return False
    from app.core.license_manager import license_status
    active, reason, _ = license_status()
    if not active:
        print(f"Testora license validation failed: {reason}", file=sys.stderr)
        raise SystemExit(3)
    import runpy
    script = os.path.abspath(sys.argv[2])
    sys.argv = [script, *sys.argv[3:]]
    sys.path.insert(0, os.path.dirname(script))
    runpy.run_path(script, run_name="__main__")
    return True


if __name__ == "__main__" and _run_python_child():
    raise SystemExit(0)

def setup_dpi_awareness():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                import ctypes
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

def setup_win_app_id():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Testora.App.v1")
        except Exception:
            pass

setup_dpi_awareness()
setup_win_app_id()

sys.path.insert(0, os.path.dirname(__file__))

import tkinter as tk
_orig_img_del = tk.Image.__del__
def _safe_img_del(self):
    try:
        _orig_img_del(self)
    except Exception:
        pass
tk.Image.__del__ = _safe_img_del


def main():
    from app.gui.common.license_dialog import ensure_license
    if not ensure_license():
        return

    from app.core.license_manager import has_permission

    from app.gui.launcher import Launcher

    apps = []

    while True:
        launcher = Launcher()
        apps.append(launcher)
        mode = launcher.run()

        if not mode:
            break

        if mode == "teacher":
            from app.gui.teacher.app import TeacherApp
            app = TeacherApp()
            apps.append(app)
            app.run()
            if not getattr(app, 'switch_mode', False):
                break
        elif mode == "student":
            from app.gui.student.app import StudentApp
            app = StudentApp()
            apps.append(app)
            app.run()
            if not getattr(app, 'switch_mode', False):
                break

    os._exit(0)

if __name__ == "__main__":
    main()
