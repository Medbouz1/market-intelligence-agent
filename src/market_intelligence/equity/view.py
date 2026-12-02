"""The report as French blocks, shared by the Markdown and the PDF: every figure of the text is formatted once.

A block is a tuple: ("h", text), ("p", text), ("note", text), ("bullets", [text]), ("table", head, rows, widths) or
("charts", [chart spec]). ``build`` returns the page-1 fields and the sections; nothing is computed here.
"""
from __future__ import annotations

from . import rating as rt
from . import sections as sc
from . import texts as t
from .universe import BALANCE_SHEET_KINDS


# --- rule lines -------------------------------------------------------------------------------------------

def line_text(line, report):
    """A rule line with its figures."""
    v, cur = line["values"], report["price"]["currency"]
    if line["id"] == "return":
        return ("Rendement attendu à douze mois " + t.pct(v["expected"], 1, True) + ", rendement exigé " + t.pct(v["required"])
                + " : écart " + t.points(v["excess"]) + " (achat à partir de " + t.points(v["need"], 0) + ", vente à partir de "
                + t.points(-v["need"], 0) + ").")
    if line["id"] == "range":
        return ("Cours " + t.money(v["price"], cur) + ", fourchette de juste valeur " + t.span(v["low"], v["high"], cur)
                + ", centre " + t.rounded(v["central"], cur) + " (achat sous la borne basse, vente au-dessus de la haute).")
    if line["id"] == "quality":
        return ("Qualité " + t.num(v["quality"]) + "/10 (minimum " + t.num(v["quality_min"]) + "), bilan " + t.num(v["balance"])
                + "/10 (minimum " + t.num(v["balance_min"]) + ")." + _reasons(line))
    if line["id"] == "deterioration":
        text = t.plural(v["active"], "signe") + " de dégradation sur " + str(v["known"]) + " vérifiables, limite " + str(v["limit"])
        return text + (" : " + ", ".join(line["reasons"]).lower() + "." if line["reasons"] else ".")
    if line["id"] == "risk":
        return ("Score de risque " + t.num(v["score"]) + "/10 (10 = faible) ; volatilité sur 60 séances " + t.pct(v["vol60"], 0)
                + ", médiane de trois ans " + t.pct(v["vol60_median"], 0) + "." + _reasons(line))
    return ("Une vente sur le seul prix doit être confirmée : " + (", ".join(line["reasons"]) or
            "aucune confirmation (qualité, signes de dégradation, tendance)") + ".")


def _reasons(line):
    return " " + " ; ".join(line["reasons"]).capitalize() + "." if line["reasons"] else ""


def _closed_gates(d):
    return [line["label"].lower() for line in d["lines"] if line["state"] == rt.CLOSED and line["id"] != "confirmation"]


def verdict(report):
    """Why this rating, in one or two sentences built from the rule lines."""
    d = report["rating"]
    if d["rating"] == rt.NOT_RATED:
        return "Pas de note : " + " ".join(d["reasons"])
    closed, kept = _closed_gates(d), " La note précédente est maintenue par l'hystérésis." if d["kept_by_hysteresis"] else ""
    if d["rating"] == rt.BUY:
        return "Les deux lignes de prix sont favorables et les trois portes sont ouvertes." + kept
    if d["rating"] == rt.SELL and any(line["decisive"] for line in d["lines"] if line["id"] == "deterioration"):
        return "Les signes de dégradation sont trop nombreux pour un cours qui n'est pas sous la juste valeur."
    if d["rating"] == rt.SELL:
        return "Les deux lignes de prix sont défavorables et une confirmation existe dans les comptes ou le marché." + kept
    if d["vote"] == rt.BUY:
        return ("Les deux lignes de prix donnent BUY, mais la " + " et la ".join(closed)
                + (" sont fermées" if len(closed) > 1 else " est fermée") + " : la note reste HOLD.")
    if d["vote"] == rt.SELL:
        return ("Les deux lignes de prix donnent SELL, mais rien ne le confirme dans les comptes ni dans le marché. La note "
                "reste HOLD.")
    return "Les lignes de prix ne justifient ni BUY ni SELL : l'une au moins est neutre, ou elles se contredisent."


