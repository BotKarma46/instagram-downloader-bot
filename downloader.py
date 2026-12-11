import os
import re
import time
import shutil

import requests
import yt_dlp

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIES_PATH = os.path.join(BASE_DIR, "cookies.txt")
DOWNLOADS_DIR = os.path.join(BASE_DIR, "downloads")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

MOBILE_UA = (
    "Instagram 275.0.0.27.98 Android (33/13; 420dpi; 1080x2400; "
    "samsung; SM-G991B; o1s; exynos2100; en_US; 458229237)"
)

IG_APP_ID = "936619743392459"
_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


class _SilentLogger:
    def debug(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


def _get_cookies_path() -> str | None:
    if os.path.exists(COOKIES_PATH):
        return COOKIES_PATH
    if os.path.exists("cookies.txt"):
        return os.path.abspath("cookies.txt")
    return None


def _read_cookies_dict(cookies_path: str) -> dict:
    """Читает Netscape cookies.txt (включая #HttpOnly_) в словарь name -> value."""
    cookies = {}
    with open(cookies_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("#HttpOnly_"):
                line = line[len("#HttpOnly_"):]
            elif not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= 7 and "instagram.com" in parts[0]:
                cookies[parts[5]] = parts[6]
    return cookies


def _shortcode_to_media_id(shortcode: str) -> int:
    shortcode = shortcode[:11]
    n = 0
    for ch in shortcode:
        n = n * 64 + _ALPHABET.index(ch)
    return n


def _pick_urls(item: dict) -> list[tuple[str, str]]:
    """Возвращает [(url, ext), ...] для поста/сторис (в т.ч. карусели)."""
    nodes = item.get("carousel_media") or [item]
    result = []
    for node in nodes:
        if node.get("video_versions"):
            result.append((node["video_versions"][0]["url"], ".mp4"))
        elif node.get("image_versions2"):
            result.append(
                (node["image_versions2"]["candidates"][0]["url"], ".jpg"))
    return result


def _download_via_api(media_id: int, cookies_path: str, folder: str) -> None:
    """Скачивает пост/сторис/карусель через web API Instagram с вашими куками."""
    cookies = _read_cookies_dict(cookies_path)
    if "sessionid" not in cookies:
        raise ValueError(
            "В cookies.txt нет sessionid — экспортируйте куки, будучи залогиненным в Instagram."
        )

    s = requests.Session()
    s.cookies.update(cookies)
    s.headers.update({
        "User-Agent": USER_AGENT,
        "X-IG-App-ID": IG_APP_ID,
        "X-CSRFToken": cookies.get("csrftoken", ""),
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://www.instagram.com/",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "X-ASBD-ID": "129477",
        "X-IG-WWW-Claim": "0",
        "Origin": "https://www.instagram.com",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    })

    endpoints = [
        ("https://www.instagram.com/api/v1/media/{}/info/", {}),
        ("https://i.instagram.com/api/v1/media/{}/info/", {"User-Agent": MOBILE_UA}),
    ]
    data = None
    problems = []
    for base, extra_headers in endpoints:
        host = base.split("/")[2]
        r = s.get(base.format(media_id), headers=extra_headers,
                  timeout=30, allow_redirects=False)

        if r.status_code in (301, 302, 303, 307, 308):
            problems.append(
                f"{host}: редирект на {r.headers.get('Location', '?')[:80]} (похоже на страницу логина)")
            continue
        if r.status_code == 404:
            problems.append(f"{host}: HTTP 404 (media_id={media_id})")
            continue
        if r.status_code == 429:
            problems.append(
                f"{host}: HTTP 429 (слишком много запросов, подождите)")
            continue
        if "json" not in r.headers.get("Content-Type", ""):
            problems.append(
                f"{host}: HTTP {r.status_code}, не JSON: {r.text[:100]!r}")
            continue
        try:
            j = r.json()
        except ValueError:
            problems.append(
                f"{host}: HTTP {r.status_code}, битый JSON: {r.text[:100]!r}")
            continue
        if r.status_code in (401, 403) or j.get("message") == "login_required":
            problems.append(f"{host}: HTTP {r.status_code}, login_required")
            continue

        if not j.get("items"):
            keys = ", ".join(sorted(j.keys()))
            problems.append(
                f"{host}: HTTP {r.status_code}, пустой items "
                f"(status={j.get('status')!r}, message={j.get('message')!r}, поля: {keys})"
            )
            continue

        data = j
        break

    if data is None:
        raise ValueError(
            "Instagram не отдал данные (пост удалён/закрыт, либо cookies недействительны, либо IP ограничен):\n"
            + "\n".join(problems)
        )

    items = data["items"]

    urls = _pick_urls(items[0])
    if not urls:
        raise ValueError("В ответе Instagram нет ссылок на медиа.")

    for i, (url, ext) in enumerate(urls, 1):
        resp = requests.get(
            url, headers={"User-Agent": USER_AGENT}, timeout=60)
        resp.raise_for_status()
        with open(os.path.join(folder, f"{media_id}_{i:02d}{ext}"), "wb") as f:
            f.write(resp.content)


def _download_via_ytdlp(url: str, folder: str, cookies_path: str | None) -> None:
    ydl_opts = {
        "outtmpl": os.path.join(folder, "%(id)s.%(ext)s"),
        "format": "best",
        "quiet": True,
        "no_warnings": True,
        "logger": _SilentLogger(),
    }
    if cookies_path:
        ydl_opts["cookiefile"] = cookies_path
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])


def _get_media_files(folder: str) -> list[str]:
    """Собирает только фото и видео из папки."""
    allowed_ext = (".mp4", ".jpg", ".jpeg", ".png", ".webp")
    if not os.path.exists(folder):
        return []
    return [
        os.path.join(folder, f)
        for f in sorted(os.listdir(folder))
        if f.lower().endswith(allowed_ext)
    ]


def download_instagram(url: str, user_id: int) -> list[str]:
    """Скачивает Reels, видео, фото, карусели и сторис из Instagram."""
    folder_name = os.path.join(DOWNLOADS_DIR, f"{user_id}_{int(time.time())}")
    os.makedirs(folder_name, exist_ok=True)
    cookies_path = _get_cookies_path()

    try:

        story_match = re.search(r"/stories/([^/]+)/(\d+)", url)
        if story_match:
            if story_match.group(1) == "highlights":
                raise ValueError(
                    "Highlights (закреплённые сторис) пока не поддерживаются.")
            if not cookies_path:
                raise ValueError(
                    "Для скачивания сторис нужен файл cookies.txt в папке бота.")
            _download_via_api(int(story_match.group(2)),
                              cookies_path, folder_name)
            files = _get_media_files(folder_name)
            if files:
                return files
            raise ValueError("Сторис не найдена.")

        post_match = re.search(r"/(?:p|reels?|tv)/([A-Za-z0-9_-]+)", url)
        last_error = None

        if post_match and cookies_path:
            try:
                _download_via_api(
                    _shortcode_to_media_id(post_match.group(
                        1)), cookies_path, folder_name
                )
            except Exception as e:
                last_error = e

        files = _get_media_files(folder_name)
        if files:
            return files

        try:
            _download_via_ytdlp(url, folder_name, cookies_path)
        except Exception as e:
            last_error = last_error or e

        files = _get_media_files(folder_name)
        if files:
            return files

        if not cookies_path:
            raise ValueError(
                "Файл cookies.txt не найден в папке бота. Добавьте его для скачивания фото и сторис."
            )
        raise ValueError(f"Не удалось скачать медиа.\n{last_error}")

    except Exception:
        shutil.rmtree(folder_name, ignore_errors=True)
        raise
