"""Sections of the report after the decision, as French blocks (see ``view``): nothing is computed here."""
from __future__ import annotations

from . import texts as t
from . import valuation as va
from .backtest import RULES
from .universe import BALANCE_SHEET_KINDS

SCENARIO = {"bear": "Bear", "base": "Base", "bull": "Bull"}
MISSING_PROSE = {
    "ai_disabled": "rédaction désactivée", "provider_unavailable": "session ou modèle de rédaction absent",
    "invalid_output": "réponse hors format", "budget_exceeded": "budget atteint", "grounding_rejected": "texte refusé par le contrôle des chiffres",
    "advice_rejected": "texte refusé (formulation de conseil)", "input_missing": "rien à rédiger"}
PROSE = {"thesis": "Thèse", "drivers": "Activité et moteurs", "changes": "Ce qui a changé", "catalysts": "Catalyseurs",
         "risks": "Risques", "mind": "Ce qui changerait notre lecture",
         "segments": "Répartition par activité"}
CHECK_WORD = {"ok": "conforme", "warning": "à noter", "missing": "absent", "blocking": "bloquant"}
SHOWN_YEARS = (0, 1, 2, 4, 9)               # columns of the scenario tables


def _bank(report):
    return report["kind"] in BALANCE_SHEET_KINDS


def _growth(x):
    return t.pct(x, 1, True)


def _whole(x):
    return t.pct(x, 0)


def _periods(title, rows, lines, width):
    """Table of periods: one line per measure (label, key, format), one column per period."""
    return ("table", [title] + [t.month(r["end"]) for r in rows],
            [[name] + [show(r[key]) for r in rows] for name, key, show in lines], [62] + [width] * len(rows))


# --- prose ----------------------------------------------------------------------------------------------------

def prose(report, name):
    """Blocks of a written part; nothing when it is missing (what is missing is printed once)."""
    items = ((report.get("prose") or {}).get("blocks") or {}).get(name)
    out = []
    for item in items or ():
        tag = {"interpretation": "[Lecture attribuée] ", "hypothesis": "[Hypothèse] "}.get(item["kind"], "")
        links = ", ".join(dict.fromkeys(s["label"] + " " + t.day(s["date"]) for s in item["sources"]))
        out.append(tag + item["text"] + " (" + item["category"] + (" ; " + links if links else "") + ")")
    return [("h", PROSE[name]), ("bullets", out)] if out else []


def _prose_missing(report):
    by, prose, out = {}, report.get("prose") or {}, []
    for entry in prose.get("missing") or []:
        by.setdefault(MISSING_PROSE.get(entry["reason"], entry["reason"]), []).append(PROSE[entry["block"]].lower())
    if by:
        out.append(("note", "Textes absents de ce rapport : " + " ; ".join(
            ", ".join(names) + " (" + why + ")" for why, names in by.items()) + "."))
    lost = prose.get("research")
    return out + ([("note", lost[0].upper() + lost[1:] + ".")] if lost else [])


# --- company and accounts ------------------------------------------------------------------------------------------

def company(report):
    i, last = report["identity"], report["fiscal"]["last"]
    activity = [report["kind_label"]] + ([] if _bank(report) else [
        t.sector(i.get("sector")).lower(), (t.industry(i.get("industry")) or "industrie non précisée").lower()])
    text = report["name"] + " (" + report["ticker"] + ") : " + ", ".join(activity) + ", " + t.country(i.get("country"))
    text += ". Cotation : " + (i.get("fullExchangeName") or "place non précisée") + ", " + report["price"]["currency"] + "."
    if last:
        text += " Dernier exercice publié : clos le " + t.day(last) + "."
    return [("p", text)] + prose(report, "drivers") + prose(report, "changes") + _prose_missing(report)


def _flow(report):
    """Diagram of the last income statement."""
    if "income_flow" not in report:
        return []
    flow = report["income_flow"]
    if not flow:
        return [("note", "Compte de résultat en flux non dessiné : chiffre d'affaires ou résultat net absent des tableaux de Yahoo.")]
    cur, nodes, whole = flow["currency"], [], "total" if flow["layout"] == "two_sides" else "revenue"
    total = next(node for node in flow["nodes"] if node["id"] == whole)
    for node in flow["nodes"]:
        share = node["value"] / total["value"]
        part = "" if node is total else " · " + t.pct(share, 0 if share >= 0.1 else 1)
        points = None if node["growth"] is None else round(100 * node["growth"])
        nodes.append(node | {"amount": t.billions(node["value"], cur, 2) + part, "change": t.DASH if points is None else
                             ("▲ " if points > 0 else "▼ " if points < 0 else "") + t.pct(points / 100, 0, points != 0)})
    note = ("Largeur des bandes proportionnelle au montant, variation sur un an. « (solde) » : différence de deux lignes publiées. "
            "Montants sous 0,2 % du chiffre d'affaires non dessinés.")
    if all(node["growth"] is None for node in nodes):
        note += " Variations absentes : Yahoo ne donne pas la même période un an avant."
    note += {"published": " Répartition du chiffre d'affaires : publication de la société.",
             "refused": " Répartition par activité non montrée : sa somme ne correspond pas au chiffre d'affaires de la période.",
             None: ""}[flow["segments"]]
    if any(c["id"] == "trailing_revenue" and c["status"] != "ok" for c in report["checks"]):
        note += " Chiffre d'affaires de Yahoo à lire avec prudence (voir les contrôles)."
    return [("charts", [{"kind": "flow", "title": "Le compte de résultat en flux : " + t.period(flow),
                         "unit": "Yahoo, " + cur + " ; % après le montant : part du poste « " + total["label"] + " »", "nodes": nodes, "links": flow["links"]}]), ("note", note)]


