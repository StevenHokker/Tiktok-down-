"""YouTube: команда /download [видео|аудио|mp3] [качество] <ссылка>.

Структура файла:
  1. Разбор вывода yt-dlp (parse_ytdlp_line)
  2. Форматирование (fmt_*) и ProgressUI: состояние и вид сообщения
  3. StatusEditor: безопасное редактирование сообщения (лимиты Telegram)
  4. download_youtube: запуск yt-dlp в отдельном процессе
  5. install_youtube_handler: обработчик /download
"""
import os
import re
import sys
import glob
import queue
import shutil
import asyncio
import tempfile
import threading
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

from telethon import events, errors
from config import DOWNLOAD_DIR, MAX_FILE_SIZE
from administration.bot_logging import get_logger
from internals.download_naming import YOUTUBE_TMP_PREFIX
from internals import chat_limits, fast_upload

log = get_logger("youtube")

ALLOWED_QUALITIES = ("360", "480", "720", "1080", "1440", "2160")
DEFAULT_QUALITY = "720"
DOWNLOAD_TIMEOUT = 1800  # секунд на скачивание, вместе со всеми повторами

VIDEO_WORDS = {"видео", "video", "v", "в"}
AUDIO_WORDS = {"аудио": "m4a", "audio": "m4a", "a": "m4a", "а": "m4a",
               "звук": "m4a", "музыка": "m4a", "m4a": "m4a", "mp3": "mp3", "мп3": "mp3"}
USAGE = (
    "📥 Использование:\n"
    "/download ссылка — видео 720p\n"
    "/download видео 1080 ссылка\n"
    "/download аудио ссылка — звук без перекодирования (m4a)\n"
    "/download mp3 ссылка\n\n"
    "Качество: " + ", ".join(ALLOWED_QUALITIES)
)


# ══════════════════════════════════════════════
# 1. РАЗБОР ВЫВОДА yt-dlp
# ══════════════════════════════════════════════

# Свои маркеры внутри шаблонов: yt-dlp сам съедает префикс "download:" /
# "postprocess:" (это выбор типа вывода), поэтому искать надо маркер,
# который мы вписали в шаблон.
DL_MARK = "YTDLP_DL|"
PP_MARK = "YTDLP_PP|"

DL_TEMPLATE = "download:" + DL_MARK + "|".join([
    "%(progress.status)s",
    "%(progress.downloaded_bytes)s",
    "%(progress.total_bytes)s",
    "%(progress.total_bytes_estimate)s",
    "%(progress.speed)s",
    "%(progress.eta)s",
    "%(progress.fragment_index)s",
    "%(progress.fragment_count)s",
    "%(info.vcodec)s",
    "%(info.acodec)s",
])
PP_TEMPLATE = "postprocess:" + PP_MARK + "|".join([
    "%(progress.status)s",
    "%(progress.postprocessor)s",
])

# Запасной разбор обычных строк yt-dlp, если шаблон не сработал.
_FALLBACK_PERCENT = re.compile(r"^\[download\]\s+(\d+(?:\.\d+)?)%")
_FALLBACK_POST = re.compile(
    r"^\[(Merger|VideoRemuxer|VideoConvertor|ExtractAudio|Fixup\w*)\]"
)


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def parse_ytdlp_line(line):
    """Строка вывода yt-dlp -> событие (dict) или None."""
    pos = line.find(DL_MARK)
    if pos != -1:
        p = line[pos + len(DL_MARK):].split("|")
        if len(p) < 10:
            return None

        status = p[0]
        downloaded = _num(p[1])
        total = _num(p[2]) or _num(p[3])
        speed = _num(p[4])
        eta = _num(p[5])
        frag_index, frag_count = _num(p[6]), _num(p[7])
        vcodec = p[8].strip().lower()

        percent = None
        if status == "finished":
            percent = 100.0
        elif downloaded is not None and total:
            percent = downloaded * 100 / total
        elif frag_index is not None and frag_count:
            percent = frag_index * 100 / frag_count

        return {
            "kind": "download",
            "stream": "audio" if vcodec == "none" else "video",
            "status": status,
            "percent": percent,
            "downloaded": downloaded,
            "total": total,
            "speed": speed,
            "eta": eta,
        }

    pos = line.find(PP_MARK)
    if pos != -1:
        p = line[pos + len(PP_MARK):].split("|")
        if len(p) >= 2:
            return {"kind": "post", "status": p[0], "name": p[1]}
        return None

    match = _FALLBACK_PERCENT.match(line)
    if match:
        return {
            "kind": "download", "stream": "video", "status": "downloading",
            "percent": float(match.group(1)), "downloaded": None,
            "total": None, "speed": None, "eta": None,
        }

    if _FALLBACK_POST.match(line):
        return {"kind": "post", "status": "started", "name": line[1:line.find("]")]}

    return None


