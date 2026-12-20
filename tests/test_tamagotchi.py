import asyncio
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
    # «час» в тестах = один расчёт (settings.TICK_SECONDS, сейчас 20 минут).
    def test_silence_kills_in_5_ticks(self):
        self.assertEqual(self.hours_to_death(lambda h: None), 5)          # 100 минут тишины

    def test_very_low_kills_in_6_to_10_ticks(self):
        # одно короткое сообщение за расчёт: уровень very_low
        hrs = self.hours_to_death(lambda h: self.talk(-100, h, [1], 1))
        self.assertTrue(6 <= hrs <= 10, hrs)

    def test_low_activity_dies_within_5_hours(self):
        # один человек пишет немного: «низкая» активность, около 4 часов
        hrs = self.hours_to_death(lambda h: self.talk(-100, h, [1], 3))
        self.assertLessEqual(hrs * settings.TICK_SECONDS, 5 * 3600)

    def test_no_survival_for_hours(self):
        self.assertLessEqual(self.hours_to_death(lambda h: None) * settings.TICK_SECONDS, 2 * 3600)

    def test_death_is_much_faster_than_recovery(self):
        self.assertGreaterEqual(abs(settings.HP_DELTA["none"]), 3 * settings.HP_DELTA["very_high"])
        self.assertEqual(settings.TICK_SECONDS, 20 * 60)

    def test_single_spammer_cannot_keep_pet_alive(self):
        hrs = self.hours_to_death(lambda h: self.talk(-100, h, [1], 150))
        self.assertIsNotNone(hrs)
        self.assertLessEqual(hrs * settings.TICK_SECONDS, 5 * 3600)

    def test_repeated_text_spam_counts_as_silence(self):
        self.pet()
        for h in range(3):
            self.talk(-100, h, [1], 100, text="ааааа спам")
            self.talk(-100, h, [2], 100, text="ааааа спам")
        res = engine.tick(T0 + 3 * HOUR + 60)
        # первое сообщение каждого засчитано, остальные нет: максимум very_low
        self.assertTrue(all(r["level"] in ("low", "very_low", "none") for r in res))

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
            self.talk(-100, h, [1, 2, 3, 4, 5], 12)      # «очень высокая» активность
        engine.tick(T0 + 4 * HOUR + 60)
        self.assertEqual(self.hp(), 40 + 4 * settings.HP_DELTA["very_high"])      # здоровье растёт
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
        self.assertEqual(self.hp(), 100 + settings.HP_DELTA["none"])

    def test_catch_up_uses_real_elapsed_time(self):
        self.pet()
        engine.tick(T0 + 4 * HOUR + 60)          # бот проснулся через 4 часа
        self.assertEqual(self.hp(), 100 + 4 * settings.HP_DELTA["none"])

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
            self.assertEqual(self.hp(), 100 + 3 * settings.HP_DELTA["none"])
        finally:
            settings.COUNT_DOWNTIME = False


class Lifecycle(Base):
    def test_death_moves_pet_to_graveyard(self):
        self.pet()
        engine.tick(T0 + 5 * HOUR + 60)
        self.assertIsNone(engine.current_pet(-100))
        self.assertFalse(engine.chat_has_pet(-100))
        with store.db() as conn:
            dead = store.last_dead(conn, -100)
        self.assertEqual(dead["died_at"], T0 + 5 * HOUR)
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
        self.assertEqual(self.hp(-2), 100 + settings.HP_DELTA["none"])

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
        self.assertEqual(self.hp(), 100 + settings.HP_DELTA["none"])          # кормление не спасло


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


class Kill(Base):
    def test_kill_pet_moves_to_graveyard_without_second_notice(self):
        row = self.pet()
        view = engine.kill_pet(-100, now=T0 + 500)
        self.assertEqual(view["name"], row["name"])
        self.assertEqual(view["state"], "dead")
        self.assertTrue(view["killed"])
        self.assertIsNone(engine.current_pet(-100))
        self.assertFalse(engine.chat_has_pet(-100))
        with store.db() as conn:
            dead = store.last_dead(conn, -100)
        self.assertEqual(dead["died_at"], T0 + 500)
        self.assertEqual(dead["notified"], 1)                 # цикл не пришлёт вторую весть о смерти
        self.assertEqual(engine.pending_deaths(), [])

    def test_kill_without_pet_returns_none(self):
        self.assertIsNone(engine.kill_pet(-100))

    def test_new_pet_can_be_made_after_kill(self):
        self.pet()
        engine.kill_pet(-100)
        self.assertIsNotNone(engine.create_pet(-100, now=T0 + 10, rng=random.Random(4)))

    def test_report_text_is_gory_and_names_the_pet(self):
        from fun_commands.tamagotchi import texts
        view = {"name": "Борька", "age": 4000, "level": 3, "stage": "teen"}
        for story in texts.KILL_STORIES:
            self.assertIn("{name}", story)
        text = texts.kill_report(view)
        self.assertIn("Борька", text)
        self.assertIn("убит", text)


