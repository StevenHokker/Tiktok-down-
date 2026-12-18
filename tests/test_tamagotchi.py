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


if __name__ == "__main__":
    unittest.main()