# ══════════════════════════════════════════════
# 2. ФОРМАТИРОВАНИЕ И СОСТОЯНИЕ АНИМАЦИИ
# ══════════════════════════════════════════════

def fmt_bytes(value):
    if value is None:
        return "—"
    value = float(value)
    for unit, size in (("ГБ", 1024 ** 3), ("МБ", 1024 ** 2), ("КБ", 1024)):
        if value >= size:
            return f"{value / size:.1f} {unit}"
    return f"{value:.0f} Б"


def fmt_speed(value):
    if not value or value <= 0:
        return "—"
    return fmt_bytes(value) + "/с"


def fmt_time(seconds):
    if seconds is None or seconds < 0 or seconds > 99 * 3600:
        return "—"
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def make_bar(percent, tick, width=18):
    """━━━━😮······  Пакман «жуёт»: рот меняется при каждом обновлении."""
    percent = max(0.0, min(100.0, percent))
    position = min(width - 1, round(percent * (width - 1) / 100))
    pacman = ("😮", "😶")[tick % 2]
    return "━" * position + pacman + "·" * (width - position - 1)


SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

ROWS = (
    ("info", "🔎", "Информация"),
    ("video", "🎬", "Видео"),
    ("audio", "🎧", "Аудио"),
    ("merge", "🧩", "Обработка"),
    ("upload", "📤", "Отправка"),
)

STATE_ICONS = {"pending": "⚪", "done": "✅", "skipped": "➖"}
ACTIVE_HINTS = {
    "info": "получаю данные о видео…",
    "merge": "склеиваю видео и звук…",
}


