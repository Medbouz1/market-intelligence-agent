"""The report as French blocks, shared by the Markdown and the PDF: every figure of the text is formatted here, once.

A block is a tuple: ("h", text), ("p", text), ("note", text), ("bullets", [text]), ("table", head, rows, widths) or
("charts", [chart spec]). ``build`` returns the page-1 fields and the sections; nothing is computed here.
"""
from __future__ import annotations

from . import rating as rt
from . import texts as t
from . import valuation as va
from .universe import BALANCE_SHEET_KINDS

SCENARIO = {"bear": "Bear", "base": "Base", "bull": "Bull"}
STATE_WORD = {"favorable": "favorable", "neutre": "neutre", "défavorable": "défavorable", "ouverte": "ouverte",
              "fermée": "fermée"}
MISSING_PROSE = {"ai_disabled": "rédaction désactivée", "provider_unavailable": "session de rédaction absente",
                 "invalid_output": "réponse de la session hors format", "grounding_rejected": "texte refusé par le contrôle des chiffres",
                 "advice_rejected": "texte refusé (formulation de conseil)", "input_missing": "rien à rédiger"}
PROSE = {"thesis": "Thèse", "drivers": "Activité et moteurs", "changes": "Ce qui a changé", "catalysts": "Catalyseurs",
         "risks": "Risques", "mind": "Ce qui changerait notre lecture"}


# --- decision ---------------------------------------------------------------------------------------------

def line_text(line, report):
    """A rule line with its figures."""
    v, cur = line.get("values", {}), report["price"]["currency"]
    if line["id"] == "return":
        return ("Rendement attendu à douze mois " + t.pct(v["expected"], 1, True) + ", rendement exigé " + t.pct(v["required"])
                + " : écart " + t.points(v["excess"]) + " (achat à partir de " + t.points(v["need"], 0) + ", vente à partir de "
                + t.points(-v["need"], 0) + ").")
    if line["id"] == "range":
        return ("Cours " + t.money(v["price"], cur) + ", fourchette de juste valeur " + t.span(v["low"], v["high"], cur)
                + ", centre " + t.rounded(v["central"], cur) + " (achat sous la borne basse, vente au-dessus de la haute).")
    if line["id"] == "quality":
        text = ("Qualité " + t.num(v["quality"]) + "/10 (minimum " + t.num(v["quality_min"]) + "), bilan " + t.num(v["balance"])
                + "/10 (minimum " + t.num(v["balance_min"]) + ").")
        return text + _reasons(line)
    if line["id"] == "deterioration":
        text = t.plural(v["active"], "signe") + " de dégradation sur " + str(v["known"]) + " vérifiables, limite " + str(v["limit"])
        return text + (" : " + ", ".join(line["reasons"]).lower() + "." if line["reasons"] else ".")
    if line["id"] == "risk":
        text = "Score de risque " + t.num(v["score"]) + "/10 (10 = faible) ; volatilité sur 60 séances " + t.pct(v["vol60"], 0)
        return text + ", médiane de trois ans " + t.pct(v["vol60_median"], 0) + "." + _reasons(line)
    return ("Une vente sur le seul prix doit être confirmée : " + (", ".join(line["reasons"]) if line["reasons"] else
            "aucune confirmation (qualité, signes de dégradation, tendance)") + ".")


def _reasons(line):
    return " " + " ; ".join(line["reasons"]).capitalize() + "." if line["reasons"] else ""


def verdict(report):
    """Why this rating, in one or two sentences built from the rule lines."""
    d = report["rating"]
    if d["rating"] == rt.NOT_RATED:
        return "Pas de note : " + " ".join(d["reasons"])
    closed = [line["label"].lower() for line in d["lines"] if line["state"] == rt.CLOSED and line["id"] != "confirmation"]
    kept = " La note précédente est maintenue par l'hystérésis." if d.get("kept_by_hysteresis") else ""
    decisive = [line["id"] for line in d["lines"] if line["decisive"]]
    if d["rating"] == rt.BUY:
        return "Les deux lignes de prix sont favorables et les trois portes sont ouvertes." + kept
    if d["rating"] == rt.SELL and "deterioration" in decisive:
        return "Les signes de dégradation sont trop nombreux pour un cours qui n'est pas sous la juste valeur."
    if d["rating"] == rt.SELL:
        return "Les deux lignes de prix sont défavorables et une confirmation existe dans les comptes ou le marché." + kept
    if d["vote"] == rt.BUY:
        gates = "la " + " et la ".join(closed)
        return "Les deux lignes de prix donnent BUY, mais " + gates + (" sont fermées" if len(closed) > 1 else " est fermée") \
            + " : la note reste HOLD."
    if d["vote"] == rt.SELL:
        return "Les deux lignes de prix donnent SELL, mais rien ne le confirme dans les comptes ni dans le marché. La note reste HOLD."
    return "Les lignes de prix ne justifient ni BUY ni SELL : l'une au moins est neutre, ou elles se contredisent."


def levels_text(report):
    """Prices at which the rating would change, with what else is needed."""
    d, cur, price = report["rating"], report["price"]["currency"], report["price"]["value"]
    if not d["levels"]:
        return []
    low, high, keep = (d["levels"][key] for key in ("buy_below", "sell_above", "keep"))

    def level(x):
        return t.rounded(x, cur) + " (" + t.pct(x / price - 1, 0, True) + ")"
    out, closed = [], [line["label"].lower() for line in d["lines"] if line["state"] == rt.CLOSED and line["id"] != "confirmation"]
    if d["rating"] == rt.BUY and keep:
        out.append("BUY est gardée jusqu'à " + level(keep) + ", tant que les trois portes restent ouvertes.")
    elif low and price <= low:
        out.append("Les lignes de prix donnent déjà BUY (seuil " + level(low) + ") ; il faut que s'ouvre : " + ", ".join(closed) + ".")
    elif low:
        out.append("BUY sous " + level(low) + ", portes ouvertes" + (" (aujourd'hui fermée : " + ", ".join(closed) + ")" if closed else "") + ".")
    if d["rating"] == rt.SELL and keep:
        out.append("SELL est gardée au-dessus de " + level(keep) + ", tant qu'une confirmation existe.")
    elif high and price >= high:
        out.append("Les lignes de prix donnent déjà SELL (seuil " + level(high) + ") ; il manque une confirmation.")
    elif high:
        out.append("SELL au-dessus de " + level(high) + " avec une confirmation.")
    return out


