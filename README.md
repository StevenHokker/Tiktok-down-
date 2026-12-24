# TikTok Downloader

Юзербот для Telegram на Telethon. Скачивает видео и фото из TikTok и видео из YouTube, умеет в игры, статистику, стикеры, браки и семейное древо.

Юзербот работает от имени твоего аккаунта. Telegram таких ботов не любит, поэтому лучше запасной аккаунт.

## Установка

Нужны Python 3.11+ и Termux из F-Droid (или обычный Linux/macOS).

```bash
git clone https://github.com/StevenHokker/Tiktok-down-.git
cd Tiktok-down-
bash scripts/install.sh
nano config.py      # API_ID и API_HASH с https://my.telegram.org
python main.py      # номер, код из Telegram, облачный пароль
```

Потом напиши `/addchat` в группе, где должен работать бот. В остальных группах он молчит.

## Запуск в фоне

```bash
mkdir -p logs && termux-wake-lock && nohup python main.py > logs/stdout.txt 2>&1 &
pkill -f main.py    # остановить
```

Две копии одновременно не запускай: будет `database is locked`.

## Если не работает

- Ошибки: `tail -n 50 logs/errors.log`
- YouTube не качается: `pip install -U "yt-dlp[default]" gallery-dl`, проверь `ffmpeg` и `nodejs`. Иногда нужен `cookies.txt` в корне.
- `No module named 'config'`: `cp config.example.py config.py`

## Безопасность

`config.py`, `*.session`, `cookies.txt` и базы никому не отправляй. Они в `.gitignore`.

## Структура

```
main.py          запуск
scripts/         установка и автогит
work_commands/   TikTok и YouTube
fun_commands/    family, games, social, stats, stickers, sud, tamagotchi, weather_art
tree_site/       страница семейного древа
publishing/      GitHub Pages для древа
administration/  логи, журнал, темы, смена аккаунта
permissions/     права и отказы
internals/       антиспам, лимит повторов, кэши, служебное
tools/           бэкап, уборка, проверки
tests/           тесты: python tools/check_project.py
docs/            документация
```

## Лицензия

NCSL 1.0, только некоммерческое использование. См. [LICENSE](LICENSE).

## Команды

Все команды: [docs/COMMANDS.md](docs/COMMANDS.md)