def accounts(report):
    f, cur = report["fundamentals"], report["identity"].get("financialCurrency") or report["price"]["currency"]
    rows, bank = f["annual"], _bank(report)

    def amount(x):
        return t.billions(x, cur)

    def two(x):
        return t.times(x, 2)
    lines = [("Chiffre d'affaires", "revenue", amount), ("Croissance", "revenue_growth", _growth)]
    if not bank:
        lines += [("Marge brute", "gross_margin", t.pct), ("Marge opérationnelle", "operating_margin", t.pct)]
    lines += [("Résultat net", "net_income", amount), ("Marge nette", "net_margin", t.pct), ("ROE", "roe", t.pct)]
    if bank:
        lines += [("Rentabilité des actifs", "roa", lambda x: t.pct(x, 2)),
                  ("Fonds propres / bilan", "equity_to_assets", t.pct)]
    else:
        lines += [("ROIC", "roic", t.pct), ("Flux disponible", "fcf", amount),
                  ("Flux après rémunération en actions", "fcf_after_sbc", amount),
                  ("Flux disponible / résultat net", "fcf_to_income", two), ("Dette nette", "net_debt", amount),
                  ("Dette nette / EBITDA", "net_debt_to_ebitda", t.times),
                  ("Couverture des intérêts", "coverage", lambda x: t.times(x, 0))]
    lines.append(("Actions (M)", "shares", lambda x: t.num(x / 1e6, 0) if x else t.DASH))
    ttm = f["ttm"]
    blocks = _flow(report) + [_periods("Exercice clos en", rows, lines, 30),
              ("p", "Douze mois au " + t.day(ttm["end"]) + " (" + ttm["note"] + ") : " + (
                  "" if bank else "chiffre d'affaires " + amount(ttm.get("revenue")) + ", ") + "résultat net "
               + amount(ttm.get("net_income")) + "."),
              ("charts", _account_charts(report, rows, cur, bank))]
    quarters = f["quarterly"][-5:]
    if quarters:
        coherent = all(c["status"] == "ok" for c in report["checks"] if c["id"] == "trailing_revenue")
        lines = [("Chiffre d'affaires", "revenue", amount), ("Sur un an", "revenue_growth", _growth)] \
            if coherent or not bank else []
        lines += [("Marge brute", "gross_margin", t.pct), ("Marge opérationnelle", "operating_margin", t.pct),
                  ("Résultat net", "net_income", amount), ("Flux disponible", "fcf", amount),
                  ("Flux d'exploitation / résultat net", "ocf_to_income", two)]
        known = [line for line in lines if any(q[line[1]] is not None for q in quarters)]
        blocks += [("h", "Derniers trimestres"), _periods("Trimestre clos en", quarters, known, 24)]
        if bank and not coherent:
            blocks.append(("note", "Chiffre d'affaires trimestriel écarté : celui des tableaux de Yahoo contredit sa "
                           "fiche (voir les contrôles)."))
    derived = f["derived_quarter"]
    if derived:
        blocks.append(("note", "Trimestre clos en " + t.month(derived["end"]) + ", absent des tableaux de Yahoo, déduit "
                       "(douze mois moins trois trimestres) : chiffre d'affaires " + amount(derived["revenue"])
                       + ", résultat net " + amount(derived.get("net_income")) + "."))
    return blocks + [("note", "Yahoo : quatre exercices, retraités, sans les chiffres tels que publiés à l'origine. "
                      "Montants en " + cur + ".")]


def _account_charts(report, rows, cur, bank):
    own, (unit, scale) = report["valuation"]["intrinsic"], t.unit_of([r["revenue"] for r in rows])
    unit += t.symbol(cur)
    covered = [y for y in own["scenarios"]["base"]["years"] if y["source"] == "consensus"] \
        if own["method"] == va.DCF else []

    def groups(keys, factor):
        return [(t.month(r["end"]), [None if r[k] is None else r[k] * factor for k in keys]) for r in rows]
    first = {"kind": "columns", "title": "Chiffre d'affaires" + (" ; clair : consensus" if covered else ""), "unit": unit,
             "groups": groups(("revenue",), scale) + [(t.month(y["end"]), [y["revenue"] * scale]) for y in covered],
             "faded": len(covered)}
    if bank:
        return [first, {"kind": "columns", "title": "Rentabilité des fonds propres", "unit": "%",
                        "groups": groups(("roe",), 100)}]
    return [first, {"kind": "columns", "title": "Résultat net et flux disponible", "unit": unit,
                    "names": ("Résultat net", "Flux disponible"), "groups": groups(("net_income", "fcf"), scale)}]


