import asyncio
import base64
import hashlib
import json
from pathlib import Path

import httpx
import pytest

from server import analysis, compare, search
from server.main import HOST, ORIGINS, app

URL = "http://" + HOST
HEADERS = {"X-ReelCheck": "1", "Origin": URL}


def call(path="/api/analyze", payload=None, headers=None, raw=None):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=URL
        ) as client:
            return await client.post(
                path,
                json=payload,
                content=raw,
                headers=HEADERS if headers is None else headers,
            )

    return asyncio.run(run())


def test_extension_key_and_origins():
    manifest = json.loads(
        (Path(__file__).parents[1] / "extension/manifest.json").read_text("utf8")
    )
    digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
    origin = "chrome-extension://" + "".join(chr(ord("a") + int(c, 16)) for c in digest)
    assert origin in ORIGINS
    valid = {"text": "Stolicą Polski jest Warszawa."}
    assert call(payload=valid, headers={**HEADERS, "Origin": origin}).status_code == 200
    for headers in [
        {},
        {"Origin": URL},
        {**HEADERS, "Origin": "null"},
        {**HEADERS, "Origin": "https://example.net"},
        {**HEADERS, "Host": "example.net:8791"},
    ]:
        assert call(payload=valid, headers=headers).status_code == 403
    assert (
        call(payload=valid, headers={**HEADERS, "Content-Length": "200000"}).status_code
        == 413
    )


def test_bad_input_and_no_echo():
    for payload in [
        {"text": " "},
        {"text": "a" * 12001},
        {"text": "x\n" * 61},
        {"text": "OK", "secret": "private value"},
    ]:
        response = call(payload=payload)
        assert response.status_code == 422
        assert "private value" not in response.text
    assert call("/api/transcribe", raw=b"").status_code == 422


def test_no_outgoing_requests_in_analysis(monkeypatch):
    def fail(*args):
        pytest.fail("No network calls for local analysis")

    monkeypatch.setattr(search, "fetch_json", fail)
    monkeypatch.setattr(compare, "compare", fail)
    cue = "Inflacja w Polsce w 2024 r. wyniosła 3,6%."
    commentary = (
        "Ceny spadły o 7,8%.\nDla mnie to za drogo.\nCzy koszty wzrosły?\nInne zdanie."
    )
    response = call(payload={"text": commentary, "context": cue}).json()
    assert [r["status"] for r in response["items"]] == [
        "contradicted",
        "opinion",
        "unknown",
        "unknown",
    ]
    assert (
        call(payload={"text": "Ceny spadły o 7,8%."}).json()["items"][0]["status"]
        == "unknown"
    )


def test_scoped_question_is_not_a_false_statement():
    question = "Czy to znaczy, że ceny spadły?"
    claim = "Według danych z Polski, w 2024 roku inflacja spadła z 11,4% do 3,6%."
    answer = analysis.analyze(claim + " " + question)[1]
    assert answer["status"] == "answered"
    assert answer["explanation"].startswith("Nie. ")
    assert answer["sources"][0]["url"].startswith("https://stat.gov.pl/")
    assert analysis.analyze(question)[0]["status"] == "unknown"
    assert (
        analysis.analyze(claim + " Inna sprawa. " + question)[-1]["status"] == "unknown"
    )
    assert (
        analysis.analyze("Czy ceny w Krakowie spadły?", claim)[0]["status"] == "unknown"
    )
    assert analysis.analyze("Czy stolicą Polski jest Warszawa?")[0][
        "explanation"
    ].startswith("Tak. ")


def test_question_about_a_monthly_reading_is_not_answered_with_no():
    claim = "Czy inflacja w Polsce w 2022 roku wyniosła 16,6%?"
    answer = analysis.analyze(claim)[0]
    assert answer["status"] == "ambiguous"
    assert answer["explanation"].startswith("To zależy od miary.")


