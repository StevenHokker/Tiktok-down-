# -*- coding: utf-8 -*-
"""Диагностика проекта через Project Core 3.0."""

from datetime import datetime

from telethon import events

from администрирование.project_core.bootstrap import run_core
from администрирование.project_core.context_bridge import build_runtime_context
from администрирование.project_core.config import PROJECT_ROOT


def is_owner_event(event):
    """Fail-closed: до регистрации владелец не определён."""
    return False


async def diagnostics_command(event):
    """Запускает полную диагностику Project Core 3.0."""

    if not is_owner_event(event):
        return

    namespace = globals().get("_diagnostics_main_namespace", {})

    try:
        if not isinstance(namespace, dict):
            raise TypeError("Основное пространство имён недоступно.")

        access_runtime = namespace.get("_access_runtime", {})

        context = build_runtime_context(
            namespace,
            access_runtime,
        )
        context["root"] = PROJECT_ROOT

        report = await run_core(context=context)

        icons = {
            "ok": "🟢",
            "warning": "🟡",
            "error": "🔴",
            "unavailable": "⚪",
            "skip": "➖",
        }

        lines = [
            "╭━━━ 🔬 PROJECT CORE 3.0 ━━━╮",
            datetime.now().astimezone().strftime(
                "📅 %d.%m.%Y %H:%M:%S"
            ),
            "",
            f"📊 Общий статус: {icons.get(report.status, '❔')} {report.status.upper()}",
            f"⏱ Время выполнения: {report.duration:.2f} сек.",
            f"🧩 Компонентов: {len(report.components)}",
        ]

        counts = {
            "ok": 0,
            "warning": 0,
            "error": 0,
            "unavailable": 0,
            "skip": 0,
        }

        for component in report.components:
            lines.extend([
                "",
                "━━━━━━━━━━━━━━━━━━━━",
                f"┏ {icons.get(component.status, '❔')} {component.component.upper()}",
                f"Статус: {component.status.upper()}",
                f"Время: {component.duration:.2f} сек.",
            ])

            for check in component.checks:
                counts[check.status] = counts.get(check.status, 0) + 1
                icon = icons.get(check.status, "❔")
                lines.append(
                    f"{icon} {check.name}: {check.details}"
                )

            shown = [check.details for check in component.checks]

            for error in component.errors:
                # Ошибка уже выведена строкой проверки выше.
                if any(error.endswith(text) for text in shown if text):
                    continue
                lines.append(f"🔴 Ошибка: {error}")

            for warning in component.warnings:
                lines.append(f"🟡 Предупреждение: {warning}")

        total = sum(counts.values())

        lines.extend([
            "",
            "━━━━━━━━━━━━━━━━━━━━",
            f"📋 Всего проверок: {total}",
            f"🟢 Успешно: {counts['ok']}",
            f"🟡 Предупреждений: {counts['warning']}",
            f"🔴 Ошибок: {counts['error']}",
            f"⚪ Недоступно: {counts['unavailable']}",
            f"➖ Пропущено: {counts['skip']}",
        ])

        if report.errors:
            lines.extend(["", "ОШИБКИ CORE:"])
            for error in report.errors:
                lines.append(f"🔴 {error}")

        if report.warnings:
            lines.extend(["", "ПРЕДУПРЕЖДЕНИЯ CORE:"])
            for warning in report.warnings:
                lines.append(f"🟡 {warning}")

        lines.extend([
            "",
            "╰━━━ PROJECT CORE 3.0 ━━━╯",
            "ℹ️ Диагностика использует единое ядро Project Core.",
        ])

        report_text = "\n".join(lines)

        chunks = []

        while report_text:
            if len(report_text) <= 3500:
                chunks.append(report_text)
                break

            cut = report_text.rfind("\n", 0, 3500)

            if cut <= 0:
                cut = 3500

            chunks.append(report_text[:cut])
            report_text = report_text[cut:].lstrip("\n")

        for chunk in chunks:
            await event.client.send_human_message("me", chunk)

        await event.client.send_human_message(
            event.chat_id,
            "Отчёт Project Core 3.0 отправлен в Избранное.",
            reply_to=event.id,
        )

    except Exception as exc:
        error_text = (
            "🔴 Ошибка запуска Project Core 3.0: "
            f"{type(exc).__name__}: {exc}"
        )

        await event.client.send_human_message(
            event.chat_id,
            error_text,
            reply_to=event.id,
        )


def register_diagnostics(
    client,
    add_handler,
    owner_check,
    main_namespace
):
    globals()["is_owner_event"] = owner_check

    # Сохраняем сам словарь, а не копию OWNER_ID:
    # после авторизации значение будет актуальным.
    globals()["_diagnostics_main_namespace"] = main_namespace

    add_handler(
        diagnostics_command,
        events.NewMessage(
            incoming=True,
            outgoing=True,
            pattern=r"^/diagnostics(?:@\w+)?$"
        )
    )