# --- quality of earnings ---------------------------------------------------------------------------------------------

def _days(x):
    return t.num(x, 0) + " jours" if x is not None else t.DASH


def _gap_times(x):
    return t.num(x, 2, True) + " x"


_LEVEL = {"conversion": lambda x: t.times(x, 2), "leverage": lambda x: t.times(x, 2), "receivables": _days,
          "inventory": _days, "dilution": lambda x: t.num(x / 1e6, 0) + " M"}
_GAP = {"margin": t.points, "roe": t.points, "conversion": _gap_times, "leverage": _gap_times}


def quality(report):
    rows = []
    for s in report["signs"]:
        show, gap = _LEVEL.get(s["id"], t.pct), _GAP.get(s["id"], _growth)
        rows.append([s["label"], s["rule"]] + [t.DASH if s[key] is None else show(s[key]) for key in ("now", "before")]
                    + [t.DASH if s["value"] is None else gap(s["value"]), s["state"]])
    found = [s["label"].lower() for s in report["signs"] if s["state"] == "oui"]
    text = t.plural(len(found), "signe") + " de dégradation : " + ", ".join(found) + "." if found else \
        "Aucun signe de dégradation parmi ceux qui sont vérifiables."
    blocks = [("p", text), ("table", ["Signe", "Mesure", "Dernier", "Avant", "Écart", "Présent"], rows,
                            [44, 66, 20, 20, 18, 14])]
    annual = report["fundamentals"]["annual"]
    if annual and not _bank(report):
        last = annual[-1]
        blocks.append(("table", ["Dernier exercice", "Valeur", "Lecture"], [
            ["Bénéfice non encaissé / actif moyen", t.pct(last["accruals"]), "plus il est haut, moins le résultat est en caisse"],
            ["Délai clients", _days(last["dso"]), "créances / chiffre d'affaires"],
            ["Délai des stocks", _days(last["dio"]), "stocks / coût des ventes"],
            ["Rémunération en actions / chiffre d'affaires", t.pct(last["sbc_share"]), "comptée comme une charge dans les flux"],
            ["Rachats et dividendes / flux disponible", _whole(last["cash_returned_to_fcf"]), "part rendue aux actionnaires"],
            ["Impôt effectif", t.pct(last["tax_rate"]), "ramené au taux normatif à l'horizon"]], [66, 30, 86]))
    return blocks


# --- value -------------------------------------------------------------------------------------------------------------

def value(report):
    v, cur, blocks = report["valuation"], report["price"]["currency"], []
    if v["fair"]:
        blocks += _fair_blocks(v, cur) + [("charts", [_field(report)])]
    own, rel = v["intrinsic"], v["relative"]
    how = va.METHODS[own["method"]] + (" ; les flux de trésorerie ne sont pas appliqués (" + own["instead_of"] + ")"
                                       if own.get("instead_of") else "") if own["method"] else "non appliquée, " + str(own["reason"])
    blocks.append(("p", "Méthode intrinsèque : " + how + ". Méthode relative : " + (
        "multiples comparés" if "scenarios" in rel else "non appliquée, " + str(rel["reason"])) + "."))
    needs = own.get("price_needs")
    if needs and needs["margin"] is not None:
        blocks.append(("p", "Ce que le cours exige : une marge opérationnelle de " + t.pct(needs["margin"]) + " dans dix ans sur "
                       "la trajectoire de chiffre d'affaires du consensus, contre " + t.pct(needs["margin_now"])
                       + " aujourd'hui et " + t.pct(needs["peers_margin"]) + " chez les pairs."))
    if v["capital"]:
        blocks += [("h", "Coût du capital"), ("table", ["Élément", "Valeur", "Origine"],
                                              _capital_rows(report, v["capital"]), [58, 26, 98])]
    return blocks