def invalidation_text(report):
    """Fundamental conditions that would invalidate the scenarios."""
    cur, out = report["price"]["currency"], []
    for item in report["rating"].get("invalidation") or []:
        show = {"%": t.pct, "devise/action": lambda x: t.money(x, cur), "signes": lambda x: str(x)}[item["unit"]]
        out.append(item["text"][0].upper() + item["text"][1:] + " : seuil " + show(item["value"]) + ", aujourd'hui " + show(item["now"]) + ".")
    return out


def decision(report):
    d = report["rating"]
    found, blocks = invalidation_text(report), []
    if found:
        blocks = [("h", "Ce qui invaliderait les scénarios"), ("bullets", found)]
    blocks += [("h", "Confiance : " + d["confidence"]["level"]),
               ("p", t.plural(d["confidence"]["points"], "point") + " de doute (élevée jusqu'à " + str(d["confidence"].get("high", 0))
                + ", moyenne jusqu'à " + str(d["confidence"].get("medium", 0)) + ")." if d["rating"] != rt.NOT_RATED else "Pas de note.")]
    doubts = [x["text"] if isinstance(x, dict) else x for x in d["confidence"]["reasons"]]
    if doubts:
        blocks.append(("bullets", doubts))
    rows = [[s["label"], t.num(s["score"]), t.pct(s["coverage"], 0), _best(s)] for s in report["scores"].values()]
    blocks += [("h", "Six scores par règle"),
               ("table", ["Score", "Sur 10", "Critères connus", "Ce qui pèse le plus"], rows, [34, 14, 22, 112]),
               ("note", "Chaque critère, sa formule et ses bornes : section Scores. Une donnée absente baisse la confiance, pas le score.")]
    previous = d.get("previous")
    if previous:
        blocks.append(("p", "Note précédente : " + previous["rating"] + " le " + t.day(previous["price_date"]) + " à "
                       + t.money(previous["price"], previous["currency"]) + "."))
    return blocks


def _best(score):
    known = sorted((c for c in score["criteria"] if c["score"] is not None), key=lambda c: c["score"])
    if not known:
        return "aucun critère connu"
    low, high = known[0], known[-1]
    return "+ " + high["label"] + " (" + t.shown(high["value"], high["unit"]) + ") ; − " + low["label"] + " (" + t.shown(low["value"], low["unit"]) + ")"


# --- prose ----------------------------------------------------------------------------------------------------

def prose(report, name):
    """Blocks of a written part; nothing when it is missing (the list of what is missing is printed once)."""
    items = ((report.get("prose") or {}).get("blocks") or {}).get(name)
    if not items:
        return []
    out = []
    for item in items:
        tag = {"interpretation": "[Lecture attribuée] ", "hypothesis": "[Hypothèse] "}.get(item["kind"], "")
        links = ", ".join(dict.fromkeys(s["label"] + " " + t.day(s["date"]) for s in item["sources"]))
        out.append(tag + item["text"] + " (" + item["category"] + (" ; " + links if links else "") + ")")
    return [("h", PROSE[name]), ("bullets", out)]


def prose_missing(report):
    found = (report.get("prose") or {}).get("missing") or []
    if not found:
        return []
    by = {}
    for entry in found:
        by.setdefault(MISSING_PROSE.get(entry["reason"], entry["reason"]), []).append(PROSE[entry["block"]].lower())
    return [("note", "Textes absents de ce rapport : " + " ; ".join(", ".join(names) + " (" + why + ")" for why, names in by.items()) + ".")]


# --- company and accounts ------------------------------------------------------------------------------------------

def company(report):
    i, fiscal = report["identity"], report["fiscal"]
    text = report["name"] + " (" + report["ticker"] + ") : " + report["kind_label"] + ", " + t.sector(i.get("sector")).lower() + ", " \
        + (t.industry(i.get("industry")) or "industrie non précisée").lower() + ", " + t.country(i.get("country")) + ". Cotation : " \
        + (i.get("fullExchangeName") or "place non précisée") + ", " + report["price"]["currency"] + "."
    if fiscal["last"]:
        text += " Dernier exercice publié : clos le " + t.day(fiscal["last"]) + "."
    return [("p", text)] + prose(report, "drivers") + prose(report, "changes") + prose_missing(report)