class ProgressUI:
    """Состояние анимации: этапы, проценты, скорость, текст сообщения.

    Ничего не знает про Telegram: принимает события (feed) и отдаёт
    текст (render). Поэтому легко проверяется отдельно.
    """

    def __init__(self, quality, audio=None):
        self.quality = quality
        self.audio = audio
        self.attempt = 1
        self.started = time.monotonic()
        self.tick = 0
        self.queued = False
        self.dirty = True  # этап сменился: нужно обновить сообщение быстро
        self.rows = {key: "pending" for key, _, _ in ROWS}
        self.rows["info"] = "active"
        self.data = {key: {} for key, _, _ in ROWS}

    # ── события ──────────────────────────────

    def _set(self, key, state):
        if self.rows[key] != state:
            self.rows[key] = state
            self.dirty = True

    def drain(self, progress_queue):
        """Забирает всё накопившееся из очереди загрузчика."""
        while True:
            try:
                event = progress_queue.get_nowait()
            except queue.Empty:
                return
            if isinstance(event, dict):
                self.feed(event)

    def feed(self, event):
        kind = event.get("kind")

        if kind == "attempt":
            self.attempt = event["number"]
            self.quality = event["quality"]
            for key in self.rows:
                self.rows[key] = "pending"
                self.data[key] = {}
            self.rows["info"] = "active"
            self.dirty = True

        elif kind == "download":
            stream = event.get("stream", "video")
            self._set("info", "done")
            if self.rows[stream] != "done":
                self._set(stream, "active")

            row = self.data[stream]
            percent = event.get("percent")
            if percent is not None:
                # Оценка размера плавает: полоса не должна откатываться.
                row["percent"] = max(row.get("percent", 0.0),
                                     min(100.0, percent))
            for name in ("downloaded", "total", "speed", "eta"):
                if event.get(name) is not None:
                    row[name] = event[name]

            if event.get("status") == "finished":
                row["percent"] = 100.0
                self._set(stream, "done")

        elif kind == "post" and event.get("status") == "started":
            name = str(event.get("name", ""))
            if name != "MoveFiles":
                self._set("info", "done")
                self._set("merge", "active")

    def finish_download(self):
        """Загрузчик завершился: закрываем все этапы до отправки."""
        for key in ("info", "video"):
            self._set(key, "done")
        for key in ("audio", "merge"):
            if self.rows[key] in ("pending", "active"):
                # Не было отдельной дорожки / склейки: этап пропущен.
                self._set(key, "done" if self.rows[key] == "active"
                          else "skipped")

    def begin_upload(self, total):
        self.finish_download()
        self.data["upload"] = {
            "percent": 0.0, "downloaded": 0, "total": total,
            "speed": 0.0, "eta": None,
            "_last_time": time.monotonic(), "_last_bytes": 0,
        }
        self._set("upload", "active")

    def upload_progress(self, current, total):
        """Колбэк Telethon. Скорость сглаживается (EMA), чтобы не прыгала."""
        row = self.data["upload"]
        if not row:
            return
        now = time.monotonic()
        elapsed = now - row["_last_time"]
        if elapsed >= 0.7:
            instant = max(0, current - row["_last_bytes"]) / elapsed
            row["speed"] = (instant if not row["speed"]
                            else row["speed"] * 0.7 + instant * 0.3)
            row["_last_time"] = now
            row["_last_bytes"] = current
        row["downloaded"] = current
        row["total"] = total or row["total"]
        if row["total"]:
            row["percent"] = current * 100 / row["total"]
            if row["speed"]:
                row["eta"] = (row["total"] - current) / row["speed"]

    # ── вид сообщения ────────────────────────

    def label(self):
        return self.audio.upper() if self.audio else f"{self.quality}p"

    def render(self):
        self.tick += 1
        spin = SPINNER[self.tick % len(SPINNER)]
        elapsed = fmt_time(time.monotonic() - self.started)
        lines = [f"📥 YouTube · {self.label()}", ""]
        if self.attempt > 1:
            lines[1:1] = [f"🔁 Пробую другой способ (№{self.attempt})"]

        if self.queued:
            lines += [f"⏳ В очереди, жду свободный слот {spin}", "",
                      f"⏱ {elapsed}"]
            return "\n".join(lines)

        for key, icon, name in ROWS:
            if key == "video" and self.audio:
                continue
            state = self.rows[key]
            if state != "active":
                lines.append(f"{STATE_ICONS[state]} {name}")
                continue

            row = self.data[key]
            percent = row.get("percent")

            if key in ACTIVE_HINTS or percent is None:
                lines.append(f"{icon} {name}")
                lines.append(f"{spin} {ACTIVE_HINTS.get(key, 'ожидаю данные…')}")
                continue

            speed = row.get("speed")
            eta = row.get("eta")
            if eta is None and speed and row.get("total"):
                eta = (row["total"] - row.get("downloaded", 0)) / speed

            lines.append(f"{icon} {name} · {percent:.1f}%")
            lines.append(make_bar(percent, self.tick))
            lines.append(f"⚡ {fmt_speed(speed)}   ⏳ {fmt_time(eta)}")
            if row.get("total"):
                lines.append(
                    f"📦 {fmt_bytes(row.get('downloaded', 0))}"
                    f" / {fmt_bytes(row['total'])}"
                )

        lines += ["", f"⏱ {elapsed}"]
        return "\n".join(lines)


# ══════════════════════════════════════════════
# 3. БЕЗОПАСНОЕ РЕДАКТИРОВАНИЕ СООБЩЕНИЯ
# ══════════════════════════════════════════════

