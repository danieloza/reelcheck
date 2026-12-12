"""Preserve original sentences. No model is allowed to rewrite the claim or supply a source."""

import re

from . import capitals, facts

# Avoid splitting digits, "r.", "np." and "proc." inside a sentence.
BOUNDARY = re.compile(
    r"(?<!\br\.)(?<!\bnp\.)(?<!\bproc\.)(?<=[.?!…])\s+(?=[„\"A-ZĄĆĘŁŃÓŚŹŻ0-9])|\n+"
)
OPINION = re.compile(
    r"(?:(?:moim zdaniem|dla mnie) (?:to |jest |to jest )?(?:nadal |wciąż )?"
    r"(?:za drogo|zbyt drogo|świetnie|beznadziejnie|okropne|super|za dużo|za mało|bez sensu)"
    r"|(?:bardzo )?(?:podoba mi się|nie podoba mi się)(?: to)?|(?:nie )?lubię to)[.!…]*",
    re.IGNORECASE,
)
STOP = {
    "że",
    "jest",
    "nie",
    "się",
    "oraz",
    "jak",
    "były",
    "było",
    "roku",
    "będzie",
    "bardzo",
    "który",
    "która",
    "niż",
    "tak",
    "dla",
    "ale",
    "czy",
    "czyli",
    "więc",
    "według",
    "pod",
    "przez",
    "tylko",
    "bardziej",
    "tym",
    "ten",
    "tej",
    "tego",
    "też",
    "tam",
    "nam",
    "to",
    "ma",
    "został",
    "została",
    "wynosi",
}


def keywords(text: str) -> str:
    text = re.sub(r"https?://\S+|[@#]\S+|\S+@\S+", "", text)
    # A whole number often sets the claim apart, e.g. "10% of the brain".
    words = re.findall(r"[^\W_]{3,}|(?<![\d.,])\d+(?![\d.,]*\d)", text)
    return " ".join(dict.fromkeys(w for w in words if w.lower() not in STOP))[
        :100
    ].strip()


QUESTION = re.compile(r"czy\s+(?:to (?:znaczy|oznacza|prawda),? że\s+)?([^?]+)\?", re.I)


def decide(text: str, context: str, previous: str = "") -> dict:
    if OPINION.fullmatch(text):
        return {
            "status": "opinion",
            "explanation": "To ocena osobista. Dane nie rozstrzygną, co autor odczuwa.",
            "sources": [],
        }
    if text.endswith("?"):
        if question := QUESTION.fullmatch(text):
            proposition = question[1].strip()
            # Only a single, directly preceding verified claim may supply omitted scope.
            scope = context or previous
            match = facts.lookup(proposition, scope) or capitals.lookup(
                proposition, scope
            )
            if match and match["status"] in {"supported", "contradicted"}:
                answer = "Tak. " if match["status"] == "supported" else "Nie. "
                return {
                    **match,
                    "status": "answered",
                    "explanation": answer + match["explanation"],
                }
            if match and match["status"] == "ambiguous":
                return match
        return {
            "status": "unknown",
            "explanation": "To pytanie. Zobacz, co na ten temat mówią źródła.",
            "sources": [],
        }
    match = facts.lookup(text, context) or capitals.lookup(text, context)
    if match:
        return match
    return {
        "status": "unknown",
        "explanation": "Brakuje dopasowanego dowodu w lokalnej bazie. Sprawdź źródła lub wklej ich treść poniżej.",
        "sources": [],
    }


def analyze(text: str, context: str = "", segments: list | None = None) -> list:
    text = text.strip()
    # Map sentence offsets back to the original audio, never show times for edited text.
    spans = []
    position = 0
    for segment in segments or []:
        chunk = segment.text.strip()
        offset = text.find(chunk, position)
        if offset < 0 or text[position:offset].strip():
            spans = []
            break
        position = offset + len(chunk)
        spans.append((offset, position, segment.start))
    if text[position:].strip():
        spans = []
    results = []
    pos = 0
    for chunk in BOUNDARY.split(text):
        statement = chunk.strip()
        if not statement:
            continue
        if len(results) >= 60 or len(statement) > 2000:
            raise ValueError(
                "Podziel materiał na krótsze zdania. Limit to 60 zdań po 2000 znaków."
            )
        start = text.index(statement, pos)
        pos = start + len(statement)
        stamp = next((t for a, b, t in spans if a <= start < b), None)
        results.append(
            dict(
                text=statement,
                start=stamp,
                query=keywords(statement),
                **decide(
                    statement,
                    context.strip(),
                    results[-1]["text"]
                    if results and results[-1]["status"] == "supported"
                    else "",
                ),
            )
        )
    if not results:
        raise ValueError("Wpisz tekst do sprawdzenia.")
    return results
