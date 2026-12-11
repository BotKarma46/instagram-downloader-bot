"""Проверка cookies.txt для Instagram.

Запуск (из папки бота):
    python check_cookies.py ШОРТКОД

Шорткод берётся из ссылки на пост: в instagram.com/p/AbC123xyz/ это AbC123xyz.
"""
import sys

import requests

from downloader import (
    _get_cookies_path,
    _read_cookies_dict,
    _shortcode_to_media_id,
    USER_AGENT,
    IG_APP_ID,
)


def build_session(cookies: dict) -> requests.Session:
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
    return s


def main() -> None:
    if len(sys.argv) < 2:
        print("Укажите шорткод поста: python check_cookies.py ШОРТКОД")
        print("Шорткод берётся из ссылки: в instagram.com/p/AbC123xyz/ это AbC123xyz")
        return

    path = _get_cookies_path()
    if not path:
        print("cookies.txt не найден рядом с ботом.")
        return

    cookies = _read_cookies_dict(path)
    print(f"Файл: {path}")
    print(f"Найдено cookies instagram.com: {len(cookies)}")
    missing = [n for n in ("sessionid", "csrftoken", "ds_user_id") if n not in cookies]
    for name in ("sessionid", "csrftoken", "ds_user_id"):
        print(f"  {name}: {'есть' if name not in missing else 'НЕТ'}")
    if "sessionid" in missing:
        print("\nИТОГ: в файле нет sessionid. Экспортируйте куки, находясь на instagram.com "
              "в браузере, где вы залогинены.")
        return

    shortcode = sys.argv[1]
    try:
        media_id = _shortcode_to_media_id(shortcode)
    except ValueError:
        print(f"\nИТОГ: шорткод {shortcode!r} выглядит неверно.")
        return

    print(f"\nЗапрос поста {shortcode} (media_id={media_id}):")
    s = build_session(cookies)
    try:
        r = s.get(f"https://www.instagram.com/api/v1/media/{media_id}/info/",
                  timeout=30, allow_redirects=False)
    except requests.RequestException as e:
        print(f"\nИТОГ: ошибка сети: {e}")
        return

    ctype = r.headers.get("Content-Type", "").split(";")[0]
    print(f"  HTTP {r.status_code}, {ctype or 'без Content-Type'}")

    if "json" in ctype:
        try:
            items = r.json().get("items") or []
        except ValueError:
            items = []
        if items:
            print("\nИТОГ: всё в порядке, Instagram отдаёт данные поста.")
            return
        print("\nИТОГ: Instagram ответил, но без данных поста. Возможно, пост закрыт или удалён, "
              "попробуйте другой шорткод.")
        return

    if 300 <= r.status_code < 400:
        print(f"  редирект на {r.headers.get('Location', '?')[:100]}")
    print("\nИТОГ: Instagram не принял сессию. Экспортируйте cookies.txt заново "
          "(см. README) и проверьте ещё раз.")


if __name__ == "__main__":
    main()