def _fair_blocks(v, cur):
    s, fair, labels = v["scenarios"], v["fair"], {"intrinsic": "Valeur intrinsèque", "relative": "Valeur relative"}
    rows = [[label] + [t.rounded(x[key], cur) for x in s.values()] + [t.rounded(v["centres"][key], cur)]
            for key, label in labels.items() if s["base"][key] is not None]
    rows.append(["Moyenne retenue"] + [t.rounded(x["value"], cur) for x in s.values()] + [t.rounded(fair["central"], cur)])
    weight, factor = s["base"]["intrinsic_weight"], s["base"]["factor"]
    text = "Fourchette de juste valeur " + t.span(fair["low"], fair["high"], cur) + " : milieux entre Bear et Base, et entre " \
        "Base et Bull. Poids : intrinsèque " + _whole(weight) + ", relative " + _whole(1 - weight) + "."
    if factor is not None and abs(factor - 1) > 1e-9:
        raw = sum(x["probability"] * x["intrinsic_raw"] for x in s.values())
        text += " Valeur intrinsèque brute " + t.rounded(raw, cur) + ", ramenée à la borne de plausibilité (entre la moitié " \
            "et le double du cours)."
    head = ["Par action"] + [SCENARIO[n] + " (" + _whole(x["probability"]) + ")" for n, x in s.items()] + ["Pondéré"]
    return [("table", head, rows, [52, 32, 32, 32, 34]), ("p", text)]


def _capital_rows(report, c):
    b, rate = c["beta"], report["rate"]
    rows = [["Taux sans risque " + rate["instrument"], t.pct(c["rf"], 2), rate["source"] + ", " + t.day(rate["date"])],
            ["Rendement attendu du marché", t.pct(c["market_return"]), "hypothèse de la méthode, long terme"],
            ["Prime de risque actions", t.pct(c["erp"], 2), "rendement attendu du marché − taux sans risque, plancher compris"],
            ["Bêta brut / de Blume / du secteur", " / ".join(t.num(b[k], 2) for k in ("raw", "blume", "sector")),
             "hebdomadaire, " + str(b["weeks"]) + " semaines, contre " + report["benchmark"]["label"]],
            ["Bêta retenu", t.num(b["used"], 2), b["note"] or "moyenne du bêta de Blume et du bêta du secteur"],
            ["Coût des fonds propres (rendement exigé)", t.pct(c["ke"]), "taux sans risque + bêta × prime"]]
    if not _bank(report):
        rows += [["Coût de la dette avant impôt", t.pct(c["kd"]), c["kd_label"]],
                 ["Poids de la dette / impôt", _whole(c["debt_weight"]) + " / " + _whole(c["tax"]),
                  "dette / (dette + capitalisation) ; médiane de trois ans"],
                 ["Coût moyen pondéré du capital (CMPC)", t.pct(c["wacc"]), "actualise les flux"]]
    return rows


def _field(report):
    v, price, rows = report["valuation"], report["price"], []
    for key, name in (("intrinsic", "Valeur intrinsèque"), ("relative", "Valeur relative")):
        s = [v["scenarios"][n][key] for n in SCENARIO]
        if None not in s:
            rows.append((name + " (Bear, Base, Bull)", min(s), s[1], max(s), 1 if key == "relative" else 0))
    rows += [("Fourchette de juste valeur", v["fair"]["low"], v["fair"]["central"], v["fair"]["high"], "navy"),
             ("Cours, 52 semaines", report["technical"]["low_52w"], None, report["technical"]["high_52w"], "grey")]
    targets = report["consensus"]["targets"]
    if targets["low"] and targets["high"]:
        rows.append(("Objectifs des analystes (information)", targets["low"], targets["mean"], targets["high"], "grey"))
    return {"kind": "ranges", "title": "Cours et valeurs par méthode", "unit": t.symbol(price["currency"]) + " par action",
            "rows": rows, "price": price["value"], "price_label": "cours " + t.money(price["value"], price["currency"])}


# --- scenarios ------------------------------------------------------------------------------------------------------

def scenarios(report):
    own, cur = report["valuation"]["intrinsic"], report["price"]["currency"]
    if own["method"] is None:
        return [("p", "Pas de trajectoire : " + str(own["reason"]) + ".")]
    return _dcf_blocks(report, own, cur) if own["method"] == va.DCF else _residual_blocks(report, own, cur)


def _grid(own, cur, first, second, show):
    s = own["sensitivity"]
    return [("h", "Sensibilité du scénario Base"),
            ("table", [first + " \\ " + second] + [show(g) for g in s["growths"]],
             [[t.pct(w)] + [t.rounded(x, cur) for x in row] for w, row in zip(s["waccs"], s["values"])], [42] + [28] * 5)]


