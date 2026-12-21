"""Параллельный запуск unittest-тестов проекта с отчётом о падениях и самых медленных тестах.

    python tools/run_tests.py                 # все тесты, до 3 процессов
    python tools/run_tests.py -j 4            # четыре процесса
    python tools/run_tests.py -j 1            # последовательно (как обычный unittest)
    python tools/run_tests.py tests.test_engrave tests.test_court.CourtTest   # только выбранное
    python tools/run_tests.py --slowest 20    # показать 20 самых медленных тестов

Как это устроено:
  * тесты раскладываются по процессам по классам (setUpClass выполняется один раз на класс);
  * класс, который по замерам прошлого запуска идёт дольше SPLIT_SECONDS, режется на отдельные тесты,
    поэтому два-три тяжёлых класса не держат весь прогон;
  * самые долгие задачи стартуют первыми (так прогон заканчивается ровно, без «хвоста» из одного процесса);
  * замеры каждого теста пишутся в tests/.timings.json (в git не нужен) и используются в следующий раз.
Каждый процесс получает свою временную папку (tests/_stubs.py), так что тесты друг другу не мешают.
"""
import argparse
import json
import os
import multiprocessing as mp
import sys
import time
import unittest
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMINGS = ROOT / "tests" / ".timings.json"
SPLIT_SECONDS = 6.0          # класс дольше этого режется по тестам
DEFAULT_COST = 0.05          # оценка для теста без замера, секунд
DEFAULT_JOBS = 3             # процессов по умолчанию (не больше числа ядер)


