# TikTok Downloader (Telegram userbot)

Юзербот на Telethon: скачивает видео и фото из TikTok, видео из YouTube (/download),
а также содержит развлекательные команды и диагностику Project Core (/diagnostics).

## Установка в Termux

    pkg update && pkg install python nodejs ffmpeg
    pip install -r requirements.txt
    cp config.example.py config.py
    nano config.py

Нужны:
- ffmpeg: склейка видео и звука YouTube
- nodejs: нужен yt-dlp для YouTube
- cookies.txt (по желанию): для YouTube, лежит в папке проекта

## Запуск

    python main.py

В фоне:

    termux-wake-lock && nohup python main.py > bot.log 2>&1 &

Остановка:

    pkill -9 -f main.py

Не запускай две копии бота одновременно: сессия Telegram одна, будет ошибка "database is locked".

## Проверка

Напиши /diagnostics (доступно только владельцу). Все проверки должны быть зелёными.
# test
