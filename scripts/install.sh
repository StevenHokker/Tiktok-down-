#!/usr/bin/env bash
# Установка бота одной командой:  bash install.sh
# Работает в Termux и на обычном Linux/macOS. Можно запускать повторно: готовое не трогает.
set -e
cd "$(dirname "$0")/.."

say() { printf '\n==> %s\n' "$*"; }

if [ -n "$TERMUX_VERSION" ] || [ -d /data/data/com.termux ]; then
    say "Termux: ставлю программы"
    pkg update -y
    pkg install -y python git nodejs ffmpeg aria2 nano python-pillow python-numpy libcairo
    PIP="pip"
else
    command -v python3 >/dev/null || { echo "Нужен Python 3.11+ (python3)."; exit 1; }
    for tool in ffmpeg node; do
        command -v "$tool" >/dev/null || echo "Внимание: не найден $tool (нужен для YouTube), поставь его отдельно."
    done
    if [ ! -d .venv ]; then
        say "Создаю виртуальное окружение .venv"
        python3 -m venv .venv
    fi
    PIP=".venv/bin/pip"
fi

say "Ставлю библиотеки"
$PIP install -r requirements.txt

if [ "$PIP" = "pip" ]; then
    say "cryptg для Termux (необязательно: без него бот тоже работает)"
    { pkg install -y rust binutils && pip install setuptools-rust &&
      ANDROID_API_LEVEL="$(getprop ro.build.version.sdk)" pip install --no-build-isolation cryptg; } ||
        echo "cryptg не установился: отправка файлов будет медленнее."
fi

say "Готовлю папки и настройки"
mkdir -p logs downloads auto_backups
if [ ! -f config.py ]; then
    cp config.example.py config.py
    echo "Создан config.py: впиши в него API_ID и API_HASH (https://my.telegram.org)."
fi

cat <<'MSG'

Установка завершена. Дальше:
  1. nano config.py              (впиши API_ID и API_HASH)
  2. python main.py              (первый запуск: вход в аккаунт Telegram)
     на обычном Linux:  .venv/bin/python main.py
  3. в нужном чате напиши /addchat
MSG
