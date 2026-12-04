# TikTok Downloader (Telegram userbot)

Юзербот на Telethon: скачивает видео и фото из TikTok, видео из YouTube (/download),
а также содержит развлекательные команды, журнал команд (/cmdlog) и лог бота (/botlog).

## Установка в Termux

    pkg update && pkg install python nodejs ffmpeg
    pip install -r документация/requirements.txt
    cp документация/config.example.py config.py
    nano config.py

Нужны:
- ffmpeg: склейка видео и звука YouTube
- nodejs: нужен yt-dlp для YouTube
- cookies.txt (по желанию): для YouTube, лежит в папке проекта

## Запуск

    python main.py

В фоне:

    mkdir -p logs && termux-wake-lock && nohup python main.py > logs/stdout.txt 2>&1 &

Остановка:

    pkill -9 -f main.py

Не запускай две копии бота одновременно: сессия Telegram одна, будет ошибка "database is locked".

## Логи

Всё, что делает бот, пишется в папку `logs/`:

- `logs/bot.log` — все события (ротация 1 МБ, 5 файлов)
- `logs/errors.log` — только предупреждения и ошибки с трейсбеками

Смотреть из Termux:

    tail -f logs/bot.log
    tail -n 50 logs/errors.log

Смотреть из Telegram (только владелец, отчёт приходит в «Избранное»):

- `/botlog` — последние 30 записей, `/botlog 100` — последние 100
- `/botlog errors` — предупреждения и ошибки
- `/botlog file` — прислать файлы логов

Уровень логов задаётся в config.py: `LOG_LEVEL = "DEBUG"` (по умолчанию INFO).

## Журнал команд

`/cmdlog` показывает, кто и какие команды вызывал: статус (✅ выполнена, 🚫 отказ,
🔇 чат не в белом списке, ❌ ошибка), время выполнения и текст ошибки.

- `/cmdlog` — этот чат за 24 часа (в «Избранном» — все чаты)
- `/cmdlog 7d`, `30d`, `12h`, `today`, `all` — период
- `/cmdlog errors`, `denied`, `ignored`, `ok` — фильтр по статусу
- `/cmdlog @user`, `/cmdlog /pidor` — фильтр по пользователю и команде
- `/cmdlog stats 7d` — статистика: топ команд, пользователей, ошибки
# test
