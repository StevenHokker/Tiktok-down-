# -*- coding: utf-8 -*-
"""Единые правила имён скачанных файлов.

Их используют и загрузчики (tiktok, youtube), и tools/trash_collector.py:
если поменять шаблон здесь, мусоросборник продолжит находить старые загрузки.
"""
import re

# yt-dlp outtmpl: <id видео>_<unix-время>.<расширение>
OUTTMPL_NAME = "%(id)s_%(epoch)s.%(ext)s"

# Префиксы временных папок внутри DOWNLOAD_DIR (tempfile.mkdtemp(prefix=...)).
YOUTUBE_TMP_PREFIX = "youtube_"
TIKTOK_PHOTOS_TMP_PREFIX = "tiktok_photos_"
TEMP_DIR_PREFIXES = (YOUTUBE_TMP_PREFIX, TIKTOK_PHOTOS_TMP_PREFIX)

# Имя файла, подходящее под OUTTMPL_NAME (в том числе недокачанное).
FILE_RE = re.compile(r"^\d{6,}_\d{9,}\.[A-Za-z0-9]+(\.(part|ytdl|temp))?$")
