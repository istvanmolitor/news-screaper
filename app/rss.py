"""Parse RSS 2.0 / Atom feed content and extract the item/entry links."""
from urllib.parse import urljoin

from lxml import etree


def _localname(tag) -> str:
    return etree.QName(tag).localname.lower()


def parse_rss(content: bytes, feed_url: str) -> list[str]:
    """Return every item/entry link in an RSS 2.0 or Atom feed."""
    try:
        root = etree.fromstring(content, parser=etree.XMLParser(resolve_entities=False, recover=True))
    except etree.XMLSyntaxError:
        return []

    if root is None:
        return []

    links: list[str] = []

    if _localname(root.tag) == "feed":
        # Atom: <feed><entry><link rel="alternate" href="..."/></entry></feed>
        for entry in root:
            if _localname(entry.tag) != "entry":
                continue
            href = None
            for child in entry:
                if _localname(child.tag) != "link":
                    continue
                if child.get("rel", "alternate") == "alternate" and child.get("href"):
                    href = child.get("href")
                    break
            if href:
                links.append(urljoin(feed_url, href))
    else:
        # RSS 2.0 / RDF: <rss><channel><item><link>...</link></item></channel></rss>
        for item in root.iter():
            if _localname(item.tag) != "item":
                continue
            for child in item:
                if _localname(child.tag) == "link":
                    loc = (child.text or "").strip()
                    if loc:
                        links.append(urljoin(feed_url, loc))
                    break

    return links