def _dcf_blocks(report, own, cur):
    money, s = report["identity"].get("financialCurrency") or cur, own["scenarios"]
    inputs, im, m, capital = own["inputs"], own["implied"], own["inputs"]["margin"], report["valuation"]["capital"]
    rows = []
    for name, x in s.items():
        years = [x["years"][i] for i in SHOWN_YEARS]
        rows += [[SCENARIO[name] + " : croissance"] + [_growth(y["growth"]) for y in years],
                 [SCENARIO[name] + " : marge opérationnelle"] + [t.pct(y["margin"]) for y in years],
                 [SCENARIO[name] + " : flux disponible"] + [t.billions(y["fcff"], money) for y in years]]
    head = ["Exercice clos en"] + [t.month(s["base"]["years"][i]["end"]) for i in SHOWN_YEARS]
    table = [[SCENARIO[n], t.rounded(x["per_share"], cur), _whole(x["value"]["terminal_share"]), t.pct(x["terminal_growth"]),
              t.pct(x["margin_target"]), _whole(x["terminal_conversion"]), t.pct(x["implied_return"])] for n, x in s.items()]
    unit, scale = t.unit_of([y["revenue"] for x in s.values() for y in x["years"]])
    base = [[inputs["base_end"], inputs["base_revenue"] * scale]]
    chart = {"kind": "lines", "title": "Chiffre d'affaires par scénario", "unit": unit + t.symbol(money), "series": [
        (SCENARIO[n], base + [[y["end"], y["revenue"] * scale] for y in x["years"]]) for n, x in s.items()]}
    text = "Au cours actuel : rendement implicite du scénario Base " + t.pct(im["return"]) + " (CMPC " + t.pct(capital["wacc"]) + ")"
    if im["growth"] is not None:
        after = " après " + t.month(im["covered_until"]) if im["covered_until"] else ""
        text += " ; croissance implicite " + t.pct(im["growth"]) + " par an" + after + ", contre " + t.pct(im["base_growth"]) \
            + " dans Base"
    if im["margin"] is not None:
        text += " ; marge de long terme implicite " + t.pct(im["margin"]) + ", contre " + t.pct(im["base_margin"])
    rules = "Règles : croissance du consensus" + ("" if inputs["has_consensus"] else " (absent : rythme passé réduit)") \
        + ", puis retour vers le long terme ; marge de long terme : " + m["label"] + ", ± " + t.points(m["sigma"]).lstrip("+") \
        + " ; choc Bear : " + t.points(-inputs["growth_sigma"]) + " de croissance la première année non couverte ; conversion " \
        "du bénéfice en flux : " + _whole(inputs["conversion"]) + " (médiane de " + str(inputs["conversion_years"]) + " exercices)."
    return [("table", head, rows, [62] + [24] * 5),
            ("table", ["Scénario", "Valeur", "Part après l'horizon", "Croissance à long terme", "Marge de long terme",
                       "Conversion finale", "Rendement au cours"], table, [20, 22, 28, 32, 28, 26, 26]),
            ("charts", [chart]), *_grid(own, cur, "CMPC", "croissance à long terme", t.pct),
            ("h", "Ce que le cours suppose"), ("p", text + "."), ("note", rules)]


def _residual_blocks(report, own, cur):
    s, inputs, im, ke = own["scenarios"], own["inputs"], own["implied"], report["valuation"]["capital"]["ke"]
    paths = {n: x["value"]["rows"] for n, x in s.items()}
    rows = [[SCENARIO[n] + " : ROE"] + [t.pct(path[i]["roe"]) for i in SHOWN_YEARS] for n, path in paths.items()]
    rows.append(["Base : fonds propres par action"] + [t.rounded(paths["base"][i]["book"], cur) for i in SHOWN_YEARS])
    table = [[SCENARIO[n], t.rounded(x["per_share"], cur), t.rounded(x["value"]["book"], cur),
              t.rounded(x["value"]["residuals"] + x["value"]["terminal"], cur), _whole(x["persistence"])] for n, x in s.items()]
    chart = {"kind": "lines", "title": "ROE par scénario ; ligne : coût des fonds propres (Ke)", "unit": "%", "series": [
        (SCENARIO[n], [[y["end"], 100 * y["roe"]] for y in path]) for n, path in paths.items()],
        "lines": [(100 * ke, "Ke " + t.num(100 * ke), "grey")]}
    return [("table", ["Exercice clos en"] + [t.month(paths["base"][i]["end"]) for i in SHOWN_YEARS], rows, [62] + [24] * 5),
            ("table", ["Scénario", "Valeur", "Fonds propres", "Profits excédentaires", "Part gardée par an"], table,
             [30, 36, 36, 42, 38]),
            ("charts", [chart]), *_grid(own, cur, "Coût des fonds propres", "part de l'excès gardée", _whole),
            ("h", "Ce que le cours suppose"),
            ("p", "Cours / valeur comptable " + t.times(im["price_book"], 2) + " ; ROE durable supposé par le cours "
             + t.pct(im["roe"]) + " (croissance " + t.pct(im["growth_used"]) + "), contre " + t.pct(im["roe_start"])
             + " aujourd'hui et " + t.pct(im["roe_history"]) + " en médiane passée."),
            ("note", "Règles : bénéfice du consensus, puis retour de l'écart (ROE − coût des fonds propres) ; "
             + inputs["payout_label"] + " " + _whole(inputs["payout"]) + " ; " + inputs["book_label"] + " "
             + t.money(inputs["book"], cur) + ".")]


# --- multiples ----------------------------------------------------------------------------------------------------------