def accounts(report):
    f, cur = report["fundamentals"], report["identity"].get("financialCurrency") or report["price"]["currency"]
    rows, columns = f["annual"], [t.month(r["end"]) for r in f["annual"]]
    bank = report["kind"] in BALANCE_SHEET_KINDS
    lines = [("Chiffre d'affaires", "revenue", lambda x: t.billions(x, cur)), ("Croissance", "revenue_growth", lambda x: t.pct(x, 1, True))]
    if not bank:
        lines += [("Marge brute", "gross_margin", t.pct), ("Marge opérationnelle", "operating_margin", t.pct)]
    lines += [("Résultat net", "net_income", lambda x: t.billions(x, cur)), ("Marge nette", "net_margin", t.pct), ("ROE", "roe", t.pct)]
    if bank:
        lines += [("Rentabilité des actifs", "roa", lambda x: t.pct(x, 2)), ("Fonds propres / bilan", "equity_to_assets", t.pct)]
    else:
        lines += [("ROIC", "roic", t.pct), ("Flux disponible", "fcf", lambda x: t.billions(x, cur)),
                  ("Flux après rémunération en actions", "fcf_after_sbc", lambda x: t.billions(x, cur)),
                  ("Flux disponible / résultat net", "fcf_to_income", lambda x: t.times(x, 2)),
                  ("Dette nette", "net_debt", lambda x: t.billions(x, cur)),
                  ("Dette nette / EBITDA", "net_debt_to_ebitda", t.times), ("Couverture des intérêts", "coverage", lambda x: t.times(x, 0))]
    lines += [("Actions (M)", "shares", lambda x: t.num(x / 1e6, 0) if x else t.DASH)]
    table = [[name] + [show(r[key]) for r in rows] for name, key, show in lines]
    blocks = [("table", ["Exercice clos en"] + columns, table, [62] + [30] * len(columns))]
    ttm = f["ttm"]
    blocks.append(("p", "Douze mois au " + t.day(ttm["end"]) + " (" + ttm["note"] + ") : " + ("" if bank else "chiffre d'affaires "
                   + t.billions(ttm.get("revenue"), cur) + ", ") + "résultat net " + t.billions(ttm.get("net_income"), cur) + "."))
    blocks.append(("charts", _account_charts(report, rows, cur, bank)))
    quarters = f["quarterly"][-5:]
    if quarters:
        keys = [k for k in (("Chiffre d'affaires", "revenue", lambda x: t.billions(x, cur)), ("Sur un an", "revenue_growth", lambda x: t.pct(x, 1, True)),
                            ("Marge brute", "gross_margin", t.pct), ("Marge opérationnelle", "operating_margin", t.pct),
                            ("Résultat net", "net_income", lambda x: t.billions(x, cur)), ("Flux disponible", "fcf", lambda x: t.billions(x, cur)),
                            ("Flux d'exploitation / résultat net", "ocf_to_income", lambda x: t.times(x, 2)))
                if any(q[k[1]] is not None for q in quarters)]
        blocks += [("h", "Derniers trimestres"), ("table", ["Trimestre clos en"] + [t.month(q["end"]) for q in quarters],
                                                  [[n] + [show(q[k]) for q in quarters] for n, k, show in keys], [62] + [24] * len(quarters))]
    derived = f["derived_quarter"]
    if derived:
        blocks.append(("note", "Trimestre clos en " + t.month(derived["end"]) + ", absent des tableaux de Yahoo, déduit (douze mois moins trois "
                       "trimestres) : chiffre d'affaires " + t.billions(derived["revenue"], cur) + ", résultat net "
                       + t.billions(derived.get("net_income"), cur) + "."))
    return blocks + [("note", "Yahoo : quatre exercices, retraités, sans les chiffres tels que publiés à l'origine. Montants en " + cur + ".")]


def _account_charts(report, rows, cur, bank):
    own = report["valuation"]["intrinsic"]
    covered = [y for y in own["scenarios"]["base"]["years"] if y["source"] == "consensus"] if own["method"] == va.DCF else []
    first = {"kind": "columns", "title": "Chiffre d'affaires" + (" ; clair : consensus" if covered else ""), "unit": "Md" + t.symbol(cur),
             "groups": [(t.month(r["end"]), [r["revenue"] / 1e9]) for r in rows] + [(t.month(y["end"]), [y["revenue"] / 1e9]) for y in covered],
             "faded": len(covered)}
    if bank:
        second = {"kind": "columns", "title": "Rentabilité des fonds propres", "unit": "%", "suffix": "",
                  "groups": [(t.month(r["end"]), [None if r["roe"] is None else 100 * r["roe"]]) for r in rows]}
    else:
        second = {"kind": "columns", "title": "Résultat net et flux disponible", "unit": "Md" + t.symbol(cur), "names": ("Résultat net", "Flux disponible"),
                  "groups": [(t.month(r["end"]), [None if r[k] is None else r[k] / 1e9 for k in ("net_income", "fcf")]) for r in rows]}
    return [first, second]


def quality(report):
    rows = []
    for s in report["signs"]:
        show = {"conversion": t.times, "leverage": t.times, "dilution": lambda x: t.num(x / 1e6, 0) + " M"}.get(s["id"], t.pct)
        if s["id"] in ("receivables", "inventory"):
            show = lambda x: t.num(x, 0) + " jours"

        value = "–" if s["value"] is None else t.points(s["value"]) if s["id"] in ("margin", "conversion", "roe") else \
            t.num(s["value"], 2, True) if s["id"] == "leverage" else t.pct(s["value"], 1, True)
        rows.append([s["label"], s["rule"], t.DASH if s["now"] is None else show(s["now"]), t.DASH if s["before"] is None else show(s["before"]),
                     value, s["state"]])
    found = [s for s in report["signs"] if s["state"] == "oui"]
    text = t.plural(len(found), "signe") + " de dégradation : " + ", ".join(s["label"].lower() for s in found) + "." if found else \
        "Aucun signe de dégradation parmi ceux qui sont vérifiables."
    last = report["fundamentals"]["annual"][-1] if report["fundamentals"]["annual"] else None
    blocks = [("p", text), ("table", ["Signe", "Mesure", "Dernier", "Avant", "Écart", "Présent"], rows, [44, 66, 20, 20, 18, 14])]
    if last and report["kind"] not in BALANCE_SHEET_KINDS:
        blocks += [("table", ["Dernier exercice", "Valeur", "Lecture"], [
            ["Bénéfice non encaissé / actif moyen", t.pct(last["accruals"]), "plus il est haut, moins le résultat est en caisse"],
            ["Délai clients", t.num(last["dso"], 0) + " jours" if last["dso"] is not None else t.DASH, "créances / chiffre d'affaires"],
            ["Délai des stocks", t.num(last["dio"], 0) + " jours" if last["dio"] is not None else t.DASH, "stocks / coût des ventes"],
            ["Rémunération en actions / chiffre d'affaires", t.pct(last["sbc_share"]), "traitée comme une charge dans les flux"],
            ["Rachats et dividendes / flux disponible", t.pct(last["cash_returned_to_fcf"], 0), "part du flux rendue aux actionnaires"],
            ["Impôt effectif", t.pct(last["tax_rate"]), "ramené au taux normatif à l'horizon"]], [66, 30, 86])]
    return blocks


# --- value -------------------------------------------------------------------------------------------------------------

