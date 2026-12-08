"""Parse robots.txt content: crawl-delay + sitemap URLs."""
from dataclasses import dataclass, field


@dataclass
class RobotsInfo:
    raw: str
    crawl_delay: float | None = None
    sitemaps: list[str] = field(default_factory=list)


def parse_robots(raw: str) -> RobotsInfo:
    crawl_delay: float | None = None
    sitemaps: list[str] = []
    relevant_user_agent = False

    for line in raw.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue

        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()

        if key == "user-agent":
            relevant_user_agent = value == "*"
        elif key == "sitemap" and value:
            sitemaps.append(value)
        elif key == "crawl-delay" and relevant_user_agent:
            try:
                crawl_delay = float(value)
            except ValueError:
                pass

    return RobotsInfo(raw=raw, crawl_delay=crawl_delay, sitemaps=sitemaps)