def multiples(report):
    rel, cur = report["valuation"]["relative"], report["price"]["currency"]
    columns = [("Capit.", "market_value", lambda x: t.billions(x, None, 0)), ("PER prév.", "pe_forward", t.times),
               ("PER 12 mois", "pe_trailing", t.times)]
    columns += [("Cours / valeur comptable", "price_book", lambda x: t.times(x, 2))] if _bank(report) else [
        ("VE/EBITDA", "ev_ebitda", t.times), ("VE/CA", "ev_sales", t.times), ("Marge op.", "operating_margin", _whole)]
    columns += [("ROE", "roe", _whole), ("Croiss. CA", "revenue_growth", lambda x: t.pct(x, 0, True))]
    rows = [[r["name"] + (" (titre)" if r["own"] else "")] + [show(r[key]) for _, key, show in columns]
            for r in report["peers"]["rows"]]
    blocks = [("table", ["Société"] + [c[0] for c in columns], rows, [48] + [134 / len(columns)] * len(columns)),
              ("note", "Pairs : " + report["peers"]["origin"] + ". Capitalisations dans la devise de chaque cotation ; marges et "
               "croissances de la fiche Yahoo.")]
    if rel.get("parts"):
        rows = [[p["label"], t.times(p["own"]), t.times(p["reference"]), t.num(p["ratio"], 2) + (
            " (borné à " + t.num(p["bounded"], 2) + ")" if abs(p["ratio"] - p["bounded"]) > 1e-9 else "")] for p in rel["parts"]]
        blocks += [("table", ["Multiple retenu", "Titre", "Référence", "Valeur au multiple de référence / cours"], rows,
                    [84, 24, 24, 50]),
                   ("p", "Moyenne géométrique des rapports : " + t.num(rel["gap"], 2) + " ; " + _whole(rel["weight"])
                    + " de l'écart est tenu pour une anomalie, le reste pour une différence de croissance, de risque ou de "
                    "qualité. Valeur relative centrale " + t.rounded(rel["base"], cur) + ".")]
    h = rel.get("history")
    if h:
        chart = {"kind": "lines", "title": "PER sur douze mois du titre ; bande : quartiles depuis le " + t.day(h["start"]),
                 "unit": "x", "decimals": 1, "series": [("PER", report["charts"]["pe"])], "band": (h["p25"], h["p75"]),
                 "lines": [(h["median"], "médiane " + t.num(h["median"]), "grey")]}
        blocks += [("charts", [chart]),
                   ("note", "PER sur " + h["label"] + " : " + t.times(h["current"]) + ", plus bas " + _whole(h["percentile"])
                    + " du temps depuis le " + t.day(h["start"]) + ". " + h["timing"])]
    return blocks


# --- market ----------------------------------------------------------------------------------------------------------------

def technicals(report):
    x, cur, prices = report["technical"], report["price"]["currency"], report["charts"]["price"][-380:]

    def line(i):
        return [[p[0], p[i]] for p in prices if p[i] is not None]

    def pair(show, *keys):
        return " / ".join(show(x[key]) for key in keys)

    def signed(value):
        return t.pct(value, 0, True)

    def gap(value):
        return t.points(value, 0)
    chart = {"kind": "lines", "title": "Cours, moyennes 50 et 200 séances", "unit": t.symbol(cur),
             "series": [("Cours", line(1)), ("Moyenne 50", line(2)), ("Moyenne 200", line(3))]}
    rows = [[r["label"], t.money(r["fast"], cur), t.money(r["slow"], cur),
             t.DASH if r["score"] is None else str(r["score"]) + " / 4", r["trend"] or "historique court"] for r in x["trends"]]
    cross = x["cross"]
    crossed = ("haussier" if cross["up"] else "baissier") + " le " + t.day(cross["date"]) if cross else t.DASH
    facts = [["RSI 14", t.num(x["rsi"], 0), "Variation 1 / 3 / 6 / 12 mois",
              pair(signed, "change_1m", "change_3m", "change_6m", "change_1y")],
             ["MACD − signal", t.num(x["macd"], 2, True), "Momentum 12 mois sans le dernier", signed(x["momentum_12_1"])],
             ["Écart à la moyenne 200", signed(x["gap_200"]), "Contre l'indice, 3 mois / 1 an",
              pair(gap, "vs_market_3m", "vs_market_1y")],
             ["Depuis le plus haut de 52 semaines", signed(x["from_high"]), "Contre le secteur, 3 mois / 1 an",
              pair(gap, "vs_sector_3m", "vs_sector_1y")],
             ["Volatilité 20 / 60 séances", pair(_whole, "vol20", "vol60"), "Amplitude moyenne (ATR 14)", t.pct(x["atr_share"])],
             ["Flux de volume (CMF 20)", t.num(x["money_flow"], 2, True), "Dernier croisement 50 / 200", crossed]]
    near = sorted(x["levels"], key=lambda level: abs(level["distance"]))[:3]
    text = "Niveaux les plus proches : " + ", ".join(
        t.money(level["level"], cur) + " (" + signed(level["distance"]) + ", " + t.plural(level["touches"], "contact") + ")"
        for level in near) + "."
    return [("charts", [chart]), ("table", ["Unité de temps", "Moyenne courte", "Moyenne longue", "Score", "Tendance"], rows,
                                  [62, 32, 32, 22, 34]),
            ("table", ["Mesure", "Valeur", "Mesure", "Valeur"], facts, [52, 34, 52, 44]), ("p", text),
            ("note", "Descriptif : cours passés seulement, aucune prévision. La tendance et le momentum entrent dans un score et "
             "dans la confirmation d'une vente, jamais dans la juste valeur.")]