def levels_text(report):
    """Prices at which the rating would change, with what else is needed."""
    d, cur, price = report["rating"], report["price"]["currency"], report["price"]["value"]
    if not d["levels"]:
        return []
    low, high, keep = (d["levels"][key] for key in ("buy_below", "sell_above", "keep"))
    out, closed = [], ", ".join(_closed_gates(d))

    def level(x):
        return t.rounded(x, cur) + " (" + t.pct(x / price - 1, 0, True) + ")"
    if d["rating"] == rt.BUY and keep:
        out.append("BUY est gardée jusqu'à " + level(keep) + ", tant que les trois portes restent ouvertes.")
    elif low and price <= low and closed:
        out.append("Les lignes de prix donnent BUY jusqu'à " + level(low) + " ; reste à ouvrir : " + closed + ".")
    elif low:
        out.append("BUY sous " + level(low) + ", portes ouvertes" + (" (aujourd'hui fermée : " + closed + ")" if closed else "") + ".")
    if d["rating"] == rt.SELL and keep:
        out.append("SELL est gardée au-dessus de " + level(keep) + ", tant qu'une confirmation existe.")
    elif high and price >= high:
        out.append("Les lignes de prix donnent SELL à partir de " + level(high) + " ; il manque une confirmation.")
    elif high:
        out.append("SELL au-dessus de " + level(high) + " avec une confirmation.")
    return out + ["Niveaux calculés à comptes, consensus et coût du capital inchangés."]


def invalidation_text(report):
    """Fundamental conditions that would invalidate the scenarios."""
    cur, out = report["price"]["currency"], []
    for item in report["rating"].get("invalidation") or []:
        show = {"%": t.pct, "devise/action": lambda x: t.money(x, cur), "signes": str}[item["unit"]]
        out.append(item["text"][0].upper() + item["text"][1:] + " : seuil " + show(item["value"]) + ", aujourd'hui "
                   + show(item["now"]) + ".")
    return out


# --- section 1 ------------------------------------------------------------------------------------------------

def decision(report):
    d, found, blocks = report["rating"], invalidation_text(report), []
    if found:
        blocks += [("h", "Ce qui invaliderait les scénarios"), ("bullets", found)]
    if d["rating"] != rt.NOT_RATED:
        c = d["confidence"]
        blocks += [("h", "Confiance : " + c["level"]),
                   ("p", t.plural(c["points"], "point") + " de doute (élevée jusqu'à " + str(c["high"]) + ", moyenne jusqu'à "
                    + str(c["medium"]) + ").")]
        if c["reasons"]:
            blocks.append(("bullets", [x["text"] + (" (2 points)" if x["points"] == 2 else "") for x in c["reasons"]]))
    rows = [[s["label"], t.num(s["score"]), t.pct(s["coverage"], 0), _weights(s)] for s in report["scores"].values()]
    blocks += [("h", "Six scores par règle"),
               ("table", ["Score", "Sur 10", "Critères connus", "Ce qui pèse le plus"], rows, [34, 14, 22, 112]),
               ("note", "Chaque critère, sa formule et ses bornes : section Scores. Une donnée absente baisse la confiance, pas "
                "le score.")]
    previous = d.get("previous")
    if previous:
        blocks.append(("p", "Note précédente : " + previous["rating"] + " le " + t.day(previous["price_date"]) + " à "
                       + t.money(previous["price"], previous["currency"]) + "."))
    return blocks


def _weights(score):
    """The criterion that lifts the score the most and the one that lowers it the most."""
    known = sorted((c for c in score["criteria"] if c["score"] is not None), key=lambda c: c["score"])

    def named(sign, c):
        return sign + " " + c["label"] + " (" + t.shown(c["value"], c["unit"]) + ")"
    out = [named("+", c) for c in known[-1:] if c["score"] >= 5] + [named("−", c) for c in known[:1] if c["score"] < 5]
    return " ; ".join(out) or "aucun critère connu"


# --- whole report ---------------------------------------------------------------------------------------------

