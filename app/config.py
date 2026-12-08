import os

from dotenv import load_dotenv

load_dotenv()


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


DB_HOST = _env("DB_HOST", "mysql")
DB_PORT = int(_env("DB_PORT", "3306"))
DB_NAME = _env("DB_NAME", "news_scraper")
DB_USER = _env("DB_USER", "scraper")
DB_PASSWORD = _env("DB_PASSWORD", "scraper")

DATABASE_URL = (
    f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4"
)

DATA_DIR = _env("DATA_DIR", "./data")
DEFAULT_CRAWL_DELAY = float(_env("DEFAULT_CRAWL_DELAY", "2"))
REQUEST_TIMEOUT = float(_env("REQUEST_TIMEOUT", "15"))
USER_AGENT = _env("USER_AGENT", "NewsScraperBot/1.0 (+https://example.com/bot)")
