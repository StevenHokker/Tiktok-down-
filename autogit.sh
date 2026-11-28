#!/data/data/com.termux/files/usr/bin/bash

cd ~/tiktok_downloader || exit 1

echo "Автосинхронизация с GitHub запущена."

while true; do
    if [ -n "$(git status --porcelain)" ]; then
        git add -A

        if ! git diff --cached --quiet; then
            git commit -m "Автообновление $(date '+%Y-%m-%d %H:%M:%S')"
        fi
    fi

    if [ -n "$(git log '@{u}..HEAD' --oneline 2>/dev/null)" ]; then
        git push || echo "Ошибка отправки. Повторим позже."
    fi

    sleep 15
done