def test_timestamps_are_original():
    a, b = "Stolicą Polski jest Warszawa.", "Stolicą Hiszpanii jest Madryt."
    seg = [{"start": 1.1, "end": 2, "text": a}, {"start": 3, "end": 5, "text": b}]
    for text, expected in [(a + " " + b, [1.1, 3]), ("Zmiana. " + b, [None, None])]:
        rows = call(payload={"text": text, "segments": seg}).json()["items"]
        assert [x["start"] for x in rows] == expected
        assert " ".join(x["text"] for x in rows) == text


def test_keywords_remove_identifiers():
    query = analysis.keywords(
        "@login Ziemia jest płaska! aaaa@domena.pl https://example.net/xyz #konto"
    )
    assert query == "Ziemia płaska"


def test_keywords_keep_whole_numbers():
    claim = "Człowiek wykorzystuje tylko 10% mózgu, a nie 3,6 ani 1.5."
    assert analysis.keywords(claim) == "Człowiek wykorzystuje 10 mózgu ani"


def test_public_search_unavailable_and_bad_link(monkeypatch):
    def fetch(url, params):
        if url == search.WIKI:
            raise TimeoutError
        assert url == search.DEMAGOG
        item = {"title": "Ziemia&nbsp;i Księżyc", "subtype": "fake_news"}
        return [
            {**item, "url": url}
            for url in [
                "javascript:void(0)",
                "https://example.net/",
                "https://demagog.org.pl/good",
            ]
        ]

    monkeypatch.setattr(search, "fetch_json", fetch)
    data = call("/api/search", payload={"query": "Ziemia"}).json()
    assert data["unavailable"] == ["Wikipedia"]
    assert len(data["results"]) == 1
    assert data["results"][0]["title"] == "Ziemia i Księżyc"
    assert "status" not in data["results"][0]


def fake_search(monkeypatch, articles, pages=()):
    """Match every word of a query against titles, like the real WordPress search."""
    asked = []

    def fetch(url, params):
        if url == search.WIKI:
            term = params["gsrsearch"]
            asked.append(("wiki", term))
            return {"query": {"pages": list(pages)}} if " OR " in term else {}
        words = params["search"].lower().split()
        asked.append(("demagog", params["search"]))
        return [
            {"title": t, "subtype": "fake_news", "url": f"https://demagog.org.pl/{i}"}
            for i, t in enumerate(articles)
            if all(w in t.lower() for w in words)
        ][: params["per_page"]]

    monkeypatch.setattr(search, "fetch_json", fetch)
    return asked


def test_search_without_exact_hit_prefers_distinctive_words(monkeypatch):
    common = [f"Premier Wielkiej Brytanii i wielki temat {i}" for i in range(40)]
    wall = "Wielki Mur Chiński widoczny z kosmosu?"
    page = {"title": "Wielki Mur Chiński", "extract": "Mur w Chinach.", "index": 1}
    asked = fake_search(monkeypatch, [*common, wall], [page])
    query = "Wielki Mur Chiński widać kosmosu"
    data = call("/api/search", payload={"query": query}).json()
    assert [r["title"] for r in data["results"]] == [wall, "Wielki Mur Chiński"]
    assert ("wiki", "Wielki OR Mur OR Chiński OR widać OR kosmosu") in asked
    assert len(asked) <= 9


def test_search_matches_numbers_exactly(monkeypatch):
    brain = "Korzystanie z 10 proc. mózgu"
    others = ["Rak mózgu po 100 latach", "Dwie półkule mózgu"]
    fake_search(monkeypatch, [*others, brain])
    data = call("/api/search", payload={"query": "Człowiek 10 mózgu"}).json()
    assert data["results"][0]["title"] == brain


def test_search_drops_articles_sharing_only_a_common_word(monkeypatch):
    fake_search(monkeypatch, [f"Polska i temat {i}" for i in range(40)])
    data = call("/api/search", payload={"query": "Polska rekordowa susza"}).json()
    assert data["results"] == []


