# -*- coding: utf-8 -*-
"""Команда /selftest."""

import ast
import importlib
from pathlib import Path

from telethon import events


def run_tests():
    root = Path(__file__).resolve().parents[1]

    results = []

    excluded = {
        ".git", "__pycache__", ".venv", "venv",
        "node_modules", "backup", "backups",
        "security_backup", "optimization_backup",
        "treat_backup", "downloads",
        "backup_before_family_removal_20261128_033000",
    }

    def test(name, fn):
        try:
            fn()
            results.append((name, True, ""))
        except Exception as error:
            results.append((name, False, type(error).__name__))

    def syntax():
        for path in root.rglob("*.py"):
            if any(
                part in excluded
                for part in path.relative_to(root).parts
            ):
                continue

            ast.parse(
                path.read_text(encoding="utf-8"),
                filename=str(path)
            )

    test("Python syntax", syntax)

    checks = {
        "Randomizer": (
            "внутренняя_кухня.randomizer",
            ["choice", "sample", "remaining"],
        ),
        "Downloader": (
            "рабочие_команды.tiktok.downloader",
            ["download_video", "download_photos"],
        ),
        "YouTube": (
            "рабочие_команды.youtube",
            ["download_youtube"],
        ),
        "Predictions": (
            "развлекательные_команды.predictions",
            ["get_level"],
        ),
        "Court": (
            "развлекательные_команды.court",
            ["is_criminal_article", "random_article"],
        ),
        "Pidor": (
            "развлекательные_команды.pidor",
            ["claim_pidor_day", "register_pidor"],
        ),
        "Reputation": (
            "развлекательные_команды.reputation",
            ["get_rank", "get_overall_rank", "get_stats"],
        ),
        "Treat": (
            "развлекательные_команды.treat",
            ["register_treat"],
        ),
    }

    for label, (module_name, functions) in checks.items():
        def verify(module_name=module_name, functions=functions):
            module = importlib.import_module(module_name)

            for function in functions:
                assert callable(
                    getattr(module, function, None)
                ), function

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
        f"{passed}/{len(results)} OK · {failed} ERRORS",
    ])

    return "\n".join(lines)


async def selftest_command(event):
    if not is_owner_event(event):
        return

    await event.client.send_human_message(
        event.chat_id,
        run_tests(),
        reply_to=event.id
    )


def register_selftest(add_handler, owner_check, main_namespace):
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
