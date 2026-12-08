# -*- coding: utf-8 -*-
"""/ресурсы: сколько памяти и процессора ест бот, отчёт уходит в Избранное."""
import asyncio
import os
import threading
import time

from telethon import events

START = time.time()


def _cpu():
    with open("/proc/self/stat") as f:
        v = f.read().rsplit(")", 1)[1].split()
    return sum(map(int, v[11:15])) / os.sysconf("SC_CLK_TCK")


def _ram():
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    return 0


def register(client):
    @client.on(events.NewMessage(outgoing=True, pattern=r"^/ресурсы\s*$"))
    async def resources(event):
        try:
            c0, t0 = _cpu(), time.monotonic()
            await asyncio.sleep(30)
            c1, t1 = _cpu(), time.monotonic()
            hours, rest = divmod(int(time.time() - START), 3600)
            text = (
                "📊 Ресурсы бота\n"
                f"Процессор за 30 с: {(c1 - c0) / (t1 - t0) * 100:.1f}% одного ядра\n"
                f"Процессорное время всего: {c1:.0f} с\n"
                f"Память: {_ram():.0f} МБ\n"
                f"Потоков: {threading.active_count()}\n"
                f"Работает: {hours} ч {rest // 60} мин"
            )
        except Exception as e:
            text = f"Не удалось измерить ресурсы: {type(e).__name__}"
        await client.send_message("me", text)
