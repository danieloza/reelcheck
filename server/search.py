"""Opt-in public queries. The caller supplies keywords, never a URL."""

import asyncio
import html
import json
import re
import urllib.request
from urllib.parse import quote, urlencode, urlsplit

DEMAGOG = "https://demagog.org.pl/wp-json/wp/v2/search"
WIKI = "https://pl.wikipedia.org/w/api.php"
PER_PAGE = 20
MAX_WORDS = 6
HEADERS = {"User-Agent": "ReelCheck/0.1 (local interactive reader; Windows)"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch_json(endpoint, params):
    request = urllib.request.Request(
        endpoint + "?" + urlencode(params), headers=HEADERS
    )
    with urllib.request.build_opener(NoRedirect).open(request, timeout=6) as reply:
        return json.loads(reply.read(1_000_000))


def plain(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", "", fragment)).split())


def shared(title: str, words: list[str]) -> list[str]:
    """Query words that the title contains, allowing for Polish endings."""
    tokens = re.findall(r"\w+", title.lower())
    return [
        w
        for w in words
        if any(t == w if w.isdigit() else t.startswith(w[:5].lower()) for t in tokens)
    ]


async def demagog(keywords):
    async def fetch(term):
        return await asyncio.to_thread(
            fetch_json, DEMAGOG, {"search": term, "per_page": PER_PAGE}
        )

    words = list(dict.fromkeys(re.findall(r"\w{3,}|\d+", keywords)))[:MAX_WORDS]
    weight = dict.fromkeys(words, 1.0)
    hits = await fetch(keywords)
    enough = min(2, len(words))
    if len(words) > 1 and not any(
        len(shared(plain(h["title"]), words)) >= enough for h in hits
    ):
        # The service needs every word to match. Ask for each one separately and
        # trust the distinctive ones: "Chiński" says more than "Wielki".
        found = await asyncio.gather(*map(fetch, words))
        weight = {w: 1 - len(rows) / PER_PAGE for w, rows in zip(words, found)}
        hits = [hit for rows in found for hit in rows]
    rows = {}
    for hit in hits:
        url = hit["url"]
        if (
            urlsplit(url).netloc != "demagog.org.pl"
            or urlsplit(url).scheme != "https"
            or hit.get("subtype")
            not in {"fake_news", "wypowiedzi", "analizy_i_raporty"}
        ):
            continue
        title = plain(hit["title"])
        matched = shared(title, words)
        score = sum(weight[w] for w in matched)
        # One word that the service finds everywhere does not make a result relevant.
        if score or len(matched) > 1:
            rows[url] = (
                (len(matched) + score),
                {"title": title, "url": url, "quote": "", "provider": "Demagog"},
            )
    return [row for _, row in sorted(rows.values(), key=lambda x: -x[0])[:3]]


async def wikipedia(keywords):
    async def fetch(term):
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": term,
            "gsrlimit": 3,
            "prop": "extracts",
            "exintro": 1,
            "explaintext": 1,
            "exlimit": 3,
            "exchars": 850,
            "format": "json",
            "formatversion": 2,
        }
        result = await asyncio.to_thread(fetch_json, WIKI, params)
        if "error" in result:
            raise ValueError("Wikipedia")
        return result.get("query", {}).get("pages", [])

    pages = await fetch(keywords)
    words = re.findall(r"\w+", keywords)
    if not pages and len(words) > 1:
        pages = await fetch(" OR ".join(words))
    return [
        {
            "title": p["title"],
            "provider": "Wikipedia",
            "url": "https://pl.wikipedia.org/wiki/"
            + quote(p["title"].replace(" ", "_"), safe="()_-"),
            "quote": " ".join(p["extract"].split())[:850],
        }
        for p in sorted(pages, key=lambda p: p.get("index", 99))
        if p.get("extract")
    ][:3]


async def search(keywords: str) -> dict:
    responses = await asyncio.gather(
        *(asyncio.wait_for(f(keywords), timeout=13) for f in (demagog, wikipedia)),
        return_exceptions=True,
    )
    rows, unavailable = [], []
    for name, response in zip(("Demagog", "Wikipedia"), responses):
        if isinstance(response, Exception):
            unavailable.append(name)
        else:
            rows.extend(response)
    return {"results": rows, "unavailable": unavailable}