class KillCommand(Base):
    """/killpet: убивает только по команде создателя."""

    class Client:
        def __init__(self, me=1):
            self.me, self.sent = me, []

        async def get_me(self):
            return type("Me", (), {"id": self.me})()

        async def send_message(self, chat, text, reply_to=None):
            self.sent.append(text)

        async def send_file(self, chat, f, caption=None, reply_to=None):
            self.sent.append(caption)

    class Event:
        def __init__(self, sender, out=False, chat=-100):
            self.is_group, self.out, self.sender_id, self.chat_id, self.id = True, out, sender, chat, 7

    def kill(self, event, client):
        from fun_commands.tamagotchi import bot
        bot._owner_id = None
        asyncio.run(bot._kill_command(client, event))

    def test_owner_kills(self):
        try:
            from fun_commands.tamagotchi import render  # noqa: F401
        except ImportError:
            self.skipTest("нет Pillow")
        self.pet()
        client = self.Client()
        self.kill(self.Event(sender=1, out=True), client)
        self.assertIsNone(engine.current_pet(-100))
        self.assertTrue(any("убит" in (t or "") for t in client.sent))

    def test_owner_by_id_kills(self):
        self.pet()
        client = self.Client(me=1)
        self.kill(self.Event(sender=1), client)
        self.assertIsNone(engine.current_pet(-100))

    def test_stranger_cannot_kill(self):
        self.pet()
        client = self.Client(me=1)
        self.kill(self.Event(sender=5), client)
        self.assertIsNotNone(engine.current_pet(-100))
        self.assertEqual(client.sent, [])

    def test_no_pet_message(self):
        from fun_commands.tamagotchi import texts
        client = self.Client()
        self.kill(self.Event(sender=1, out=True), client)
        self.assertEqual(client.sent, [texts.NO_PET_TO_KILL])


class Evolution(Base):
    def test_stage_change_is_queued_once(self):
        row = self.pet()
        with store.db() as conn:
            conn.execute("UPDATE pets SET xp=55")
        self.talk(-100, 0, [1, 2, 3, 4, 5], 12)         # много опыта: яйцо станет малышом
        engine.tick(T0 + HOUR + 60)
        evos = engine.pending_evolutions()
        self.assertEqual([(e["pet_id"], e["stage"]) for e in evos], [(row["id"], "baby")])
        engine.tick(T0 + HOUR + 120)                      # тот же интервал повторно не считается
        self.assertEqual(len(engine.pending_evolutions()), 1)
        engine.mark_evolution_notified(evos[0]["id"])
        self.assertEqual(engine.pending_evolutions(), [])

    def test_no_evolution_without_stage_change(self):
        self.pet()
        self.talk(-100, 0, [1, 2, 3, 4, 5], 12)
        engine.tick(T0 + HOUR + 60)
        self.assertEqual(engine.pending_evolutions(), [])

    def test_texts(self):
        from fun_commands.tamagotchi import texts
        self.assertEqual(texts.evolution_text("Борька", "baby"), "🐣 Питомец Борька вылупился!")
        self.assertEqual(texts.evolution_text("Борька", "teen"), "🌱 Питомец Борька вырос! Теперь он подросток!")
        self.assertIn("старейшина", texts.evolution_text("Борька", "elder"))

    def test_notifier_sends_and_marks(self):
        from fun_commands.tamagotchi import bot
        row = self.pet()
        with store.db() as conn:
            conn.execute("UPDATE pets SET xp=55")
        self.talk(-100, 0, [1, 2, 3, 4, 5], 12)
        engine.tick(T0 + HOUR + 60)
        client = KillCommand.Client()
        asyncio.run(bot._notify_evolutions(client))
        self.assertTrue(any("вылупился" in (t or "") for t in client.sent))
        self.assertEqual(engine.pending_evolutions(), [])


