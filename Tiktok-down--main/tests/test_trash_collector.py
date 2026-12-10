import os
import shutil
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

from internals import download_naming as dn
from tools import trash_collector as tc

HOUR = 3600
DAY = 86400


def touch(path, size=1, age_s=0, now=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    t = (now or time.time()) - age_s
    os.utime(path, (t, t))
    return path


def args(*extra):
    return tc.build_parser().parse_args(["--no-git", "--no-system", *extra])


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.now = time.time()

    def tearDown(self):
        self._tmp.cleanup()

    def scan(self, cfg=None):
        return tc.scan(self.root, self.now, cfg)

    def cats(self, cfg=None):
        return {(i.cat, i.path.name, i.action) for i in self.scan(cfg)}

    def run_main(self, *extra):
        out = StringIO()
        a = args(*extra)
        with redirect_stdout(out):
            tc.run(self.root, a)
        return out.getvalue()


class ScanTests(Base):
    def test_pycache_and_old_temp_found_fresh_temp_kept(self):
        touch(self.root / "pkg" / "__pycache__" / "a.pyc", 10)
        touch(self.root / "old.swp", age_s=2 * DAY)
        touch(self.root / "fresh.swp", age_s=60)
        found = self.cats()
        self.assertIn(("pycache", "__pycache__", "rm"), found)
        self.assertIn(("temp", "old.swp", "rm"), found)
        self.assertFalse(any(n == "fresh.swp" for _c, n, _a in found))

    def test_skips_venv_git_and_node_modules(self):
        for d in ("venv", ".venv", "node_modules", ".git", "auto_backups"):
            touch(self.root / d / "__pycache__" / "x.pyc", 10)
            touch(self.root / d / "x.swp", age_s=3 * DAY)
        self.assertEqual(self.scan(), [])

    def test_downloads_by_age_and_temp_dirs(self):
        d = self.root / "downloads"
        name = dn.OUTTMPL_NAME % {"id": "7312345678901234567", "epoch": 1733650000, "ext": "mp4"}
        self.assertRegex(name, dn.FILE_RE)
        touch(d / name, age_s=7 * HOUR)
        touch(d / "7312345678901234568_1733650001.mp4", age_s=HOUR)
        touch(d / "7312345678901234569_1733650002.mp4.part", age_s=2 * HOUR)
        touch(d / "notes.txt", age_s=9 * DAY)
        touch(d / (dn.YOUTUBE_TMP_PREFIX + "abc") / "v.mp4", age_s=2 * HOUR, now=self.now)
        touch(d / (dn.TIKTOK_PHOTOS_TMP_PREFIX + "fresh") / "p.jpg", age_s=60)
        found = {i.path.name for i in self.scan() if i.cat == "downloads"}
        self.assertEqual(found, {name, "7312345678901234569_1733650002.mp4.part",
                                 dn.YOUTUBE_TMP_PREFIX + "abc"})

    def test_downloads_thresholds_from_config(self):
        (self.root / "config.py").write_text("DOWNLOAD_DIR = 'dl'\nTRASH_DL_HOURS = 1  # час\n")
        touch(self.root / "dl" / "7312345678901234567_1733650000.mp4", age_s=2 * HOUR)
        cfg = tc.make_cfg(self.root, args())
        self.assertEqual(cfg.dl_h, 1)
        self.assertEqual(len(self.scan(cfg)), 1)
        # флаг важнее config.py
        cfg = tc.make_cfg(self.root, args("--dl-hours", "5"))
        self.assertEqual(cfg.dl_h, 5)
        self.assertEqual(self.scan(cfg), [])

    def test_downloads_dir_outside_project_ignored(self):
        (self.root / "config.py").write_text("DOWNLOAD_DIR = '/sdcard/dl'\n")
        self.assertIsNone(tc.downloads_dir(self.root))


class BackupTests(Base):
    def make(self):
        touch(self.root / "m.py.bak_roles", 5, age_s=30 * DAY)
        touch(self.root / "m.py.bak2", 5, age_s=1 * DAY)
        touch(self.root / "config.py.bak", 5, age_s=90 * DAY)
        touch(self.root / "bot.db.bak", 5, age_s=90 * DAY)
        touch(self.root / "x.session.bak", 5, age_s=90 * DAY)

    def test_default_is_report_only(self):
        self.make()
        bak = {(i.path.name, i.action) for i in self.scan() if i.cat == "bak"}
        self.assertEqual(bak, {("m.py.bak_roles", "keep"), ("m.py.bak2", "keep")})

    def test_old_baks_go_to_trash_when_asked(self):
        self.make()
        cfg = tc.Cfg(bak_days=14)
        bak = {(i.path.name, i.action) for i in self.scan(cfg) if i.cat == "bak"}
        self.assertEqual(bak, {("m.py.bak_roles", "mv"), ("m.py.bak2", "keep")})

    def test_run_never_touches_kept_baks(self):
        self.make()
        out = self.run_main()
        self.assertIn("не трогаю", out)
        self.assertTrue((self.root / "m.py.bak_roles").exists())


class TrashTests(Base):
    def legacy(self):
        touch(self.root / "randomizer_state.json", 10)
        touch(self.root / "randomizer_state.sqlite3", 70 * 1024)

    def test_legacy_goes_to_trash_and_can_be_restored(self):
        self.legacy()
        self.run_main()
        self.assertFalse((self.root / "randomizer_state.json").exists())
        moved = list((self.root / tc.TRASH_DIR).glob("*/randomizer_state.json"))
        self.assertEqual(len(moved), 1)
        shutil.move(str(moved[0]), str(self.root / "randomizer_state.json"))
        self.assertTrue((self.root / "randomizer_state.json").exists())

    def test_hard_deletes_immediately(self):
        self.legacy()
        self.run_main("--hard")
        self.assertFalse((self.root / "randomizer_state.json").exists())
        self.assertFalse((self.root / tc.TRASH_DIR).exists())

    def test_dry_changes_nothing(self):
        self.legacy()
        touch(self.root / "p" / "__pycache__" / "a.pyc", 10)
        out = self.run_main("--dry")
        self.assertIn("найдено", out.lower())
        self.assertTrue((self.root / "randomizer_state.json").exists())
        self.assertTrue((self.root / "p" / "__pycache__").exists())
        self.assertFalse((self.root / tc.TRASH_DIR).exists())

    def test_purge_removes_only_old_batches(self):
        base = self.root / tc.TRASH_DIR
        old = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.now - 72 * HOUR))
        new = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.now - 1 * HOUR))
        touch(base / old / "a.txt", 5)
        touch(base / new / "b.txt", 5)
        touch(base / "not-a-batch" / "c.txt", 5)
        n, size = tc.purge_trash(self.root, self.now, 48)
        self.assertEqual((n, size), (1, 5))
        self.assertFalse((base / old).exists())
        self.assertTrue((base / new).exists())
        self.assertTrue((base / "not-a-batch").exists())

    def test_trash_itself_is_not_scanned(self):
        touch(self.root / tc.TRASH_DIR / "20200101-000000" / "__pycache__" / "a.pyc", 3)
        self.assertEqual(self.scan(), [])


