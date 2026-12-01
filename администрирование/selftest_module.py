# -*- coding: utf-8 -*-
"""Команда /selftest, вынесенная из main.py."""

from telethon import events

async def selftest_command(event):
    if not is_owner_event(event):
        return

    import ast
    import importlib

    results = []

    def test(name, fn):
        try:
            fn()
            results.append((name, True, ""))
        except Exception as e:
            results.append((name, False, type(e).__name__))

    root = Path(__file__).parent

    def syntax():
        for file in root.glob("*.py"):
            if file.name not in ("config.py",):
                ast.parse(file.read_text(encoding="utf-8"))

    test("Python syntax", syntax)

    # Автоматически обнаруживаем Python-модули проекта.
    # Проверяем только импортируемые модули проекта.
    excluded = {
        "main", "config", "check_project",
        "remove_status", "update_diagnostics",
        "install_structure", "youtube_handler",
    }
    modules = sorted(
        file.stem
        for file in root.glob("*.py")
        if file.stem.isidentifier()
        and file.stem not in excluded
        and not file.stem.startswith("test_")
    )

    loaded = {}

    for name in modules:
        test(name, lambda n=name: loaded.update({
            n: importlib.import_module(n)
        }))

    checks = {
        "Randomizer": ("randomizer", ["choice", "sample", "remaining"]),
        "Downloader": ("tiktok.downloader", ["download_video", "download_photos"]),
        "YouTube": ("youtube", ["download_youtube"]),
        "Predictions": ("predictions", ["get_level"]),
        "Court": ("court", ["is_criminal_article", "random_article"]),
        "Pidor": ("pidor", ["claim_pidor_day", "register_pidor"]),
        "Reputation": ("reputation", ["get_rank", "get_overall_rank", "get_stats"]),
        "Treat": ("treat", ["register_treat"]),
    }

    for label, (module, functions) in checks.items():
        def verify(m=module, fs=functions):
            obj = loaded[m]
            for function in fs:
                assert callable(getattr(obj, function, None)), function

        if module in loaded:
            test(label, verify)

    passed = sum(ok for _, ok, _ in results)
    failed = len(results) - passed

    lines = ["🧪 SELFTEST", ""]

    for name, ok, error in results:
        lines.append(
            f"{'🟢' if ok else '🔴'} {name}"
            + (f" — {error}" if error else "")
        )

    lines.extend([
        "",
        "━━━━━━━━━━━━",
        f"{passed}/{len(results)} OK · {failed} ERRORS"
    ])

    await event.client.send_human_message(event.chat_id, "\n".join(lines), reply_to=event.id)

def register_selftest(add_handler, owner_check, main_namespace):
    # Самотест использует существующие модули и пути проекта.
    globals().update(main_namespace)
    globals()["is_owner_event"] = owner_check

    add_handler(
        selftest_command,
        events.NewMessage(
            incoming=True,
            outgoing=True,
            pattern=r"^/selftest(?:@\w+)?$"
        )
    )
