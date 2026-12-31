"""Anonymous, direct HTTP reads for catalogue timing and readiness checks."""

from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from scripts.practice import MAX_RESPONSE, NoRedirect, PracticeError


def site_origin(value):
    parts = urlsplit(value)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or parts.netloc.endswith(":")
        or parts.path not in {"", "/"}
        or parts.port == 0
        or any(c in value for c in "?#\\")
        or any(ord(c) <= 32 for c in value)
    ):
        raise ValueError("Supply just the HTTP or HTTPS origin of your PraxiMesh site.")
    return value.removesuffix("/")


def fetch(server, path, language=None):
    headers = (
        {"Cookie": f"django_language={language}"}
        if language
        else {"Accept": "application/json", "Cache-Control": "no-cache"}
    )
    request = Request(server + path, headers=headers)
    content = "text/html" if language else "application/json"
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=6) as response:
            if response.status != 200 or response.headers.get_content_type() != content:
                raise ValueError(f"Unexpected response on {path}")
            lengths = response.headers.get_all("Content-Length", [])
            body = response.read(MAX_RESPONSE + 1)
    except HTTPError as error:
        error.close()
        raise ValueError(f"HTTP {error.code} on {path}") from None
    except (HTTPException, OSError, PracticeError) as exc:
        raise ValueError(f"Request failed on {path} ({type(exc).__name__})") from None
    if len(body) > MAX_RESPONSE:
        raise ValueError(f"Response too large on {path}")
    # A bounded HTTPResponse.read() can return a short body without raising
    # IncompleteRead, even if the received prefix is itself valid JSON.
    if lengths:
        size = lengths[0].strip()
        if (
            len(lengths) != 1
            or not size.isascii()
            or not size.isdecimal()
            or int(size) != len(body)
        ):
            raise ValueError(f"Unexpected response length on {path}")
    return body
