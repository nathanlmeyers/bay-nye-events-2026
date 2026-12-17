"""Tiny stdlib HTTP helper: polite rate limiting, retries, optional on-disk cache."""
import gzip
import hashlib
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

# Set NYE_CACHE_DIR to reuse responses between runs while developing.
CACHE_DIR = os.environ.get("NYE_CACHE_DIR")
MIN_INTERVAL = float(os.environ.get("NYE_MIN_INTERVAL", "0.6"))
# Per-host minimum spacing (seconds) for sites that rate-limit aggressively.
HOST_INTERVAL = {"www.eventbrite.com": float(os.environ.get("NYE_EB_INTERVAL", "2.5"))}
_last = {}


def _ssl_context():
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    ctx = ssl.create_default_context()
    if not ctx.get_ca_certs() and os.path.exists("/etc/ssl/cert.pem"):
        ctx = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
    return ctx


SSL_CTX = _ssl_context()


def _throttle(host):
    now = time.time()
    wait = _last.get(host, 0) + HOST_INTERVAL.get(host, MIN_INTERVAL) - now
    if wait > 0:
        time.sleep(wait)
    _last[host] = time.time()


def _cache_path(key):
    if not CACHE_DIR:
        return None
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, hashlib.sha1(key.encode()).hexdigest())


def _firecrawl(url):
    """Fetch raw HTML through the Firecrawl CLI (different egress IPs) when a site rate-limits us."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "page.html")
        subprocess.run(["firecrawl", "scrape", url, "-f", "rawHtml", "-o", out],
                       check=True, capture_output=True, timeout=180)
        with open(out, encoding="utf-8", errors="replace") as f:
            return f.read()


FIRECRAWL_OK = bool(shutil.which("firecrawl")) and os.environ.get("NYE_FIRECRAWL", "1") != "0"


def fetch(url, data=None, headers=None, retries=4, timeout=30):
    """Return response body as text. `data` (dict) is sent as a JSON POST."""
    body = json.dumps(data).encode() if data is not None else None
    key = url + "|" + (body.decode() if body else "")
    cp = _cache_path(key)
    if cp and os.path.exists(cp):
        with open(cp, encoding="utf-8") as f:
            return f.read()
    h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip"}
    if body is not None:
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    host = urllib.parse.urlsplit(url).netloc
    err = None
    for attempt in range(retries):
        _throttle(host)
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                text = raw.decode("utf-8", errors="replace")
            if cp:
                with open(cp, "w", encoding="utf-8") as f:
                    f.write(text)
            return text
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = e
            code = getattr(e, "code", None)
            blocked = code in (403, 405, 429)
            if code and 400 <= code < 500 and not blocked:
                break
            if blocked and data is None and FIRECRAWL_OK:
                try:
                    text = _firecrawl(url)
                    if cp:
                        with open(cp, "w", encoding="utf-8") as f:
                            f.write(text)
                    return text
                except Exception as fe:  # noqa: BLE001
                    err = fe
            if code in (403, 405):
                break  # bot wall (e.g. Eventbrite vs. datacenter IPs); retrying won't help
            time.sleep(30 * (attempt + 1) if code == 429 else 2 * (attempt + 1))
    raise RuntimeError(f"fetch failed {url}: {err}")


def fetch_json(url, data=None, headers=None):
    return json.loads(fetch(url, data=data, headers=headers))

