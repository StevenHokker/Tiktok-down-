import asyncio
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests import _stubs  # noqa: F401,E402

from fun_commands.tamagotchi import assets, engine, settings, store  # noqa: E402

HOUR = settings.TICK_SECONDS
T0 = 1_800_000_000


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old = (settings.DB_FILE, settings.ASSETS_DIR)
        settings.DB_FILE = self.tmp / "t.db"
        settings.ASSETS_DIR = self.tmp / "assets"
        store._schema_ready.discard(str(settings.DB_FILE))
        engine._alive.clear()

    def tearDown(self):
        settings.DB_FILE, settings.ASSETS_DIR = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pet(self, chat=-100, now=T0):
        row = engine.create_pet(chat, now=now, rng=random.Random(1))
        self.assertIsNotNone(row)
        return row

    def talk(self, chat, hour, users, per_user, now_base=T0, text=None):
        """Каждый из users пишет per_user разных сообщений внутри часа hour."""
        n = 0
        for u in users:
            for i in range(per_user):
                n += 1
                engine.record_message(chat, u, now_base + hour * HOUR + 10 + n,
                                      text or f"сообщение номер {u}-{i}-{hour}-{n}", now=now_base + (hour + 1) * HOUR)

    def hp(self, chat=-100):
        row = engine.current_pet(chat)
        return None if row is None else row["hp"]

    def hours_to_death(self, make_activity, limit=60, chat=-100):
        self.pet(chat)
        for h in range(limit):
            make_activity(h)
            engine.tick(T0 + (h + 1) * HOUR + 60)
            if engine.current_pet(chat) is None:
                return h + 1
        return None


class Balance(Base):
    def test_silence_kills_in_9_hours(self):
        self.assertEqual(self.hours_to_death(lambda h: None), 9)

    def test_very_low_kills_in_12_to_20_hours(self):
        # одно короткое сообщение в час: уровень very_low
        hrs = self.hours_to_death(lambda h: self.talk(-100, h, [1], 1))
        self.assertTrue(12 <= hrs <= 20, hrs)

    def test_low_activity_dies_within_a_day(self):
        hrs = self.hours_to_death(lambda h: self.talk(-100, h, [1, 2], 2))
        self.assertLessEqual(hrs, 24)

    def test_no_survival_for_days(self):
        self.assertLess(self.hours_to_death(lambda h: None), 24)

    def test_single_spammer_cannot_keep_pet_alive(self):
        hrs = self.hours_to_death(lambda h: self.talk(-100, h, [1], 150))
        self.assertIsNotNone(hrs)
        self.assertLessEqual(hrs, 24)

    def test_repeated_text_spam_counts_as_silence(self):
        self.pet()
        for h in range(3):
            self.talk(-100, h, [1], 100, text="ааааа спам")
            self.talk(-100, h, [2], 100, text="ааааа спам")
        res = engine.tick(T0 + 3 * HOUR + 60)
        # первое сообщение каждого засчитано, остальные нет: максимум very_low
        self.assertTrue(all(r["level"] in ("very_low", "none") for r in res))

    def test_forwards_and_stretched_letters_are_weak(self):
        a = engine.message_weight("ыыыыыыыыыыыыы")[1]
        b = engine.message_weight("привет всем", forwarded=True)[1]
        c = engine.message_weight("нормальное сообщение")[1]
        self.assertLess(a, c)
        self.assertLess(b, c)

    def test_active_chat_restores_hp(self):
        self.pet()
        with store.db() as conn:
            conn.execute("UPDATE pets SET hp=40")
        for h in range(12):
            self.talk(-100, h, [1, 2, 3, 4, 5], 12)      # «высокая» активность: +5 в час
        engine.tick(T0 + 4 * HOUR + 60)
        self.assertEqual(self.hp(), 60)                  # 40 + 4 * 5: здоровье растёт
        engine.tick(T0 + 12 * HOUR + 60)
        self.assertEqual(self.hp(), 100)

    def test_hp_never_above_100_or_below_0(self):
        self.pet()
        for h in range(5):
            self.talk(-100, h, list(range(1, 8)), 15)
        engine.tick(T0 + 5 * HOUR + 60)
        self.assertEqual(self.hp(), 100)

    def test_high_levels_need_several_people(self):
        self.assertEqual(engine.evaluate_activity({1: 1000})["level"], "low")
        self.assertIn(engine.evaluate_activity({1: 50, 2: 50})["level"], ("medium", "low"))
        self.assertEqual(engine.evaluate_activity({u: 20 for u in range(1, 6)})["level"], "very_high")
        self.assertEqual(engine.evaluate_activity({})["level"], "none")