def value(report):
    v, cur, price = report["valuation"], report["price"]["currency"], report["price"]["value"]
    c = v["capital"]
    blocks = []
    if v["fair"]:
        s = v["scenarios"]
        rows = [[("Valeur intrinsèque" if key == "intrinsic" else "Valeur relative" if key == "relative" else "Moyenne retenue")]
                + [t.rounded(s[name][key], cur) for name in s] + [t.rounded(v["centres"][key] if key != "value" else v["fair"]["central"], cur)]
                for key in ("intrinsic", "relative", "value") if s["base"][key] is not None]
        blocks.append(("table", ["Par action"] + [SCENARIO[n] + " (" + t.pct(s[n]["probability"], 0) + ")" for n in s] + ["Pondéré"], rows,
                       [52, 32, 32, 32, 34]))
        w = s["base"]["intrinsic_weight"]
        text = "Fourchette de juste valeur " + t.span(v["fair"]["low"], v["fair"]["high"], cur) + " : milieux entre Bear et Base, et entre Base et Bull."
        text += " Poids : intrinsèque " + t.pct(w, 0) + ", relative " + t.pct(1 - w, 0) + "."
        if s["base"]["factor"] is not None and abs(s["base"]["factor"] - 1) > 1e-9:
            text += " Valeur intrinsèque brute " + t.rounded(sum(x["probability"] * x["intrinsic_raw"] for x in s.values()), cur) \
                + ", ramenée à la borne de plausibilité (entre la moitié et le double du cours)."
        blocks.append(("p", text))
        blocks.append(("charts", [_field(report)]))
    own = v["intrinsic"]
    blocks.append(("p", "Méthode intrinsèque : " + (va.METHODS[own["method"]] + (
        " ; les flux de trésorerie ne sont pas appliqués (" + own["instead_of"] + ")" if own.get("instead_of") else "") if own["method"]
        else "non appliquée, " + str(own.get("reason"))) + ". Méthode relative : "
        + ("multiples comparés" if "scenarios" in v["relative"] else "non appliquée, " + str(v["relative"].get("reason"))) + "."))
    needs = own.get("price_needs")
    if needs and needs["margin"] is not None:
        blocks.append(("p", "Ce que le cours exige : une marge opérationnelle de " + t.pct(needs["margin"]) + " dans dix ans sur la trajectoire de chiffre "
                       "d'affaires du consensus, contre " + t.pct(needs["margin_now"]) + " aujourd'hui et " + t.pct(needs["peers_margin"]) + " chez les pairs."))
    if c:
        blocks += [("h", "Coût du capital"), ("table", ["Élément", "Valeur", "Origine"], _capital_rows(report, c), [58, 26, 98])]
    return blocks


def _capital_rows(report, c):
    b, rate = c["beta"], report["rate"]
    rows = [["Taux sans risque " + rate["instrument"], t.pct(c["rf"], 2), rate["source"] + ", " + t.day(rate["date"])],
            ["Rendement attendu du marché", t.pct(c["market_return"]), "hypothèse de la méthode, long terme"],
            ["Prime de risque actions", t.pct(c["erp"], 2), "rendement attendu du marché − taux sans risque, plancher compris"],
            ["Bêta brut / de Blume / du secteur", " / ".join(t.num(b[k], 2) for k in ("raw", "blume", "sector")),
             "hebdomadaire, " + str(b["weeks"]) + " semaines, contre " + report["benchmark"]["label"]],
            ["Bêta retenu", t.num(b["used"], 2), b["note"] or "moyenne du bêta de Blume et du bêta du secteur"],
            ["Coût des fonds propres (rendement exigé)", t.pct(c["ke"], 1), "taux sans risque + bêta × prime"]]
    if report["kind"] not in BALANCE_SHEET_KINDS:
        rows += [["Coût de la dette avant impôt", t.pct(c["kd"], 1), c["kd_label"]],
                 ["Poids de la dette / impôt", t.pct(c["debt_weight"], 0) + " / " + t.pct(c["tax"], 0), "dette / (dette + capitalisation) ; médiane de trois ans"],
                 ["Coût moyen pondéré du capital", t.pct(c["wacc"], 1), "actualise les flux"]]
    return rows


def _field(report):
    v, cur, rows = report["valuation"], report["price"]["currency"], []
    for key, name in (("intrinsic", "Valeur intrinsèque (Bear, Base, Bull)"), ("relative", "Valeur relative (Bear, Base, Bull)")):
        s = [v["scenarios"][n][key] for n in SCENARIO]
        if None not in s:
            rows.append((name, min(s), s[1], max(s), 1 if key == "relative" else 0))
    rows.append(("Fourchette de juste valeur", v["fair"]["low"], v["fair"]["central"], v["fair"]["high"], "navy"))
    rows.append(("Cours, 52 semaines", report["technical"]["low_52w"], None, report["technical"]["high_52w"], "grey"))
    targets = report["consensus"]["targets"]
    if targets["low"] and targets["high"]:
        rows.append(("Objectifs des analystes (information)", targets["low"], targets["mean"], targets["high"], "grey"))
    return {"kind": "ranges", "title": "Cours et valeurs par méthode", "unit": t.symbol(cur) + " par action", "rows": rows,
            "price": report["price"]["value"], "price_label": "cours " + t.money(report["price"]["value"], cur)}


def scenarios(report):
    own, cur = report["valuation"]["intrinsic"], report["price"]["currency"]
    if own["method"] is None:
        return [("p", "Pas de trajectoire : " + str(own.get("reason")) + ".")]
    return _dcf_blocks(report, own, cur) if own["method"] == va.DCF else _residual_blocks(report, own, cur)


def _grid(own, cur, first, second, show):
    s = own["sensitivity"]
    return ("table", [first + " \\ " + second] + [show(g) for g in s["growths"]],
            [[t.pct(w, 1)] + [t.rounded(x, cur) for x in row] for w, row in zip(s["waccs"], s["values"])], [42] + [28] * 5)


