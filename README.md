# news-scraper

Hírportálok cikkeinek letöltése HTML formátumban, MySQL-ben nyilvántartott
linkekkel, domainenként mappázott fájlokkal.

## Felépítés

- `domains` tábla: a bejárandó domainek, a hozzájuk tartozó `robots.txt`
  tartalommal, crawl-delay-vel és a felfedezés időpontjaival.
- `urls` tábla: minden domainen talált URL, típussal (`robots` / `sitemap` /
  `rss` / `page`) és státusszal (`pending` / `downloaded` / `failed`). A domain
  `robots.txt`-je is egy sor ebben a táblában; amikor letöltődik, a benne
  talált `Sitemap:` linkek új `sitemap` típusú sorokként kerülnek be, azok
  letöltésekor pedig a bennük talált lapok (vagy további sitemapek, sitemap
  index esetén) `page` típusú sorokként. Az `rss` típusú sorok (ld. `add-feed`)
  letöltésekor a csatorna elemeiben talált linkek kerülnek be `page`
  típusúként - így a felfedezés lépcsőzetesen, letöltés közben történik.
- A letöltött HTML-ek `data/<domain>/<slug>.html` alá kerülnek, a `<script>`
  tagek eltávolítva.
- Minden letöltés domainenkénti, szekvenciális munkamenetben, a robots.txt
  `Crawl-delay`-ét (vagy a `DEFAULT_CRAWL_DELAY` env változót) tiszteletben
  tartó várakozással történik — így nem terheli egyszerre túl sok/gyors
  kéréssel az adott szervert.

## Indítás

```bash
cp .env.example .env
docker compose up -d mysql
docker compose build scraper
```

## Használat

```bash
# domain regisztrálása
docker compose run --rm scraper add-domain example.com

# RSS/Atom csatorna felvétele a sorba (opcionális, domainenként többször is hívható)
docker compose run --rm scraper add-feed example.com https://example.com/rss

# robots.txt felvétele a sorba (ha még nincs ott)
docker compose run --rm scraper discover

# letöltés: robots.txt -> sitemap(ek) -> lapok, lépcsőzetesen (max N lap / domain)
docker compose run --rm scraper download --limit 50

# a kettő egyben, minden aktív domainre
docker compose run --rm scraper run --limit 50

# egy adott domainre szűkítve
docker compose run --rm scraper run --domain example.com --limit 20
```

A `--limit` mindig domainenkénti limit: hány *page* típusú URL-t töltsön le
futásonként az adott domainről. A `robots`/`sitemap` sorok feldolgozása (és az
általuk felfedezett új sorok felvétele) nem számít bele a limitbe.