def test_search_matches_whole_word_beginnings(monkeypatch):
    # "opłacalność" contains "płac" but says nothing about wages.
    fake_search(monkeypatch, ["Spór o opłacalność programu", "Płaca minimalna rośnie"])
    data = call("/api/search", payload={"query": "płaca"}).json()
    assert [r["title"] for r in data["results"]] == ["Płaca minimalna rośnie"]


def ask_model(monkeypatch, output, claim, evidence):
    """Run /api/compare with a canned model reply. Return the response and request."""
    sent = []
    original = httpx.AsyncClient.post

    async def route(self, url, **kwargs):
        if url != compare.API + "/chat":
            return await original(self, url, **kwargs)
        sent.append(kwargs["json"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"message": {"content": json.dumps(output)}},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", route)
    response = call("/api/compare", payload={"claim": claim, "evidence": evidence})
    return response, sent[0]


@pytest.mark.parametrize(
    "index,code", [(2, 200), (0, 503), (-1, 503), (3, 503), (True, 503)]
)
def test_comparison_cites_real_sentence_only(monkeypatch, index, code):
    output = {
        "relation": "agrees",
        "sentence": index,
        "reason": "Krótki opis.",
        "quote": "zmyślony cytat",
    }
    response, _ = ask_model(
        monkeypatch, output, "Przykład", "Zdanie pierwsze. Zdanie drugie."
    )
    assert response.status_code == code
    if code == 200:
        assert response.json()["quote"] == "Zdanie drugie."


def test_comparison_reasons_before_the_verdict_and_keeps_whole_sentences(monkeypatch):
    evidence = "W 2024 r. inflacja spadła do 3,6 proc. Ceny wzrosły np. o 3,6%."
    output = {"relation": "disagrees", "sentence": 1, "reason": "Opis."}
    response, sent = ask_model(monkeypatch, output, "Ceny spadły.", evidence)
    # The model writes fields in schema order, so a verdict first is a guess.
    assert list(sent["format"]["properties"]) == ["reason", "relation", "sentence"]
    assert response.json()["quote"].startswith("W 2024 r. inflacja spadła")


def test_comparison_without_a_verdict_has_no_citation(monkeypatch):
    output = {"relation": "unclear", "sentence": 1, "reason": "Brak danych."}
    response, _ = ask_model(
        monkeypatch, output, "Bezrobocie wynosi 5%.", "Inflacja wyniosła 5%."
    )
    assert response.json() == {
        "relation": "unclear",
        "quote": "",
        "reason": "Brak danych.",
    }


@pytest.mark.parametrize(
    "claim,evidence,relation",
    [
        ("Inflacja wyniosła 5%.", "Inflacja wyniosła 3,6%.", "unclear"),
        ("W 2025 inflacja wyniosła 3,6%.", "Inflacja wyniosła 3,6%.", "unclear"),
        ("Inflacja wyniosła 4%.", "Inflacja wyniosła 3,6%.", "agrees"),
        ("Płaca to 4300 zł.", "Płaca wynosi 4 300 zł.", "agrees"),
        ("Płaca to 4\u00a0300 zł.", "W 2024 300 osób dostało 4300 zł.", "agrees"),
        ("Palenie szkodzi.", "Dym zwiększa ryzyko raka.", "agrees"),
        ("Liczba " + "9" * 1500, "Liczba " + "9" * 3000, "agrees"),
    ],
)
def test_agreement_needs_every_number_in_the_passage(
    monkeypatch, claim, evidence, relation
):
    output = {"relation": "agrees", "sentence": 1, "reason": "Zgadza się."}
    result = ask_model(monkeypatch, output, claim, evidence)[0].json()
    assert result["relation"] == relation
    assert bool(result["quote"]) == (relation == "agrees")
    if relation == "unclear":
        assert "Zgadza się." not in result["reason"]