class StatusEditor:
    """Редактирует одно сообщение, не нарушая лимиты Telegram.

    - обычные обновления не чаще раза в MIN_INTERVAL секунд;
    - срочные (смена этапа) не чаще раза в FORCE_INTERVAL;
    - FloodWait: делаем паузу на нужное время, а не сыпем ошибками;
    - если сообщение удалено или недоступно, молча перестаём править.
    """

    MIN_INTERVAL = 2.0
    FORCE_INTERVAL = 0.8

    def __init__(self, message):
        self.message = message
        self.last_text = None
        self.last_edit = time.monotonic()  # сообщение только что создано
        self.blocked_until = 0.0
        self.dead = False

    async def update(self, make_text, force=False):
        """Возвращает True, если сообщение действительно обновлено."""
        if self.dead:
            return False

        now = time.monotonic()
        gap = self.FORCE_INTERVAL if force else self.MIN_INTERVAL
        if now < self.blocked_until or now - self.last_edit < gap:
            return False

        text = make_text()
        if text == self.last_text:
            return False

        try:
            await self.message.edit(text)
        except errors.FloodWaitError as error:
            self.blocked_until = now + error.seconds + 1
            return False
        except errors.MessageNotModifiedError:
            pass
        except (errors.MessageIdInvalidError,
                errors.MessageEditTimeExpiredError,
                errors.MessageAuthorRequiredError):
            self.dead = True
            return False
        except Exception:
            self.blocked_until = now + 5  # временный сбой сети
            return False

        self.last_text = text
        self.last_edit = time.monotonic()
        return True

    async def show_final(self, client, chat_id, text):
        """Итоговое сообщение (ошибка): в обход частоты, с запасным путём."""
        if not self.dead:
            for _ in range(2):
                try:
                    await self.message.edit(text)
                    return
                except errors.FloodWaitError as error:
                    if error.seconds > 30:
                        break
                    await asyncio.sleep(error.seconds + 1)
                except errors.MessageNotModifiedError:
                    return
                except Exception:
                    break
        await client.send_message(chat_id, text)

    async def delete(self):
        try:
            await self.message.delete()
        except Exception:
            pass


# ══════════════════════════════════════════════
# 4. ЗАГРУЗЧИК
# ══════════════════════════════════════════════

URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)

ERROR_HINTS = (
    ("not a bot", "YouTube просит подтвердить, что это не бот. "
                  "Обнови cookies.txt в папке проекта."),
    ("sign in to confirm", "YouTube требует вход. "
                           "Обнови cookies.txt в папке проекта."),
    ("private video", "Видео приватное."),
    ("video unavailable", "Видео недоступно."),
    ("confirm your age", "Видео с возрастным ограничением: нужны cookies."),
    ("requested format is not available",
     "Нет подходящего формата. Попробуй другое качество."),
    ("members-only", "Видео только для спонсоров канала."),
    ("join this channel", "Видео только для спонсоров канала."),
    ("not available in your country", "Видео заблокировано в твоей стране."),
    ("превысило лимит", "Скачивание заняло слишком много времени."),
)


def friendly_error(error):
    """Короткая причина + детали, без ссылок (их незачем светить в чате)."""
    text = URL_RE.sub("[ссылка]", str(error) or type(error).__name__)
    low = text.lower()
    hint = next((h for key, h in ERROR_HINTS if key in low), None)

    details = [ln.strip() for ln in text.splitlines() if ln.strip()]
    tail = details[-1] if details else ""
    if hint:
        return f"{hint}\n\n{tail[:300]}" if tail else hint
    return text[:600]


def _validate(url, height):
    if str(height) not in ALLOWED_QUALITIES:
        raise ValueError("Неподдерживаемое разрешение.")

    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (
        host == "youtube.com"
        or host.endswith(".youtube.com")
        or host == "youtu.be"
        or host in ("youtube-nocookie.com", "www.youtube-nocookie.com")
    ):
        raise ValueError("Разрешены только ссылки YouTube.")

    if parsed.path.rstrip("/") == "/playlist":
        raise ValueError("Это плейлист. Пришли ссылку на одно видео.")