class Graveyard(Base):
    def test_empty(self):
        from fun_commands.tamagotchi import texts
        self.assertEqual(texts.graveyard_text([]), texts.GRAVEYARD_EMPTY)

    def test_lists_dead_pets_with_record(self):
        from fun_commands.tamagotchi import texts
        self.pet(-100, now=T0)
        engine.kill_pet(-100, now=T0 + 3600)
        engine.create_pet(-100, now=T0 + 4000, rng=random.Random(7))
        engine.kill_pet(-100, now=T0 + 4000 + 86400)
        text = texts.graveyard_text(engine.graveyard_rows(-100))
        self.assertIn("Похоронено: 2", text)
        self.assertIn("рекорд", text)
        self.assertIn("1 д", text)

    def test_command_replies(self):
        from fun_commands.tamagotchi import bot
        self.pet()
        engine.kill_pet(-100)
        client = KillCommand.Client()
        asyncio.run(bot._graveyard_command(client, KillCommand.Event(sender=5)))
        self.assertTrue(client.sent and "Кладбище" in client.sent[0])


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
        # Полный перебор 5 × 6 × 4 = 120 карточек занимал ~100 с. Действие выбираем со сдвигом (i + j) % 4:
        # так в 30 карточках встречается каждая пара стадия–состояние, стадия–действие и состояние–действие.
        actions = (None, "feed", "pet", "play")
        for i, stage in enumerate(settings.STAGES):
            for j, (_, state) in enumerate(settings.STATE_BANDS):
                action = actions[(i + j) % len(actions)]
                data = render.render_card(self.view(stage=stage, state=state, hp=50), action)
                self.assertTrue(data.startswith(b"\x89PNG"), (stage, state, action))

    def test_every_name_has_its_own_known_character(self):
        names, looks = engine.load_names()
        for name in names:
            self.assertIn(name, looks)
            real = Path(__file__).resolve().parents[1] / "fun_commands" / "tamagotchi" / "assets" / looks[name]
            self.assertTrue(looks[name] in assets.CHARACTER_LOOKS or real.is_dir(), name)   # персонаж или своя картинка
        self.assertFalse(set(assets.CHARACTER_LOOKS) & set(assets.random_pool()))   # в случайный выбор не попадают

    def test_every_character_renders_in_all_stages(self):
        try:
            from fun_commands.tamagotchi import render
        except ImportError:
            self.skipTest("нет Pillow")
        # Все 55 пар «персонаж × стадия» проверяем на самом существе (рисуется за ~0,2 с), а целую карточку
        # (комната + панель, ~1,3 с) рисуем по одной на персонажа, сдвигая стадию: раньше было 55 карточек.
        for i, look in enumerate(assets.CHARACTER_LOOKS):
            for stage in settings.STAGES:
                tile = render.make_tile(self.view(look=look, stage=stage, state="sick", hp=30), "pet")
                self.assertEqual(tile.size, (render.TILE, render.TILE), (look, stage))
                self.assertIsNotNone(tile.getbbox(), (look, stage))        # существо не пустое
            stage = settings.STAGES[i % len(settings.STAGES)]
            data = render.render_card(self.view(look=look, stage=stage, state="sick", hp=30), "pet")
            self.assertTrue(data.startswith(b"\x89PNG"), (look, stage))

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
        self.assertEqual(len(client.handlers), 5)       # карточка, действия, /killpet, /кладбище, сбор активности


DAY = 86400


