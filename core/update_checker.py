import json
import re
import urllib.error
import urllib.request

LATEST_RELEASE_API = f"https://api.github.com/repos/utkucanc/yznvltranslate/releases/latest"


def _parse_version(version_str: str) -> tuple[int, ...]:
    
    cleaned = version_str.strip().lstrip("vV")
    numbers = re.findall(r"\d+", cleaned)
    return tuple(int(n) for n in numbers) if numbers else (0,)


def check_for_updates(current_version: str, timeout: int = 5) -> dict | None:
    """
    GitHub'da daha yeni bir sürüm varsa bilgilerini dict olarak döner,
    aksi halde veya hata durumunda None döner.
    """
    request = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "yznvltranslate-update-checker",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None

    tag_name = data.get("tag_name", "")
    html_url = data.get("html_url", "")
    body = data.get("body", "")

    if not tag_name or not html_url:
        return None

    if _parse_version(tag_name) > _parse_version(current_version):
        return {
            "latest_version": tag_name,
            "current_version": current_version,
            "url": html_url,
            "notes": body.strip(),
        }
    return None