def _dcf_blocks(report, own, cur):
    accounts_cur = report["identity"].get("financialCurrency") or cur
    s, inputs, im = own["scenarios"], own["inputs"], own["implied"]
    years = {name: x["years"] for name, x in s.items()}
    pick = (0, 1, 2, 4, 9)
    rows = []
    for name in s:
        rows.append([SCENARIO[name] + " : croissance"] + [t.pct(years[name][i]["growth"], 1, True) for i in pick])
        rows.append([SCENARIO[name] + " : marge opérationnelle"] + [t.pct(years[name][i]["margin"]) for i in pick])
        rows.append([SCENARIO[name] + " : flux disponible"] + [t.billions(years[name][i]["fcff"], accounts_cur) for i in pick])
    head = ["Exercice clos en"] + [t.month(years["base"][i]["end"]) for i in pick]
    blocks = [("table", head, rows, [62] + [24] * 5)]
    table = [[SCENARIO[n], t.rounded(x["per_share"], cur), t.pct(x["value"]["terminal_share"], 0), t.pct(x["terminal_growth"]), t.pct(x["margin_target"]),
              t.pct(x["terminal_conversion"], 0), t.pct(x["implied_return"])] for n, x in s.items()]
    blocks.append(("table", ["Scénario", "Valeur", "Part après l'horizon", "Croissance à long terme", "Marge de long terme", "Conversion finale",
                             "Rendement au cours"], table, [20, 24, 30, 30, 28, 26, 24]))
    blocks.append(("charts", [{"kind": "lines", "title": "Chiffre d'affaires par scénario", "unit": "Md" + t.symbol(accounts_cur), "series": [
        (SCENARIO[n], [[inputs["base_end"], inputs["base_revenue"] / 1e9]] + [[y["end"], y["revenue"] / 1e9] for y in years[n]]) for n in s]}]))
    blocks += [("h", "Sensibilité du scénario Base"), _grid(own, cur, "CMPC", "croissance à long terme", t.pct)]
    text = "Au cours actuel : rendement implicite du scénario Base " + t.pct(im["return"]) + " (CMPC " + t.pct(report["valuation"]["capital"]["wacc"]) + ")"
    if im["growth"] is not None:
        text += " ; croissance implicite " + t.pct(im["growth"]) + " par an" + (" après " + t.month(im["covered_until"]) if im["covered_until"] else "") \
            + ", contre " + t.pct(im["base_growth"]) + " dans Base"
    if im["margin"] is not None:
        text += " ; marge de long terme implicite " + t.pct(im["margin"]) + ", contre " + t.pct(im["base_margin"])
    blocks += [("h", "Ce que le cours suppose"), ("p", text + ".")]
    m = inputs["margin"]
    blocks.append(("note", "Règles : croissance du consensus" + ("" if inputs["has_consensus"] else " (absent : rythme passé réduit)") + ", puis retour vers le long terme ; marge de long "
                   "terme : " + m["label"] + ", ± " + t.points(m["sigma"]).lstrip("+") + " ; choc Bear : " + t.points(-inputs["growth_sigma"]) + " de croissance la première année "
                   "non couverte ; conversion du bénéfice en flux : " + t.pct(inputs["conversion"], 0) + " (médiane de " + str(inputs["conversion_years"]) + " exercices)."))
    return blocks


def _residual_blocks(report, own, cur):
    s, inputs, im = own["scenarios"], own["inputs"], own["implied"]
    pick = (0, 1, 2, 4, 9)
    rows = [[SCENARIO[n] + " : ROE"] + [t.pct(x["value"]["rows"][i]["roe"]) for i in pick] for n, x in s.items()]
    rows += [["Base : fonds propres par action"] + [t.rounded(s["base"]["value"]["rows"][i]["book"], cur) for i in pick]]
    head = ["Exercice clos en"] + [t.month(s["base"]["value"]["rows"][i]["end"]) for i in pick]
    table = [[SCENARIO[n], t.rounded(x["per_share"], cur), t.rounded(x["value"]["book"], cur), t.rounded(x["value"]["residuals"] + x["value"]["terminal"], cur),
              t.pct(x["persistence"], 0)] for n, x in s.items()]
    text = "Cours / valeur comptable " + t.times(im["price_book"], 2) + " ; ROE durable supposé par le cours " + t.pct(im["roe"]) + " (croissance " + t.pct(im["growth_used"]) \
        + "), contre " + t.pct(im["roe_start"]) + " aujourd'hui et " + t.pct(im["roe_history"]) + " en médiane passée."
    return [("table", head, rows, [62] + [24] * 5),
            ("table", ["Scénario", "Valeur", "Fonds propres", "Profits excédentaires", "Part gardée par an"], table, [30, 36, 36, 42, 38]),
            ("charts", [{"kind": "lines", "title": "ROE par scénario ; ligne : coût des fonds propres", "unit": "%", "series": [
                (SCENARIO[n], [[y["end"], 100 * y["roe"]] for y in x["value"]["rows"]]) for n, x in s.items()],
                "lines": [(100 * report["valuation"]["capital"]["ke"], "Ke", "grey")]}]),
            ("h", "Sensibilité du scénario Base"), _grid(own, cur, "Coût des fonds propres", "part de l'excès gardée", lambda g: t.pct(g, 0)),
            ("h", "Ce que le cours suppose"), ("p", text),
            ("note", "Règles : bénéfice du consensus, puis retour de l'écart (ROE − coût des fonds propres) ; " + inputs["payout_label"] + " "
             + t.pct(inputs["payout"], 0) + " ; " + inputs["book_label"] + " " + t.money(inputs["book"], cur) + ".")]


