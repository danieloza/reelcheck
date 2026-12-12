"""Narrow, offline verification of Polish annual CPI against published GUS data.

The CSV files are snapshots of the tables at GUS_URL and GUS_MONTHLY_URL on
2026-12-12. Only allow-listed whole statements are scored. A comment can inherit
scope from one complete, unambiguous statement, never a guess about a video's topic.

"Inflation in 2022" may mean the annual average (14.4%) or a monthly reading such
as December to December (16.6%). A statement is contradicted only if it fits neither.
"""

import csv
import operator
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

GUS_URL = (
    "https://stat.gov.pl/obszary-tematyczne/ceny-handel/wskazniki-cen/"
    "wskazniki-cen-towarow-i-uslug-konsumpcyjnych-pot-inflacja-/"
    "roczne-wskazniki-cen-towarow-i-uslug-konsumpcyjnych/"
)
GUS_MONTHLY_URL = GUS_URL.replace(
    "roczne-wskazniki-cen-towarow-i-uslug-konsumpcyjnych/",
    "miesieczne-wskazniki-cen-towarow-i-uslug-konsumpcyjnych-od-1982-roku/",
)
_DATA = Path(__file__).parent / "data"
with (_DATA / "gus_cpi.csv").open(encoding="utf-8") as file:
    _INDEX = {int(row["year"]): Decimal(row["index"]) for row in csv.DictReader(file)}
# (year, month) -> index, the same month of the previous year = 100
with (_DATA / "gus_cpi_monthly.csv").open(encoding="utf-8") as file:
    _MONTHLY = {
        (int(row["year"]), month): Decimal(row[str(month)])
        for row in csv.DictReader(file)
        for month in range(1, 13)
    }
_MONTHS = (
    "styczeń luty marzec kwiecień maj czerwiec lipiec sierpień wrzesień "
    "październik listopad grudzień"
).split()

_YEAR = re.compile(r"\bw (?:roku )?([12][0-9]{3})(?: (?:roku|r\.?))?(?![\w%,])")
_COUNTRY = re.compile(
    r"\bw polsce\b|^(?:według|wg\.?) (?:danych )?(?:z polski|gus)\b,?"
)
_FOLLOWUP = re.compile(
    r"(?<=[.!]) czy (?:to (?:znaczy|oznacza),? że )?ceny (?:wzrosły|spadły)\?$"
)
_NUMBER = r"[0-9]{1,3}(?:[.,][0-9])?"
_RATE = rf"-?{_NUMBER}%"
_INFLATION = r"(?:(?:średnioroczna|średnia roczna) )?inflacja(?: średnioroczna)?"
_DIRECTION = r"(spadła|zmalała|obniżyła się|wzrosła|zwiększyła się)"
_AVERAGE = re.compile(r"\bśrednioroczna\b|\bśrednia roczna\b")
_RISES = {"wzrosła", "zwiększyła się", "wzrosły", "droższe"}


def _clean(text: str) -> str:
    if not text or len(text) > 400:
        return ""
    text = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    text = text.strip(' „”"«»!.').replace("−", "-")
    text = re.sub(r"(?<=\d) *(?:proc\b\.?|procent(?:a|y|ów)?\b|%)", "%", text)
    text = re.sub(r"(?<=\d) przecinek (?=\d)", ",", text)
    text = re.sub(
        r"\b(?:punkt(?:u|y|ów)? procentow(?:y|ego|e|ych)|p\.? ?p\.?)$", "pp", text
    )
    return text.removeprefix("czyli ")


def _scope(text: str, inherited: int | None) -> tuple[int, str] | None:
    """Remove at most one country and year before full matching the remaining words."""
    years = _YEAR.findall(text)
    countries = _COUNTRY.findall(text)
    if len(years) > 1 or len(countries) > 1:
        return None
    if not countries and inherited is None:
        return None
    year = int(years[0]) if years else inherited
    if year not in _INDEX:
        return None
    body = _COUNTRY.sub(" ", _YEAR.sub(" ", text))
    if not years:
        body = body.replace("w tym czasie", " ", 1)
    return year, " ".join(body.split())


def _value(number: str) -> Decimal:
    return Decimal(number.rstrip("%").replace(",", "."))


def _pl(value: Decimal) -> str:
    return str(value).replace(".", ",")


def _direction_matches(verb: str, delta: Decimal) -> bool:
    return bool(delta) and (delta > 0) == (verb in _RISES)


def rounds_to(claimed: Decimal, actual: Decimal) -> bool:
    """Compare at the precision the speaker used, so 14% agrees with 14.4%."""
    return actual.quantize(claimed, ROUND_HALF_UP) == claimed


def _check(
    body: str, rate: Decimal, previous: Decimal | None, same=rounds_to
) -> bool | None:
    """Price growth is a rate. Inflation growth is a change between two rates."""
    if m := re.fullmatch(rf"{_INFLATION} (?:wyniosła|wynosiła|to) ({_RATE})", body):
        return same(_value(m[1]), rate)

    if m := re.fullmatch(
        rf"(?:średnio )?ceny(?: konsumpcyjne)? (?:średnio )?"
        rf"(wzrosły|spadły)(?: (?:średnio )?o ({_NUMBER})%)?",
        body,
    ):
        return _direction_matches(m[1], rate) and (
            not m[2] or same(_value(m[2]), abs(rate))
        )
    if m := re.fullmatch(
        rf"(?:średnio )?(?:zakupy|ceny) były (?:średnio )?o ({_NUMBER})% "
        r"(tańsze|droższe) niż rok wcześniej",
        body,
    ):
        return _direction_matches(m[2], rate) and same(_value(m[1]), abs(rate))

    if previous is None:
        return None
    delta = rate - previous
    if m := re.fullmatch(
        rf"{_INFLATION} {_DIRECTION}(?:(?: z (-?{_NUMBER}%?))? do ({_RATE}))?", body
    ):
        return (
            _direction_matches(m[1], delta)
            and (not m[2] or same(_value(m[2]), previous))
            and (not m[3] or same(_value(m[3]), rate))
        )
    if m := re.fullmatch(rf"{_INFLATION} {_DIRECTION} o ({_NUMBER}) pp", body):
        return _direction_matches(m[1], delta) and same(_value(m[2]), abs(delta))
    return None


