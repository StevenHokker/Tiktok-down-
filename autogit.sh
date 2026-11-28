#!/data/data/com.termux/files/usr/bin/bash

cd ~/tiktok_downloader || exit 1

echo "Автосинхронизация с GitHub запущена."

while true; do
    sleep 15

    if [ -n "$(git status --porcelain)" ]; then
        git add -A

        if ! git diff --cached --quiet; then
            git commit -m "Автообновление $(date '+%Y-%m-%d %H:%M:%S')"

            if git push; then
                echo "Изменения успешно отправлены на GitHub."
            else
                echo "Ошибка отправки. Повторим при следующей проверке."
            fi
        fi
    fi
done
