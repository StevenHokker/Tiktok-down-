import json
import time
from pathlib import Path
from datetime import datetime

from telethon import events

LOG_FILE = Path("message_diagnostics.jsonl")
sent_messages = {}
MAX_CACHE = 5000


def write_log(data):
    data["time"] = datetime.now().astimezone().isoformat(
        timespec="seconds"
    )

    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")
    except Exception as error:
        print(f"DIAGNOSTICS ERROR: {error}")


def install_message_diagnostics(client):

    @client.on(events.NewMessage(outgoing=True))
    async def on_outgoing(event):
        now = time.monotonic()

        sent_messages[event.id] = {
            "chat_id": event.chat_id,
            "time": now,
            "length": len(event.raw_text or ""),
        }

        if len(sent_messages) > MAX_CACHE:
            oldest = next(iter(sent_messages))
            sent_messages.pop(oldest, None)

        write_log({
            "event": "OUTGOING",
            "message_id": event.id,
            "chat_id": event.chat_id,
            "length": len(event.raw_text or ""),
            "media": bool(event.media),
        })

    @client.on(events.MessageDeleted)
    async def on_deleted(event):
        for message_id in event.deleted_ids:
            cached = sent_messages.pop(message_id, None)

            elapsed = None
            chat_id = event.chat_id

            if cached:
                elapsed = round(
                    time.monotonic() - cached["time"], 2
                )

                if chat_id is None:
                    chat_id = cached["chat_id"]

            write_log({
                "event": "DELETED",
                "message_id": message_id,
                "chat_id": chat_id,
                "was_outgoing": cached is not None,
                "seconds_after_send": elapsed,
            })

            if cached:
                print(
                    f"🗑 Удалено сообщение {message_id} "
                    f"через {elapsed} сек."
                )

    print("🔬 Диагностика сообщений: включена")
    print(f"📁 Журнал: {LOG_FILE}")
