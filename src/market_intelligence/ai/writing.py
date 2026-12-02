"""Writing of the blocks: one order for a session, one task per group of blocks for an API provider.

Both paths share the same control (``blocks.evaluate``): the raw blocks are kept, rebuilt after each answer, and only
the refused ones are asked again, within the repairs that the provider accepts. A repair that does worse than the
answer it replaces is ignored.
"""
from __future__ import annotations

import json
from dataclasses import replace

from . import blocks
from .blocks_base import make_context
from .router import GROUNDING, INPUT_MISSING, INVALID, UNAVAILABLE, Check, Verdict, repair_task
from .taskdefs import EDITION, WRITING, dossier_part, load_task
from .types import input_fingerprint

TEXTS = ("summary", "macro")


class BlockCheck(Check):
    """Control of the answers to one writing task, block by block.

    ``raw``: raw blocks already accepted by earlier tasks, on which these ones may rest. ``strict``: the first
    answer is also sent back for the elements removed from blocks that stand without them."""

    def __init__(self, definition, wanted, ctx, parts, values, *, raw=None, strict=False):
        super().__init__()
        self.definition, self.wanted, self.ctx = definition, tuple(wanted), ctx
        self._parts, self._values, self._strict = parts, values, strict
        self.raw, self.errors, self.draft = dict(raw or {}), {}, None
        self._again, self._answers = tuple(wanted), 0

    # --- requests ------------------------------------------------------------------------------

    def _build(self, wanted):
        values = self._values | {"blocks": ", ".join("`" + block + "`" for block in wanted)}
        return self.definition.build(self._parts, values=values, blocks=wanted)

    def fresh(self, task):
        """First request, or the request of the next candidate for the blocks still refused."""
        return self._build(self._again or self.wanted)

    def repair(self, task, result, problems, number):
        refused = {block: self.raw[block] for block in self._again if block in self.raw}
        raw = json.dumps(refused, ensure_ascii=False, indent=1) if refused else (result.raw or "")
        asked = "Ne renvoie que ces blocs : " + ", ".join("`" + block + "`" for block in self._again) + "."
        task = self._build(self._again)
        again = repair_task(replace(task, instruction=task.instruction + "\n\n" + asked), raw, problems, number)
        return replace(again, base=input_fingerprint(self._build(self.wanted)))

    # --- control ---------------------------------------------------------------------------------

    def _evaluate(self):
        known = [block for block in blocks.ORDER if block in self.raw or block in self.wanted]
        return blocks.evaluate(self.raw, self.errors, self.ctx, known)

    def _without_loss(self, answered, before, draft_before):
        """Keep the previous version of a block that the new answer made worse."""
        worse = [block for block in answered
                 if draft_before and block in draft_before.accepted and block not in self.draft.accepted]
        for block in worse:
            self.raw[block] = before[block]
            self.errors.pop(block, None)
        if worse:
            self.draft = self._evaluate()

    def control(self, result):
        before, draft_before = dict(self.raw), self.draft
        self.raw.update(result.output)
        for block in result.output:
            self.errors.pop(block, None)
        for block, error in result.block_errors.items():
            if block not in self.raw:
                self.errors[block] = error
        self.draft = self._evaluate()
        self._without_loss(result.output, before, draft_before)
        return self._verdict(tuple(result.output) + tuple(result.block_errors))

    def invalid(self, result):
        for block in self._again:
            if block not in self.raw:
                self.errors[block] = result.error or "sortie invalide"
        self.draft = self._evaluate()
        return self._verdict(tuple(self._again), error=result.error)

    def _refused(self):
        """Blocks to ask again: refused ones, except those that only wait for another block or have no matter."""
        return tuple(b for b in self.wanted if b in self.draft.refused and b not in self.draft.waiting
                     and self.draft.refused[b] != INPUT_MISSING)

    def _verdict(self, answered, error=None):
        self._answers += 1
        refused = self._refused()
        trimmed = tuple(b for b in self.wanted if b in self.draft.accepted and self.draft.removed(b))
        again = refused + (trimmed if self._strict and self._answers == 1 else ())
        waiting = tuple(b for b in self.wanted if b in self.draft.waiting and b not in self.raw) if again else ()
        self._again = tuple(b for b in blocks.ORDER if b in again + waiting)
        logged = [r for r in self.draft.rejections + self.draft.notes if r["block"] in answered]
        problems = tuple(r["block"] + ", " + r["element"] + " : " + r["detail"] for r in self.draft.rejections
                         if r["block"] in self._again)
        reason = None if not refused else next((self.draft.refused[b] for b in refused), GROUNDING)
        return Verdict(not self._again, self.draft, reason if self._again else None,
                       problems or ((error or "réponse incomplète",) if self._again else ()), tuple(logged))