class Intervals(Base):
    def test_hour_is_counted_once(self):
        self.pet()
        engine.tick(T0 + HOUR + 60)
        first = self.hp()
        engine.tick(T0 + HOUR + 120)
        engine.tick(T0 + HOUR + 180)
        self.assertEqual(self.hp(), first)
        with store.db() as conn:
            n = conn.execute("SELECT COUNT(*) FROM activity_stats").fetchone()[0]
        self.assertEqual(n, 1)

    def test_double_process_is_rejected(self):
        row = self.pet()
        with store.db() as conn:
            self.assertIsNotNone(engine._process_one(conn, row["id"], T0 + HOUR + 60))
            conn.execute("UPDATE pets SET last_tick=?", (T0,))      # имитация гонки: тот же час ещё раз
            self.assertIsNone(_try(engine._process_one, conn, row["id"], T0 + HOUR + 60))
        self.assertEqual(self.hp(), 88)

    def test_catch_up_uses_real_elapsed_time(self):
        self.pet()
        engine.tick(T0 + 4 * HOUR + 60)          # бот проснулся через 4 часа
        self.assertEqual(self.hp(), 100 - 4 * 12)

    def test_state_survives_restart(self):
        self.pet()
        self.talk(-100, 0, [1, 2], 5)
        engine.tick(T0 + HOUR + 60)
        before = dict(engine.current_pet(-100))
        engine._alive.clear()
        engine.init()
        self.assertEqual(dict(engine.current_pet(-100)), before)
        self.assertTrue(engine.chat_has_pet(-100))

    def test_downtime_is_not_punished(self):
        self.pet()
        engine.heartbeat(T0 + 60)
        engine.mark_startup(T0 + 6 * HOUR)       # бот лежал 6 часов
        engine.tick(T0 + 6 * HOUR + 60)
        self.assertEqual(self.hp(), 100)
        with store.db() as conn:
            skipped = conn.execute("SELECT COUNT(*) FROM activity_stats WHERE skipped=1").fetchone()[0]
        self.assertGreaterEqual(skipped, 5)

    def test_downtime_counts_when_configured(self):
        settings.COUNT_DOWNTIME = True
        try:
            self.pet()
            engine.heartbeat(T0 + 60)
            engine.mark_startup(T0 + 3 * HOUR)
            engine.tick(T0 + 3 * HOUR + 60)
            self.assertEqual(self.hp(), 100 - 36)
        finally:
            settings.COUNT_DOWNTIME = False


