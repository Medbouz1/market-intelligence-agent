"""PDF blocks of schema 0.4 and 0.5: degraded banner, official headlines, category badges, production, failure.

Mixin of ``pdf._Builder``, which gives the text helpers (``esc``, ``font``, ``P``, ``grid``, ``stripe_box``…),
``self.v`` (display model), ``self.f`` (fonts) and ``self.width`` (content width).
"""
from __future__ import annotations

from reportlab.lib.units import mm
from reportlab.platypus import Spacer

from .fmt import NB
from .pdf_widgets import ACCENT, AMB, AMB_BG, AMB_T, DOWN, INK2, MUTED, TEAL
from .view_production import CATEGORY_NOTE, CHIP_LABELS, FINAL_CATEGORY_NOTE, HEADLINES_NOTE

BADGE_TONES = {"established": TEAL, "statement": ACCENT, "expectation": AMB_T, "reading": ACCENT,
               "data": MUTED}                           # the word always comes with it
HEADLINE_HEAD = ("Publié (Paris)", "Organisme", "Communiqué", "Source")
HEADLINE_WIDTHS = (27, 41, 98, 16)


class ProductionBlocks:
    width = None                # content width, set by the builder

    # ---------------------------------------------------------------- degraded editions
    def degraded(self):
        d = self.v["degraded"]
        title = self.font(self.esc(d["title"]), AMB_T, self.f.bold)
        body = ([self.P(title + self.esc(" · " + d["line"]), "cell")] if self.dense
                else [self.P(title, "boxt"), self.P(self.esc(d["line"]), "cell")])
        return [self.stripe_box(body, AMB, AMB_BG, self.width, pad=4 if self.dense else 5),
                Spacer(1, 4 if self.dense else 5)]

    # ---------------------------------------------------------------- categories
    def badge(self, category):
        """« ● Établi » in its colour; nothing without a category."""
        if category not in CHIP_LABELS:
            return ""
        word = self.esc("●" + NB + CHIP_LABELS[category])
        return self.font(word, BADGE_TONES[category], self.f.semibold, 7) + "  "

    def legend(self, block):
        """Meaning of the badges, once, in the first block that shows one."""
        note = FINAL_CATEGORY_NOTE if self.v["layout"] == "final" else CATEGORY_NOTE
        return [self.P(self.esc(note), "smalli")] if self.v["category_legend"] == block else []

    # ---------------------------------------------------------------- headlines
    def headlines(self):
        data = [self.head_row(HEADLINE_HEAD)]
        for h in self.v["headlines"]:
            lang = NB + self.font(self.esc("(" + h["lang"] + ")"), MUTED, size=6.8) if h["lang"] else ""
            number = self.esc("[%d]" % h["number"]) if h["number"] else self.esc("–")
            data.append([self.P(self.font(self.esc(h["when_text"]), INK2), "cell"),
                         self.P("<b>%s</b>" % self.esc(h["publisher"]), "cell"),
                         self.P(self.badge(h["category"]) + self.esc(h["title"]) + lang, "cell"),
                         self.P(self.link(h["url"], number) if h["url"] else number, "cell")])
        more = self.v["headlines_more"]
        tail = [self.P(self.esc("%d autre(s) communiqué(s) dans market_intelligence.json (headlines)." % more),
                       "small")] if more else []
        return (self.h2("Communiqués officiels", table=True)
                + [self.grid(data, [w * mm for w in HEADLINE_WIDTHS], pad=2.6)] + tail
                + [self.P(self.esc(HEADLINES_NOTE), "smalli")] + self.legend("headlines"))

    # ---------------------------------------------------------------- production
    def production(self):
        return self.h2("Production de l'édition") + [self.item(self.esc(line)) for line in self.v["production"]]

    # ---------------------------------------------------------------- failed editions
    def failure(self):
        """Short diagnosis: what failed and why, the other stages, the sources in failure."""
        f, log = self.v["failure"], self.v["collection"]
        out = [self.stripe_box([self.P(self.font(self.esc(f["title"]), DOWN[0], self.f.bold), "boxt"),
                                self.P(self.esc(f["note"]), "cell")], DOWN[0], DOWN[2], self.width, pad=5)]
        out += self.h2("Cause") + [self.item(self.esc(cause), DOWN[0]) for cause in f["causes"]]
        out += [self.item(self.esc(line)) for line in ([f["stages"]] if f["stages"] else []) + f["missing"]]
        return out + (self.collection("Sources en échec") if log else [])