def _rate(table: dict, key) -> Decimal | None:
    return table[key] - 100 if key in table else None


def _check_average(body: str, year: int, same=rounds_to) -> bool | None:
    return _check(body, _rate(_INDEX, year), _rate(_INDEX, year - 1), same)


def _monthly_readings(body: str, year: int) -> list[tuple[int, int]]:
    """Find the monthly year-on-year readings that the statement could be quoting."""
    if _AVERAGE.search(body):
        return []
    last = (year - 1, 12)
    months = [(year, month) for month in range(12, 0, -1)]
    starts = [last]
    if re.search(r" z -?\d", body):
        starts += months  # "from A to B" names both readings
    elif body.endswith(" pp") or not re.search(r"\d", body):
        months = months[:1]  # no level quoted, so only December to December
    is_change = re.match(rf"{_INFLATION} {_DIRECTION}", body)
    for end in months:
        for start in starts:
            if end not in _MONTHLY or start >= end:
                continue
            if _check(body, _rate(_MONTHLY, end), _rate(_MONTHLY, start)):
                return [start, end] if is_change else [end]
    return []


def _source(year: int) -> dict:
    rows = [f"{y} | {_pl(_INDEX[y])}" for y in (year - 1, year) if y in _INDEX]
    return {
        "title": "GUS · Roczne wskaźniki cen towarów i usług konsumpcyjnych",
        "url": GUS_URL,
        "quote": "Rok | Wskaźnik cen przy podstawie rok poprzedni = 100\n"
        + "\n".join(rows),
    }


def _explain(year: int) -> str:
    rate = _INDEX[year] - 100
    if rate:
        movement = "wzrosły" if rate > 0 else "spadły"
        result = f"średnie ceny w Polsce {movement} o {_pl(abs(rate))}% względem {year - 1} r."
    else:
        result = f"średnie ceny w Polsce nie zmieniły się względem {year - 1} r."
    if year - 1 in _INDEX:
        previous = _INDEX[year - 1] - 100
        delta = rate - previous
        if delta:
            verb = "wzrosła" if delta > 0 else "spadła"
            result += (
                f" Średnioroczna inflacja {verb} z {_pl(previous)}% do {_pl(rate)}%, "
                f"czyli o {_pl(abs(delta))} p.p."
            )
        else:
            result += f" Średnioroczna inflacja pozostała na poziomie {_pl(rate)}%."
    return f"W {year} r. {result}"


def _month(key: tuple[int, int]) -> str:
    return f"{_MONTHS[key[1] - 1]} {key[0]}"


def _ambiguous(year: int, readings: list[tuple[int, int]]) -> dict:
    quoted = " i ".join(f"{_month(k)} r. ({_pl(_MONTHLY[k] - 100)}%)" for k in readings)
    return {
        "status": "ambiguous",
        "explanation": "To zależy od miary. Wypowiedź zgadza się z inflacją liczoną "
        f"rok do roku za {quoted}, ale nie ze średnią roczną. {_explain(year)}",
        "sources": [
            _source(year),
            {
                "title": "GUS · Miesięczne wskaźniki cen towarów i usług konsumpcyjnych",
                "url": GUS_MONTHLY_URL,
                "quote": "Miesiąc | Wskaźnik cen przy podstawie analogiczny miesiąc "
                "poprzedniego roku = 100\n"
                + "\n".join(f"{_month(k)} | {_pl(_MONTHLY[k])}" for k in readings),
            },
        ],
    }


def lookup(text: str, context: str = "") -> dict | None:
    """Return a sourced verdict or abstain when the sentence exceeds the grammar."""
    inherited = None
    # A trailing price question in the recording does not introduce another
    # year or location. Do not ignore arbitrary extra sentences.
    if context and (
        scope := _scope(_FOLLOWUP.sub("", _clean(context)).rstrip("."), None)
    ):
        year, body = scope
        if _check_average(body, year) is not None:
            inherited = year
    cleaned = _clean(text)
    if inherited and re.search(r"\bceny żywności\b", cleaned):
        return {
            "status": "unknown",
            "explanation": "Ogólnopolski wskaźnik cen z nagrania nie rozstrzyga, jak zmieniły się "
            "ceny samej żywności. Potrzebne są dane dla wskazanego obszaru i okresu.",
            "sources": [_source(inherited)],
        }
    if scope := _scope(cleaned, inherited):
        year, body = scope
        if (matched := _check_average(body, year)) is not None:
            if not matched and (readings := _monthly_readings(body, year)):
                return _ambiguous(year, readings)
            explanation = _explain(year)
            if matched and not _check_average(body, year, operator.eq):
                explanation = "Zgadza się po zaokrągleniu. " + explanation
            return {
                "status": "supported" if matched else "contradicted",
                "explanation": explanation,
                "sources": [_source(year)],
            }
    return None