_LINK_RE = re.compile(
    r"^(?:https?://)?(?:[\w-]+\.)*(?:youtube\.com|youtu\.be|youtube-nocookie\.com)/",
    re.IGNORECASE,
)


def normalize_url(url):
    """<ссылка>, http:// и ссылка без схемы -> https://."""
    url = url.strip().strip("<>()[]«»\"'")
    if not _LINK_RE.match(url):
        return url
    return "https://" + re.sub(r"(?i)^https?://", "", url)


def parse_command(text):
    """'/download аудио ссылка' -> (качество, mp3|m4a|None, ссылка). Порядок слов любой."""
    quality, audio, url = None, None, None
    for token in text.split()[1:]:
        low = token.lower()
        number = low[:-1] if low.endswith(("p", "р")) else low
        if number in ALLOWED_QUALITIES:
            quality = number
        elif low in AUDIO_WORDS:
            audio = AUDIO_WORDS[low]
        elif low in VIDEO_WORDS:
            continue
        elif url is None and _LINK_RE.match(token.strip("<>()[]«»\"'")):
            url = normalize_url(token)
        else:
            raise ValueError(f"Не понял «{token[:30]}».")
    if url is None:
        raise ValueError("Не вижу ссылки YouTube.")
    return quality or DEFAULT_QUALITY, audio, url


# Повторять бессмысленно: другой клиент или качество не помогут.
PERMANENT_ERRORS = (
    "private video", "has been removed", "members-only", "join this channel",
    "copyright", "premieres in", "live event will begin", "account associated",
    "unsupported url", "incomplete youtube id",
)

WIDE_CLIENTS = "default,web_safari,web_embedded,mweb"


class _TooBig(RuntimeError):
    pass


def _strategies(has_cookies):
    """(брать ли cookies, player_client). Протухшие cookies часто ломают загрузку."""
    if has_cookies:
        return [(True, None), (False, None), (True, WIDE_CLIENTS), (False, "tv")]
    return [(False, None), (False, WIDE_CLIENTS), (False, "tv")]


def download_youtube(url, height, progress_queue, cancel_event=None, audio=None):
    """Скачивает видео или звук. В progress_queue кладёт события для ProgressUI.

    Если способ не сработал, пробует следующий; если файл больше лимита,
    берёт качество ниже. Возвращает (папка, путь_к_файлу).
    """
    _validate(url, height)

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    directory = tempfile.mkdtemp(prefix=YOUTUBE_TMP_PREFIX, dir=DOWNLOAD_DIR)

    # cookies.txt лежит в корне проекта, независимо от папки запуска.
    cookies_path = Path(__file__).resolve().parents[2] / "cookies.txt"
    strategies = _strategies(cookies_path.is_file())
    heights = [str(height)] if audio else [
        q for q in reversed(ALLOWED_QUALITIES) if int(q) <= int(height)
    ]
    deadline = time.monotonic() + DOWNLOAD_TIMEOUT
    step = number = 0

    try:
        while True:
            use_cookies, clients = strategies[step]
            number += 1
            if number > 1:
                for leftover in glob.glob(os.path.join(directory, "*")):
                    os.remove(leftover)
                progress_queue.put({"kind": "attempt", "number": number,
                                    "quality": heights[0]})
            command = _build_command(
                url, heights[0], audio, directory,
                cookies_path if use_cookies else None, clients,
            )
            try:
                return directory, _run_ytdlp(
                    command, directory, progress_queue, cancel_event, deadline)
            except _TooBig:
                if len(heights) == 1:
                    raise
                heights.pop(0)
            except RuntimeError as error:
                low = str(error).lower()
                step += 1
                if step >= len(strategies) or any(k in low for k in PERMANENT_ERRORS):
                    raise
                log.warning("Способ %d не сработал, пробую следующий: %s",
                            number, friendly_error(error).replace("\n", " "))
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def _build_command(url, height, audio, directory, cookies_path, clients):
    command = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "--no-warnings",
        "--newline",
        "--progress",
        "--progress-template", DL_TEMPLATE,
        "--progress-template", PP_TEMPLATE,
        "--concurrent-fragments", "12",
        "--retries", "10",
        "--fragment-retries", "10",
        "--extractor-retries", "3",
        "--file-access-retries", "3",
        "--retry-sleep", "exp=1:10",
        "--socket-timeout", "20",
        "--abort-on-unavailable-fragments",
        "--match-filters", "!is_live",
        "--max-filesize", str(MAX_FILE_SIZE),
    ]

    if audio:
        # m4a у YouTube уже есть: берём как есть, без долгого перекодирования.
        command += ["--format", "ba[ext=m4a]/ba/b", "--extract-audio",
                    "--audio-format", audio, "--audio-quality", "0",
                    "--output", os.path.join(directory, "%(title).80B.%(ext)s")]
    else:
        # res считается по меньшей стороне: Shorts и ролики без точного
        # разрешения находятся. H.264/AAC в приоритете: играют везде.
        command += ["--format", "bv*+ba/b",
                    "--format-sort", f"res:{height},vcodec:h264,acodec:aac",
                    "--merge-output-format", "mp4",
                    "--output", os.path.join(directory, "%(id)s.%(ext)s")]

    if cookies_path:
        command += ["--cookies", str(cookies_path)]
    if clients:
        command += ["--extractor-args", f"youtube:player_client={clients}"]
    if shutil.which("node"):
        command += ["--js-runtimes", "node"]

    return command + ["--", url]


