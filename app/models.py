import enum

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class UrlStatus(str, enum.Enum):
    PENDING = "pending"
    DOWNLOADED = "downloaded"
    FAILED = "failed"


class UrlType(str, enum.Enum):
    ROBOTS = "robots"
    SITEMAP = "sitemap"
    RSS = "rss"
    PAGE = "page"


class Domain(Base):
    __tablename__ = "domains"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    scheme: Mapped[str] = mapped_column(String(10), default="https", nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    robots_txt: Mapped[str | None] = mapped_column(Text, nullable=True)
    robots_fetched_at: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True)
    crawl_delay: Mapped[float | None] = mapped_column(Float, nullable=True)

    sitemaps_fetched_at: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now())

    urls: Mapped[list["Url"]] = relationship(back_populates="domain", cascade="all, delete-orphan")

    @property
    def base_url(self) -> str:
        return f"{self.scheme}://{self.name}"


class Url(Base):
    __tablename__ = "urls"
    __table_args__ = (
        UniqueConstraint("url_hash", name="uq_urls_url_hash"),
        # the parse pass filters on exactly these columns, and with millions
        # of rows expected, a full table scan per domain isn't an option.
        Index("ix_urls_parse_queue", "domain_id", "status", "url_type", "parsed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    # sha256 of `url` - MySQL can't put a unique index on a 2048-char column,
    # so uniqueness is enforced on this fixed-length hash instead.
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    status: Mapped[UrlStatus] = mapped_column(
        Enum(UrlStatus), default=UrlStatus.PENDING, nullable=False
    )
    url_type: Mapped[UrlType] = mapped_column(
        Enum(UrlType), default=UrlType.PAGE, nullable=False
    )
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    discovered_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now())
    downloaded_at: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True)
    parsed_at: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True)

    domain: Mapped[Domain] = relationship(back_populates="urls")
