import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.core.files.utils import validate_file_name


class SupabaseStorage(Storage):
    """Private Supabase Storage backend using the authenticated Storage REST API."""

    signed_url_ttl = 3600
    signed_url_cache_margin = 120

    def __init__(self):
        self.base_url = settings.SUPABASE_URL.rstrip("/")
        self.service_key = settings.SUPABASE_SERVICE_ROLE_KEY
        self.bucket = settings.SUPABASE_STORAGE_BUCKET
        if not self.base_url or not self.service_key or not self.bucket:
            raise ImproperlyConfigured("Supabase Storage credentials and bucket must be configured.")
        endpoint = urlsplit(self.base_url)
        is_local_http = endpoint.scheme == "http" and endpoint.hostname in {"localhost", "127.0.0.1"}
        if not endpoint.hostname or (endpoint.scheme != "https" and not (settings.DEBUG and is_local_http)):
            raise ImproperlyConfigured("SUPABASE_URL must use HTTPS outside local development.")
        self._signed_urls: dict[str, tuple[float, str]] = {}
        self._exists_cache: dict[str, tuple[float, bool]] = {}

    def _object_path(self, name: str) -> str:
        safe_name = validate_file_name(name, allow_relative_path=True)
        return f"{quote(self.bucket, safe='')}/{quote(safe_name, safe='/')}"

    def _request(self, path: str, method: str, *, body: bytes | None = None, content_type: str = ""):
        headers = {
            "apikey": self.service_key,
            "Authorization": f"Bearer {self.service_key}",
        }
        if content_type:
            headers["Content-Type"] = content_type
        request = Request(
            f"{self.base_url}/storage/v1/{path}",
            data=body,
            headers=headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=25) as response:
                return response.status, dict(response.headers.items()), response.read()
        except HTTPError as exc:
            return exc.code, dict(exc.headers.items()) if exc.headers else {}, exc.read()
        except URLError as exc:
            raise OSError("Could not reach Supabase Storage.") from exc

    def _open(self, name: str, mode: str = "rb"):
        if mode not in {"rb", "r"}:
            raise ValueError("SupabaseStorage only supports reading stored uploads.")
        status, _, data = self._request(f"object/{self._object_path(name)}", "GET")
        if status == 404:
            raise FileNotFoundError(name)
        if status != 200:
            raise OSError(f"Supabase Storage download failed with HTTP {status}.")
        return ContentFile(data, name=name)

    def _save(self, name: str, content):
        safe_name = validate_file_name(name, allow_relative_path=True)
        body = b"".join(content.chunks())
        mime_type = getattr(content, "content_type", None) or "application/octet-stream"
        status, _, _ = self._request(
            f"object/{self._object_path(safe_name)}",
            "POST",
            body=body,
            content_type=mime_type,
        )
        if status not in {200, 201, 204}:
            raise OSError(f"Supabase Storage upload failed with HTTP {status}.")
        self._exists_cache.pop(safe_name, None)
        self._signed_urls.pop(safe_name, None)
        return safe_name

    def exists(self, name: str) -> bool:
        if not name:
            return False
        cached = self._exists_cache.get(name)
        if cached and cached[0] > time.monotonic():
            return cached[1]

        path = f"object/info/{self._object_path(name)}"
        request = Request(
            f"{self.base_url}/storage/v1/{path}",
            headers={"apikey": self.service_key, "Authorization": f"Bearer {self.service_key}"},
            method="HEAD",
        )
        try:
            with urlopen(request, timeout=12) as response:
                found = response.status == 200
        except HTTPError:
            found = False
        except URLError:
            found = False

        self._exists_cache[name] = (time.monotonic() + 180, found)
        return found

    def delete(self, name: str):
        if not name:
            return
        status, _, _ = self._request(f"object/{self._object_path(name)}", "DELETE")
        if status not in {200, 204, 404}:
            raise OSError(f"Supabase Storage delete failed with HTTP {status}.")
        self._exists_cache.pop(name, None)
        self._signed_urls.pop(name, None)

    def size(self, name: str) -> int:
        request = Request(
            f"{self.base_url}/storage/v1/object/info/{self._object_path(name)}",
            headers={"apikey": self.service_key, "Authorization": f"Bearer {self.service_key}"},
            method="HEAD",
        )
        try:
            with urlopen(request, timeout=12) as response:
                return int(response.headers.get("Content-Length", "0"))
        except (HTTPError, URLError, ValueError) as exc:
            raise FileNotFoundError(name) from exc

    def listdir(self, path: str):
        return [], []

    def url(self, name: str) -> str:
        cached = self._signed_urls.get(name)
        if cached and cached[0] > time.monotonic():
            return cached[1]

        payload = json.dumps({"expiresIn": self.signed_url_ttl}).encode("utf-8")
        status, _, data = self._request(
            f"object/sign/{self._object_path(name)}",
            "POST",
            body=payload,
            content_type="application/json",
        )
        if status not in {200, 201}:
            raise OSError(f"Supabase Storage could not create a signed URL (HTTP {status}).")
        response = json.loads(data.decode("utf-8"))
        signed_path = response.get("signedURL", "")
        if not signed_path:
            raise OSError("Supabase Storage returned an empty signed URL.")
        if signed_path.startswith("https://"):
            signed_url = signed_path
        elif signed_path.startswith("/storage/v1/"):
            signed_url = f"{self.base_url}{signed_path}"
        else:
            signed_url = f"{self.base_url}/storage/v1/{signed_path.lstrip('/')}"
        self._signed_urls[name] = (
            time.monotonic() + self.signed_url_ttl - self.signed_url_cache_margin,
            signed_url,
        )
        return signed_url