def risk(report):
    r, rows, market = report["risk"], [], report["benchmark"]["label"]
    names = [("Titre", r), (market, r.get("benchmark") or {}),
             ("Fonds sectoriel " + ((report["sector_etf"] or {}).get("ticker") or ""), r.get("sector") or {})]
    for name, found in names:
        for y, p in (found.get("performance") or {}).items():
            rows.append([name + ", " + str(y) + (" an" if int(y) == 1 else " ans"), _growth(p["cagr"]), _whole(p["volatility"]),
                         t.num(p["sharpe"], 2), t.num(p["sortino"], 2), _whole(p["max_drawdown"])])
    blocks = [("table", ["Dividendes réinvestis", "Par an", "Volatilité", "Sharpe", "Sortino", "Baisse maximale"], rows,
               [62, 24, 24, 22, 22, 28]),
              ("charts", [{"kind": "lines", "title": "Baisse depuis le plus haut", "unit": "%", "area": True,
                           "series": [("Titre", [[d, 100 * v] for d, v in report["charts"]["drawdown"]])]}])]
    if r["var"]:
        blocks.append(("p", "Perte d'une séance sur vingt (cinq ans) : au moins " + t.pct(r["var"]["historical"]) + ", "
                       + t.pct(r["var"]["expected_shortfall"]) + " en moyenne dans ces séances ; une sur cent : "
                       + t.pct(r["var99"]["historical"]) + " (loi normale : " + t.pct(r["var99"]["normal"])
                       + "). Corrélation hebdomadaire sur trois ans avec " + market + " : "
                       + t.num((r.get("benchmark") or {}).get("correlation"), 2) + "."))
    if r["episodes"]:
        blocks += [("h", "Baisses de plus de 25 %"), ("table", ["Plus haut", "Plus bas", "Retour au plus haut", "Baisse"], [
            [t.day(e["peak"]), t.day(e["trough"]), t.day(e["recovery"]) if e["recovery"] else "en cours", _whole(e["fall"])]
            for e in r["episodes"][-5:]], [42, 42, 50, 34])]
    return blocks


def catalysts(report):
    e, c, cur = report["events"], report["consensus"], report["price"]["currency"]
    text = "Prochain catalyseur connu : résultats le " + t.day(e["next"]["date"]) + (
        " (date confirmée par Yahoo)." if e["next"]["confirmed"] else " (date estimée).") if e["next"] else \
        "Prochain catalyseur : date des prochains résultats non communiquée par Yahoo."
    blocks = [("p", text)] + prose(report, "catalysts") + prose(report, "risks") + prose(report, "mind")
    names = {"0y": "Exercice en cours", "+1y": "Exercice suivant"}
    rows = [[names[p], t.money(x["avg"], cur), t.money(x.get("low"), cur), t.money(x.get("high"), cur), t.pct(x["growth"], 0, True),
             str(int(x["analysts"])) if x.get("analysts") else t.DASH, _growth(c["revisions"].get(p))] for p, x in c["eps"].items()]
    if rows:
        blocks += [("h", "Consensus de bénéfice par action"),
                   ("table", ["", "Moyenne", "Bas", "Haut", "Croissance", "Analystes", "Révision 90 jours"], rows,
                    [40, 26, 24, 24, 24, 20, 28])]
    s = e["summary"]
    if s:
        blocks += [("charts", [{"kind": "columns", "title": "Variation du lendemain des résultats", "unit": "%", "signed": True,
                                "groups": [(t.month(x["date"]), [100 * x["reaction"]]) for x in e["reactions"][-12:]]}]),
                   ("p", t.plural(s["count"], "publication") + " : variation absolue moyenne du lendemain " + t.pct(s["absolute"])
                    + ", positive " + _whole(s["positive"]) + " du temps ; consensus battu " + _whole(s["beats"])
                    + " du temps ; dérive moyenne des quatre séances suivantes " + _growth(s["drift"]) + ".")]
    else:
        blocks.append(("note", "Trop peu de publications datées chez Yahoo : réactions aux résultats non mesurées."))
    reco = c["recommendations"]
    if reco:
        blocks.append(("note", "Opinions des analystes (information, jamais dans la note) : "
                       + t.num(reco["strongBuy"] + reco["buy"], 0) + " à l'achat, " + t.num(reco["hold"], 0) + " neutres, "
                       + t.num(reco["sell"] + reco["strongSell"], 0) + " à la vente."))
    return blocks


