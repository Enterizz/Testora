
from __future__ import annotations
import threading
import random
from dataclasses import dataclass, field
from typing import Callable, Optional

from .models import InputSchema, SubtaskConfig, TestCase, Lang, Verdict
from .schema import SchemaGenerator
from .judge import JudgeEngine, JudgeConfig, compare_ignore_ws


@dataclass
class StressResult:
    round: int = 0
    total_rounds: int = 0
    ok: bool = True
    failing_test: Optional[TestCase] = None
    expected_out: str = ""
    actual_out: str = ""
    diff: str = ""
    error: str = ""
    stopped_reason: str = ""
    seed: Optional[int] = None
    last_input: str = ""
    last_expected_out: str = ""
    last_actual_out: str = ""


class StressTester:


    def __init__(self):
        self._stop = threading.Event()
        self._cand_eng  = JudgeEngine()
        self._brute_eng = JudgeEngine()

    def stop(self):
        self._stop.set()

    def run(
        self,
        schema: InputSchema,
        subtask: SubtaskConfig,
        cand_code: str, cand_lang: Lang,
        brute_code: str, brute_lang: Lang,
        max_rounds: int = 200,
        time_limit: float = 2.0,
        progress_cb: Optional[Callable[[int, int], None]] = None,
        found_cb: Optional[Callable[[StressResult], None]] = None,
        live_cb: Optional[Callable[[int, str, str, str], None]] = None,
        start_seed: Optional[int] = None,
        gen_code: str = "",
        gen_lang: Optional[Lang] = None,
    ) -> StressResult:
        from .judge import compile_cpp, save_script, run_one
        self._stop.clear()
        gen = SchemaGenerator()
        rng = random.Random(start_seed)
        last_input = last_expected = last_actual = ""

        gen_exe = None
        if gen_code and gen_lang:
            if gen_lang == Lang.CPP:
                gen_exe, err = compile_cpp(gen_code)
                if not gen_exe:
                    return StressResult(stopped_reason="compile_error", ok=False,
                                         error=f"Lỗi biên dịch code Generator:\n{err}")
            else:
                gen_exe = save_script(gen_code, ".py")

        ok, err = self._cand_eng.compile(cand_code, cand_lang)
        if not ok:
            return StressResult(stopped_reason="compile_error", ok=False,
                                 error=f"Lỗi biên dịch code cần kiểm tra:\n{err}")
        ok, err = self._brute_eng.compile(brute_code, brute_lang)
        if not ok:
            return StressResult(stopped_reason="compile_error", ok=False,
                                 error=f"Lỗi biên dịch Code brute force:\n{err}")

        for i in range(1, max_rounds + 1):
            if self._stop.is_set():
                return StressResult(round=i - 1, total_rounds=max_rounds, ok=True,
                                     stopped_reason="stopped",
                                     last_input=last_input, last_expected_out=last_expected,
                                     last_actual_out=last_actual)

            seed = rng.randint(0, 2**31 - 1)

            if gen_exe:
                res_gen = run_one(gen_exe, gen_lang.value, "", 5.0, 512, args=[str(seed)])
                if res_gen.exit_code != 0:
                    return StressResult(stopped_reason="found_bug", ok=False, round=i,
                                        total_rounds=max_rounds, error=f"Generator chạy lỗi: {res_gen.stderr}")
                inp = res_gen.stdout
                gen_err = ""
            else:
                try:
                    import random as _rnd
                    _rnd.seed(seed)
                except Exception:
                    pass
                inp, gen_err = gen._gen_one(schema, subtask)
                if gen_err:


                    return StressResult(round=i, total_rounds=max_rounds, ok=False,
                                        stopped_reason="gen_error", error=gen_err, seed=seed,
                                        last_input=inp)

            tc = TestCase(test_id=i, subtask_id=0, subtask_name=subtask.name,
                          input_data=inp, error=gen_err)

            r_brute = self._brute_eng._judge_one(tc, time_limit, 512, JudgeConfig())
            r_cand  = self._cand_eng._judge_one(tc, time_limit, 512, JudgeConfig())

            if progress_cb:
                progress_cb(i, max_rounds)

            if r_brute.verdict in (Verdict.RE, Verdict.TLE, Verdict.MLE, Verdict.CE):
                continue

            last_input, last_expected, last_actual = inp, r_brute.actual_out, r_cand.actual_out
            if live_cb:
                live_cb(i, inp, r_brute.actual_out, r_cand.actual_out)

            if r_cand.verdict in (Verdict.RE, Verdict.TLE, Verdict.MLE):
                res = StressResult(round=i, total_rounds=max_rounds, ok=False,
                                    failing_test=tc, expected_out=r_brute.actual_out,
                                    actual_out=r_cand.actual_out,
                                    diff=f"Verdict: {r_cand.verdict.value}\n{r_cand.stderr}",
                                    stopped_reason="found_bug", seed=seed,
                                    last_input=inp, last_expected_out=r_brute.actual_out,
                                    last_actual_out=r_cand.actual_out)
                if found_cb: found_cb(res)
                return res

            same, diff = compare_ignore_ws(r_brute.actual_out, r_cand.actual_out)
            if not same:
                res = StressResult(round=i, total_rounds=max_rounds, ok=False,
                                    failing_test=tc, expected_out=r_brute.actual_out,
                                    actual_out=r_cand.actual_out, diff=diff,
                                    stopped_reason="found_bug", seed=seed,
                                    last_input=inp, last_expected_out=r_brute.actual_out,
                                    last_actual_out=r_cand.actual_out)
                if found_cb: found_cb(res)
                return res

        return StressResult(round=max_rounds, total_rounds=max_rounds, ok=True,
                             stopped_reason="max_rounds",
                             last_input=last_input, last_expected_out=last_expected,
                             last_actual_out=last_actual)

    def cleanup(self):
        self._cand_eng.cleanup()
        self._brute_eng.cleanup()
