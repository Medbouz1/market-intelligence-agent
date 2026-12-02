"""Markdown of a report, from the same blocks as the PDF (charts left out: their figures are in the JSON)."""
from __future__ import annotations

from .view import build


def _cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def _table(head, rows):
    lines = ["| " + " | ".join(_cell(x) or " " for x in head) + " |", "|" + "---|" * len(head)]
    return lines + ["| " + " | ".join(_cell(x) or " " for x in row) + " |" for row in rows]


def block(item):
    kind = item[0]
    if kind == "h":
        return ["### " + item[1]]
    if kind == "bullets":
        return ["- " + text for text in item[1]]
    if kind == "table":
        return _table(item[1], item[2])
    if kind == "charts":
        return []
    return ["*" + item[1] + "*" if kind == "note" else item[1]]


def render(report):
    view = build(report)
    first = view["first"]
    out = ["# " + first["title"] + " : " + first["rating"], "", first["subtitle"], "", first["stamp"], "",
           "**" + first["verdict"] + "**", "", "- Cours : " + first["price"], "- Fourchette de juste valeur : " + first["fair"],
           "- Confiance : " + first["confidence"], "- Prochains résultats : " + first["next"]]
    out += [""] + _table(["Règle", "État", "Détail"], [[name + (" (décisive)" if decisive else ""), state, text]
                                                       for name, state, text, decisive in first["lines"]])
    out += [""] + ["- " + text for text in first["levels"]]
    for item in first["thesis"]:
        out += [""] + block(item)
    out += [""] + _table(["Chiffre clé", "Valeur"], first["key"])
    for title, blocks in view["sections"]:
        out += ["", "## " + title]
        for item in blocks:
            lines = block(item)
            out += ([""] + lines) if lines else []
    return "\n".join(out) + "\n"