def rules(report):
    rows = []
    for x in report["backtest"]:
        for rule, m in x["rules"].items():
            rows.append([x["label"] if rule == "hold" else "", RULES[rule], _growth(m["cagr"]), _whole(m["volatility"]),
                         t.num(m["sharpe"], 2), _whole(m["max_drawdown"]), _whole(m["exposure"])])
    if not rows:
        return [("p", "Historique trop court pour tester une règle.")]
    return [("p", "Deux règles fixes contre la détention, sur le titre puis sur son fonds sectoriel, l'indice et les pairs : ce "
             "qui ne tient pas hors du titre n'est pas robuste. Signal à la clôture, exécution à l'ouverture suivante, 10 points "
             "de base par côté, liquidités non rémunérées, aucun paramètre optimisé. Aucune règle n'entre dans la note."),
            ("table", ["Série", "Règle", "Par an", "Volatilité", "Sharpe", "Baisse max.", "Exposition"], rows,
             [44, 46, 20, 20, 18, 20, 20])]


# --- scores and method -----------------------------------------------------------------------------------------------------

def score_table(report):
    rows = []
    for s in report["scores"].values():
        rows.append(["**" + s["label"] + "**", "", "", "", "**" + t.num(s["score"]) + "**", ""])
        rows += [[c["label"], c["formula"], t.shown(c["value"], c["unit"]),
                  t.shown(c["zero"], c["unit"]) + " → " + t.shown(c["ten"], c["unit"]), t.num(c["score"]), t.num(c["weight"])]
                 for c in s["criteria"]]
    return [("table", ["Critère", "Formule", "Valeur", "De 0 à 10", "Note", "Poids"], rows, [50, 62, 22, 36, 11, 11]),
            ("note", "Note linéaire entre la valeur qui vaut 0 et celle qui vaut 10, bornée ; score = moyenne pondérée des "
             "critères connus.")]


LIMITS = [
    "Yahoo (yfinance) : quatre exercices, comptes retraités, pas d'historique tel que publié ; consensus sans date ni liste de "
    "contributeurs ; définitions parfois propres à Yahoo.",
    "La valeur intrinsèque dépend d'abord du coût du capital, de la croissance à long terme et de la marge de long terme (voir "
    "les sensibilités) ; leurs règles sont des hypothèses.",
    "La valeur relative part du cours : elle corrige l'écart aux pairs et à l'histoire, elle ne dit rien du niveau général du "
    "marché.",
    "Les minoritaires sont estimés par leur part du résultat ; les participations, engagements de retraite et activités de "
    "financement ne sont pas séparés.",
    "Une rupture de périmètre, un changement de réglementation ou un événement récent peut échapper aux données : les textes "
    "sourcés, quand ils existent, les signalent sans changer la note."]


def method(report):
    d = report.get("disclosures") or {"rows": [], "history": []}              # absent from the dossier of the session
    checks, missing = [[c["text"], CHECK_WORD[c["status"]]] for c in report["checks"]], report["missing"]
    blocks = [("h", "Contrôles des données"), ("table", ["Contrôle", "État"], checks, [152, 30])]
    if missing:
        shown = " ; ".join(m["id"].replace("/", " ") + " (" + m["reason"] + ")" for m in missing[:8])
        blocks.append(("note", "Non obtenu : " + shown + (
            " et " + str(len(missing) - 8) + " autres" if len(missing) > 8 else "") + "."))
    blocks += [("h", "Limites"), ("bullets", LIMITS), ("h", "Déclarations"), ("table", ["Élément", "Contenu"], d["rows"], [44, 138])]
    if d["history"]:
        blocks += [("h", "Notes des douze derniers mois"),
                   ("table", ["Date", "Note", "Cours", "Fourchette", "Confiance"],
                    [[t.day(e["price_date"]), e["rating"], t.money(e["price"], e["currency"]),
                      t.span(e["fair_low"], e["fair_high"], e["currency"]), e["confidence"]] for e in d["history"]],
                    [32, 24, 36, 54, 36])]
    used = (report.get("prose") or {}).get("sources") or []
    if used:
        blocks += [("h", "Sources des textes"),
                   ("bullets", [s["title"] + ", " + t.day(s["published_at"]) + ", " + s["url"] for s in used])]
    publishers = {}
    for x in report["documents"]:
        publishers.setdefault(x["publisher"], []).append(x)
    rows = [[name, str(len(found)), t.moment(max(x["retrieved_at"] for x in found if x.get("retrieved_at"))),
             ", ".join(sorted({x["title"].split(", ")[-1] for x in found}))] for name, found in publishers.items()]
    return blocks + [("h", "Sources"), ("table", ["Source", "Documents", "Dernière lecture (Paris)", "Contenu"], rows, [38, 20, 40, 84]),
                     ("note", "Chaque document est archivé sous son empreinte SHA-256 ; la liste complète, les entrées et les "
                      "formules sont dans le JSON. Données Yahoo : usage personnel, non redistribuées.")]