# --- tasks -------------------------------------------------------------------------------------------

def _texts_part(check_raw, ctx):
    """Summary and analysis already kept, as data for the tasks that follow."""
    draft = blocks.evaluate({b: v for b, v in check_raw.items() if b in TEXTS}, {}, ctx, TEXTS)
    view = {block: [{"texte": item["text"], "refs": item["refs"]} for item in check_raw.get(block) or []]
            for block in TEXTS if block in draft.accepted}
    return dossier_part(json.dumps(view, ensure_ascii=False, indent=1), part_id="TEXTES")


def _values(ctx):
    return {"edition_date": ctx.dossier.header["edition"]["date"],
            "cutoff": ctx.dossier.header["edition"]["arret_des_donnees"]}


class Writer:
    """State of the writing of one edition: raw blocks kept so far, and why the others are missing."""

    def __init__(self, snapshot, dossier, engine, cfg, wanted):
        self.ctx, self.engine = make_context(snapshot, dossier, cfg), engine
        self.wanted = list(wanted)
        self.raw, self.reasons, self.removed, self.pending = {}, {}, {}, []

    @property
    def open_blocks(self):
        """Blocks not written yet."""
        return [block for block in self.wanted if block not in self.raw]

    def _run(self, name, wanted, *, strict):
        definition = load_task(name)
        parts = [dossier_part(self.ctx.dossier.text(), cache=bool(self.engine.conf.get("cache_dossier")))]
        if definition.name not in EDITION + ("write_summary",) and any(b in self.raw for b in TEXTS):
            parts.append(_texts_part(self.raw, self.ctx))
        check = BlockCheck(definition, wanted, self.ctx, parts, _values(self.ctx), raw=self.raw, strict=strict)
        outcome = self.engine.run(check.fresh(None), check)
        if outcome.pending:
            self.pending.append(outcome.pending)
        else:
            self._keep(check, wanted, outcome)

    def _keep(self, check, wanted, outcome):
        draft = check.draft
        for block in wanted:
            if draft is not None and block in draft.accepted:
                self.raw[block] = check.raw[block]
                self.reasons.pop(block, None)
            elif draft is not None and block in draft.refused:
                self.reasons[block] = draft.refused[block]
            else:
                self.reasons[block] = outcome.reason or INVALID

    def run_order(self):
        """The single order of a session: every block at once."""
        self._run(EDITION[0], self.open_blocks, strict=True)

    def run_tasks(self):
        """The separate tasks of an API provider, critical ones first, for the blocks still open."""
        for name in WRITING:
            wanted = [block for block in load_task(name).blocks if block in self.open_blocks]
            if wanted and self.engine.available(name):
                self._run(name, wanted, strict=False)
            if self.pending:
                return
        for block in self.open_blocks:
            self.reasons.setdefault(block, UNAVAILABLE)

    def result(self):
        """(accepted blocks, {block: reason}, {block: [(element, reason)]}) after a last evaluation."""
        draft = blocks.evaluate(self.raw, {}, self.ctx, list(self.raw))
        reasons = {block: self.reasons.get(block) or draft.refused.get(block) or INPUT_MISSING
                   for block in self.wanted if block not in draft.accepted}
        removed = {block: draft.removed(block) for block in draft.accepted if draft.removed(block)}
        return draft.accepted, reasons, removed
