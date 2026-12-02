"""Snapshot 0.2 rules: page-1 blocks, numeric changes, no-recommendation guard.

Called by ``engine.validate`` after the 0.1 rules, only for ``schema_version "0.2"``.
Raises ``ValueError`` on a blocking problem, returns quality warnings otherwise.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

from .engine import parse_time
from .fmt import INSTRUMENTS, MINUS, NB, edition_day, number, shown, to_paris

SOURCE_KINDS = {"official", "press", "aggregator", "calendar", "estimate"}
ABS_UNITS = {"pts", "USD", ""}
MORNING_UNITS = {"%", "pb"}
UNUSUAL = {"%": 15, "pb": 75}
TINY = {"%": 0.01, "pb": 1}      # below this a published move is probably in the wrong unit
MAX_MORNING, MAX_WATCHLIST, MAX_AGENDA = 6, 6, 5
DIAGNOSTIC_LONG, KEY_EVENT_LONG = 650, 400

_THE = (r"(?:\w+ment )?(?:l'|(?:les?|la|ce|cet|cette|ces|un|une|des?|son|sa|ses|leurs?|notre|nos|votre|vos|toute?) )?"
        r"(?:\w+ )?")
_HELD = r"(?:eviter|conserver|garder|fuir|delaisser)"
_RATED = r"\b(?:releve|rehausse|abaisse|degrade|maintient|initie|confirme|reitere)\w*"
_RATING = (r"(?:l')?(?:achat|vente|neutre|conserver|renforcer|alleger|(?:sur|sous)-?ponderation|(?:sur|sous)-?performance"
           r"|buy|sell|hold|neutral|(?:out|under)perform|(?:over|under|equal[- ])weight)\b")
_PRICE = r"(?:[$€£]|\d[\d., ]*(?:dollars?|euros?|points?|livres?|francs?|yens?|[$€£]))"
# Infinitives, imperatives and broker wordings only: what the markets do (« les fonds réduisent leur exposition ») passes.
_ADVICE = [re.compile(p) for p in (
    r"\b(acheter|achetez|achetons|achete|vendre|vendez|vendons|vends)\b",
    r"\ba l'achat\b",
    r"\ba la vente\b",
    r"\b(renforcer|renforcez|renforcons|alleger|allegez|allegeons)\b",
    r"\bbuy\b(?![- ]?(back|side))",
    r"\bsell\b(?![- ]?(off|side))",
    r"\brecommand\w*",
    # an action on an exposure, a position, a security, a portfolio
    r"\b(?:eviter|reduire|diminuer|limiter|augmenter|accroitre|conserver|garder|maintenir|prendre) " + _THE + r"expositions?\b",
    r"\b(?:reduire|diminuer|augmenter|accroitre) " + _THE + r"positions?\b",
    r"\b(?:eviter|conserver|garder) (?:les|ces|des) (?:\w+ )?valeurs\b",
    r"\beviter (?:les?|la|ces?|cette|un|des) (?:\w+ )?(?:titres?|valeur)\b",
    r"\b(?:valeurs?|titres?|actions?|secteurs?)(?:(?: \w+){0,3} (?:est|sont|restent?|parait|paraissent))? a " + _HELD + r"\b",
    r"\b(?:conserver|garder|mettre|reduire|merite\w*)\b[^.;:]{0,40}\b(?:en|dans (?:l[ea]s?|un|son|leurs?|votre|vos)) portefeuilles?\b",
    r"\bsortir (?:du|des|de la|de ce|de cette|de ces|d'une?) (?:\w+ )?(?:valeurs?|titres?|positions?)\b",
    r"\b(?:se|vous|nous) (?:re)?positionner\b|\bse (?:re)?placer sur\b|\b(?:rester|se tenir) a l'ecart\b",
    r"\bs'exposer (?:a|aux?) (?:l'|les? |la )?(?:\w+ )?"
    r"(?:valeurs?|titres?|actions?|obligations?|secteurs?|or|dollar|petrole|dette|credit)\b",
    r"\b(?:evit|gard|conserv|sort|reduis|expos|(?:re)?positionn|rest|profit|mis|prefer|entr|plac|pren)ez\b",
    # a moment, an opportunity
    r"\b(?:mieux vaut|vaut mieux|mieux vaudrait|vaudrait mieux)\b(?! que\b)|\binvestisseurs? (?:ont|auraient) tout interet\b",
    r"\bmoment\b(?: \w+){0,3} (?:opportun|ideal|propice) pour\b",
    r"\b(?:achat|vente|position)s?\b[^.;:]{0,50}\b(?:opportune?s?|judicieu\w+)\b",
    r"\b(?:points?|opportunites?) d'achat\b|\bopportunites? de vente\b|\bsurveiller\b[^.;:]{0,30}\bpour (?:un achat|une vente)\b",
    r"\binvestors? (?:should|ought to|may want to)\b|\b(?:buying|selling) opportunit(?:y|ies)\b|\btop picks?\b",
    # a rating, a target
    r"\b(?:up|down)graded? (?:\w+ ){0,3}to " + _RATING + r"|\b(?:out|under)perform\b",
    r"\b(?:de |d')" + _RATING + " a " + _RATING + "|" + _RATED + " (?:a|en) " + _RATING,
    r"(?:" + _RATED + r"|\bpasse\w*)(?: \w+){0,4} (?:titre|valeur|action|conseil|opinion|note)s?(?: \w+){0,4} (?:a|en) " + _RATING,
    _RATED + r" son (?:opinion|conseil)\b(?! d[e'])",
    r"\bobjectif (?:sur [^.;:]{1,30} )?(?:(?:releve|porte|abaisse|rehausse|ramene|fixe)\w* )?(?:de \d[\d.,]* )?a " + _PRICE,
    r"\btarget (?:raised|cut|lifted|lowered) to\b|\b(?:rais|cut|lift|lower)\w* (?:its |their |the )?target to\b",
)]


_COMPANY = re.compile(r"\bBest Buy\b")


def _normalize(text):
    text = unicodedata.normalize("NFKD", text.replace("’", "'"))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


_EQUITY = {_normalize(code) for code in ("S&P 500", "Nasdaq 100", "CAC 40", "Euro Stoxx 50")} | {"nasdaq", "s&p"}
_FUTURES = re.compile(r"\b(future|futures|contrat|contrats|e-mini|mini)\b")
_SIGN = re.compile("([+\\-\u2212])\\s?\\d")
_TRACKED = sorted(
    {_normalize(code) for code in INSTRUMENTS}
    | {_normalize(i.label) for i in INSTRUMENTS.values()}
    | {"or", "gold", "treasury", "ust", "bund", "euro/dollar", "nasdaq", "s&p"},
    key=len, reverse=True,
)


def find_advice(text):
    """Return the recommendation wording found in ``text``, or None (a company named Best Buy is not one)."""
    norm = _normalize(_COMPANY.sub("", text or ""))
    for pattern in _ADVICE:
        match = pattern.search(norm)
        if match:
            return match.group(0)
    return None


def _tracked_instrument(label):
    """True when the label names one of the 12 instruments anywhere, as a whole word.

    Futures on the four equity indices are allowed (the spec lists index futures for the band).
    """
    norm = _normalize(label).strip()
    futures = bool(_FUTURES.search(norm))
    for alias in _TRACKED:
        if futures and alias in _EQUITY:
            continue
        if re.search(r"(?<![\w&/])" + re.escape(alias) + r"(?![\w&/])", norm):
            return True
    return False


def _size_warning(name, change, unit):
    if abs(change) > UNUSUAL[unit]:
        return [name + " : variation inhabituelle, vérifier l'unité"]
    if change != 0 and abs(change) < TINY[unit]:
        return [name + " : variation minuscule, vérifier l'unité"]
    return []


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _known(ids, sources):
    return isinstance(ids, list) and all(ref in sources for ref in ids)


def _iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _check_diagnostic(data, sources):
    diag = data.get("diagnostic")
    if not isinstance(diag, dict) or not _text(diag.get("text")):
        raise ValueError("Diagnostic absent ou vide")
    ids = diag.get("source_ids")
    if not ids or not _known(ids, sources):
        raise ValueError("Diagnostic sans source connue")
    cited = {ref for field in ("summary", "macro") for item in data[field]
             if item.get("kind") != "hypothesis" for ref in item.get("source_ids", [])}
    missing = [ref for ref in ids if ref not in cited]
    if missing:
        raise ValueError("Diagnostic : source non reprise dans les sections : " + ", ".join(missing))
    return ["page 1 : diagnostic long"] if len(diag["text"]) > DIAGNOSTIC_LONG else []


def _check_markets(data):
    warnings = []
    for item in data["markets"]:
        code = item["instrument"]
        spec = INSTRUMENTS.get(code)
        if spec is None:
            raise ValueError("Instrument inconnu : " + code)
        if "change_value" not in item:
            raise ValueError("Variation manquante (change_value) : " + code)
        change = item["change_value"]
        if item.get("value") is None:
            if change is not None:
                raise ValueError("Variation sans valeur : " + code)
            continue
        if change is None:
            if not _text(item.get("comparison_basis")):
                raise ValueError("Variation absente sans explication : " + code)
        else:
            if not _number(change) or item.get("change_unit") != spec.change_unit:
                raise ValueError("Unité de variation invalide : " + code)
            warnings += _size_warning(code, change, spec.change_unit)
        if item.get("change_abs") is not None:
            if not _number(item["change_abs"]) or item.get("change_abs_unit") not in ABS_UNITS:
                raise ValueError("Variation absolue invalide : " + code)
            if change and item["change_abs"] and (change > 0) != (item["change_abs"] > 0):
                warnings.append(code + " : signes contraires entre variation et variation absolue")
    return warnings


def _check_morning(data, sources, cutoff):
    warnings = []
    items = data.get("morning") or []
    if len(items) > MAX_MORNING:
        raise ValueError("Bande du matin : 6 éléments maximum")
    for item in items:
        label = item.get("label")
        if not _text(label):
            raise ValueError("Bande du matin : libellé vide")
        if _tracked_instrument(label):
            raise ValueError("Bande du matin : instrument du tableau interdit (" + label + ")")
        ids = item.get("source_ids")
        if not ids or not _known(ids, sources):
            raise ValueError("Bande du matin : source inconnue (" + label + ")")
        try:
            observed = parse_time(item.get("asof"))
        except ValueError as exc:
            raise ValueError("Bande du matin : heure invalide (" + label + ")") from exc
        if observed > cutoff:
            raise ValueError("Bande du matin : observation après cutoff (" + label + ")")
        change = item.get("change_value")
        if change is not None:
            if not _number(change) or item.get("change_unit") not in MORNING_UNITS:
                raise ValueError("Bande du matin : variation ou unité invalide (" + label + ")")
            warnings += _size_warning(label, change, item["change_unit"])
        elif not _text(item.get("value_text")):
            raise ValueError("Bande du matin : ni valeur ni variation (" + label + ")")
    return warnings


def _check_key_event(data):
    ke = data.get("key_event")
    if not isinstance(ke, dict):
        raise ValueError("Rendez-vous clé absent")
    index = ke.get("event_index")
    if not isinstance(index, int) or isinstance(index, bool) or index not in (0, 1, 2):
        raise ValueError("Rendez-vous clé : event_index doit valoir 0, 1 ou 2")
    if index >= len(data["events"]):            # only a degraded edition may hold fewer than three events
        raise ValueError("Rendez-vous clé : event_index désigne un événement absent")
    for field in ("why", "watch"):
        if not _text(ke.get(field)):
            raise ValueError("Rendez-vous clé : champ " + field + " vide")
        word = find_advice(ke[field])
        if word:
            raise ValueError("Recommandation interdite dans key_event." + field + " : " + word)
    if len(ke["why"]) + len(ke["watch"]) > KEY_EVENT_LONG:
        return ["page 1 : rendez-vous clé long"]
    return []


def _check_watchlist(data, sources):
    warnings = []
    items = data.get("watchlist") or []
    if len(items) > MAX_WATCHLIST:
        raise ValueError("Valeurs à suivre : 6 lignes maximum")
    for n, item in enumerate(items):
        if not all(_text(item.get(f)) for f in ("name", "move_text", "reason")):
            raise ValueError("Valeurs à suivre : nom, mouvement et raison obligatoires")
        d = item.get("direction")
        if isinstance(d, bool) or d not in (-1, 0, 1):
            raise ValueError("Valeurs à suivre : direction -1, 0 ou 1 (" + item["name"] + ")")
        ids = item.get("source_ids")
        if not ids or not _known(ids, sources):
            raise ValueError("Valeurs à suivre : source inconnue (" + item["name"] + ")")
        word = find_advice(item["reason"])
        if word:
            raise ValueError("Recommandation interdite dans watchlist[" + str(n) + "].reason : " + word)
        sign = _SIGN.search(item["move_text"])
        if sign and ((sign.group(1) == "+" and d == -1) or (sign.group(1) != "+" and d == 1)):
            warnings.append(item["name"] + " : sens contraire au mouvement indiqué (" + item["move_text"] + ")")
    return warnings


def _check_events(data, day):
    warnings = []
    for item in data["events"]:
        when = _iso_date(item.get("date"))
        if when is None:
            raise ValueError("Date d'événement invalide : " + str(item.get("title")))
        if when < day:
            warnings.append("Événement antérieur à l'édition : " + str(item.get("title")))
        if item.get("verified") and item.get("asof"):
            paris_day = to_paris(item["asof"]).date()
            if paris_day != when:
                warnings.append(str(item.get("title")) + " : date différente de l'heure vérifiée ("
                                + paris_day.strftime("%d/%m") + " à Paris)")
    return warnings


def _check_agenda(data, sources):
    items = data.get("agenda") or []
    if len(items) > MAX_AGENDA:
        raise ValueError("Agenda : 5 rendez-vous maximum")
    for item in items:
        if _iso_date(item.get("date")) is None or not _text(item.get("title")):
            raise ValueError("Agenda : date ou titre invalide")
        ids = item.get("source_ids", [])
        if not _known(ids, sources):
            raise ValueError("Agenda : source inconnue (" + item["title"] + ")")
        if item.get("time_verified") and (not _text(item.get("when")) or not ids):
            raise ValueError("Agenda : heure vérifiée sans heure ou sans source (" + item["title"] + ")")


def _check_risks(data):
    for item in data["risks"]:
        if not _text(item.get("trigger")) or not _text(item.get("invalidation")):
            raise ValueError("Risque incomplet (déclencheur ou invalidation) : " + str(item.get("title")))


def _check_sources(data):
    for item in data["sources"]:
        kind = item.get("kind")
        if kind is not None and kind not in SOURCE_KINDS:
            raise ValueError("Type de source inconnu : " + item["id"])


_GAP = re.compile("(?<=\\d)[ \u00a0\u202f](?=\\d{3}(?!\\d))")   # thousands space
_DOT = re.compile(r"(?<=\d)\.(?=\d)")                               # decimal point


def _plain_numbers(text):
    """'1 010,00', '1 010,00' or '1010.00' → '1010,00'; minus signs → '-'."""
    text = _DOT.sub(",", _GAP.sub("", text or ""))
    return text.replace(MINUS, "-").replace("\u2013", "-")


def _table_figures(data):
    """(label, regexes) for each market: its level and its % change as the table shows them."""
    out = []
    for item in data["markets"]:
        spec = INSTRUMENTS[item["instrument"]]
        if item.get("value") is None:
            continue
        level = number(item["value"], spec.decimals).replace(NB, "")
        patterns = [re.compile(r"(?<![\d,.])" + re.escape(level) + r"(?!\d|,\d)")]
        change = item.get("change_value")
        if change is not None and spec.change_unit == "%" and shown(change, "%") != 0:
            value = shown(change, "%")
            body = "{:.2f}".format(abs(value)).replace(".", ",")
            sign = "-" if value < 0 else "+"          # same sign or none: « +0,10 % » is not « −0,10 % »
            patterns.append(re.compile(r"(?<![\d,.+-])" + re.escape(sign) + "?" + re.escape(body) + r"(?!\d)\s?%"))
        out.append((spec.label, patterns))
    return out


def _texts(data):
    """Every written block where a figure of the table could be repeated, with a reader's label."""
    diag = data.get("diagnostic")
    if isinstance(diag, dict):
        yield "Diagnostic", diag.get("text")
    for n, item in enumerate(data["summary"]):
        yield ("Synthèse « " + item["theme"] + " »" if item.get("theme") else "Synthèse, point " + str(n + 1)), item.get("text")
    for n, item in enumerate(data["macro"]):
        yield ("Analyse « " + item["section"] + " »" if item.get("section") else "Analyse, point " + str(n + 1)), item.get("text")
    ke = data.get("key_event")
    if isinstance(ke, dict):
        yield "Rendez-vous clé", (ke.get("why") or "") + " " + (ke.get("watch") or "")
    for item in data["markets"]:
        if item.get("notes"):
            yield "À savoir « " + INSTRUMENTS[item["instrument"]].label + " »", item["notes"]