def _run_ytdlp(command, directory, progress_queue, cancel_event, deadline):
    """Один запуск yt-dlp. Возвращает путь к готовому файлу."""
    errors_log = []
    too_big = False
    is_live = False
    process = None
    lines = queue.Queue()
    reader = None

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        def read_output():
            try:
                for raw in process.stdout:
                    lines.put(raw)
            finally:
                lines.put(None)

        reader = threading.Thread(target=read_output, daemon=True)
        reader.start()

        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("Скачивание отменено.")

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Скачивание YouTube превысило лимит {DOWNLOAD_TIMEOUT} секунд."
                )

            try:
                line = lines.get(timeout=min(0.5, remaining))
            except queue.Empty:
                if process.poll() is not None and not reader.is_alive():
                    break
                continue

            if line is None:
                break

            line = line.strip()
            if not line:
                continue

            if "larger than max-filesize" in line:
                too_big = True
            if "does not pass filter" in line:
                is_live = True

            event = parse_ytdlp_line(line)
            if event is not None:
                progress_queue.put(event)
                continue

            if "ERROR:" in line or "WARNING:" in line:
                errors_log.append(line)

        try:
            return_code = process.wait(
                timeout=max(0.1, deadline - time.monotonic())
            )
        except subprocess.TimeoutExpired:
            raise TimeoutError(
                f"Скачивание YouTube превысило лимит {DOWNLOAD_TIMEOUT} секунд."
            )

        if is_live:
            # не RuntimeError: повторять незачем
            raise ValueError("Идёт прямая трансляция: скачаю, когда она закончится.")

        limit_text = (
            "Файл превышает лимит "
            + f"{MAX_FILE_SIZE / 1024 ** 3:.1f}".replace(".", ",") + " ГБ."
        )
        if too_big:
            raise _TooBig(limit_text)

        if return_code != 0:
            details = "\n".join(errors_log[-5:])
            raise RuntimeError(
                "yt-dlp завершился с ошибкой."
                + ("\n" + details if details
                   else " Проверь доступность видео и качество.")
            )

        files = [
            p for p in glob.glob(os.path.join(directory, "*"))
            if os.path.isfile(p) and not p.endswith((".part", ".ytdl"))
        ]

        if not files:
            raise RuntimeError("Готовый файл не найден.")

        filepath = max(files, key=os.path.getsize)
        if os.path.getsize(filepath) > MAX_FILE_SIZE:
            raise _TooBig(limit_text)

        return filepath

    except BaseException:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()
        raise

    finally:
        if process is not None and process.stdout:
            process.stdout.close()
        if reader is not None:
            reader.join(timeout=2)


