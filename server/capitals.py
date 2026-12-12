"""Verify simple present-tense Polish statements against EU country profiles."""

import re
import unicodedata

_BASE = "https://european-union.europa.eu/principles-countries-history/eu-countries/"

# Polish genitive, official page slug, capital as published on 2026-12-12.
_PROFILES = (
    ("Austrii", "austria", "Wiedeń"),
    ("Belgii", "belgium", "Bruksela"),
    ("Bułgarii", "bulgaria", "Sofia"),
    ("Chorwacji", "croatia", "Zagrzeb"),
    ("Cypru", "cyprus", "Nikozja"),
    ("Czech", "czechia", "Praga"),
    ("Danii", "denmark", "Kopenhaga"),
    ("Estonii", "estonia", "Tallin"),
    ("Finlandii", "finland", "Helsinki"),
    ("Francji", "france", "Paryż"),
    ("Grecji", "greece", "Ateny"),
    ("Hiszpanii", "spain", "Madryt"),
    ("Irlandii", "ireland", "Dublin"),
    ("Litwy", "lithuania", "Wilno"),
    ("Łotwy", "latvia", "Ryga"),
    ("Luksemburga", "luxembourg", "Luksemburg"),
    ("Malty", "malta", "Valletta"),
    ("Niderlandów", "netherlands", "Amsterdam"),
    ("Niemiec", "germany", "Berlin"),
    ("Polski", "poland", "Warszawa"),
    ("Portugalii", "portugal", "Lizbona"),
    ("Rumunii", "romania", "Bukareszt"),
    ("Słowacji", "slovakia", "Bratysława"),
    ("Słowenii", "slovenia", "Lublana"),
    ("Szwecji", "sweden", "Sztokholm"),
    ("Węgier", "hungary", "Budapeszt"),
    ("Włoch", "italy", "Rzym"),
)
_BY_COUNTRY = {
    name.casefold(): (name, slug, capital) for name, slug, capital in _PROFILES
}
_BY_COUNTRY["holandii"] = _BY_COUNTRY["niderlandów"]

# Do not turn a typo, an unfamiliar exonym or extra words into a negative verdict.
_OTHER_CITIES = (
    "Kraków",
    "Gniezno",
    "Poznań",
    "Gdańsk",
    "Wrocław",
    "Łódź",
    "Lublin",
    "Katowice",
    "Haga",
    "Rotterdam",
    "Barcelona",
    "Porto",
    "Mediolan",
    "Neapol",
    "Monachium",
    "Bonn",
    "Hamburg",
    "Lyon",
    "Marsylia",
    "Londyn",
    "Oslo",
    "Kijów",
    "Zurych",
)
_CITIES = {city.casefold() for city in _OTHER_CITIES}
_CITIES.update(city.casefold() for _, _, city in _PROFILES)
_FORMS = (
    re.compile(r"stolicą (?P<country>\w+) jest (?:obecnie )?(?P<city>\w+)"),
    re.compile(r"stolica (?P<country>\w+) to (?:obecnie )?(?P<city>\w+)"),
    re.compile(r"(?P<city>\w+) jest (?:obecnie )?stolicą (?P<country>\w+)"),
    re.compile(r"(?P<city>\w+) to (?:obecnie )?stolica (?P<country>\w+)"),
)
_TIME_SHIFT = re.compile(
    r"\b(?:[0-9]{3,4}|[ivx]+ (?:w(?=\.)|wieku)|kiedyś|dawniej|historycz\w*|przyszłości|"
    r"przeszłości|średniowiecz\w*|starożytno\w*)\b",
    re.IGNORECASE,
)


def lookup(text: str, context: str = "") -> dict | None:
    """Score only complete, explicit present-day statements about national capitals."""
    if not text or len(text) > 160:
        return None
    phrase = " ".join(unicodedata.normalize("NFC", text).casefold().split()).strip(
        ' „”"«»!.'
    )
    if "obecnie" not in phrase and context and _TIME_SHIFT.search(context):
        return None
    phrase = phrase.removeprefix("obecnie ")
    for form in _FORMS:
        match = form.fullmatch(phrase)
        if not match:
            continue
        city = match["city"]
        if city == "tallinn":
            city = "tallin"
        profile = _BY_COUNTRY.get(match["country"])
        if not profile or city not in _CITIES:
            return None
        country, slug, capital = profile
        return {
            "status": "supported" if city == capital.casefold() else "contradicted",
            "explanation": f"Według oficjalnego profilu kraju w UE stolicą {country} jest {capital}.",
            "sources": [
                {
                    "title": f"Unia Europejska · Stolica {country}",
                    "url": f"{_BASE}{slug}_pl",
                    "quote": f"Stolica: {capital}",
                }
            ],
        }
    return None
