"""Downloads pages for a single domain, politely and sequentially.

Everything in here operates on one domain at a time (one requests.Session,
one delay between requests) so that scraping many domains never hammers a
single host with a burst of concurrent/rapid requests, which is how an IP
gets rate-limited or banned.
"""
import gzip
import hashlib
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from app.config import DATA_DIR, REQUEST_TIMEOUT, USER_AGENT

_SAFE_CHARS = re.compile(r"[^a-zA-Z0-9._-]+")

# downloaded pages live under data/html/<domain>/<shard1>/<shard2>/<file> -
# sharding by the md5 of the filename keeps any single directory from ever
# holding more than a few thousand entries, even with millions of pages.
HTML_SUBDIR = "html"
# parsed articles mirror that same domain/shard1/shard2 layout, under
# data/json/ instead, so the two trees line up file-for-file.
JSON_SUBDIR = "json"


def strip_scripts(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for script in soup.find_all("script"):
        script.decompose()
    return str(soup)


def _slugify_path(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.strip("/") or "index"
    slug = _SAFE_CHARS.sub("_", path)
    if parsed.query:
        slug += "_" + _SAFE_CHARS.sub("_", parsed.query)
    return slug[:200]


def _shard_dirs(filename: str) -> tuple[str, str]:
    digest = hashlib.md5(filename.encode("utf-8")).hexdigest()
    return digest[:2], digest[2:4]


def file_path_for(domain_name: str, url: str, ext: str = ".html") -> Path:
    slug = _slugify_path(url)
    # the url's own path may already end in this extension (robots.txt,
    # sitemap.xml, ...) - don't double it up.
    filename = slug if slug.lower().endswith(ext.lower()) else f"{slug}{ext}"
    shard1, shard2 = _shard_dirs(filename)
    return Path(DATA_DIR) / HTML_SUBDIR / domain_name / shard1 / shard2 / filename


def json_path_for(domain_name: str, url: str) -> Path:
    """Where the parsed-json counterpart of `file_path_for(..., ext='.html')`
    lives - same domain/shard1/shard2 bucket, just under data/json/ with a
    .json suffix instead.
    """
    html_path = file_path_for(domain_name, url, ext=".html")
    relative = html_path.relative_to(Path(DATA_DIR) / HTML_SUBDIR)
    return (Path(DATA_DIR) / JSON_SUBDIR / relative).with_suffix(".json")


class DomainDownloader:
    """Sequential, rate-limited downloader bound to a single domain."""

    def __init__(self, domain_name: str, delay_seconds: float):
        self.domain_name = domain_name
        self.delay_seconds = max(delay_seconds, 0)
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self._first_request = True

    def _throttle(self) -> None:
        if self._first_request:
            self._first_request = False
            return
        time.sleep(self.delay_seconds)

    def _get(self, url: str) -> requests.Response:
        self._throttle()
        resp = self.session.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        return resp

    def fetch_text(self, url: str) -> str:
        resp = self._get(url)
        resp.encoding = resp.encoding or "utf-8"
        return resp.text

    def fetch_bytes(self, url: str) -> bytes:
        """Fetch raw bytes, transparently gunzipping file-level gzip (e.g. sitemap.xml.gz)."""
        resp = self._get(url)
        content = resp.content
        if url.endswith(".gz") or resp.headers.get("Content-Type", "").endswith("gzip"):
            try:
                content = gzip.decompress(content)
            except OSError:
                pass
        return content

    def save_html(self, url: str, html: str) -> Path:
        cleaned = strip_scripts(html)
        path = file_path_for(self.domain_name, url, ext=".html")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(cleaned, encoding="utf-8")
        return path

    def close(self) -> None:
        self.session.close()
