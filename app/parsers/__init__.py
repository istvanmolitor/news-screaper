from app.parsers.base import BaseArticleParser
from app.parsers.index_hu import IndexHuParser

PARSERS: dict[str, type[BaseArticleParser]] = {
    "index.hu": IndexHuParser,
}


def get_parser(domain_name: str) -> BaseArticleParser:
    return PARSERS.get(domain_name, BaseArticleParser)()
