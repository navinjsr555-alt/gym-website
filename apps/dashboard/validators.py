import re
from urllib.parse import parse_qs, unquote, urlsplit

from django.core.exceptions import ValidationError

YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = {"youtu.be", "youtube.com", "www.youtube.com", "m.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}


def _youtube_id(value: str) -> str:
    parts = urlsplit((value or "").strip())
    if parts.scheme != "https" or (parts.hostname or "").lower() not in YOUTUBE_HOSTS:
        return ""

    if (parts.hostname or "").lower() == "youtu.be":
        candidate = parts.path.strip("/").split("/", 1)[0]
    elif parts.path.rstrip("/").endswith(("/embed", "/shorts", "/live")):
        candidate = ""
    elif any(part in parts.path.split("/") for part in ("embed", "shorts", "live")):
        path_parts = [part for part in parts.path.split("/") if part]
        candidate = path_parts[-1] if len(path_parts) >= 2 else ""
    else:
        candidate = parse_qs(parts.query).get("v", [""])[0]

    return candidate if YOUTUBE_ID_RE.fullmatch(candidate) else ""


def validate_youtube_url(value: str) -> None:
    if value and not _youtube_id(value):
        raise ValidationError("Enter a valid HTTPS YouTube video URL.")


def youtube_embed_url(value: str) -> str:
    video_id = _youtube_id(value)
    return f"https://www.youtube-nocookie.com/embed/{video_id}" if video_id else ""


def validate_safe_media_url(value: str) -> None:
    value = (value or "").strip()
    if not value:
        return

    if "\\" in value or value.startswith("//"):
        raise ValidationError("Use an HTTPS URL or a safe path under /static/.")

    try:
        parts = urlsplit(value)
    except ValueError as exc:
        raise ValidationError("Enter a valid HTTPS URL or static path.") from exc

    if parts.scheme:
        if parts.scheme.lower() != "https" or not parts.hostname or parts.username or parts.password:
            raise ValidationError("External media URLs must use HTTPS and must not include credentials.")
        return

    decoded_path = parts.path
    for _ in range(3):
        decoded_path = unquote(decoded_path)
    if "\\" in decoded_path:
        raise ValidationError("Static media paths cannot contain backslashes.")
    path_parts = [part for part in decoded_path.split("/") if part]
    if not parts.path or parts.netloc or any(part in {".", ".."} for part in path_parts):
        raise ValidationError("Use a safe relative path under /static/.")
    if not (decoded_path.startswith("/static/") or decoded_path.startswith("static/")):
        raise ValidationError("Relative media paths must point under /static/.")


def safe_media_url(value: str) -> str:
    try:
        validate_safe_media_url(value)
    except ValidationError:
        return ""
    value = (value or "").strip()
    return f"/{value}" if value.startswith("static/") else value