def multiples(report):
    rel, cur = report["valuation"]["relative"], report["price"]["currency"]
    rows = [[r["name"][:30] + (" (titre)" if r["own"] else ""), t.billions(r["market_value"], None, 0), t.times(r["pe_forward"]), t.times(r["pe_trailing"]), t.times(r["ev_ebitda"]),
             t.times(r["ev_sales"]), t.pct(r["operating_margin"], 0), t.pct(r["roe"], 0), t.pct(r["revenue_growth"], 0, True)] for r in report["peers"]["rows"]]
    blocks = [("table", ["Société", "Capit.", "PER prév.", "PER 12 mois", "VE/EBITDA", "VE/CA", "Marge op.", "ROE", "Croiss. CA"], rows,
               [46, 18, 17, 19, 19, 16, 17, 14, 18]),
              ("note", "Pairs : " + report["peers"]["origin"] + ". Capitalisations dans la devise de chaque cotation ; marges et croissances de la fiche Yahoo.")]
    if rel.get("parts"):
        rows = [[p["label"], t.times(p["own"]), t.times(p["reference"]), t.num(p["ratio"], 2) + (" (borné à " + t.num(p["bounded"], 2) + ")" if abs(p["ratio"] - p["bounded"]) > 1e-9
                 else "")] for p in rel["parts"]]
        blocks += [("table", ["Multiple retenu", "Titre", "Référence", "Valeur au multiple de référence / cours"], rows, [84, 24, 24, 50]),
                   ("p", "Moyenne géométrique des rapports : " + t.num(rel["gap"], 2) + " ; la moitié de l'écart (" + t.pct(rel["weight"], 0) + ") est tenue pour une anomalie, le reste pour une "
                    "différence de croissance, de risque ou de qualité. Valeur relative centrale " + t.rounded(rel["base"], cur) + ".")]
    h = rel.get("history")
    if h:
        blocks += [("charts", [{"kind": "lines", "title": "PER sur douze mois du titre ; bande : quartiles de cinq ans", "unit": "x", "decimals": 1,
                                "series": [("PER", report["charts"]["pe"])], "band": (h["p25"], h["p75"]), "lines": [(h["median"], "médiane " + t.num(h["median"]), "grey")]}]),
                   ("note", "PER sur " + h["label"] + " : " + t.times(h["current"]) + ", plus bas " + t.pct(h["percentile"], 0) + " du temps depuis le " + t.day(h["start"]) + ". Chaque résultat compte "
                    "à partir du lendemain de sa publication.")]
    return blocks


# --- market ----------------------------------------------------------------------------------------------------------------

def technicals(report):
    x, cur = report["technical"], report["price"]["currency"]
    prices = report["charts"]["price"][-380:]
    near = sorted(x["levels"], key=lambda lv: abs(lv["distance"]))[:3]
    chart = {"kind": "lines", "title": "Cours, moyennes 50 et 200 séances", "unit": t.symbol(cur), "series": [
        ("Cours", [[d, c] for d, c, _, _ in prices]), ("Moyenne 50", [[d, m] for d, _, m, _ in prices if m is not None]),
        ("Moyenne 200", [[d, m] for d, _, _, m in prices if m is not None])]}
    rows = [[r["label"], t.money(r["fast"], cur), t.money(r["slow"], cur), t.DASH if r["score"] is None else str(r["score"]) + " / 4", r["trend"] or "historique court"] for r in x["trends"]]
    cross = x["cross"]
    facts = [["RSI 14", t.num(x["rsi"], 0), "Variation 1 / 3 / 6 / 12 mois", " / ".join(t.pct(x[k], 0, True) for k in ("change_1m", "change_3m", "change_6m", "change_1y"))],
             ["MACD − signal", t.num(x["macd"]["histogram"], 2, True) if x["macd"] else t.DASH, "Momentum 12 mois sans le dernier", t.pct(x["momentum_12_1"], 0, True)],
             ["Écart à la moyenne 200", t.pct(x["gap_200"], 0, True), "Contre l'indice, 3 mois / 1 an", t.points(x["vs_market_3m"], 0) + " / " + t.points(x["vs_market_1y"], 0)],
             ["Depuis le plus haut de 52 semaines", t.pct(x["from_high"], 0, True), "Contre le secteur, 3 mois / 1 an", t.points(x["vs_sector_3m"], 0) + " / " + t.points(x["vs_sector_1y"], 0)],
             ["Volatilité 20 / 60 séances", t.pct(x["vol20"], 0) + " / " + t.pct(x["vol60"], 0), "Amplitude moyenne (ATR 14)", t.pct(x["atr_share"])],
             ["Flux de volume (CMF 20)", t.num(x["money_flow"], 2, True), "Dernier croisement 50 / 200", (("haussier" if cross["up"] else "baissier") + " le " + t.day(cross["date"])) if cross else t.DASH]]
    text = "Niveaux les plus proches : " + ", ".join(t.money(lv["level"], cur) + " (" + t.pct(lv["distance"], 0, True) + ", " + t.plural(lv["touches"], "contact") + ")" for lv in near) + "."
    return [("charts", [chart]), ("table", ["Unité de temps", "Moyenne courte", "Moyenne longue", "Score", "Tendance"], rows, [62, 32, 32, 22, 34]),
            ("table", ["Mesure", "Valeur", "Mesure", "Valeur"], facts, [52, 34, 52, 44]), ("p", text),
            ("note", "Descriptif : cours passés seulement, aucune prévision. La tendance et le momentum entrent dans un score et dans la confirmation d'une vente, jamais dans la juste valeur.")]


def risk(report):
    r = report["risk"]
    blocks, rows = [], []
    names = [("Titre", r["performance"]), (report["benchmark"]["label"], (r.get("benchmark") or {}).get("performance") or {}),
             ("Fonds sectoriel " + ((report["sector_etf"] or {}).get("ticker") or ""), (r.get("sector") or {}).get("performance") or {})]
    for name, table in names:
        for y, p in table.items():
            rows.append([name + ", " + str(y) + (" an" if int(y) == 1 else " ans"), t.pct(p["cagr"], 1, True), t.pct(p["volatility"], 0), t.num(p["sharpe"], 2), t.num(p["sortino"], 2), t.pct(p["max_drawdown"], 0)])
    blocks.append(("table", ["Dividendes réinvestis", "Par an", "Volatilité", "Sharpe", "Sortino", "Baisse maximale"], rows, [62, 24, 24, 22, 22, 28]))
    blocks.append(("charts", [{"kind": "lines", "title": "Baisse depuis le plus haut", "unit": "%", "suffix": "", "area": True,
                               "series": [("Titre", [[d, 100 * v] for d, v in report["charts"]["drawdown"]])]}]))
    if r["var"]:
        blocks.append(("p", "Perte d'une séance sur vingt (cinq ans) : au moins " + t.pct(r["var"]["historical"]) + ", " + t.pct(r["var"]["expected_shortfall"]) + " en moyenne dans ces séances ; une sur cent : "
                       + t.pct(r["var99"]["historical"]) + " (loi normale : " + t.pct(r["var99"]["normal"]) + "). Corrélation hebdomadaire sur trois ans avec " + report["benchmark"]["label"] + " : "
                       + t.num((r.get("benchmark") or {}).get("correlation"), 2) + "."))
    episodes = r["episodes"][-5:]
    if episodes:
        blocks += [("h", "Baisses de plus de 25 %"), ("table", ["Plus haut", "Plus bas", "Retour au plus haut", "Baisse"], [
            [t.day(e["peak"]), t.day(e["trough"]), t.day(e["recovery"]) if e["recovery"] else "en cours", t.pct(e["fall"], 0)] for e in episodes], [42, 42, 50, 34])]
    return blocks