def key_figures(report):
    v, cur, x = report["valuation"], report["price"]["currency"], report["technical"]
    own, f = v["relative"].get("own") or {}, report["fundamentals"]
    last = f["annual"][-1] if f["annual"] else {}
    eps = report["consensus"]["eps"].get("+1y") or {}
    rows = [("Capitalisation", t.billions(own.get("market_value"), cur, 0)),
            ("PER prévisionnel / 12 mois", t.times(own.get("pe_forward")) + " / " + t.times(own.get("pe_trailing")))]
    if report["kind"] in BALANCE_SHEET_KINDS:
        rows += [("Cours / valeur comptable", t.times(own.get("price_book"), 2)), ("ROE", t.pct(last.get("roe")))]
    else:
        debt = next((s["now"] for s in report["signs"] if s["id"] == "leverage"), None)
        rows += [("VE / EBITDA", t.times(own.get("ev_ebitda"))), ("Marge opérationnelle", t.pct(f["operating_margin"][0])),
                 ("ROIC", t.pct(last.get("roic"), 0)), ("Dette nette / EBITDA", t.times(debt))]
    return rows + [("Bénéfice attendu, an suivant", t.pct(eps.get("growth"), 0, True)),
                   ("Rendement du dividende", t.pct(report["dividend_yield"])),
                   ("Plus haut / plus bas 52 semaines", t.money(x["high_52w"], cur, 0) + " / " + t.money(x["low_52w"], cur, 0))]


def _first(report):
    """Fields of page 1."""
    d, price, fair, i = report["rating"], report["price"], report["valuation"]["fair"], report["identity"]
    cur = price["currency"]
    chart = {"kind": "lines", "title": "Cours sur trois ans", "unit": t.symbol(cur),
             "series": [("Cours", [[day, close] for day, close, _, _ in report["charts"]["price"]])]}
    if fair:
        chart |= {"title": "Cours sur trois ans ; bande : fourchette de juste valeur d'aujourd'hui",
                  "band": (fair["low"], fair["high"]),
                  "lines": [(fair["central"], "centre " + t.rounded(fair["central"], cur), "grey")]}
    coming = report["events"]["next"]
    return {"title": report["name"], "rating": d["rating"], "verdict": verdict(report), "confidence": d["confidence"]["level"],
            "subtitle": " · ".join([report["ticker"], i.get("fullExchangeName") or "", t.industry(i.get("industry"))
                                    or t.sector(i.get("sector"))]),
            "stamp": "Cours de clôture du " + t.day(price["date"]) + " (" + t.moment(price["time"]) + ", heure de Paris) · Données "
                     "lues jusqu'au " + t.moment(report["asof"]),
            "produced": "Produit le " + t.moment(report["produced_at"]) if report.get("produced_at") else "",
            "price": t.money(price["value"], cur), "fair": t.span(fair["low"], fair["high"], cur) if fair else t.DASH,
            "expected": (t.pct(d["expected_return"], 0, True), t.pct(d["required_return"]))
            if d["rating"] != rt.NOT_RATED else None,
            "next": t.day(coming["date"]) if coming else t.DASH, "key": key_figures(report), "chart": chart,
            "lines": [(line["label"], line["state"], line_text(line, report), line["decisive"]) for line in d["lines"]],
            "levels": levels_text(report), "thesis": sc.prose(report, "thesis")}


def build(report):
    """{"first": page 1, "sections": [(title, blocks)]}."""
    parts = [("La décision", decision), ("L'entreprise", sc.company), ("Les comptes", sc.accounts),
             ("Qualité des bénéfices", sc.quality), ("La valeur", sc.value), ("Les scénarios", sc.scenarios),
             ("Multiples, pairs et histoire", sc.multiples), ("Analyse technique", sc.technicals), ("Risque", sc.risk),
             ("Catalyseurs et consensus", sc.catalysts), ("Règles testées", sc.rules), ("Scores", sc.score_table),
             ("Méthode, limites et déclarations", sc.method)]
    return {"first": _first(report),
            "sections": [(str(n) + ". " + title, part(report)) for n, (title, part) in enumerate(parts, 1)]}
