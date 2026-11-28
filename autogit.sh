#!/data/data/com.termux/files/usr/bin/bash

cd "$HOME/tiktok_downloader" || exit 1

if [ -f .autogit.pid ] && kill -0 "$(cat .autogit.pid)" 2>/dev/null; then
    echo "Автосинхронизация уже запущена."
    exit 0
fi

echo $$ > .autogit.pid
trap 'rm -f .autogit.pid; exit' INT TERM EXIT

echo "🔐 Автоматическая система контроля запущена."

while true; do

    git add -A

    BAD=$(git diff --cached --name-only | grep -Ei '(^|/)(config\.py|\.env[^/]*|.*\.session.*|.*\.db|.*\.sqlite.*|.*\.pem|.*\.key|id_rsa)$')

    if [ -n "$BAD" ]; then
        echo "🔴 Публикация заблокирована: защищённые файлы."
        echo "$BAD"
        sleep 60
        continue
    fi

    if git diff --cached --unified=0 | grep -Eiq '([0-9]{6,}:[A-Za-z0-9_-]{30,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16})'; then
        echo "🔴 Возможная утечка секрета."
        sleep 60
        continue
    fi

    echo "🔍 Запуск проверок..."

    if ! python check_project.py; then
        echo "🔴 Проверки не пройдены. Публикация остановлена."
        sleep 60
        continue
    fi

    if ! git diff --cached --check; then
        echo "🔴 Ошибки Git."
        sleep 60
        continue
    fi

    if ! git diff --cached --quiet; then
        git commit -m "Автообновление $(date '+%Y-%m-%d %H:%M:%S')" || {
            sleep 60
            continue
        }
    fi

    if git rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1; then
        if [ -n "$(git log '@{u}..HEAD' --oneline 2>/dev/null)" ]; then
            git push || echo "🟠 Ошибка отправки."
        fi
    fi

    sleep 15
done