def catalysts(report):
    e, c = report["events"], report["consensus"]
    blocks = []
    if e["next"]:
        blocks.append(("p", "Prochain catalyseur connu : résultats le " + t.day(e["next"]["date"]) + (" (date confirmée par Yahoo)." if e["next"]["confirmed"] else " (date estimée).")))
    else:
        blocks.append(("p", "Prochain catalyseur : date des prochains résultats non communiquée par Yahoo."))
    blocks += prose(report, "catalysts") + prose(report, "risks") + prose(report, "mind")
    rows = [[{"0y": "Exercice en cours", "+1y": "Exercice suivant"}[p], t.money(x["avg"], report["price"]["currency"]), t.money(x.get("low"), report["price"]["currency"]),
             t.money(x.get("high"), report["price"]["currency"]), t.pct(x["growth"], 0, True), str(int(x["analysts"])) if x.get("analysts") else t.DASH,
             t.pct(c["revisions"].get(p), 1, True)] for p, x in c["eps"].items()]
    if rows:
        blocks += [("h", "Consensus de bénéfice par action"), ("table", ["", "Moyenne", "Bas", "Haut", "Croissance", "Analystes", "Révision 90 jours"], rows, [40, 26, 24, 24, 24, 20, 28])]
    s = e["summary"]
    if s:
        last = e["reactions"][-12:]
        blocks += [("charts", [{"kind": "columns", "title": "Variation du lendemain des résultats", "unit": "%", "signed": True,
                                "groups": [(t.month(x["date"]), [100 * x["reaction"]]) for x in last]}]),
                   ("p", t.plural(s["count"], "publication") + " : variation absolue moyenne du lendemain " + t.pct(s["absolute"]) + ", positive " + t.pct(s["positive"], 0) + " du temps ; consensus battu "
                    + t.pct(s["beats"], 0) + " du temps ; dérive moyenne des quatre séances suivantes " + t.pct(s["drift"], 1, True) + ".")]
    reco = c["recommendations"].get("0m")
    if reco:
        blocks.append(("note", "Opinions des analystes (information, jamais dans la note) : " + t.num(reco["strongBuy"] + reco["buy"], 0) + " à l'achat, " + t.num(reco["hold"], 0) + " neutres, "
                       + t.num(reco["sell"] + reco["strongSell"], 0) + " à la vente."))
    return blocks


def rules(report):
    rows = []
    names = {"hold": "Conserver", "trend": "Moyennes 50 / 200", "trend_vol": "Moyenne 200 + volatilité"}
    for x in report["backtest"]:
        for rule, m in x["rules"].items():
            rows.append([x["label"] if rule == "hold" else "", names[rule], t.pct(m["cagr"], 1, True), t.pct(m["volatility"], 0), t.num(m["sharpe"], 2), t.pct(m["max_drawdown"], 0), t.pct(m["exposure"], 0)])
    if not rows:
        return [("p", "Historique trop court pour tester une règle.")]
    return [("p", "Deux règles fixes contre la détention, sur le titre puis sur son fonds sectoriel, l'indice et les pairs : ce qui ne tient pas hors du titre n'est pas robuste. Signal à la "
             "clôture, exécution à l'ouverture suivante, 10 points de base par côté, liquidités non rémunérées, aucun paramètre optimisé. Aucune règle n'entre dans la note."),
            ("table", ["Série", "Règle", "Par an", "Volatilité", "Sharpe", "Baisse max.", "Exposition"], rows, [44, 46, 20, 20, 18, 20, 20])]


def score_table(report):
    rows = []
    for s in report["scores"].values():
        rows.append(["**" + s["label"] + "**", "", "", "", "**" + t.num(s["score"]) + "**", ""])
        rows += [[c["label"], c["formula"], t.shown(c["value"], c["unit"]), t.shown(c["zero"], c["unit"]) + " → " + t.shown(c["ten"], c["unit"]),
                  t.num(c["score"]), t.num(c["weight"])] for c in s["criteria"]]
    return [("table", ["Critère", "Formule", "Valeur", "De 0 à 10", "Note", "Poids"], rows, [50, 62, 22, 36, 11, 11]),
            ("note", "Note linéaire entre la valeur qui vaut 0 et celle qui vaut 10, bornée ; score = moyenne pondérée des critères connus.")]


# --- method -------------------------------------------------------------------------------------------------------------------

LIMITS = [
    "Yahoo (yfinance) : quatre exercices, comptes retraités, pas d'historique tel que publié ; consensus sans date ni liste de contributeurs ; définitions parfois propres à Yahoo.",
    "La valeur intrinsèque dépend d'abord du coût du capital, de la croissance à long terme et de la marge de long terme (voir les sensibilités) ; leurs règles sont des hypothèses.",
    "La valeur relative part du cours : elle corrige l'écart aux pairs et à l'histoire, elle ne dit rien du niveau général du marché.",
    "Les minoritaires sont estimés par leur part du résultat ; les participations, engagements de retraite et activités de financement ne sont pas séparés.",
    "Une rupture de périmètre, un changement de réglementation ou un événement récent peut échapper aux données : les textes sourcés, quand ils existent, les signalent sans changer la note."]


