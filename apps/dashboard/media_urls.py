from django.templatetags.static import static

from .validators import safe_media_url


def stored_file_url(field_file) -> str:
    if not field_file or not getattr(field_file, "name", ""):
        return ""
    try:
        if field_file.storage.exists(field_file.name):
            return field_file.url
    except (OSError, ValueError):
        return ""
    return ""


def image_url_with_fallback(field_file, external_url: str = "", fallback: str = "images/media-placeholder.svg") -> str:
    return stored_file_url(field_file) or safe_media_url(external_url) or static(fallback)
