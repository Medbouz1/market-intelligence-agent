"""Control of one written text: advice, markup, internal references, figures, direction, attribution, conditional.

Every check returns a list of ``(reason, French problem)`` where the reason is a REASONS value. A text with a
problem is removed by the caller, never corrected.
"""
from __future__ import annotations

import re

from ..crossasset import _CONDITIONAL, _FUTURE
from ..sectors import _advice
from .grounding import plain, text_problems
from .router import ADVICE, GROUNDING, INVALID

_MARKUP = re.compile(r"https?://|www\.|</?[a-zA-Z!][^>]*>|\]\(|[{}`\ufffd]")
_REFERENCE = re.compile(r"\b(?:F|MK|MX|RL|SP|RG|CM|QT|EV|MV|HL|AN)\d{1,3}\b")
# Advice forms that the shared guards let through, read on lowercase text without accents.
_MORE_ADVICE = [re.compile(pattern) for pattern in (
    r"\bprivilegi(er|ez|ons)\b",
    r"\b(il faut|il convient de|il est temps de) (s'exposer|eviter|reduire|augmenter|couvrir)",
    r"\binvestisseurs? (devraient|doivent|devront|ont interet|auraient interet)\b",
    r"\b(vous|nous) (devriez|devez|devrions|devons)\b",
    r"\b(hedge|overweight|underweight|take profit)\b",
)]

# --- direction ----------------------------------------------------------------------------------

_UP_VERB = (r"(?:progress(?:e|ent|ait)|monte|montent|gagne|gagnent|avance|avancent|grimpe\w*|bondi\w*|rebondi\w*"
            r"|s'apprecie\w*|se raffermi\w*|se tend(?:ent)?|(?:en|de|une) (?:nette |forte |legere )?(?:hausse|progression)"
            r"|(?:a|ont) (?:\w+ )?(?:progresse|monte|gagne|avance|grimpe|bondi|rebondi))")
_DOWN_VERB = (r"(?:baisse\w*|recule\w*|se replie\w*|cede\w*|perd|perdent|chute\w*|flechi\w*|se detend(?:ent)?"
              r"|se deprecie\w*|s'affaibli\w*|s'effrite\w*|en (?:nette |forte |legere )?(?:baisse|recul|repli|chute)"
              r"|(?:a|ont) (?:\w+ )?(?:baisse|recule|cede|perdu|chute|flechi))")
_UP_NOUN, _DOWN_NOUN = r"(?:hausse|progression|rebond)", r"(?:baisse|recul|repli|chute|detente)"
_OF = r" (?:du |de l'|de la |des |de )(?:taux |rendement |prix )?(?:du |de l'|de la |des )?"
_GAP = r"(?: [\w']+){0,2} "
_CLAUSE = re.compile(r"[.;:,]| tandis que | alors que | mais | et | apres | malgre ")

# --- authors, hearsay, forecasts ------------------------------------------------------------------

_ATTRIBUTION = re.compile(r"\b(selon|d'apres|estim\w+|juge\w*|indiqu\w+|declar\w+|affirm\w+|annonc\w+|prevoi\w+"
                          r"|anticip\w+|souligne\w*|soulign\w+|attend\w*|rapporte\w*|evoqu\w+|signal\w+|expliqu\w+"
                          r"|precis\w+|publi\w+|projet\w+)\b")
_AUTHOR = re.compile(r"(?:\b[Ss]elon|\b[Dd]['’]après)\s+(?:l['’]|la |le |les |un |une |des )?([A-ZÉÈÀÎÔ][\w&.-]*)")
_ALIASES = tuple(frozenset(names) for names in (
    ("bce", "ecb", "banque centrale europeenne", "european central bank", "conseil des gouverneurs"),
    ("fed", "reserve federale", "federal reserve", "fomc", "federal open market committee"),
    ("boe", "banque d'angleterre", "bank of england"), ("boj", "banque du japon", "bank of japan"),
    ("bns", "snb", "banque nationale suisse", "swiss national bank"), ("opep", "opec"),
    ("tresor americain", "u.s. treasury", "us treasury", "department of the treasury"),
    ("bls", "bureau of labor statistics"), ("bea", "bureau of economic analysis"),
    ("fmi", "imf", "international monetary fund", "fonds monetaire international"),
    ("aie", "iea", "international energy agency", "agence internationale de l'energie"),
    ("eia", "energy information administration"), ("ocde", "oecd"), ("bri", "bis"),
    ("commission europeenne", "european commission"), ("bundesbank", "deutsche bundesbank"),
))
_HEARSAY = re.compile(
    r"\b(?:rumeurs?|rumou?rs?|bruits? de (?:marche|couloir)|chatter|reportedly|allegedly|speculation|unconfirmed"
    r"|non confirmee?s?|croi(?:t|ent) savoir|selon nos informations|according to sources|couvert (?:de l'|d')anonymat"
    r"|(?:requis|demande|exige|garder|conserver) l'anonymat|condition of anonymity|request\w* anonymity|anonymously"
    r"|(?:is|are|was|were) said to (?:be|have)|(?:not|declin\w+)(?: to)? be(?:ing)? (?:named|identified)"
    r"|(?:selon|d'apres) (?:(?:une|deux|trois|quatre|plusieurs|des|nos) (?:sources?|personnes?)"
    r"|(?:deux|trois|quatre|plusieurs|des|nos) responsables)"
    r"|de sources? concordantes?|sources? (?:bien informees?|said|say)|(?:sources?|persons?|people) close to"
    r"|(?:sources?|persons?|people|personnes?|officials?)(?:\W+\w+){0,3}\W+"
    r"(?:familiar|knowledge of|briefed on|au fait|au courant|proches?|anonymes?)"
    r"|(?:sources?|persons?|people)(?:\W+\w+){0,3}\W+told"
    r"|familiar with the (?:matter|situation|plans?|talks|deal|discussions|negotiations)"
    r"|(?:proches?|au fait|au courant) (?:du dossier|des (?:discussions|negociations)|de l'affaire))\b")