class Lifecycle(Base):
    def test_death_moves_pet_to_graveyard(self):
        self.pet()
        engine.tick(T0 + 9 * HOUR + 60)
        self.assertIsNone(engine.current_pet(-100))
        self.assertFalse(engine.chat_has_pet(-100))
        with store.db() as conn:
            dead = store.last_dead(conn, -100)
        self.assertEqual(dead["died_at"], T0 + 9 * HOUR)
        self.assertEqual(dead["notified"], 0)
        self.assertEqual(len(engine.pending_deaths()), 1)
        engine.mark_notified(dead["id"])
        self.assertEqual(len(engine.pending_deaths()), 0)

    def test_new_pet_after_death_and_no_resurrection(self):
        self.pet()
        engine.tick(T0 + 9 * HOUR + 60)
        again = engine.create_pet(-100, now=T0 + 10 * HOUR, rng=random.Random(2))
        self.assertIsNotNone(again)
        with store.db() as conn:
            self.assertEqual(len(store.graveyard(conn, -100)), 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM pets").fetchone()[0], 1)

    def test_one_living_pet_per_chat(self):
        self.pet()
        self.assertIsNone(engine.create_pet(-100, now=T0, rng=random.Random(3)))

    def test_chats_are_independent(self):
        self.pet(-1)
        self.pet(-2)
        self.talk(-1, 0, [1, 2, 3, 4], 15)
        engine.tick(T0 + HOUR + 60)
        self.assertEqual(self.hp(-1), 100)
        self.assertEqual(self.hp(-2), 88)

    def test_xp_stage_level_and_no_max_hp_bonus(self):
        self.assertEqual(engine.stage_for_xp(0), "egg")
        self.assertEqual(engine.stage_for_xp(60), "baby")
        self.assertEqual(engine.stage_for_xp(400), "teen")
        self.assertEqual(engine.stage_for_xp(1500), "adult")
        self.assertEqual(engine.stage_for_xp(99999), "elder")
        self.assertLess(engine.level_for_xp(60), engine.level_for_xp(4000))
        self.pet()
        with store.db() as conn:
            conn.execute("UPDATE pets SET xp=5000")
        engine.tick(T0 + 9 * HOUR + 60)                 # старейшина без общения всё равно умирает
        self.assertIsNone(engine.current_pet(-100))

    def test_activity_gives_xp(self):
        self.pet()
        self.talk(-100, 0, [1, 2, 3, 4], 15)
        engine.tick(T0 + HOUR + 60)
        self.assertGreater(engine.current_pet(-100)["xp"], 0)

    def test_state_bands(self):
        want = {100: "healthy", 80: "healthy", 79: "sad", 60: "sad", 59: "weak", 40: "weak",
                39: "sick", 20: "sick", 19: "dying", 1: "dying", 0: "dead"}
        for hp, state in want.items():
            self.assertEqual(engine.state_for_hp(hp), state, hp)

    def test_interactions_do_not_change_pet(self):
        row = self.pet()
        before = dict(engine.current_pet(-100))
        for kind in ("feed", "pet", "play"):
            engine.add_interaction(-100, row["id"], 7, kind, now=T0 + 5)
        self.assertEqual(dict(engine.current_pet(-100)), before)
        with store.db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM interactions").fetchone()[0], 3)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM activity").fetchone()[0], 0)
        engine.tick(T0 + HOUR + 60)
        self.assertEqual(self.hp(), 88)          # кормление не спасло


class Names(Base):
    def test_names_come_from_list_and_bound_looks(self):
        names, looks = engine.load_names()
        self.assertEqual(len(names), 13)
        self.assertEqual(looks["домино"], "domino")
        self.assertEqual(looks["=PPaws== v0idc6t"], "paws")

    def test_bound_look_is_applied_and_kept(self):
        real = Path(__file__).resolve().parents[1] / "fun_commands" / "tamagotchi" / "assets"
        shutil.copytree(real, settings.ASSETS_DIR)
        got = {}
        for i in range(400):
            row = engine.create_pet(-1000 - i, now=T0, rng=random.Random(i))
            got.setdefault(row["name"], set()).add(row["look"])
        self.assertEqual(got["домино"], {"domino"})
        self.assertEqual(got["=PPaws== v0idc6t"], {"paws"})
        others = set().union(*[v for k, v in got.items() if k not in ("домино", "=PPaws== v0idc6t")])
        self.assertFalse(others & {"domino", "paws"})
        names, _ = engine.load_names()
        self.assertTrue(set(got) <= set(names))

    def test_names_unique_among_living_then_repeat(self):
        names, _ = engine.load_names()
        seen = []
        for i in range(len(names)):
            seen.append(engine.create_pet(-2000 - i, now=T0, rng=random.Random(i))["name"])
        self.assertEqual(sorted(seen), sorted(names))
        extra = engine.create_pet(-3000, now=T0, rng=random.Random(5))      # все заняты: повтор разрешён
        self.assertIn(extra["name"], names)


