"""Small interactive terminal menu for the common admin actions: arrow-key
select instead of typing option numbers, with a live progress bar while
downloading.
"""
import questionary
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn

from app.db import get_session
from app.models import Domain, Url, UrlType
from app.service import (
    add_domain,
    add_feed,
    add_url,
    delete_domain,
    discover_domain,
    domain_url_counts,
    download_domain,
    downloaded_page_count,
    list_domains,
    parse_all,
    parse_domain,
    unparsed_page_count,
)

EXIT = "Kilépés"


def _pick_domain(db) -> Domain | None:
    domains = list_domains(db)
    if not domains:
        print("Nincs regisztrált domain.")
        return None
    name = questionary.select("Domain", choices=[d.name for d in domains]).ask()
    if name is None:
        return None
    return next(d for d in domains if d.name == name)


def _text(label: str, default: str = "") -> str | None:
    return questionary.text(label, default=default).ask()


def _action_list_domains(db) -> None:
    domains = list_domains(db)
    if not domains:
        print("Nincs regisztrált domain.")
        return
    for domain in domains:
        status = "aktív" if domain.active else "inaktív"
        print(f"- {domain.name} ({domain.base_url}, {status})")


def _action_add_domain(db) -> None:
    name = _text("Domain neve (pl. example.com)")
    if not name:
        return
    scheme = questionary.select("Séma", choices=["https", "http"]).ask()
    if scheme is None:
        return
    domain = add_domain(db, name, scheme=scheme)
    print(f"Domain regisztrálva: {domain.name} ({domain.base_url})")


def _action_add_feed(db) -> None:
    domain = _pick_domain(db)
    if domain is None:
        return
    url = _text("Feed URL")
    if not url:
        return
    added = add_feed(db, domain, url)
    print(f"{domain.name}: feed {'felvéve' if added else 'már a sorban van'} ({url})")


def _action_add_url(db) -> None:
    domain = _pick_domain(db)
    if domain is None:
        return
    url = _text("URL")
    if not url:
        return
    type_value = questionary.select(
        "Típus", choices=[t.value for t in UrlType], default=UrlType.PAGE.value
    ).ask()
    if type_value is None:
        return
    added = add_url(db, domain, url, UrlType(type_value))
    print(f"{domain.name}: {type_value} url {'felvéve' if added else 'már a sorban van'} ({url})")


def _action_discover(db) -> None:
    domain = _pick_domain(db)
    if domain is None:
        return
    added = discover_domain(db, domain)
    print(f"{domain.name}: {added} új url felvéve")


def _download_with_progress(db, domain: Domain, limit: int) -> int:
    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
    ) as progress:
        task = progress.add_task(f"Letöltés ({domain.name})", total=limit)

        def on_progress(url_obj: Url, downloaded: int) -> None:
            progress.update(task, completed=downloaded, description=url_obj.url[:60])

        return download_domain(db, domain, limit, on_progress=on_progress)


def _action_download(db) -> None:
    domain = _pick_domain(db)
    if domain is None:
        return
    limit_raw = _text("Letöltendő lapok max. száma", default="50")
    if not limit_raw:
        return
    count = _download_with_progress(db, domain, int(limit_raw))
    print(f"{domain.name}: {count} lap letöltve")


def _action_run(db) -> None:
    domain = _pick_domain(db)
    if domain is None:
        return
    limit_raw = _text("Letöltendő lapok max. száma", default="50")
    if not limit_raw:
        return
    added = discover_domain(db, domain)
    print(f"{domain.name}: {added} új url felvéve")
    count = _download_with_progress(db, domain, int(limit_raw))
    print(f"{domain.name}: {count} lap letöltve")


def _parse_with_progress(db, domain: Domain, limit: int, force: bool = False) -> int:
    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
    ) as progress:
        task = progress.add_task(f"Feldolgozás ({domain.name})", total=limit)

        def on_progress(url_obj: Url, processed: int) -> None:
            progress.update(task, completed=processed, description=url_obj.url[:60])

        return parse_domain(db, domain, limit, on_progress=on_progress, force=force)