def _iter_tests(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from _iter_tests(t)
        else:
            yield t


def _discover(names):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    loader = unittest.defaultTestLoader
    if names:
        suite = loader.loadTestsFromNames(names)
    else:
        suite = loader.discover(str(ROOT / "tests"), pattern="test_*.py", top_level_dir=str(ROOT))
    ids = []
    for t in _iter_tests(suite):
        if type(t).__name__ in ("_FailedTest", "ModuleImportFailure"):
            # модуль теста не импортируется: покажем настоящую причину, а не потеряем тест молча
            try:
                t.debug()
            except Exception as exc:
                raise SystemExit(f"Не удалось загрузить тесты ({t.id()}): {exc!r}")
        ids.append(t.id())
    return ids


def _load_timings():
    try:
        return json.loads(TIMINGS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _plan(test_ids, timings):
    """Список задач [(оценка_секунд, [id тестов])], самые долгие первыми."""
    by_class = {}
    for tid in test_ids:
        by_class.setdefault(tid.rsplit(".", 1)[0], []).append(tid)
    tasks = []
    for cls, ids in by_class.items():
        cost = sum(timings.get(i, DEFAULT_COST) for i in ids)
        if cost > SPLIT_SECONDS and len(ids) > 1:
            tasks.extend((timings.get(i, DEFAULT_COST), [i]) for i in ids)
        else:
            tasks.append((cost, ids))
    tasks.sort(key=lambda t: -t[0])
    return tasks


class _Result(unittest.TextTestResult):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.durations = {}
        self._t0 = 0.0

    def startTest(self, test):
        self._t0 = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        self.durations[test.id()] = time.perf_counter() - self._t0
        super().stopTest(test)


def _run_task(ids):
    """Выполняется в рабочем процессе: возвращает словарь с итогами (только простые типы, чтобы передать по pipe)."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import io
    suite = unittest.TestSuite()
    for tid in ids:
        suite.addTests(unittest.defaultTestLoader.loadTestsFromName(tid))
    stream = io.StringIO()
    res = unittest.TextTestRunner(stream=stream, resultclass=_Result, verbosity=0).run(suite)
    return {
        "run": res.testsRun,
        "failures": [(t.id(), tb) for t, tb in res.failures],
        "errors": [(t.id(), tb) for t, tb in res.errors],
        "skipped": [(t.id(), why) for t, why in res.skipped],
        "durations": res.durations,
    }


def run(names=(), jobs=None, slowest=10, quiet=False):
    """Запускает тесты. Возвращает True, если всё прошло. names: имена модулей/классов/тестов или пусто (все)."""
    jobs = jobs or min(DEFAULT_JOBS, os.cpu_count() or 1)
    t0 = time.perf_counter()
    ids = _discover(names)
    timings = _load_timings()
    tasks = _plan(ids, timings)
    jobs = max(1, min(jobs, len(tasks)))
    merged = {"run": 0, "failures": [], "errors": [], "skipped": [], "durations": {}}

    def take(r):
        merged["run"] += r["run"]
        for k in ("failures", "errors", "skipped"):
            merged[k].extend(r[k])
        merged["durations"].update(r["durations"])

    if jobs == 1:
        print("\\n╭────── ПРОВЕРКА ПРОЕКТА ──────╮", flush=True)
        print(f"│ Всего тестов: {len(ids):<18}│", flush=True)
        print("╰─────────────────────────────╯", flush=True)
        completed = 0

        for _, chunk in tasks:
            result = _run_task(chunk)
            take(result)

            failed = {tid for tid, _ in result["failures"] + result["errors"]}
            skipped = {tid for tid, _ in result["skipped"]}

            for tid in chunk:
                completed += 1
                duration = result["durations"].get(tid, 0)

                if tid in failed:
                    status = "FAIL"
                elif tid in skipped:
                    status = "SKIP"
                else:
                    status = "PASS"

                print(
                    f"[{completed:>3}/{len(ids)}] {status:<4} "
                    f"{duration:>7.2f}s  {tid}",
                    flush=True
                )
    else:
        with ProcessPoolExecutor(max_workers=jobs, mp_context=mp.get_context("fork")) as pool:
            futures = [pool.submit(_run_task, chunk) for _, chunk in tasks]
            for f in as_completed(futures):
                take(f.result())
                done, bad = merged["run"], len(merged["failures"]) + len(merged["errors"])
                k = min(20, done * 20 // max(1, len(ids)))
                pct = min(100, done * 100 // max(1, len(ids)))
                color = 31 if bad else 32
                print(f"\r\033[{color}m{'█' * k}{'░' * (20 - k)}\033[0m {pct:3}% ✗{bad}", end="", flush=True)
            print()

    total = time.perf_counter() - t0
    if merged["durations"]:
        timings.update(merged["durations"])
        timings = {k: round(v, 3) for k, v in timings.items() if k in set(ids) or k in merged["durations"]}
        try:
            TIMINGS.write_text(json.dumps(timings, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
        except OSError:
            pass                                                # папка только для чтения: замеры не обязательны

    if not quiet:
        for kind, rows in (("FAIL", merged["failures"]), ("ERROR", merged["errors"])):
            for tid, tb in rows:
                print("=" * 70 + f"\n{kind}: {tid}\n" + "-" * 70 + f"\n{tb}")
        if slowest and merged["durations"]:
            print(f"\nСамые медленные тесты (топ {slowest}):")
            for tid, d in sorted(merged["durations"].items(), key=lambda kv: -kv[1])[:slowest]:
                print(f"  {d:7.2f} с  {tid}")
        bad = len(merged["failures"]) + len(merged["errors"])
        print(f"\nТестов: {merged['run']}, упало: {len(merged['failures'])}, ошибок: {len(merged['errors'])}, "
              f"пропущено: {len(merged['skipped'])}; процессов: {jobs}; {total:.1f} с "
              f"(сумма по тестам {sum(merged['durations'].values()):.1f} с)")
        print("OK" if not bad else "FAILED")
    return not (merged["failures"] or merged["errors"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="модули/классы/тесты, например tests.test_engrave (по умолчанию все)")
    ap.add_argument("-j", "--jobs", type=int, default=None, help="число процессов (по умолчанию 3, но не больше числа ядер)")
    ap.add_argument("--slowest", type=int, default=10, help="сколько самых медленных тестов показать (0 = не показывать)")
    args = ap.parse_args(argv)
    return 0 if run(args.names, args.jobs, args.slowest) else 1


if __name__ == "__main__":
    raise SystemExit(main())