# ══════════════════════════════════════════════
# 5. ОБРАБОТЧИК /download
# ══════════════════════════════════════════════

async def _ui_loop(ui, editor, progress_queue, stop):
    """Раз в 0.5 с забирает события и обновляет сообщение (с троттлингом)."""
    while not stop.is_set():
        ui.drain(progress_queue)
        if await editor.update(ui.render, force=ui.dirty):
            ui.dirty = False
        try:
            await asyncio.wait_for(stop.wait(), timeout=0.5)
        except asyncio.TimeoutError:
            pass


def install_youtube_handler(client, download_youtube=download_youtube):
    """Регистрирует команду /download."""

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"(?i)^/download(?:@\w+)?(?:\s|$)"
    ))
    async def handle_youtube_download(event):
        try:
            quality, audio, url = parse_command((event.raw_text or "").strip())
        except ValueError as error:
            text = URL_RE.sub("[ссылка]", str(error))
            await event.reply(f"❌ {text}\n\n{USAGE}")
            return

        started = time.monotonic()
        log.info(
            "Скачиваю %s: %s (чат %s)",
            audio or f"{quality}p", url[:120], event.chat_id,
        )

        ui = ProgressUI(quality, audio)
        progress_queue = queue.Queue()
        cancel_event = threading.Event()
        stop_ui = asyncio.Event()
        editor = None
        ui_task = None
        directory = None
        failed = False

        try:
            await event.delete()
            status = await event.respond(ui.render())
            editor = StatusEditor(status)

            ui_task = asyncio.create_task(
                _ui_loop(ui, editor, progress_queue, stop_ui)
            )

            async def run_download():
                ui.queued = chat_limits.busy("youtube", event.chat_id)
                ui.dirty = True
                async with chat_limits.slot("youtube", event.chat_id):
                    ui.queued = False
                    ui.dirty = True
                    ui.started = time.monotonic()
                    return await asyncio.to_thread(
                        download_youtube, url, quality,
                        progress_queue, cancel_event, audio
                    )

            directory, filepath = await run_download()

            ui.drain(progress_queue)
            file_size = Path(filepath).stat().st_size
            log.info(
                "Скачано %s: %.1f МБ за %.1f с, отправляю",
                ui.label(), file_size / 1048576, time.monotonic() - started,
            )
            ui.begin_upload(file_size)

            await fast_upload.send_media(
                client,
                event.chat_id,
                filepath,
                caption=f"📥 YouTube · {ui.label()}",
                progress_callback=ui.upload_progress,
            )

            log.info(
                "Отправлено %s, всего %.1f с",
                ui.label(), time.monotonic() - started,
            )

        except asyncio.CancelledError:
            failed = True
            log.warning("Скачивание %sp отменено", quality)
            raise

        except Exception as error:
            failed = True
            log.error(
                "Ошибка скачивания %sp: %s",
                quality, friendly_error(error).replace("\n", " "),
                exc_info=True,
            )
            text = f"❌ Ошибка:\n{friendly_error(error)}"[:1000]
            stop_ui.set()
            if ui_task:
                await asyncio.gather(ui_task, return_exceptions=True)
                ui_task = None
            if editor is not None:
                await editor.show_final(client, event.chat_id, text)
            else:
                await event.respond(text)

        finally:
            cancel_event.set()  # если процесс ещё жив, его остановят
            stop_ui.set()
            if ui_task:
                await asyncio.gather(ui_task, return_exceptions=True)
            if editor is not None and not failed:
                await editor.delete()  # успех: статус больше не нужен
            if directory:
                shutil.rmtree(directory, ignore_errors=True)

    return {
        "client": client,
        "events": events,
        "asyncio": asyncio,
        "Path": Path,
        "shutil": shutil,
        "handle_youtube_download": handle_youtube_download,
        "download_youtube": download_youtube,
        "ProgressUI": ProgressUI,
        "StatusEditor": StatusEditor,
    }
