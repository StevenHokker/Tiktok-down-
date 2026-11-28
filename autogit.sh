#!/data/data/com.termux/files/usr/bin/bash

cd "$HOME/tiktok_downloader" || exit 1

if [ -f .autogit.pid ] && kill -0 "$(cat .autogit.pid)" 2>/dev/null; then
    echo "Автосинхронизация уже запущена."
    exit 0
fi

echo $$ > .autogit.pid
trap 'rm -f .autogit.pid; exit' INT TERM EXIT

echo "🔐 Безопасная автосинхронизация запущена."

SECRET_RE='([0-9]{6,}:[A-Za-z0-9_-]{30,}|api_hash.{0,10}[0-9a-fA-F]{32}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN ([A-Z ]+ )?PRIVATE KEY-----)'

while true; do

    git add -A

    # Проверка имён потенциально опасных файлов
    BAD_FILES=$(git diff --cached --name-only | grep -Ei '(^|/)(config\.py|\.env[^/]*|.*\.session(-journal)?|.*\.db|.*\.sqlite.*|.*\.pem|.*\.key|id_rsa)$')

    if [ -n "$BAD_FILES" ]; then
        echo "🔴 Публикация отменена: обнаружены защищённые файлы."
        sleep 60
        continue
    fi

    # Проверка секретов в изменениях
    if git diff --cached --unified=0 | grep -Eiq "$SECRET_RE"; then
        echo "🔴 Публикация отменена: возможная утечка секрета."
        sleep 60
        continue
    fi

    # Проверка синтаксиса Python
    if ! python -m compileall -q .; then
        echo "🔴 Ошибка Python. Публикация остановлена."
        sleep 60
        continue
    fi

    # Проверка пробелов и конфликтных изменений
    if ! git diff --cached --check; then
        echo "🟠 Обнаружены ошибки оформления изменений."
        sleep 60
        continue
    fi

    # Создание коммита
    if ! git diff --cached --quiet; then
        git commit -m "Автообновление $(date '+%Y-%m-%d %H:%M:%S')"
    fi

    # Отправка на GitHub
    if git rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1; then
        if [ -n "$(git log '@{u}..HEAD' --oneline 2>/dev/null)" ]; then
            git push || echo "🟠 Ошибка отправки. Повторим позже."
        fi
    fi

    sleep 15
done
