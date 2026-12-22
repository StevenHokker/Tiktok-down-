#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/Tiktok-down--main" || exit 1

old=$(cat .autogit.pid 2>/dev/null)
if [ -n "$old" ] && [ "$old" != "$$" ] && grep -qa autogit "/proc/$old/cmdline" 2>/dev/null; then
    echo "Уже запущен."; exit 0
fi
echo $$ > .autogit.pid
trap 'rm -f .autogit.pid' EXIT
trap 'exit' INT TERM

say() { echo "$(date '+%F %T') $*"; }
files_re='(^|/)(config\.py|\.env|id_rsa)$|\.(session|db|sqlite|pem|key)[^/]*$'
keys_re='[0-9]{6,}:[A-Za-z0-9_-]{30,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}'
say "Автогит запущен"

while true; do
    git add -A

    # секреты убираем из коммита, остальное коммитится
    while IFS= read -r -d '' f; do
        if [[ $f =~ $files_re ]] || git diff --cached -U0 -- "$f" | grep '^+' | grep -Eq -e "$keys_re"; then
            git reset -q -- "$f"
            say "🔴 Не коммичу (секрет): $f"
        fi
    done < <(git diff --cached --name-only --no-renames --diff-filter=ACM -z)

    if ! git diff --cached --quiet; then
        n=$(git diff --cached --name-only | wc -l)
        git commit -qm "Авто: $n файл(ов)" && say "✅ Коммит: $n"
    fi

    if [ -n "$(git log '@{u}..HEAD' --oneline 2>/dev/null)" ]; then
        if git push -q; then
            say "⬆️ Отправлено"
        else
            say "🟠 Push не прошёл, пробую pull"
            git pull -q --rebase --autostash || git rebase --abort 2>/dev/null
        fi
    fi

    sleep 60
done
