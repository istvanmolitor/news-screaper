"""Parser for index.hu article pages.

Body text lives in a div.cikk-torzs; byline and publish date sit in
div.szerzo / div.datum (format "YYYY.MM.DD. HH:MM"); tags/category labels
sit in ul.cikk-cimkek.
"""
import re
from datetime import datetime

from bs4 import BeautifulSoup

from app.parsers.base import BaseArticleParser, _dedupe

_DATE_RE = re.compile(r"\d{4}\.\d{2}\.\d{2}\.\s+\d{2}:\d{2}")


class IndexHuParser(BaseArticleParser):
    def _extract_body(self, soup: BeautifulSoup) -> str:
        body = soup.find(class_="cikk-torzs")
        if body is None:
            return super()._extract_body(soup)
        return " ".join(body.get_text(separator=" ", strip=True).split())

    def _extract_author(self, soup: BeautifulSoup) -> str | None:
        author = soup.find(class_="szerzo")
        return author.get_text(strip=True) or None if author else None

    def _extract_keywords(self, soup: BeautifulSoup) -> list[str]:
        tags_list = soup.find(class_="cikk-cimkek")
        if tags_list:
            keywords = _dedupe([a.get_text(strip=True) for a in tags_list.find_all("a") if a.get_text(strip=True)])
            if keywords:
                return keywords
        return super()._extract_keywords(soup)

    def _extract_published_at(self, soup: BeautifulSoup) -> str | None:
        datum = soup.find(class_="datum")
        if datum:
            match = _DATE_RE.search(datum.get_text())
            if match:
                try:
                    return datetime.strptime(match.group(), "%Y.%m.%d. %H:%M").isoformat()
                except ValueError:
                    pass
        return super()._extract_published_at(soup)