class LogTests(Base):
    def stamp(self, hours_ago):
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.now - hours_ago * HOUR))

    def dated_log(self, name="bot.log", hours=(60, 40, 30, 1), age_s=3600):
        """Лог в формате бота: строки с датой, у второй - трейсбек без даты."""
        p = self.root / name
        lines = []
        for i, h in enumerate(hours):
            lines.append(f"{self.stamp(h)} | INFO  | main | событие {i}\n")
            if i == 1:
                lines.append("Traceback (most recent call last):\n  File x\n")
        p.write_text("".join(lines), encoding="utf-8")
        t = self.now - age_s
        os.utime(p, (t, t))
        return p

    def plain_log(self, size=1000, age_s=3600, name="plain.log"):
        p = self.root / name
        p.write_bytes(b"".join(b"line %04d\n" % i for i in range(size // 10)))
        t = self.now - age_s
        os.utime(p, (t, t))
        return p

    def trim(self, p, cfg=None, mode=None):
        with mock.patch.object(tc, "open_mode", return_value=mode):
            return tc.trim_log(p, cfg or tc.Cfg(), self.now)

    def test_defaults(self):
        cfg = tc.Cfg()
        self.assertEqual(cfg.log_hours, 36)
        self.assertEqual(cfg.log_max, int(1.5 * 1024 * 1024))

    def test_dated_log_keeps_only_last_36_hours(self):
        p = self.dated_log()
        self.assertTrue(self.trim(p))
        text = p.read_text(encoding="utf-8")
        self.assertNotIn("событие 0", text)
        self.assertNotIn("событие 1", text)
        self.assertNotIn("Traceback", text)      # трейсбек старой строки ушёл вместе с ней
        self.assertIn("событие 2", text)
        self.assertIn("событие 3", text)
        self.assertTrue(text.startswith(self.stamp(30)))

    def test_fresh_log_is_untouched_and_not_listed(self):
        p = self.dated_log(hours=(20, 10, 1))
        before = p.read_bytes()
        self.assertEqual(tc.log_plan(p, tc.Cfg(), self.now).drop, 0)
        self.assertEqual([i for i in self.scan() if i.cat == "log"], [])
        self.trim(p)
        self.assertEqual(p.read_bytes(), before)

    def test_hours_setting_changes_the_window(self):
        p = self.dated_log()
        self.trim(p, tc.Cfg(log_hours=12))
        text = p.read_text(encoding="utf-8")
        self.assertIn("событие 3", text)
        self.assertNotIn("событие 2", text)

    def test_log_entirely_older_than_window_is_emptied(self):
        p = self.dated_log(hours=(100, 90, 80))
        self.trim(p)
        self.assertEqual(p.read_bytes(), b"")

    def test_log_without_dates_falls_back_to_size(self):
        p = self.plain_log(1000)
        cfg = tc.Cfg(log_max=500, log_keep=200)
        self.assertTrue(self.trim(p, cfg))
        data = p.read_bytes()
        self.assertLessEqual(len(data), 200)
        self.assertTrue(data.startswith(b"line "))      # режем по границе строки
        self.assertTrue(data.endswith(b"line 0099\n"))

    def test_small_log_without_dates_is_untouched(self):
        p = self.plain_log(100)
        self.assertEqual(tc.log_plan(p, tc.Cfg(), self.now).drop, 0)

    def test_time_trim_can_be_switched_off(self):
        p = self.dated_log()
        self.assertEqual(tc.log_plan(p, tc.Cfg(log_hours=0), self.now).drop, 0)

    def test_scan_lists_stale_log_with_trim_action(self):
        self.dated_log()
        logs = [i for i in self.scan() if i.cat == "log"]
        self.assertEqual([(i.path.name, i.action) for i in logs], [("bot.log", "trim")])
        self.assertGreater(logs[0].size, 0)

    # ---- шум: строки успешных тестов (как в autogit.log) ----

    OK = "test_{n} (tests.test_mod.Case.test_{n}) ... ok\n"

    def noisy_log(self, name="autogit.log", ok=200, real=None, tail=""):
        real = real if real is not None else [
            "FAIL: test_bad (tests.test_mod.Case.test_bad)\n",
            "AssertionError: 1 != 2\n",
            "Ran 201 tests in 5.0s\n",
            "FAILED (failures=1)\n",
        ]
        body = []
        for i in range(ok):
            body.append(self.OK.format(n=i))
            if i == ok // 2:
                body.extend(real[:2])
        body.extend(real[2:])
        p = self.root / name
        p.write_text("".join(body) + tail, encoding="utf-8")
        t = self.now - 3600
        os.utime(p, (t, t))
        return p

    def test_noise_lines_removed_but_failures_and_summary_stay(self):
        p = self.noisy_log()
        self.assertTrue(self.trim(p))
        text = p.read_text(encoding="utf-8")
        self.assertNotIn("... ok", text)
        self.assertEqual(text, "FAIL: test_bad (tests.test_mod.Case.test_bad)\n"
                               "AssertionError: 1 != 2\n"
                               "Ran 201 tests in 5.0s\n"
                               "FAILED (failures=1)\n")

    def test_noise_removal_works_across_chunk_boundaries(self):
        # больше 1 МБ: файл читается несколькими кусками
        lines, expected = [], []
        for i in range(30000):
            lines.append(self.OK.format(n=i))
            if i % 1000 == 0:
                keep = f"real line {i}\n"
                lines.append(keep)
                expected.append(keep)
        p = self.root / "big.log"
        p.write_text("".join(lines), encoding="utf-8")
        self.assertGreater(p.stat().st_size, 1 << 20)
        self.assertTrue(self.trim(p, tc.Cfg(log_max=1 << 30)))
        self.assertEqual(p.read_text(encoding="utf-8"), "".join(expected))

    def test_unfinished_last_line_is_kept(self):
        p = self.noisy_log(ok=5, real=["Ran 5 tests\n"], tail="test_x (tests.m.C.test_x) ... ")
        self.trim(p)
        self.assertEqual(p.read_text(encoding="utf-8"),
                         "Ran 5 tests\ntest_x (tests.m.C.test_x) ... ")

    def test_keep_noise_flag_and_non_log_files(self):
        p = self.noisy_log()
        before = p.read_bytes()
        cfg = tc.make_cfg(self.root, args("--keep-noise"))
        self.assertFalse(cfg.noise)
        self.trim(p, cfg)
        self.assertEqual(p.read_bytes(), before)
        jl = self.root / "events.jsonl"          # в .jsonl шум не ищем
        jl.write_bytes(before)
        self.assertEqual([i for i in self.scan() if i.path.name == "events.jsonl"], [])

    def test_noise_does_not_trigger_needless_size_cut(self):
        # без дат; 1500 строк шума ~ 90 КБ > log_max, но после очистки остаётся мало
        p = self.noisy_log(ok=1500)
        self.trim(p, tc.Cfg(log_max=2000, log_keep=1000))
        self.assertTrue(p.read_text(encoding="utf-8").startswith("FAIL: test_bad"))

    def test_size_cut_still_applies_after_noise_removal(self):
        real = ["important line %04d\n" % i for i in range(300)]
        p = self.noisy_log(ok=50, real=real)
        self.trim(p, tc.Cfg(log_max=2000, log_keep=1000))
        data = p.read_bytes()
        self.assertLessEqual(len(data), 1000)
        self.assertNotIn(b"... ok", data)
        self.assertTrue(data.startswith(b"important line "))
        self.assertTrue(data.endswith(b"important line 0299\n"))

    def test_noise_with_dates_combines_time_cut_and_noise(self):
        p = self.root / "mix.log"
        old, new = self.stamp(50), self.stamp(2)
        p.write_text(f"{old} | old line\n{self.OK.format(n=1)}{new} | fresh line\n"
                     f"{self.OK.format(n=2)}Ran 2 tests\n", encoding="utf-8")
        self.trim(p)
        self.assertEqual(p.read_text(encoding="utf-8"), f"{new} | fresh line\nRan 2 tests\n")

    def test_scan_lists_noisy_log(self):
        self.noisy_log()
        logs = [i for i in self.scan() if i.cat == "log"]
        self.assertEqual([i.path.name for i in logs], ["autogit.log"])
        self.assertGreater(logs[0].size, 5000)


    def test_config_and_flag_for_hours(self):
        (self.root / "config.py").write_text("TRASH_LOG_HOURS = 12\n")
        self.assertEqual(tc.make_cfg(self.root, args()).log_hours, 12)
        self.assertEqual(tc.make_cfg(self.root, args("--log-hours", "5")).log_hours, 5)

    def test_plain_writer_is_left_alone(self):
        p = self.dated_log()
        before = p.read_bytes()
        self.assertFalse(self.trim(p, mode="plain"))
        self.assertEqual(p.read_bytes(), before)

    def test_unknown_writer_only_idle_logs_are_trimmed(self):
        busy = self.dated_log("busy.log", age_s=10)
        idle = self.dated_log("idle.log", age_s=tc.LOG_IDLE_S + 60)
        self.assertFalse(self.trim(busy, mode="unknown"))
        self.assertTrue(self.trim(idle, mode="unknown"))
        self.assertNotIn("событие 0", idle.read_text(encoding="utf-8"))
        self.assertIn("событие 0", busy.read_text(encoding="utf-8"))

    def test_open_mode_unknown_when_proc_unreadable(self):
        p = self.plain_log(10)
        with mock.patch.object(tc.os, "listdir") as ls:
            def fake(path):
                if path == "/proc":
                    return ["123", "456"]
                raise PermissionError(path)
            ls.side_effect = fake
            self.assertEqual(tc.open_mode(p), "unknown")


class RuntimeTests(Base):
    def test_watch_survives_pass_errors(self):
        a = args("--watch", "1")
        with mock.patch.object(tc, "run", side_effect=[RuntimeError("boom"), None]) as r, \
                mock.patch.object(tc.time, "sleep", side_effect=[None, KeyboardInterrupt]), \
                mock.patch("sys.stderr", new=StringIO()) as err:
            tc.loop(self.root, a, tc.Cfg())
        self.assertEqual(r.call_count, 2)
        self.assertIn("boom", err.getvalue())

    def test_single_pass_still_raises(self):
        with mock.patch.object(tc, "run", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                tc.loop(self.root, args(), tc.Cfg())

    @unittest.skipUnless(hasattr(os, "fork"), "нужен POSIX")
    def test_second_instance_is_refused(self):
        first = tc.acquire_lock(self.root)
        try:
            with self.assertRaises(BlockingIOError):
                tc.acquire_lock(self.root)
        finally:
            first.close()
        tc.acquire_lock(self.root).close()  # после освобождения снова можно

    def test_git_gc_not_more_than_once_a_day(self):
        git = self.root / ".git"
        git.mkdir()
        self.assertTrue(tc.gc_due(self.root, self.now))
        touch(git / tc.GC_MARK, 0, age_s=2 * HOUR, now=self.now)
        self.assertFalse(tc.gc_due(self.root, self.now))
        touch(git / tc.GC_MARK, 0, age_s=30 * HOUR, now=self.now)
        self.assertTrue(tc.gc_due(self.root, self.now))

    def test_clean_project_prints_nothing_when_quiet(self):
        self.assertEqual(self.run_main("-q"), "")


if __name__ == "__main__":
    unittest.main()


class PycacheKeepTests(Base):
    TAG = tc.sys.implementation.cache_tag

    def pyc(self, folder, mod, tag=None, size=10):
        return touch(self.root / folder / "__pycache__" / f"{mod}.{tag or self.TAG}.pyc", size)

    def test_live_cache_is_kept(self):
        touch(self.root / "pkg" / "a.py", 5)
        self.pyc("pkg", "a")
        self.assertEqual([i for i in self.scan() if i.cat == "pycache"], [])

    def test_orphan_cache_removed_live_one_kept(self):
        touch(self.root / "pkg" / "a.py", 5)
        self.pyc("pkg", "a")
        gone = self.pyc("pkg", "deleted_module")
        items = [i for i in self.scan() if i.cat == "pycache"]
        self.assertEqual([i.path for i in items], [gone])

    def test_dir_with_only_junk_goes_whole(self):
        self.pyc("pkg", "deleted_module")
        items = [i for i in self.scan() if i.cat == "pycache"]
        self.assertEqual([i.path.name for i in items], ["__pycache__"])

    def test_other_python_version_removed_only_if_fresh_exists(self):
        touch(self.root / "pkg" / "a.py", 5)
        touch(self.root / "pkg" / "b.py", 5)
        old_a = self.pyc("pkg", "a", tag="cpython-27")
        self.pyc("pkg", "a")                      # у a свежий есть: старый - мусор
        self.pyc("pkg", "b", tag="cpython-27")   # у b свежего нет: не трогаем
        items = [i for i in self.scan() if i.cat == "pycache"]
        self.assertEqual([i.path for i in items], [old_a])

    def test_run_removes_junk_and_keeps_live_cache(self):
        touch(self.root / "pkg" / "a.py", 5)
        live = self.pyc("pkg", "a")
        junk = self.pyc("pkg", "deleted_module")
        self.run_main()
        self.assertTrue(live.exists())
        self.assertFalse(junk.exists())


class ExtraBackupTests(Base):
    def test_media_and_dotfile_baks_are_listed_but_kept_by_default(self):
        touch(self.root / "assets" / "song.mp3.bak", 5, age_s=30 * DAY)
        touch(self.root / ".gitignore.bak", 5, age_s=30 * DAY)
        touch(self.root / "bot.db.bak", 5, age_s=30 * DAY)
        bak = {(i.path.name, i.action) for i in self.scan() if i.cat == "bak"}
        self.assertEqual(bak, {("song.mp3.bak", "keep"), (".gitignore.bak", "keep")})

    def test_patch_backup_dir_is_one_item(self):
        d = self.root / "backup_patch_20261205_065033"
        touch(d / "main.py", 7, age_s=30 * DAY)
        touch(d / "sub" / "x.py", 3, age_s=30 * DAY)
        touch(self.root / "backup_notes.txt", 1)
        items = [i for i in self.scan() if i.cat == "bak"]
        self.assertEqual([(i.path.name, i.size, i.action) for i in items],
                         [("backup_patch_20261205_065033", 10, "keep")])

    def test_old_patch_backup_dir_goes_to_trash_when_asked(self):
        d = self.root / "backup_patch_20261205_065033"
        touch(d / "main.py", 7, age_s=30 * DAY)
        self.run_main("--bak-days", "14")
        self.assertFalse(d.exists())
        moved = list((self.root / tc.TRASH_DIR).glob("*/backup_patch_20261205_065033/main.py"))
        self.assertEqual(len(moved), 1)

    def test_fresh_patch_backup_dir_stays(self):
        d = self.root / "backup_patch_20261205_065033"
        touch(d / "main.py", 7, age_s=60)
        self.run_main("--bak-days", "14")
        self.assertTrue((d / "main.py").exists())
