from __future__ import annotations
import os, csv
from typing import List
from .models import (JudgeProblem, JudgeSession, JudgeVerdict, Student,
                     SubmissionResult, result_cell_label)
from .pipeline import rank_students

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.cell import WriteOnlyCell
    _HAS_OPENPYXL = True
except ImportError:
    _HAS_OPENPYXL = False


def has_openpyxl() -> bool:
    return _HAS_OPENPYXL


def export_scoreboard(session: JudgeSession, out_path: str) -> str:
    session = _export_snapshot(session)
    rows = rank_students(session)
    problems = session.problems

    if not _HAS_OPENPYXL:
        csv_path = os.path.splitext(out_path)[0] + ".csv"
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            header = ["Thí sinh"] + [p.code for p in problems] + ["Tổng điểm"]
            w.writerow(header)
            for row in rows:
                line = [row["student"]]
                for p in problems:
                    r = row["cells"].get(p.code)
                    line.append(_score_value(r))
                line += [row["total_score"]]
                w.writerow(line)
        return csv_path

    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Scoreboard")
    header = ["Thí sinh"] + [p.code for p in problems] + ["Tổng điểm"]
    ws.freeze_panes = "A2"
    for i, col in enumerate(header, start=1):
        ws.column_dimensions[get_column_letter(i)].width = max(10, min(22, len(col) + 6))
    header_cells = []
    for value in header:
        cell = WriteOnlyCell(ws, value=value)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="374151")
        cell.alignment = Alignment(horizontal="center")
        header_cells.append(cell)
    ws.append(header_cells)

    for row in rows:
        line = [row["student"]]
        for p in problems:
            r = row["cells"].get(p.code)
            cell = WriteOnlyCell(ws, value=_score_value(r))
            style = _verdict_style(r)
            if style:
                if style[0]:
                    cell.fill = PatternFill("solid", fgColor=style[0])
                if style[1]:
                    cell.font = Font(color=style[1], bold=True)
            line.append(cell)
        line += [row["total_score"]]
        ws.append(line)

    _add_submissions_sheet(wb, session)
    _add_statistics_sheet(wb, session, rows)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    wb.save(out_path)
    return out_path


def _export_snapshot(session: JudgeSession) -> JudgeSession:

    with session.history_lock:
        problems = [JudgeProblem(code=p.code, display_name=p.display_name,
                                 enabled=getattr(p, "enabled", True))
                    for p in session.problems]
        students = [Student(name=s.name, folder="", enabled=getattr(s, "enabled", True))
                    for s in session.students]
        history = {}
        for key, results in session.history.items():
            if not results:
                continue
            result = results[-1]
            history[key] = [SubmissionResult(
                id=result.id, student=result.student, problem=result.problem,
                source_path=result.source_path, lang=result.lang, timestamp=result.timestamp,
                verdict=result.verdict, score=result.score, max_score=result.max_score,
                compile_ok=result.compile_ok, compile_error=result.compile_error,
                total_time_ms=result.total_time_ms, max_memory_kb=result.max_memory_kb,
                is_latest=True,
            )]
        return JudgeSession(session_id=session.session_id, name=session.name,
                            created_at=session.created_at, config=session.config,
                            problems=problems, students=students, history=history,
                            status=session.status)


def _cell_text(r) -> str:
    return result_cell_label(r)


def _score_value(r):





    return None if r is None else float(r.score)


def _verdict_style(r):
    if r is None or not _HAS_OPENPYXL:
        return None
    if r.verdict == JudgeVerdict.AC and (r.max_score <= 0 or r.score >= r.max_score - 1e-6):
        return ("FFE2EFDA", "FF00B050")
    if r.score > 0 and (r.max_score <= 0 or r.score < r.max_score - 1e-6):
        return None

    return (None, "FFED7D31")


def _add_submissions_sheet(wb, session: JudgeSession):
    ws = wb.create_sheet("Submissions")
    ws.append(["Student", "Problem", "Verdict", "Score", "Max score",
               "Thời gian test chậm nhất (ms)", "Memory (KB)", "Timestamp"])
    for lst in session.history.values():
        for r in lst:
            if not r.is_latest:
                continue
            ws.append([r.student, r.problem, r.verdict.value, r.score, r.max_score,
                       round(r.total_time_ms, 1), r.max_memory_kb, r.timestamp])


def _add_statistics_sheet(wb, session: JudgeSession, rows: List[dict]):
    ws = wb.create_sheet("Statistics")
    ws.append(["Problem", "Submissions", "AC", "WA", "TLE", "MLE", "RE", "CE", "Avg score", "AC rate"])
    for p in session.problems:
        results = []
        for s in session.students:
            r = session.latest_result(s.name, p.code)
            if r:
                results.append(r)
        n = len(results) or 1
        counts = {v: 0 for v in ("AC", "WA", "TLE", "MLE", "RE", "CE")}
        for r in results:
            if r.verdict.value in counts:
                counts[r.verdict.value] += 1
        avg = sum(r.score for r in results) / n if results else 0
        ac_rate = counts["AC"] / n if results else 0
        ws.append([p.code, len(results), counts["AC"], counts["WA"], counts["TLE"],
                   counts["MLE"], counts["RE"], counts["CE"], round(avg, 2),
                   f"{ac_rate*100:.1f}%"])
