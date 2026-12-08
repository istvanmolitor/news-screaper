#!/usr/bin/env python3
"""CLI entrypoint for the news scraper.

Commands:
    add-domain  <domain>       register a domain to crawl
    delete-domain <domain>     delete a domain, its urls, and its downloaded files
    add-feed    <domain> <url> register an RSS/Atom feed url for a domain
    add-url     <domain> <url> [--type robots|sitemap|rss|page]
                                manually queue any url for a domain
    discover    [--domain d]   queue robots.txt for a domain, if not already queued
    download    [--domain d] [--limit N]
                                work through the pending queue (one domain at a
                                time); downloading robots.txt/sitemap urls
                                cascades into queuing further urls, down to pages
    run         [--domain d] [--limit N]
                                discover, then download, for every active domain
    parse       [--domain d] [--limit N] [--force]
                                convert downloaded pages into json files under
                                data/json/; only not-yet-parsed ones, unless
                                --force regenerates everything regardless
    parse-all   [--domain d] [--force]
                                convert every downloaded page into json - i.e.
                                all of them, not just one batch; --force
                                regenerates ones already parsed too
    menu                        interactive terminal admin menu
"""
import argparse
import logging
import sys

from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn

from app.admin import run_admin_menu
from app.db import get_session, init_db
from app.models import Domain, Url, UrlType
from app.service import (
    add_domain,
    add_feed,
    add_url,
    delete_domain,
    discover_domain,
    download_domain,
    downloaded_page_count,
    find_domain,
    parse_all,
    parse_domain,
    unparsed_page_count,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def _active_domains(db, only: str | None) -> list[Domain]:
    query = db.query(Domain).filter_by(active=True)
    if only:
        query = query.filter_by(name=only)
    return query.all()


def _download_with_progress(db, domain: Domain, limit: int) -> int:
    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
    ) as progress:
        task = progress.add_task(f"Downloading ({domain.name})", total=limit)

        def on_progress(url_obj: Url, downloaded: int) -> None:
            progress.update(task, completed=downloaded, description=url_obj.url[:60])

        return download_domain(db, domain, limit, on_progress=on_progress)


def _parse_with_progress(db, domain: Domain, limit: int, force: bool = False) -> int:
    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
    ) as progress:
        task = progress.add_task(f"Parsing ({domain.name})", total=limit)

        def on_progress(url_obj: Url, processed: int) -> None:
            progress.update(task, completed=processed, description=url_obj.url[:60])

        return parse_domain(db, domain, limit, on_progress=on_progress, force=force)


def cmd_add_domain(args: argparse.Namespace) -> None:
    db = get_session()
    domain = add_domain(db, args.domain, scheme=args.scheme)
    print(f"domain registered: {domain.name} ({domain.base_url})")


def cmd_delete_domain(args: argparse.Namespace) -> None:
    db = get_session()
    domain = find_domain(db, args.domain)
    if domain is None:
        print(f"unknown domain: {args.domain}")
        sys.exit(1)
    deleted = delete_domain(db, domain)
    print(f"domain deleted: {args.domain} ({deleted} url(s) + downloaded files removed)")


def cmd_add_feed(args: argparse.Namespace) -> None:
    db = get_session()
    domain = find_domain(db, args.domain)
    if domain is None:
        print(f"unknown domain: {args.domain} (use add-domain first)")
        sys.exit(1)
    added = add_feed(db, domain, args.url)
    print(f"{domain.name}: feed {'queued' if added else 'already queued'} ({args.url})")


def cmd_add_url(args: argparse.Namespace) -> None:
    db = get_session()
    domain = find_domain(db, args.domain)
    if domain is None:
        print(f"unknown domain: {args.domain} (use add-domain first)")
        sys.exit(1)
    added = add_url(db, domain, args.url, UrlType(args.type))
    print(f"{domain.name}: {args.type} url {'queued' if added else 'already queued'} ({args.url})")


def cmd_discover(args: argparse.Namespace) -> None:
    db = get_session()
    for domain in _active_domains(db, args.domain):
        added = discover_domain(db, domain)
        print(f"{domain.name}: {added} new url(s) discovered")


def cmd_download(args: argparse.Namespace) -> None:
    db = get_session()
    for domain in _active_domains(db, args.domain):
        count = _download_with_progress(db, domain, args.limit)
        print(f"{domain.name}: {count} page(s) downloaded")


