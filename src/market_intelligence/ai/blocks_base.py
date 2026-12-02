"""What the block builders share: the edition they read, the draft they fill, and the checks of a cited text."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..engine import parse_time
from ..fmt import edition_day
from ..provenance import organisation
from .grounding import quoted, squash
from .prose import author_problems, check_text, strongest
from .router import GROUNDING, INVALID


@dataclass
class Context:
    """What the builders read: dossier, sources and settings of the edition."""
    dossier: object
    snapshot: dict
    cfg: dict
    sources: dict = field(default_factory=dict)
    codes: tuple = ()
    signs: tuple = ()

    @property
    def cutoff(self):
        return parse_time(self.snapshot["edition"]["asof"])

    @property
    def day(self):
        return edition_day(self.snapshot["edition"]["asof"])


def internal_codes(sources):
    """Source ids, and their stems when they are unmistakable codes (« UST-YIELD »)."""
    codes = set()
    for sid in sources:
        stem, _sep, tail = sid.rpartition("-")
        codes.add(sid)
        if "-" in stem and len(tail) == 8:
            codes.add(stem)
    return tuple(sorted(codes))


def make_context(snapshot, dossier, cfg):
    sources = {item["id"]: item for item in snapshot.get("sources") or []}
    return Context(dossier, snapshot, cfg, sources, internal_codes(sources), tuple(dossier.signs()))


@dataclass
class Draft:
    """Result of the building of a set of raw blocks."""
    accepted: dict = field(default_factory=dict)
    refused: dict = field(default_factory=dict)            # {block: reason}
    waiting: set = field(default_factory=set)              # refused only because another block is missing
    rejections: list = field(default_factory=list)         # {"block", "element", "reason", "detail"}
    notes: list = field(default_factory=list)              # same shape: dropped without harming the element
    figures: dict = field(default_factory=dict)            # {(value, unit): element that quotes it}
    facts: set = field(default_factory=set)                # facts already presented

    def reject(self, block, element, problems):
        """Record a refused element with all its problems."""
        self.rejections.append({"block": block, "element": element, "reason": strongest(problems),
                                "detail": " ; ".join(dict.fromkeys(text for _reason, text in problems))})

    def note(self, block, element, reason, detail):
        """Record something dropped that does not harm its element (probabilities without a base)."""
        self.notes.append({"block": block, "element": element, "reason": reason, "detail": detail})

    def of(self, block):
        return [r for r in self.rejections if r["block"] == block]

    def removed(self, block):
        """[(element, reason)] of the elements taken out of an accepted block."""
        return [(r["element"], r["reason"]) for r in self.of(block)]

    def reason(self, block):
        """Reason of a block lost because its elements were refused."""
        found = [(r["reason"], r["detail"]) for r in self.of(block)]
        return strongest(found) if found else INVALID


# --- checks of a cited text ----------------------------------------------------------------------

def unknown_refs(refs, ctx):
    missing = ctx.dossier.unknown(refs)
    return [(INVALID, "référence inconnue (" + ", ".join(missing) + ")")] if missing else []


def known_texts(refs, ctx):
    """Every text of the cited entries and of their sources: the authors a text may name."""
    out = []
    for ref in refs:
        entry = ctx.dossier.entries[ref]
        out += [str(value) for value in entry.view.values()] + list(entry.extracts) + [entry.attribution]
        out += [organisation(ctx.sources[sid]) + " " + str(ctx.sources[sid].get("origin") or "")
                for sid in entry.source_ids if sid in ctx.sources]
    return out


def text_errors(text, refs, ctx, *, hypothesis=False, levels=False, bold=False, direction=True):
    """Problems of one text that cites ``refs`` (all known). The direction of the markets is checked in what
    reports the day, not in what imagines another one."""
    grounds, signs = ctx.dossier.grounds(refs, levels=levels), ctx.signs if direction and not hypothesis else ()
    problems = check_text(text, grounds, signs=signs, hypothesis=hypothesis, codes=ctx.codes, bold=bold)
    return problems + [(GROUNDING, problem) for problem in author_problems(text, known_texts(refs, ctx))]


def repeated(text, label, draft, ctx):
    """Figures of the text already quoted by another element: one figure, one place."""
    others = [figure for figure in quoted(text, ctx.cfg) if draft.figures.get(figure, label) != label]
    return [(INVALID, "chiffre déjà cité (" + draft.figures[others[0]] + ")")] if others else []


def keep_figures(text, label, draft, ctx):
    for figure in quoted(text, ctx.cfg):
        draft.figures.setdefault(figure, label)


def alternatives_errors(item, ctx):
    """A hypothesis carries at least one alternative; each one is checked like any text."""
    given = [text for text in item["alternatives"] if text.strip()]
    if not given:
        return [(INVALID, "hypothèse sans explication de rechange")]
    return [problem for text in given for problem in text_errors(text, item["refs"], ctx, direction=False)]


def with_alternatives(text, alternatives):
    """Hypothesis printed with its alternative explanations."""
    given = [squash(a).rstrip(" .") for a in alternatives if a.strip()]
    text = squash(text)
    text = text if text.endswith((".", "!", "?", "…")) else text + "."
    if not given:
        return text
    label = " Autre lecture possible : " if len(given) == 1 else " Autres lectures possibles : "
    return text + label + " ; ".join(given) + "."


def cited_facts(refs, ctx):
    return [ctx.dossier.entries[ref] for ref in refs if ctx.dossier.entries[ref].kind == "fact"]


def with_rule(block, name, draft, rule, element=None):
    """(block, None) when the existing rule accepts it, else (None, reason)."""
    try:
        rule()
    except ValueError as exc:
        draft.reject(name, element or name, [(INVALID, str(exc))])
        return None, INVALID
    return block, None