def _action_parse(db) -> None:
    domain = _pick_domain(db)
    if domain is None:
        return
    limit_raw = _text("Feldolgozandó lapok max. száma", default="50")
    if not limit_raw:
        return
    count = _parse_with_progress(db, domain, int(limit_raw))
    print(f"{domain.name}: {count} lap feldolgozva")


def _action_parse_all(db) -> None:
    domains = list_domains(db)
    total = sum(unparsed_page_count(db, d) for d in domains)
    if total == 0:
        print("Nincs feldolgozandó lap.")
        return

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
    ) as progress:
        task = progress.add_task("Feldolgozás (minden domain)", total=total)

        def on_progress(url_obj: Url, processed: int) -> None:
            progress.update(task, completed=processed, description=url_obj.url[:60])

        count = parse_all(db, domains, on_progress=on_progress)

    print(f"{count} lap feldolgozva (minden domain).")


def _action_regenerate_all(db) -> None:
    domains = list_domains(db)
    total = sum(downloaded_page_count(db, d) for d in domains)
    if total == 0:
        print("Nincs letöltött lap.")
        return

    confirmed = questionary.confirm(
        f"Ez újra feldolgozza és felülírja mind a {total} már letöltött lap json fájlját. Folytatod?",
        default=False,
    ).ask()
    if not confirmed:
        print("Megszakítva.")
        return

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
    ) as progress:
        task = progress.add_task("Újragenerálás (minden domain)", total=total)

        def on_progress(url_obj: Url, processed: int) -> None:
            progress.update(task, completed=processed, description=url_obj.url[:60])

        count = parse_all(db, domains, on_progress=on_progress, force=True)

    print(f"{count} lap újragenerálva (minden domain).")


def _action_stats(db) -> None:
    domain = _pick_domain(db)
    if domain is None:
        return
    counts = domain_url_counts(db, domain)
    for status, count in counts.items():
        print(f"- {status.value}: {count}")


def _action_delete_domain(db) -> None:
    domain = _pick_domain(db)
    if domain is None:
        return
    counts = domain_url_counts(db, domain)
    total = sum(counts.values())
    print(f"{domain.name}: {total} url ({', '.join(f'{s.value}: {c}' for s, c in counts.items())})")
    confirmed = questionary.confirm(
        f"Biztosan törlöd '{domain.name}'-t az összes url-jével és letöltött fájljával együtt?",
        default=False,
    ).ask()
    if not confirmed:
        print("Megszakítva.")
        return
    deleted = delete_domain(db, domain)
    print(f"{domain.name}: törölve ({deleted} url + letöltött fájlok).")


MENU = [
    ("Domainok listázása", _action_list_domains),
    ("Domain hozzáadása", _action_add_domain),
    ("Domain törlése", _action_delete_domain),
    ("Feed hozzáadása egy domainhez", _action_add_feed),
    ("URL hozzáadása egy domainhez", _action_add_url),
    ("Discover (robots.txt felvétele a sorba)", _action_discover),
    ("Letöltés (download)", _action_download),
    ("Teljes futás (discover + download)", _action_run),
    ("Feldolgozás (HTML -> JSON)", _action_parse),
    ("Minden HTML feldolgozása (összes domain)", _action_parse_all),
    ("Minden JSON újragenerálása (összes domain, felülírja a meglévőt)", _action_regenerate_all),
    ("Domain statisztika", _action_stats),
    (EXIT, None),
]


def _clear_screen() -> None:
    # plain ANSI clear instead of shelling out to `clear` - works even
    # without TERM set (e.g. non-interactive docker run), unlike ncurses.
    print("\033[H\033[2J", end="", flush=True)


def run_admin_menu() -> None:
    db = get_session()
    actions = dict(MENU)
    _clear_screen()
    while True:
        choice = questionary.select(
            "=== News Scraper - Admin ===", choices=[label for label, _ in MENU]
        ).ask()
        if choice is None or choice == EXIT:
            print("Viszlát!")
            return

        try:
            actions[choice](db)
        except Exception as exc:  # noqa: BLE001 - keep the menu alive on any error
            print(f"Hiba: {exc}")

        questionary.press_any_key_to_continue("Nyomj egy gombot a folytatáshoz...").ask()
