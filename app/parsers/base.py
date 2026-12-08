"""Common ancestor for per-domain article parsers.

A parser's job is narrow: turn one downloaded page's raw HTML into a plain
dict of article fields, saved as that page's json counterpart. The default
implementation here uses standard meta tags (og:title, og:description,
article:published_time, <time datetime>) and is a reasonable fallback for
any domain without a dedicated subclass; domain-specific parsers override
just the extraction hooks that need it.
"""
from bs4 import BeautifulSoup


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    unique = []
    for item in items:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


class BaseArticleParser:
    def parse(self, html: str, url: str) -> dict:
        soup = BeautifulSoup(html, "lxml")
        return {
            "url": url,
            "title": self._extract_title(soup),
            "description": self._extract_description(soup),
            "author": self._extract_author(soup),
            "keywords": self._extract_keywords(soup),
            "published_at": self._extract_published_at(soup),
            "body": self._extract_body(soup),
        }

    def _extract_title(self, soup: BeautifulSoup) -> str | None:
        og_title = soup.find("meta", property="og:title")
        if og_title and og_title.get("content"):
            return og_title["content"].strip()
        if soup.title and soup.title.string:
            return soup.title.string.strip()
        return None

    def _extract_description(self, soup: BeautifulSoup) -> str | None:
        og_description = soup.find("meta", property="og:description")
        if og_description and og_description.get("content"):
            return og_description["content"].strip()
        meta_description = soup.find("meta", attrs={"name": "description"})
        if meta_description and meta_description.get("content"):
            return meta_description["content"].strip()
        return None

    def _extract_author(self, soup: BeautifulSoup) -> str | None:
        meta_author = soup.find("meta", attrs={"name": "author"}) or soup.find(
            "meta", property="article:author"
        )
        if meta_author and meta_author.get("content"):
            return meta_author["content"].strip()
        rel_author = soup.find(attrs={"rel": "author"})
        if rel_author:
            text = rel_author.get_text(strip=True)
            if text:
                return text
        return None

    def _extract_keywords(self, soup: BeautifulSoup) -> list[str]:
        keywords: list[str] = []
        for meta_name in ("keywords", "news_keywords"):
            meta = soup.find("meta", attrs={"name": meta_name})
            if meta and meta.get("content"):
                keywords.extend(part.strip() for part in meta["content"].split(",") if part.strip())
        return _dedupe(keywords)

    def _extract_published_at(self, soup: BeautifulSoup) -> str | None:
        meta_time = soup.find("meta", property="article:published_time")
        if meta_time and meta_time.get("content"):
            return meta_time["content"].strip()
        time_tag = soup.find("time")
        if time_tag and time_tag.get("datetime"):
            return time_tag["datetime"].strip()
        return None

    def _extract_body(self, soup: BeautifulSoup) -> str:
        container = soup.find("article") or soup.body or soup
        return " ".join(container.get_text(separator=" ", strip=True).split())