def cmd_run(args: argparse.Namespace) -> None:
    db = get_session()
    for domain in _active_domains(db, args.domain):
        added = discover_domain(db, domain)
        print(f"{domain.name}: {added} new url(s) discovered")
        count = _download_with_progress(db, domain, args.limit)
        print(f"{domain.name}: {count} page(s) downloaded")


def cmd_parse(args: argparse.Namespace) -> None:
    db = get_session()
    for domain in _active_domains(db, args.domain):
        count = _parse_with_progress(db, domain, args.limit, force=args.force)
        print(f"{domain.name}: {count} page(s) parsed")


def cmd_parse_all(args: argparse.Namespace) -> None:
    db = get_session()
    domains = _active_domains(db, args.domain)
    count_fn = downloaded_page_count if args.force else unparsed_page_count
    total = sum(count_fn(db, d) for d in domains)
    if total == 0:
        print("nothing to parse")
        return

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
    ) as progress:
        task = progress.add_task("Parsing (all)", total=total)

        def on_progress(url_obj: Url, processed: int) -> None:
            progress.update(task, completed=processed, description=url_obj.url[:60])

        count = parse_all(db, domains, on_progress=on_progress, force=args.force)

    print(f"{count} page(s) parsed")


def cmd_menu(args: argparse.Namespace) -> None:
    run_admin_menu()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="News article scraper")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add-domain", help="register a domain to crawl")
    p_add.add_argument("domain", help="e.g. example.com")
    p_add.add_argument("--scheme", default="https", choices=["http", "https"])
    p_add.set_defaults(func=cmd_add_domain)

    p_delete = sub.add_parser("delete-domain", help="delete a domain, its urls, and its downloaded files")
    p_delete.add_argument("domain", help="e.g. example.com")
    p_delete.set_defaults(func=cmd_delete_domain)

    p_feed = sub.add_parser("add-feed", help="register an RSS/Atom feed url for a domain")
    p_feed.add_argument("domain", help="e.g. example.com (must already be registered)")
    p_feed.add_argument("url", help="feed URL, e.g. https://example.com/rss")
    p_feed.set_defaults(func=cmd_add_feed)

    p_url = sub.add_parser("add-url", help="manually queue a url for a domain")
    p_url.add_argument("domain", help="e.g. example.com (must already be registered)")
    p_url.add_argument("url", help="url to queue, e.g. https://example.com/sitemap/sitemapindex.xml")
    p_url.add_argument(
        "--type",
        default=UrlType.PAGE.value,
        choices=[t.value for t in UrlType],
        help="how to treat the url once downloaded (default: page)",
    )
    p_url.set_defaults(func=cmd_add_url)

    p_discover = sub.add_parser("discover", help="queue robots.txt for a domain, if not already queued")
    p_discover.add_argument("--domain", help="limit to a single domain")
    p_discover.set_defaults(func=cmd_discover)

    p_download = sub.add_parser("download", help="download pending URLs, one domain at a time")
    p_download.add_argument("--domain", help="limit to a single domain")
    p_download.add_argument("--limit", type=int, default=50, help="max pages to download per domain")
    p_download.set_defaults(func=cmd_download)

    p_run = sub.add_parser("run", help="discover + download for every active domain")
    p_run.add_argument("--domain", help="limit to a single domain")
    p_run.add_argument("--limit", type=int, default=50, help="max pages to download per domain")
    p_run.set_defaults(func=cmd_run)

    p_parse = sub.add_parser("parse", help="convert downloaded pages into json files under data/json/")
    p_parse.add_argument("--domain", help="limit to a single domain")
    p_parse.add_argument("--limit", type=int, default=50, help="max pages to parse per domain")
    p_parse.add_argument("--force", action="store_true", help="regenerate already-parsed pages too")
    p_parse.set_defaults(func=cmd_parse)

    p_parse_all = sub.add_parser("parse-all", help="convert every downloaded page into json, not just one batch")
    p_parse_all.add_argument("--domain", help="limit to a single domain")
    p_parse_all.add_argument("--force", action="store_true", help="regenerate already-parsed pages too")
    p_parse_all.set_defaults(func=cmd_parse_all)

    p_menu = sub.add_parser("menu", help="interactive terminal admin menu")
    p_menu.set_defaults(func=cmd_menu)

    return parser


def main() -> None:
    init_db()
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(1)
