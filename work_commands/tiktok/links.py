"""Какие ссылки считаются TikTok и как привести их к виду, понятному загрузчикам."""
import re
import urllib.parse

# Схема необязательна, но без неё перед доменом не должно быть части другого адреса.
TIKTOK_REGEX = re.compile(
    r'(?:https?://|(?<![\w./@=-]))'
    r'(?:[\w-]+\.)*(?:tiktok|tiktokv|vxtiktok|tnktok)\.com/'
    r'[^\s<>"\']*[^\s<>"\'.,;:!?)\]}»…]',
    re.IGNORECASE
)

_POST_ID = re.compile(
    r"/(?:share/(?:video|photo)|embed(?:/v\d)?|player/v1|v)/(\d{8,})", re.IGNORECASE)


def normalize(url):
    """https, зеркала и служебные виды ссылок -> обычная ссылка tiktok.com."""
    url = re.sub(r"(?i)^(?:https?://)?", "https://", url.strip())
    parsed = urllib.parse.urlsplit(url)
    if parsed.username or parsed.password or not parsed.hostname:
        return url
    host = parsed.hostname.lower()
    host = re.sub(r"(^|\.)(?:tiktokv|vxtiktok|tnktok)\.com$", r"\1tiktok.com", host)
    if host != "tiktok.com" and not host.endswith(".tiktok.com"):
        return url

    query = urllib.parse.parse_qs(parsed.query)
    # Страница логина вместо видео: настоящий адрес лежит в redirect_url.
    if parsed.path.startswith("/login") and query.get("redirect_url"):
        target = query["redirect_url"][0]
        if "/login" not in target:
            return normalize(target)

    match = _POST_ID.search(parsed.path)
    post_id = match.group(1) if match else None
    if not post_id and "/video/" not in parsed.path and "/photo/" not in parsed.path:
        post_id = next((query[k][0] for k in ("modal_id", "item_id", "share_item_id")
                        if query.get(k) and query[k][0].isdigit()), None)
    if post_id:
        kind = "photo" if "/photo/" in parsed.path else "video"
        return f"https://www.tiktok.com/@_/{kind}/{post_id}"

    return urllib.parse.urlunsplit(("https", host, parsed.path, parsed.query, ""))


def is_short(url):
    """Короткая ссылка: настоящий адрес узнаётся только по переадресации."""
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    return host in ("vm.tiktok.com", "vt.tiktok.com") or parsed.path.startswith("/t/")


def is_post(url):
    """Один пост или короткая ссылка. Профили и ленты не качаем."""
    url = normalize(url)
    path = urllib.parse.urlsplit(url).path
    return is_short(url) or "/video/" in path or "/photo/" in path