def _balance_tool():
    """Симулятор баланса из tools/ (там не пакет, грузим по пути)."""
    import importlib.util
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "tamagotchi_balance.py")
    spec = importlib.util.spec_from_file_location("tamagotchi_balance", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AgeDifficulty(Base):
    """Чем старше питомец, тем труднее. Всё считается только из возраста и активности чата."""

    def test_newborn_table_is_untouched(self):
        for level in settings.LEVEL_ORDER:
            self.assertEqual(engine.hp_delta_for(level, 0), settings.HP_DELTA[level], level)
        self.assertEqual(engine.activity_rules(0), [(n, float(sc), u) for n, sc, u in settings.ACTIVITY_RULES])
        self.assertEqual(engine.evaluate_activity({1: 3.0, 2: 3.0, 3: 3.0}), engine.evaluate_activity({1: 3.0, 2: 3.0, 3: 3.0}, 0))

    def test_requirements_grow_nonlinearly(self):
        days = list(range(0, 31, 5))
        mult = [engine.age_params(d * DAY)["score"] for d in days]
        steps = [b - a for a, b in zip(mult, mult[1:])]
        self.assertTrue(all(s > 0 for s in steps))
        self.assertTrue(all(b > a for a, b in zip(steps, steps[1:])), steps)       # рост ускоряется
        self.assertLess(engine.age_params(1 * DAY)["score"], 1.2)                  # в первые сутки почти не заметно
        self.assertGreater(engine.age_params(10 * DAY)["score"], 4.0)
        self.assertGreater(engine.age_params(30 * DAY)["score"], 20.0)

    def test_losses_grow_and_recovery_shrinks(self):
        for level in settings.LEVEL_ORDER:
            last = engine.hp_delta_for(level, 0)
            for d in (1, 3, 5, 7, 10, 15, 20, 30):
                now = engine.hp_delta_for(level, d * DAY)
                self.assertLessEqual(now, last, (level, d))
                last = now
        for d in (0, 5, 10, 20, 30):
            self.assertLess(engine.hp_delta_for("low", d * DAY), 0, d)             # нехватка активности всегда стоит HP
            self.assertGreaterEqual(engine.hp_delta_for("very_high", d * DAY), 0, d)
        self.assertLessEqual(engine.hp_delta_for("low", 20 * DAY), 3 * settings.HP_DELTA["low"])
        self.assertLessEqual(engine.hp_delta_for("very_high", 20 * DAY), 0.4 * settings.HP_DELTA["very_high"])

    def test_old_pet_stops_recovering_on_ordinary_activity(self):
        self.assertEqual(engine.hp_delta_for("medium", 10 * DAY), 0)
        self.assertEqual(engine.hp_delta_for("medium", 30 * DAY), 0)
        self.assertGreater(engine.hp_delta_for("none", 20 * DAY), -100)            # тишина уже почти мгновенная смерть
        self.assertLessEqual(engine.hp_delta_for("none", 20 * DAY), -60)

    def test_same_chat_gets_harder_every_week(self):
        chat = {u: 3.0 for u in (1, 2, 3, 4)}
        order = settings.LEVEL_ORDER
        levels = [order.index(engine.evaluate_activity(chat, d * DAY)["level"]) for d in (0, 3, 7, 14, 30)]
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(engine.evaluate_activity(chat, 0)["level"], "high")
        self.assertGreater(levels[-1], levels[0] + 1)

    def test_need_summary_is_readable_and_grows(self):
        self.assertEqual(engine.need_summary(0), (3, 2))
        prev = (0, 0)
        for d in (0, 5, 10, 20, 30):
            cur = engine.need_summary(d * DAY)
            self.assertGreaterEqual(cur[0], prev[0])
            self.assertGreaterEqual(cur[1], prev[1])
            prev = cur

    def test_tick_uses_real_age(self):
        for age_days, grows in ((0, True), (12, False)):
            chat = -300 - age_days
            engine.create_pet(chat, now=T0, rng=random.Random(1))
            with store.db() as conn:
                conn.execute("UPDATE pets SET born_at=?, hp=50 WHERE chat_id=?", (T0 - age_days * DAY, chat))
            self.talk(chat, 0, [1, 2, 3], 3)
            engine.tick(T0 + HOUR + 60)
            hp = engine.current_pet(chat)["hp"]
            self.assertEqual(hp > 50, grows, (age_days, hp))

    def test_xp_does_not_make_life_harder(self):
        """Опыт меняет только стадию. Требования зависят от возраста, а не от накопленного опыта."""
        chat = -400
        engine.create_pet(chat, now=T0, rng=random.Random(1))
        with store.db() as conn:
            conn.execute("UPDATE pets SET xp=9000, hp=50 WHERE chat_id=?", (chat,))
        self.talk(chat, 0, [1, 2, 3], 3)
        engine.tick(T0 + HOUR + 60)
        self.assertGreater(engine.current_pet(chat)["hp"], 50)


class Survival(Base):
    """Выживание как математика активности: никакой рулетки, но месяц возможен."""

    def test_a_month_is_mathematically_possible(self):
        # Экстремальная активность 24/7: 30 человек по 12 сообщений за 20 минут.
        per_user = {u: 12.0 for u in range(30)}
        hp = settings.START_HP
        for t in range(31 * 72):
            age = t * settings.TICK_SECONDS + settings.TICK_SECONDS / 2.0
            level = engine.evaluate_activity(per_user, age)["level"]
            hp = min(settings.MAX_HP, hp + engine.hp_delta_for(level, age))
            self.assertEqual(hp, settings.MAX_HP, (t, level))
        medium = dict((n, sc) for n, sc, _ in engine.activity_rules(30 * DAY))["medium"]
        self.assertLess(medium, 30 * settings.USER_CAP)                    # порог месячного питомца достижим для 30 человек

    def test_every_age_is_survivable_in_principle(self):
        """Требование на любом возрасте до 40 суток достижимо набором людей, а не недостижимо по формуле."""
        for d in range(0, 41):
            _, score, users = engine.survival_hint(d * DAY)
            self.assertLess(score, 60 * settings.USER_CAP, d)
            self.assertLessEqual(users, 60, d)

    def test_no_randomness_in_the_rules(self):
        import inspect
        for fn in (engine.evaluate_activity, engine.hp_delta_for, engine.age_params, engine.activity_rules, engine._process_one):
            self.assertNotIn("random", inspect.getsource(fn), fn.__name__)
        chat = {1: 4.0, 2: 2.0, 3: 5.0}
        self.assertEqual([engine.evaluate_activity(chat, d * DAY) for d in (0, 9, 20)],
                         [engine.evaluate_activity(chat, d * DAY) for d in (0, 9, 20)])

    def test_ten_days_is_exceptional_and_fifteen_extremely_rare(self):
        tool = _balance_tool()
        strong = [("очень активный", 40, 90)]
        extreme = [("экстремальный", 60, 250)]
        busy = tool.survival_table(trials=40, seed=1, profiles=[("активный чат", 25, 45)])[0]
        very = tool.survival_table(trials=40, seed=1, profiles=strong)[0]
        top = tool.survival_table(trials=40, seed=1, profiles=extreme)[0]
        self.assertEqual(busy[4][10], 0.0)                         # просто оживлённый чат до 10 суток не доживает
        self.assertLessEqual(very[4][10], 0.10)                    # очень активный: 10 суток исключительны
        self.assertLessEqual(very[4][15], 0.05)
        self.assertGreater(top[4][10], 0.5)                        # экстремальный чат до 10 суток дотягивает
        self.assertLessEqual(top[4][15], 0.30)                     # но 15 суток уже крайне редки
        self.assertLessEqual(top[4][20], 0.05)

    def test_old_age_is_life_on_the_edge(self):
        tool = _balance_tool()
        row = tool.survival_table(trials=120, seed=1, profiles=[("активный чат", 25, 45)])[0]
        self.assertIsNotNone(row[5])
        self.assertGreater(row[5], 0.2)                            # дожившие до 7 суток проводят у смерти немалую долю времени


class Care(Base):
    """/покормить, /погладить, /поиграть: немного опыта, красота и кулдаун. Здоровье не трогают."""

    def setHp(self, hp):
        with store.db() as conn:
            conn.execute("UPDATE pets SET hp=?", (hp,))

    def test_xp_only_and_cooldown(self):
        self.pet()
        self.setHp(50)
        res = engine.interact(-100, 7, "feed", now=T0 + 5)
        self.assertEqual((res["status"], res["xp_gain"]), ("ok", 1))
        row = engine.current_pet(-100)
        self.assertEqual((row["hp"], row["xp"]), (50, 1))
        res = engine.interact(-100, 7, "feed", now=T0 + 100)
        self.assertEqual(res["status"], "cooldown")
        self.assertEqual(res["wait"], settings.ACTION_COOLDOWN - 95)
        self.assertEqual(engine.current_pet(-100)["xp"], 1)                # во время кулдауна ничего не меняется
        self.assertEqual(engine.interact(-100, 7, "feed", now=T0 + 5 + settings.ACTION_COOLDOWN)["status"], "ok")

    def test_health_depends_only_on_chat_activity(self):
        self.pet()
        self.setHp(37)
        for kind in ("feed", "pet", "play"):
            engine.interact(-100, 7, kind, now=T0 + 5)
        self.assertEqual(engine.current_pet(-100)["hp"], 37)

    def test_actions_cool_down_independently(self):
        self.pet()
        for kind in ("feed", "pet", "play"):
            self.assertEqual(engine.interact(-100, 7, kind, now=T0 + 5)["status"], "ok", kind)
        self.assertEqual(engine.current_pet(-100)["xp"], sum(settings.ACTION_XP.values()))

    def test_cooldown_is_shared_by_default_and_per_user_on_request(self):
        self.pet()
        self.assertEqual(engine.interact(-100, 7, "pet", now=T0 + 5)["status"], "ok")
        self.assertEqual(engine.interact(-100, 8, "pet", now=T0 + 6)["status"], "cooldown")
        settings.COOLDOWN_PER_USER = True
        try:
            self.assertEqual(engine.interact(-100, 8, "pet", now=T0 + 6)["status"], "ok")
            self.assertEqual(engine.interact(-100, 8, "pet", now=T0 + 7)["status"], "cooldown")
        finally:
            settings.COOLDOWN_PER_USER = False

    def test_effects_are_laughably_small(self):
        for xp in settings.ACTION_XP.values():
            self.assertLessEqual(xp, 3)
        self.assertGreaterEqual(settings.ACTION_COOLDOWN, 3600)

    def test_no_pet(self):
        self.assertEqual(engine.interact(-999, 7, "feed", now=T0)["status"], "no_pet")

    def test_care_xp_can_trigger_evolution(self):
        row = self.pet()
        with store.db() as conn:
            conn.execute("UPDATE pets SET xp=59")
        engine.interact(-100, 7, "feed", now=T0 + 5)
        self.assertEqual([(e["pet_id"], e["stage"]) for e in engine.pending_evolutions()], [(row["id"], "baby")])

    def test_bot_replies_with_bonus_then_cooldown(self):
        from fun_commands.tamagotchi import bot
        self.pet()
        self.setHp(50)
        sent = []

        class Client:
            async def send_message(self, chat, text, reply_to=None):
                sent.append(text)

            async def send_file(self, chat, f, caption=None, reply_to=None, **kw):
                sent.append(caption)

        class Event:
            is_group, chat_id, id, sender_id = True, -100, 5, 7
            pattern_match = type("M", (), {"group": lambda self, i: "покормить"})()

        asyncio.run(bot._interact(Client(), Event()))
        asyncio.run(bot._interact(Client(), Event()))
        self.assertIn("+1", sent[0])
        self.assertIn("пока не готов", sent[1])

    def test_animation_can_be_switched_off(self):
        from fun_commands.tamagotchi import bot
        names = []

        class Client:
            async def send_file(self, chat, f, caption=None, reply_to=None, **kw):
                names.append(f.name)

            async def send_message(self, chat, text, reply_to=None):
                names.append("text")

        view = Rendering.view(Rendering, stage="adult", xp=2000, id=1)
        settings.ANIM_ENABLED = False
        try:
            asyncio.run(bot._send_action(Client(), -100, view, "x", 1, "pet", (0, 1)))
        finally:
            settings.ANIM_ENABLED = True
        self.assertIn(names[0], ("pet.jpg", "text"))


class Notices(Base):
    """Редкие уведомления о самочувствии."""

    NOTE = {"kind": "warn", "hp": 33, "stage": "elder", "need_msgs": 19, "need_users": 7}

    def decide(self, hp, now, xp=0):
        with store.db() as conn:
            return engine._decide_notice(conn, 1, hp, xp, now)

    def test_healthy_is_quiet(self):
        self.assertIsNone(self.decide(90, T0))
        self.assertIsNone(self.decide(65, T0 + 10))

    def test_once_per_episode(self):
        h = 3600
        self.assertEqual(self.decide(35, T0), "warn")
        self.assertIsNone(self.decide(30, T0 + 5 * h))                   # то же состояние: молчим
        self.assertEqual(self.decide(15, T0 + 6 * h), "crit")
        self.assertIsNone(self.decide(10, T0 + 12 * h))
        self.assertIsNone(self.decide(45, T0 + 13 * h))                  # ещё не оправился
        self.assertEqual(self.decide(65, T0 + 14 * h), "recover")
        self.assertIsNone(self.decide(70, T0 + 15 * h))
        self.assertEqual(self.decide(35, T0 + 20 * h), "warn")           # новый эпизод

    def test_gaps_between_messages(self):
        self.assertEqual(self.decide(35, T0), "warn")
        self.assertIsNone(self.decide(15, T0 + 600))                     # слишком скоро для критического
        self.assertEqual(self.decide(15, T0 + settings.NOTICE_CRIT_GAP), "crit")

    def test_recovery_needs_a_warning_first(self):
        self.assertIsNone(self.decide(70, T0))

    def test_tick_carries_notice(self):
        self.pet()
        with store.db() as conn:
            conn.execute("UPDATE pets SET hp=55")
        res = engine.tick(T0 + HOUR + 60)
        self.assertEqual(res[-1]["notice"]["kind"], "warn")
        self.assertEqual(res[-1]["notice"]["hp"], 35)
        self.assertIn("need_msgs", res[-1]["notice"])
        self.assertIn("need_users", res[-1]["notice"])
        res = engine.tick(T0 + 2 * HOUR + 60)                            # дальше падает до 15: критическое рано
        self.assertIsNone(res[-1]["notice"])

    def test_death_clears_state(self):
        row = self.pet()
        with store.db() as conn:
            store.set_meta(conn, f"notice:{row['id']}", f"1:{T0}")
        for h in range(6):
            engine.tick(T0 + (h + 1) * HOUR + 60)
        with store.db() as conn:
            self.assertIsNone(store.get_meta(conn, f"notice:{row['id']}"))

    def test_texts(self):
        from fun_commands.tamagotchi import texts
        text = texts.notice_text(self.NOTE, "Дедуля")
        self.assertIn("Дедуля", text)
        self.assertIn("33", text)
        self.assertIn("19", text)
        self.assertIn("7+", text)
        for kind in ("crit", "recover"):
            self.assertIn("Дедуля", texts.notice_text(dict(self.NOTE, kind=kind), "Дедуля"))

    def test_loop_helper_sends_text_only(self):
        from fun_commands.tamagotchi import bot
        self.pet()
        sent = []

        class Client:
            async def send_message(self, chat, text, reply_to=None):
                sent.append(text)

            async def send_file(self, *a, **kw):
                raise AssertionError("уведомление должно быть текстом")

        res = [{"chat_id": -100, "died": False, "notice": dict(self.NOTE, kind="crit", hp=12, stage="adult")}]
        asyncio.run(bot._send_notices(Client(), res))
        self.assertEqual(len(sent), 1)

    def test_player_hint_only_when_requirements_grew(self):
        from fun_commands.tamagotchi import texts
        self.assertEqual(texts.need_line(0), "")
        self.assertIn("сообщений за 20 минут", texts.need_line(10 * DAY))


class Aging(Base):
    def test_age_t(self):
        from fun_commands.tamagotchi import aging
        self.assertEqual(aging.age_t(0), 0.0)
        self.assertEqual(aging.age_t(settings.AGING_FULL_DAYS * DAY), 1.0)
        self.assertEqual(aging.age_t(10 ** 9), 1.0)
        self.assertLess(aging.age_t(5 * DAY), aging.age_t(9 * DAY))

    def tile(self):
        from PIL import Image, ImageDraw
        img = Image.new("RGBA", (460, 460), (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse((80, 120, 380, 414), fill=(90, 200, 140, 255))
        return img

    def test_young_pets_are_untouched_and_old_ones_differ(self):
        try:
            from fun_commands.tamagotchi import aging
        except ImportError:
            self.skipTest("нет Pillow")
        tile = self.tile()
        self.assertIs(aging.apply(tile, "teen", 30 * DAY), tile)         # стадия задаёт набор признаков
        self.assertIs(aging.apply(tile, "baby", 30 * DAY), tile)
        adult = aging.apply(tile, "adult", 6 * DAY)
        elder = aging.apply(tile, "elder", 20 * DAY)
        for out in (adult, elder):
            self.assertEqual(out.size, tile.size)
            self.assertNotEqual(out.tobytes(), tile.tobytes())
        self.assertNotEqual(adult.tobytes(), elder.tobytes())
        self.assertNotEqual(aging.apply(tile, "elder", 2 * DAY).tobytes(), aging.apply(tile, "elder", 20 * DAY).tobytes())
        self.assertNotEqual(aging.apply(tile, "elder", 9 * DAY, extras=True).tobytes(),
                            aging.apply(tile, "elder", 9 * DAY, extras=False).tobytes())

    def test_empty_tile_does_not_crash(self):
        try:
            from PIL import Image
            from fun_commands.tamagotchi import aging
        except ImportError:
            self.skipTest("нет Pillow")
        empty = Image.new("RGBA", (460, 460), (0, 0, 0, 0))
        self.assertEqual(aging.apply(empty, "elder", 9 * DAY).size, (460, 460))

    def test_every_look_ages_visibly(self):
        try:
            from fun_commands.tamagotchi import render
        except ImportError:
            self.skipTest("нет Pillow")
        for look in ("blob_mint", "wheel", "leech", "domino"):
            young = render.make_tile({"look": look, "stage": "adult", "state": "healthy", "age": 0, "id": 1})
            old = render.make_tile({"look": look, "stage": "elder", "state": "healthy", "age": 15 * DAY, "id": 1})
            self.assertNotEqual(young.tobytes(), old.tobytes(), look)


class OwnPictures(Base):
    def test_chertoplet_has_its_own_picture(self):
        import json
        import os
        from fun_commands.tamagotchi import assets
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fun_commands", "tamagotchi")
        with open(os.path.join(base, "names.json"), encoding="utf-8") as fh:
            looks = json.load(fh)["looks"]
        self.assertEqual(looks["чертоплет"], "imp")
        import pathlib
        settings.ASSETS_DIR = pathlib.Path(base) / "assets"                  # настоящие картинки, а не временная папка теста
        meta = assets.list_variants()["imp"]
        self.assertTrue(meta["exclusive"])                                  # случайным питомцам картинка не достаётся
        self.assertFalse(assets.find_image("imp", "adult", "healthy", None).procedural)


class Animation(Base):
    def view(self, action_stage="elder"):
        return {"id": 4, "name": "Дедуля", "look": "blob_mint", "stage": action_stage, "state": "healthy", "hp": 70,
                "xp": 4500, "level": 12, "age": 4000}

    def have_video(self):
        try:
            import PIL  # noqa: F401
            from fun_commands.tamagotchi import anim
        except ImportError:
            self.skipTest("нет Pillow")
        if not anim.ffmpeg_path():
            self.skipTest("нет ffmpeg")
        return anim

    def test_video_for_every_action(self):
        anim = self.have_video()
        for action in ("feed", "pet", "play"):
            data, thumb, width, height, duration = anim.render_action_video(self.view(), action, gains=(0, 1))
            self.assertEqual(data[4:8], b"ftyp", action)                    # настоящий MP4
            self.assertEqual((width % 2, height % 2), (0, 0))                # H.264 любит чётные размеры
            self.assertEqual((width, height), (round(900 * settings.VIDEO_SCALE) // 2 * 2, round(1200 * settings.VIDEO_SCALE) // 2 * 2))
            self.assertTrue(thumb.startswith(b"\xff\xd8"))                  # миниатюра JPEG
            self.assertAlmostEqual(duration, settings.VIDEO_FRAMES / float(settings.VIDEO_FPS) + settings.VIDEO_HOLD_SEC, places=3)
            self.assertLess(len(data), 1024 * 1024, action)

    def test_video_file_is_real_mp4_and_small(self):
        anim = self.have_video()
        data, thumb, width, height, duration = anim.render_action_video(self.view(), "pet")
        self.assertEqual(data[4:8], b"ftyp")
        self.assertLess(len(data), 600 * 1024)                              # лёгкое видео отправляется быстро
        self.assertGreater(width * height, 400 * 500)

    def test_light_retry_is_smaller_but_still_video(self):
        anim = self.have_video()
        full = anim.render_action_video(self.view(), "feed")
        light = anim.render_action_video(self.view(), "feed", light=True)
        self.assertEqual(light[0][4:8], b"ftyp")
        self.assertLess(light[2] * light[3], full[2] * full[3])

    def test_codec_chain_survives_a_broken_codec(self):
        anim = self.have_video()
        real, calls = anim._encode, []

        def flaky(exe, codec, *a, **kw):
            calls.append(codec)
            if len(calls) == 1:
                raise RuntimeError("кодек не собран")
            return real(exe, codec, *a, **kw)

        anim._encode = flaky
        original = anim.available_encoders
        anim.available_encoders = lambda exe=None: ["libx264", "mpeg4"]
        try:
            data = anim.render_action_video(self.view(), "feed")
        finally:
            anim._encode, anim.available_encoders = real, original
        self.assertEqual(calls, ["libx264", "mpeg4"])
        self.assertEqual(data[0][4:8], b"ftyp")

    def make_client(self, names, kwargs=None):
        class Client:
            async def send_file(self, chat, f, caption=None, reply_to=None, **kw):
                names.append(f.name)
                if kwargs is not None:
                    kwargs.append(kw)

            async def send_message(self, chat, text, reply_to=None):
                names.append("text")
        return Client()

    def test_bot_sends_real_video_not_gif(self):
        self.have_video()
        from fun_commands.tamagotchi import bot
        names, kwargs = [], []
        asyncio.run(bot._send_action(self.make_client(names, kwargs), -100, self.view(), "x", 1, "feed", (0, 1)))
        self.assertEqual(names[-1], "pet.mp4")
        self.assertTrue(kwargs[-1].get("supports_streaming"))
        for attr in kwargs[-1].get("attributes", []):
            self.assertNotEqual(type(attr).__name__, "DocumentAttributeAnimated")      # без этого Telegram считает файл GIF

    def test_bot_retries_light_then_falls_back_to_picture(self):
        self.have_video()
        from fun_commands.tamagotchi import bot
        names = []
        original, tries = bot._video_job, []

        def first_fails(view, action, gains, light=False):
            tries.append(light)
            if not light:
                raise RuntimeError("ffmpeg упал")
            return original(view, action, gains, light)

        bot._video_job = first_fails
        try:
            asyncio.run(bot._send_action(self.make_client(names), -100, self.view(), "x", 1, "feed", (0, 1)))
            self.assertEqual(tries, [False, True])
            self.assertEqual(names[-1], "pet.mp4")                          # лёгкая попытка тоже видео
            bot._video_job = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ffmpeg упал"))
            asyncio.run(bot._send_action(self.make_client(names), -100, self.view(), "x", 1, "feed", (0, 1)))
            self.assertEqual(names[-1], "pet.jpg")                           # совсем не вышло: картинка, не GIF
        finally:
            bot._video_job = original

    def test_missing_ffmpeg_means_picture(self):
        try:
            from fun_commands.tamagotchi import anim, bot
        except ImportError:
            self.skipTest("нет Pillow")
        names = []
        original, flag = anim.ffmpeg_path, bot._video_checked
        anim.ffmpeg_path, bot._video_checked = (lambda: None), None
        try:
            asyncio.run(bot._send_action(self.make_client(names), -100, self.view(), "x", 1, "feed", (0, 1)))
        finally:
            anim.ffmpeg_path, bot._video_checked = original, flag
        self.assertEqual(names[-1], "pet.jpg")

    def test_zero_gains_do_not_break_labels(self):
        anim = self.have_video()
        self.assertEqual(anim.render_action_video(self.view("baby"), "pet", gains=(0, 0))[0][4:8], b"ftyp")

    def test_no_gif_left_in_settings_or_code(self):
        from fun_commands.tamagotchi import anim
        self.assertFalse(hasattr(anim, "render_action_gif"))
        self.assertFalse(hasattr(settings, "ANIM_FORMAT"))


class ComicStyle(Base):
    def setUp(self):
        super().setUp()
        try:
            from fun_commands.tamagotchi import style  # noqa: F401
        except ImportError:
            self.skipTest("нет Pillow")

    def test_finish_keeps_size_and_is_stable_between_frames(self):
        from PIL import Image
        from fun_commands.tamagotchi import style
        img = Image.new("RGB", (120, 90), (200, 120, 90))
        g = style.grain(img.size)
        a, b = style.finish(img, g), style.finish(img, g)
        self.assertEqual(a.size, img.size)
        self.assertEqual(a.tobytes(), b.tobytes())                         # одинаковый вход даёт одинаковый кадр: видео не мерцает

    def test_grain_is_cached_per_size(self):
        from fun_commands.tamagotchi import style
        self.assertIs(style.grain((64, 64)), style.grain((64, 64)))

    def test_hazard_tape_and_scotch_have_requested_size(self):
        from fun_commands.tamagotchi import style
        self.assertEqual(style.hazard(300, 14).size, (300, 14))
        self.assertGreater(style.tape(38, 84, 30).width, 30)

    def test_card_can_be_jpeg_and_room_is_not_covered_by_shadow(self):
        import io
        from PIL import Image
        from fun_commands.tamagotchi import render
        view = {"id": 4, "name": "Дедуля", "look": "blob_mint", "stage": "adult", "state": "healthy", "hp": 70,
                "xp": 1600, "level": 9, "age": 3000}
        data = render.render_card(view, None, "JPEG")
        self.assertTrue(data.startswith(b"\xff\xd8"))
        im = Image.open(io.BytesIO(data))
        self.assertEqual(im.size, (render.W, render.H))
        px = im.getpixel((render.ROOM_X + 400, render.ROOM_Y + 120))        # середина стены: не чёрная тень рамки
        self.assertGreater(sum(px), 200)


if __name__ == "__main__":
    unittest.main()
