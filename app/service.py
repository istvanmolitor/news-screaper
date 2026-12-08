"""High level operations tying together robots/sitemap/rss discovery and downloading.

Discovery now happens as a side effect of downloading: a domain's robots.txt,
sitemap(s) and rss feed(s) are themselves rows in the `urls` table (url_type
ROBOTS / SITEMAP / RSS). Downloading a ROBOTS url enqueues its sitemap
url(s); downloading a SITEMAP url enqueues the pages (or further sitemaps,
for a sitemap index) it lists; downloading an RSS url enqueues the pages it
links to - cascading all the way down to PAGE urls.
"""
import hashlib
import json
import logging
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import DATA_DIR, DEFAULT_CRAWL_DELAY
from app.downloader import HTML_SUBDIR, DomainDownloader, json_path_for
from app.models import Domain, Url, UrlStatus, UrlType
from app.parsers import get_parser
from app.robots import parse_robots
from app.rss import parse_rss
from app.sitemap import parse_sitemap

logger = logging.getLogger(__name__)


def url_hash(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def _normalize_domain_name(name: str) -> str:
    return name.strip().lower().removeprefix("http://").removeprefix("https://").rstrip("/")


def add_domain(db: Session, name: str, scheme: str = "https") -> Domain:
    name = _normalize_domain_name(name)
    existing = db.query(Domain).filter_by(name=name).one_or_none()
    if existing:
        return existing

    domain = Domain(name=name, scheme=scheme)
    db.add(domain)
    db.commit()
    return domain


def find_domain(db: Session, name: str) -> Domain | None:
    return db.query(Domain).filter_by(name=_normalize_domain_name(name)).one_or_none()


def list_domains(db: Session) -> list[Domain]:
    return db.query(Domain).order_by(Domain.name).all()


def delete_domain(db: Session, domain: Domain) -> int:
    """Delete `domain`, all of its queued/downloaded urls, and its downloaded
    files on disk. Returns the number of url rows removed.
    """
    domain_name = domain.name

    # bulk DELETE instead of the ORM cascade - a domain can have hundreds of
    # thousands of url rows, and loading them all into the session just to
    # cascade-delete would be needlessly slow.
    deleted = db.query(Url).filter_by(domain_id=domain.id).delete(synchronize_session=False)
    db.delete(domain)
    db.commit()

    shutil.rmtree(Path(DATA_DIR) / HTML_SUBDIR / domain_name, ignore_errors=True)
    return deleted


def domain_url_counts(db: Session, domain: Domain) -> dict[UrlStatus, int]:
    rows = (
        db.query(Url.status, func.count(Url.id))
        .filter_by(domain_id=domain.id)
        .group_by(Url.status)
        .all()
    )
    counts = {status: 0 for status in UrlStatus}
    counts.update(dict(rows))
    return counts


def _enqueue(db: Session, domain: Domain, url: str, url_type: UrlType) -> bool:
    """Add `url` to the queue if it isn't already known. Returns True if added."""
    h = url_hash(url)
    if db.query(Url).filter_by(url_hash=h).one_or_none():
        return False
    db.add(Url(domain_id=domain.id, url=url, url_hash=h, url_type=url_type))
    return True


def discover_domain(db: Session, domain: Domain) -> int:
    """Seed `domain`'s robots.txt as a pending url, if not already queued. Returns count added."""
    robots_url = urljoin(domain.base_url + "/", "robots.txt")
    added = 1 if _enqueue(db, domain, robots_url, UrlType.ROBOTS) else 0
    db.commit()
    logger.info("discover %s: %d new url(s)", domain.name, added)
    return added


def add_url(db: Session, domain: Domain, url: str, url_type: UrlType) -> bool:
    """Queue an arbitrary url for `domain` with the given type. Returns True if newly queued."""
    added = _enqueue(db, domain, url, url_type)
    db.commit()
    return added


def add_feed(db: Session, domain: Domain, feed_url: str) -> bool:
    """Register an RSS/Atom feed url for `domain`. Returns True if newly queued."""
    return add_url(db, domain, feed_url, UrlType.RSS)


def _handle_robots(db: Session, domain: Domain, downloader: DomainDownloader, url_obj: Url) -> None:
    try:
        raw = downloader.fetch_text(url_obj.url)
    except Exception as exc:  # noqa: BLE001 - robots.txt is optional, fall back below
        raw = ""
        url_obj.status = UrlStatus.FAILED
        url_obj.error = str(exc)[:500]
        logger.info("no robots.txt for %s: %s", domain.name, exc)
    else:
        url_obj.status = UrlStatus.DOWNLOADED
        url_obj.downloaded_at = datetime.utcnow()

    info = parse_robots(raw)
    domain.robots_txt = raw
    domain.crawl_delay = info.crawl_delay
    domain.robots_fetched_at = datetime.utcnow()
    db.add(domain)

    # robots.txt should contain absolute Sitemap URLs, but some sites emit
    # relative ones (e.g. "Sitemap: /sitemap.xml") - resolve against the domain.
    sitemap_urls = [urljoin(domain.base_url + "/", s) for s in info.sitemaps]
    if not sitemap_urls:
        sitemap_urls = [urljoin(domain.base_url + "/", "sitemap.xml")]

    for sitemap_url in sitemap_urls:
        _enqueue(db, domain, sitemap_url, UrlType.SITEMAP)


def _handle_sitemap(db: Session, domain: Domain, downloader: DomainDownloader, url_obj: Url) -> None:
    content = downloader.fetch_bytes(url_obj.url)

    url_obj.status = UrlStatus.DOWNLOADED
    url_obj.downloaded_at = datetime.utcnow()
    domain.sitemaps_fetched_at = datetime.utcnow()
    db.add(domain)

    kind, links = parse_sitemap(content, url_obj.url)
    # a sitemap index points at further sitemaps; a urlset points at pages -
    # either way, queue them and let the next pass through the queue handle it.
    child_type = UrlType.SITEMAP if kind == "sitemapindex" else UrlType.PAGE
    for link in links:
        _enqueue(db, domain, link, child_type)


def _handle_rss(db: Session, domain: Domain, downloader: DomainDownloader, url_obj: Url) -> None:
    content = downloader.fetch_bytes(url_obj.url)

    url_obj.status = UrlStatus.DOWNLOADED
    url_obj.downloaded_at = datetime.utcnow()

    for link in parse_rss(content, url_obj.url):
        _enqueue(db, domain, link, UrlType.PAGE)


def _handle_page(downloader: DomainDownloader, url_obj: Url) -> None:
    html = downloader.fetch_text(url_obj.url)
    url_obj.file_path = str(downloader.save_html(url_obj.url, html))
    url_obj.status = UrlStatus.DOWNLOADED
    url_obj.downloaded_at = datetime.utcnow()


def download_domain(
    db: Session,
    domain: Domain,
    limit: int,
    on_progress: Callable[[Url, int], None] | None = None,
) -> int:
    """Work through `domain`'s pending queue, one url at a time.

    robots.txt, sitemap and rss urls are structural - processing them just
    enqueues more urls and doesn't count against `limit`. `limit` caps how
    many PAGE urls get downloaded in this call. Returns the number of pages
    downloaded.

    `on_progress`, if given, is called after every url (structural or page)
    is processed, with that url and the running downloaded-page count - e.g.
    to drive a progress bar.
    """
    delay = domain.crawl_delay or DEFAULT_CRAWL_DELAY
    downloader = DomainDownloader(domain.name, delay)
    downloaded = 0

    try:
        while downloaded < limit:
            # prefer a pending PAGE url (already known, ready to download) over
            # structural robots/sitemap/rss urls - otherwise a large sitemap
            # index would fully expand every sibling sitemap before any page
            # gets downloaded, even once pages are sitting in the queue.
            url_obj = (
                db.query(Url)
                .filter_by(domain_id=domain.id, status=UrlStatus.PENDING)
                .order_by(Url.url_type != UrlType.PAGE, Url.discovered_at.asc())
                .first()
            )
            if url_obj is None:
                break

            try:
                if url_obj.url_type == UrlType.ROBOTS:
                    _handle_robots(db, domain, downloader, url_obj)
                elif url_obj.url_type == UrlType.SITEMAP:
                    _handle_sitemap(db, domain, downloader, url_obj)
                elif url_obj.url_type == UrlType.RSS:
                    _handle_rss(db, domain, downloader, url_obj)
                else:
                    _handle_page(downloader, url_obj)
                    downloaded += 1
            except Exception as exc:  # noqa: BLE001 - keep crawling other urls
                url_obj.status = UrlStatus.FAILED
                url_obj.error = str(exc)[:500]
                logger.warning("failed %s: %s", url_obj.url, exc)

            db.add(url_obj)
            db.commit()
            if on_progress:
                on_progress(url_obj, downloaded)
    finally:
        downloader.close()

    return downloaded


def parse_domain(
    db: Session,
    domain: Domain,
    limit: int,
    on_progress: Callable[[Url, int], None] | None = None,
    force: bool = False,
) -> int:
    """Turn up to `limit` already-downloaded PAGE urls for `domain` into
    json files under data/json/ (same domain/shard layout as data/html/),
    using the domain's registered parser class (falling back to the generic
    one). Returns the number of urls processed.

    Without `force`, only urls with `parsed_at IS NULL` are picked up - the
    normal incremental mode. With `force`, every downloaded PAGE url is
    reprocessed and its json file overwritten, e.g. to regenerate everything
    after a parser change; an id cursor (not `parsed_at`) tracks progress
    through the batch in that case, since parsed_at can't tell "already
    reprocessed this call" from "reprocessed last time" once it's being
    overwritten regardless.

    `parsed_at` is stamped whether parsing succeeds or fails, so a page that
    keeps failing isn't picked up again on every call - with millions of
    rows expected, an unbounded retry loop isn't an option. Failures are
    recorded in `error` instead.

    `on_progress`, if given, is called after every url processed, with that
    url and the running processed count - e.g. to drive a progress bar.
    """
    parser = get_parser(domain.name)
    processed = 0
    last_id = 0

    while processed < limit:
        query = db.query(Url).filter_by(
            domain_id=domain.id,
            status=UrlStatus.DOWNLOADED,
            url_type=UrlType.PAGE,
        )
        if force:
            query = query.filter(Url.id > last_id).order_by(Url.id.asc())
        else:
            query = query.filter(Url.parsed_at.is_(None)).order_by(Url.id.asc())
        url_obj = query.first()
        if url_obj is None:
            break
        last_id = url_obj.id

        try:
            html = Path(url_obj.file_path).read_text(encoding="utf-8")
            data = parser.parse(html, url_obj.url)
            json_path = json_path_for(domain.name, url_obj.url)
            json_path.parent.mkdir(parents=True, exist_ok=True)
            json_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 - keep parsing other urls
            url_obj.error = str(exc)[:500]
            logger.warning("failed to parse %s: %s", url_obj.url, exc)
        else:
            url_obj.error = None

        url_obj.parsed_at = datetime.utcnow()
        processed += 1

        db.add(url_obj)
        db.commit()
        if on_progress:
            on_progress(url_obj, processed)

    return processed


def unparsed_page_count(db: Session, domain: Domain) -> int:
    return (
        db.query(func.count(Url.id))
        .filter_by(domain_id=domain.id, status=UrlStatus.DOWNLOADED, url_type=UrlType.PAGE)
        .filter(Url.parsed_at.is_(None))
        .scalar()
    )


def downloaded_page_count(db: Session, domain: Domain) -> int:
    return (
        db.query(func.count(Url.id))
        .filter_by(domain_id=domain.id, status=UrlStatus.DOWNLOADED, url_type=UrlType.PAGE)
        .scalar()
    )


def parse_all(
    db: Session,
    domains: list[Domain],
    on_progress: Callable[[Url, int], None] | None = None,
    force: bool = False,
) -> int:
    """Parse every downloaded page across `domains` - i.e. convert every
    html file into its json counterpart. Without `force`, only not-yet-
    parsed pages; with `force`, every one of them is regenerated (e.g.
    after a parser change). One `parse_domain` call per domain, sized to
    that domain's exact remaining count - still safe at millions of rows,
    since parse_domain streams and commits one row at a time regardless of
    how large that count is. Returns the total number of pages processed.

    `on_progress`, if given, is called after every url processed, with that
    url and the running total processed count across all domains.
    """
    count_fn = downloaded_page_count if force else unparsed_page_count
    total = 0
    for domain in domains:
        remaining = count_fn(db, domain)
        if remaining == 0:
            continue

        def _bump(url_obj: Url, _count: int) -> None:
            nonlocal total
            total += 1
            if on_progress:
                on_progress(url_obj, total)

        parse_domain(db, domain, remaining, on_progress=_bump, force=force)

    return total