# Verbs only: « relève ses prévisions » or « above forecasts » tell something that happened.
_EXPECTED = re.compile(r"\b(prevoi(?:t|ent)|projett\w+|anticipe(?:nt)?|s'attend(?:ent)?|table(?:nt)? sur"
                       r"|devrai(?:t|ent)|est attendue?|sont attendue?s|expects?|expecting|(?:is|are) expected"
                       r"|(?:is|are) forecast|forecasts? (?:a|an|that|growth|inflation)|(?:is|are) seen (?:at|rising|falling)"
                       r"|projects (?:a|an|that|growth|inflation)|(?:is|are) projected|(?:is|are) likely to"
                       r"|probabilit\w+|chances? of|odds of)\b")


def advice_word(text):
    """Recommendation wording found in a text, or None: the shared guard, the trade forms, then more forms."""
    word = _advice(text or "")
    if word:
        return word
    body = plain(text or "")
    found = next((m for m in (pattern.search(body) for pattern in _MORE_ADVICE) if m), None)
    return found.group(0) if found else None


def is_attributed(text):
    """True when the wording names who says it."""
    return _ATTRIBUTION.search(plain(text)) is not None


def is_hearsay(text):
    return _HEARSAY.search(plain(text)) is not None


def is_expected(text):
    """True for a wording of forecast, projection or scenario, or for a percentage in the future tense."""
    return _EXPECTED.search(plain(text)) is not None or (has_future(text) and "%" in text)


def is_conditional(text):
    return _CONDITIONAL.search(plain(text)) is not None


def has_future(text):
    return _FUTURE.search(plain(text)) is not None


def author_problems(text, known):
    """Authors named by « selon X » that the cited entries do not name (aliases of institutions included)."""
    body = plain(" ".join(known))
    for names in _ALIASES:
        if any(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", body) for name in names):
            body += " " + " ".join(sorted(names))
    return ["auteur absent des entrées citées (" + name + ")" for name in _AUTHOR.findall(text)
            if plain(name).rstrip(".") not in body]


def reference_problems(text, codes):
    """References of the dossier or internal source ids written in the prose."""
    found = _REFERENCE.search(text)
    if found:
        return ["référence interne dans le texte (" + found.group(0) + ")"]
    return ["identifiant interne dans le texte (" + code + ")" for code in codes
            if re.search(r"(?<![\w-])" + re.escape(code) + r"(?![\w-])", text)]


def _stated(name, clause):
    """Directions (1, -1) that a clause states for a market."""
    body = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
    for verb, noun, direction in ((_UP_VERB, _UP_NOUN, 1), (_DOWN_VERB, _DOWN_NOUN, -1)):
        if re.search(body + r"(?:" + _GAP + r"| )" + verb + r"\b", clause) or re.search(noun + _OF + body, clause):
            yield direction


def direction_problems(text, signs):
    """Markets said to move against their displayed change: « <market> recule », « hausse du <market> ».

    ``signs``: [(plain names, 1 or -1)]. Only these two forms are judged, clause by clause; a clause that states
    both directions for the market is left alone."""
    problems = []
    for clause in _CLAUSE.split(plain(text)):
        for names, sign in signs:
            stated = {direction for name in names for direction in _stated(name, clause)}
            if stated == {-sign}:
                problems.append("sens contraire à la variation affichée (" + names[0] + ")")
    return problems


def check_text(text, grounds, *, signs=(), hypothesis=False, codes=(), bold=False):
    """(reason, problem) list of one text; ``hypothesis`` requires a conditional and no affirmative future."""
    if not isinstance(text, str) or not text.strip():
        return [(INVALID, "texte vide")]
    problems = []
    word = advice_word(text)
    if word:
        problems.append((ADVICE, "formulation de conseil (" + word + ")"))
    if _MARKUP.search(text) or ("**" in text and not bold):
        problems.append((INVALID, "lien ou balisage interdit"))
    problems += [(INVALID, problem) for problem in reference_problems(text, codes)]
    if is_hearsay(text):
        problems.append((GROUNDING, "rumeur ou source non identifiée"))
    problems += [(GROUNDING, problem) for problem in text_problems(text.replace("**", ""), grounds)]
    problems += [(GROUNDING, problem) for problem in direction_problems(text, signs)]
    if hypothesis and not is_conditional(text):
        problems.append((INVALID, "hypothèse non formulée au conditionnel"))
    if hypothesis and has_future(text):
        problems.append((INVALID, "futur affirmatif dans une hypothèse"))
    return problems


def strongest(problems):
    """Reason to keep for an element with several problems: advice, then proof, then form."""
    reasons = {reason for reason, _problem in problems}
    return next(reason for reason in (ADVICE, GROUNDING, INVALID) if reason in reasons)