def method(report):
    d = report.get("disclosures") or {"rows": [], "history": []}              # absent from the dossier of the session
    checks = [[c["text"], {"ok": "conforme", "warning": "à noter", "missing": "absent", "blocking": "bloquant"}[c["status"]]] for c in report["checks"]]
    blocks = [("h", "Contrôles des données"), ("table", ["Contrôle", "État"], checks, [152, 30])]
    if report["missing"]:
        blocks.append(("note", "Non obtenu : " + " ; ".join(m["id"].replace("/", " ") + " (" + m["reason"] + ")" for m in report["missing"][:8])
                       + (" et " + str(len(report["missing"]) - 8) + " autres" if len(report["missing"]) > 8 else "") + "."))
    blocks += [("h", "Limites"), ("bullets", LIMITS), ("h", "Déclarations"), ("table", ["Élément", "Contenu"], d["rows"], [44, 138])]
    if d["history"]:
        blocks += [("h", "Notes des douze derniers mois"), ("table", ["Date", "Note", "Cours", "Fourchette", "Confiance"], [
            [t.day(e["price_date"]), e["rating"], t.money(e["price"], e["currency"]), t.span(e["fair_low"], e["fair_high"], e["currency"]), e["confidence"]] for e in d["history"]], [32, 24, 36, 54, 36])]
    kinds = {}
    for x in report["documents"]:
        kinds.setdefault(x["publisher"], []).append(x)
    rows = [[name, str(len(found)), t.moment(max(x["retrieved_at"] for x in found if x.get("retrieved_at"))), ", ".join(sorted({x["title"].split(", ")[-1] for x in found}))] for name, found in kinds.items()]
    used = (report.get("prose") or {}).get("sources") or []
    if used:
        blocks += [("h", "Sources des textes"), ("bullets", [s["title"] + ", " + t.day(s["published_at"]) + ", " + s["url"] for s in used])]
    return blocks + [("h", "Sources"), ("table", ["Source", "Documents", "Dernière lecture (Paris)", "Contenu"], rows, [38, 20, 40, 84]),
                     ("note", "Chaque document est archivé sous son empreinte SHA-256 ; la liste complète, les entrées et les formules sont dans le JSON. Données Yahoo : usage personnel, non redistribuées.")]


# --- whole report -------------------------------------------------------------------------------------------------------------

def key_figures(report):
    v, cur, x = report["valuation"], report["price"]["currency"], report["technical"]
    own, f = v["relative"].get("own") or {}, report["fundamentals"]
    last = f["annual"][-1] if f["annual"] else {}
    eps = report["consensus"]["eps"].get("+1y") or {}
    rows = [("Capitalisation", t.billions(own.get("market_value"), cur, 0)), ("PER prévisionnel / 12 mois", t.times(own.get("pe_forward")) + " / " + t.times(own.get("pe_trailing")))]
    if report["kind"] in BALANCE_SHEET_KINDS:
        rows += [("Cours / valeur comptable", t.times(own.get("price_book"), 2)), ("ROE", t.pct(last.get("roe")))]
    else:
        rows += [("VE / EBITDA", t.times(own.get("ev_ebitda"))), ("Marge opérationnelle", t.pct(f["operating_margin"][0])), ("ROIC", t.pct(last.get("roic"), 0)),
                 ("Dette nette / EBITDA", t.times(last.get("net_debt_to_ebitda")))]
    rows += [("Bénéfice attendu, exercice suivant", t.pct(eps.get("growth"), 0, True)), ("Rendement du dividende", t.pct(report["dividends"]["yield"])),
             ("Plus haut / plus bas 52 semaines", t.money(x["high_52w"], cur, 0) + " / " + t.money(x["low_52w"], cur, 0))]
    return rows


def build(report):
    """{"first": page 1, "sections": [(title, blocks)]}."""
    d, cur, v = report["rating"], report["price"]["currency"], report["valuation"]
    price = report["charts"]["price"]
    chart = {"kind": "lines", "title": "Cours sur trois ans" + (" ; bande : fourchette de juste valeur d'aujourd'hui" if v["fair"] else ""), "unit": t.symbol(cur),
             "series": [("Cours", [[a, b] for a, b, _, _ in price])]}
    if v["fair"]:
        chart |= {"band": (v["fair"]["low"], v["fair"]["high"]), "lines": [(v["fair"]["central"], "centre " + t.rounded(v["fair"]["central"], cur), "grey")]}
    first = {"title": report["name"], "subtitle": report["ticker"] + " · " + (report["identity"].get("fullExchangeName") or "") + " · " + (t.industry(report["identity"].get("industry")) or t.sector(report["identity"].get("sector"))),
             "stamp": "Cours de clôture du " + t.day(report["price"]["date"]) + " (" + t.moment(report["price"]["time"]) + ", heure de Paris) · Données lues jusqu'au " + t.moment(report["asof"]),
             "produced": "Produit le " + t.moment(report["produced_at"]) if report.get("produced_at") else "", "rating": d["rating"], "verdict": verdict(report),
             "confidence": d["confidence"]["level"], "price": t.money(report["price"]["value"], cur), "chart": chart,
             "fair": t.span(v["fair"]["low"], v["fair"]["high"], cur) if v["fair"] else t.DASH,
             "expected": (t.pct(d["expected_return"], 0, True), t.pct(d["required_return"], 1)) if v["fair"] and d["rating"] != rt.NOT_RATED else None,
             "next": t.day(report["events"]["next"]["date"]) if report["events"]["next"] else t.DASH, "key": key_figures(report),
             "lines": [(line["label"], STATE_WORD[line["state"]], line_text(line, report), line["decisive"]) for line in d["lines"]],
             "levels": levels_text(report), "thesis": prose(report, "thesis")}
    if first["levels"]:
        first["levels"].append("Niveaux calculés à comptes, consensus et coût du capital inchangés.")
    sections = [("La décision", decision(report)), ("L'entreprise", company(report)), ("Les comptes", accounts(report)), ("Qualité des bénéfices", quality(report)),
                ("La valeur", value(report)), ("Les scénarios", scenarios(report)), ("Multiples, pairs et histoire", multiples(report)), ("Analyse technique", technicals(report)),
                ("Risque", risk(report)), ("Catalyseurs et consensus", catalysts(report)), ("Règles testées", rules(report)), ("Scores", score_table(report)),
                ("Méthode, limites et déclarations", method(report))]
    return {"first": first, "sections": [(str(i) + ". " + title, blocks) for i, (title, blocks) in enumerate(sections, 1)]}
