"""Parse sitemap XML content: either a sitemap index or a urlset of pages."""
from urllib.parse import urljoin

from lxml import etree

_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def parse_sitemap(content: bytes, sitemap_url: str) -> tuple[str, list[str]]:
    """Return (root tag, links) for a sitemap document.

    `root tag` is "sitemapindex" (links point to further sitemaps) or
    "urlset" (links point to pages) - or "" if the content couldn't be parsed.
    """
    try:
        root = etree.fromstring(content, parser=etree.XMLParser(resolve_entities=False, recover=True))
    except etree.XMLSyntaxError:
        return "", []

    if root is None:
        return "", []

    tag = etree.QName(root.tag).localname.lower()
    links: list[str] = []

    if tag == "sitemapindex":
        for sitemap_el in root.findall("sm:sitemap/sm:loc", namespaces=_NS):
            loc = (sitemap_el.text or "").strip()
            if loc:
                links.append(urljoin(sitemap_url, loc))
    elif tag == "urlset":
        for url_el in root.findall("sm:url/sm:loc", namespaces=_NS):
            loc = (url_el.text or "").strip()
            if loc:
                links.append(urljoin(sitemap_url, loc))

    return tag, links