class Assets(Base):
    def make(self, *files):
        folder = settings.ASSETS_DIR / "v"
        folder.mkdir(parents=True)
        for name in files:
            (folder / name).write_bytes(b"x")

    def test_nearest_image_fallback(self):
        self.make("base.png", "adult.png", "baby_sick.png", "dead.png", "feed.png")
        self.assertEqual(assets.find_image("v", "adult", "healthy").path.name, "adult.png")
        self.assertEqual(assets.find_image("v", "baby", "sick").path.name, "baby_sick.png")
        self.assertEqual(assets.find_image("v", "elder", "dead").path.name, "dead.png")
        self.assertEqual(assets.find_image("v", "adult", "healthy", "feed").path.name, "feed.png")
        self.assertEqual(assets.find_image("v", "adult", "healthy", "play").path.name, "adult.png")

    def test_missing_files_use_placeholder(self):
        self.assertTrue(assets.find_image("нет-такого", "adult", "healthy").procedural)
        self.assertTrue(assets.find_image("blob_mint", "baby", "sick", "pet").procedural)
        self.make("base.png")
        self.assertTrue(assets.find_image("v", "egg", "healthy").procedural)   # яйцо ещё не нарисовано

    def test_pool_has_builtin_without_files(self):
        self.assertEqual(set(assets.random_pool()), set(assets.BUILTIN_LOOKS))


class Collector(Base):
    def test_other_chats_not_recorded(self):
        self.pet(-1)
        self.assertIsNone(engine.record_message(-2, 5, T0 + 5, "привет", now=T0 + 10))
        self.assertIsNotNone(engine.record_message(-1, 5, T0 + 5, "привет", now=T0 + 10))

    def test_repeat_is_zero_weight(self):
        self.pet()
        self.assertGreater(engine.record_message(-100, 1, T0 + 5, "Привет, как дела", now=T0 + 10), 0)
        self.assertEqual(engine.record_message(-100, 1, T0 + 6, "привет как дела!!!", now=T0 + 10), 0)
        self.assertGreater(engine.record_message(-100, 2, T0 + 7, "привет как дела", now=T0 + 10), 0)


def _try(func, *args):
    try:
        return func(*args)
    except Exception:
        return None


class Rendering(Base):
    def view(self, **kw):
        base = {"name": "тест", "look": "blob_mint", "stage": "baby", "state": "healthy", "hp": 100,
                "xp": 70, "level": 2, "age": 4000}
        base.update(kw)
        return base

    def test_cards_render_for_all_stages_states_actions(self):
        try:
            from fun_commands.tamagotchi import render
        except ImportError:
            self.skipTest("нет Pillow")
        for stage in settings.STAGES:
            for _, state in settings.STATE_BANDS:
                for action in (None, "feed", "pet", "play"):
                    data = render.render_card(self.view(stage=stage, state=state, hp=50), action)
                    self.assertTrue(data.startswith(b"\x89PNG"))

    def test_broken_or_missing_image_file_does_not_crash(self):
        try:
            from fun_commands.tamagotchi import render
        except ImportError:
            self.skipTest("нет Pillow")
        folder = settings.ASSETS_DIR / "битый"
        folder.mkdir(parents=True)
        (folder / "base.png").write_bytes(b"not an image")
        data = render.render_card(self.view(look="битый", stage="adult"))
        self.assertTrue(data.startswith(b"\x89PNG"))
        data = render.render_card(self.view(look="нет-папки", stage="adult"))
        self.assertTrue(data.startswith(b"\x89PNG"))


class Handlers(Base):
    """Проверка живых обработчиков на заглушках Telethon."""

    def test_handlers_register(self):
        from fun_commands.tamagotchi import register_tamagotchi

        class Client:
            def __init__(self):
                self.handlers = []

            def on(self, ev):
                def deco(fn):
                    self.handlers.append((ev, fn))
                    return fn
                return deco

        client = Client()
        register_tamagotchi(client)
        self.assertEqual(len(client.handlers), 3)


if __name__ == "__main__":
    unittest.main()