def _check_repeats(data):
    """One figure, one place: the 12 markets' levels and daily changes live only in the table."""
    figures = _table_figures(data)
    warnings = []
    for label, text in _texts(data):
        plain = _plain_numbers(text)
        names = [name for name, patterns in figures if any(p.search(plain) for p in patterns)]
        if names:
            warnings.append(label + " : chiffres déjà dans le tableau (" + ", ".join(names) + ")")
    return warnings


def _check_edition(data):
    for key in ("period_start", "produced_at"):
        if data["edition"].get(key) is not None:
            parse_time(data["edition"][key])


def validate_v2(data, sources, cutoff, relaxed=frozenset()):
    """Check the 0.2 blocks. ``sources`` maps id → source, ``cutoff`` is the edition time; ``relaxed``
    names the blocks this edition may lack (0.4: listed in ``production.missing``, or stage « data »)."""
    _check_edition(data)
    _check_sources(data)
    warnings = [] if "diagnostic" in relaxed else _check_diagnostic(data, sources)
    warnings += _check_markets(data)
    warnings += _check_morning(data, sources, cutoff)
    warnings += [] if "key_event" in relaxed else _check_key_event(data)
    warnings += _check_watchlist(data, sources)
    warnings += _check_events(data, edition_day(data["edition"]["asof"]))
    _check_agenda(data, sources)
    _check_risks(data)
    return warnings + _check_repeats(data)
