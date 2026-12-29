"""Which AI answers: the Claude session of the subscription, with any API model as its backup, or that model alone.

    python -m market_intelligence.ai.connect mistral:mistral-large-latest    a model of a known service, for when the session does not answer
    python -m market_intelligence.ai.connect mistral:mistral-large-latest --principal      the same one for everything, without Claude
    python -m market_intelligence.ai.connect session                         the Claude session alone
    python -m market_intelligence.ai.connect                                 shows the choice and the known services

The key is read in the environment and never written nor shown; the limits and the prices come from a public catalogue,
or from the options. A model is saved only after it answered one very small question, in the first form of request that
its server accepts. The choice is ``control/ai.json``, on this computer; ``with_choice`` applies it to the configuration.
The local service calls the backup (``alerts.watch`` for the newsletter, ``control`` for the studies and the questions).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from .. import cli, control
from ..collect.fetch import FetchError, fetch
from ..config import deep_merge, load_config
from ..fmt import PARIS, number
from ..runstate import read_json, write_json
from . import providers as adapters
from .budget import Budget
from .costs import MTOK
from .journal import CallJournal
from .taskdefs import TASKS, load_task
from .types import AITask, AuthError, InvalidRequest, ProviderError, ProviderUnavailable, RateLimited

FILE = "ai.json"
TIMEOUT_S = 600                        # an edition is written in one answer of several minutes
EDITION_TOKENS = (400_000, 50_000)     # prompt and answer tokens of one edition, measured on 29 December 2026: for the cost shown
CONTEXT = 120_000                      # the longest call of that edition as the router counts it, its answer included
MONTH = 21                             # editions of a month
CATALOGUE = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
OPENROUTER = "https://openrouter.ai/api/v1/models"
# Requests tried in order. A server that ignores a schema fails the first one: its answer has the wrong keys.
FORMS = [{"structured_output": schema, "json_mode": plain, "effort": effort}
         for schema, plain in ((True, False), (False, True), (False, False)) for effort in (True, False)]
QUESTION = AITask(
    name="connection", version="1", system="Tu réponds en français, dans le format demandé.", context=(),
    instruction="Présente la ville de Paris.", max_output_tokens=4000, effort="low", data_class="public",
    output_schema={"type": "object", "additionalProperties": False, "required": ["resume_court", "fleuve_principal"],
                   "properties": {"resume_court": {"type": "string"}, "fleuve_principal": {"type": "string"}}})


class NotConnected(Exception):
    """The model cannot be used as asked; the message says why, in French."""


# --- the choice --------------------------------------------------------------------------------------------------

def _file(root):
    return Path(root) / control.FOLDER / FILE


def chosen(root):
    """The connected model, or None: the Claude session alone. A damaged file counts for none: it never stops the session."""
    try:
        choice = read_json(_file(root))
    except (OSError, ValueError):
        return None
    return choice if isinstance(choice, dict) and {"provider", "model", "main", "table", "budget"} <= set(choice) else None


def with_choice(cfg, root, backup=False):
    """The configuration where the connected model answers every task: no session is awaited, a run always ends.

    A model that is only the backup of the session changes nothing until it is called (``backup``); a run where it then gives
    nothing goes on waiting for the session (``run.Edition.expect``)."""
    choice = chosen(root)
    if choice is None or not (choice["main"] or backup):
        return cfg
    routes = {task: {"candidates": [choice["provider"] + ":" + choice["model"]]} for task in cfg["ai"]["routes"]}
    out = deep_merge(cfg, {"ai": {"enabled": True, "timeout_s": TIMEOUT_S, "max_retries": 1, "budget": choice["budget"], "routes": routes}})
    out["ai"]["backup"] = not choice["main"]
    others = {name: table | {"enabled": False} for name, table in out["ai"]["providers"].items()}
    out["ai"]["providers"] = others | {choice["provider"]: choice["table"] | {"enabled": True}}      # whole, as it was tried
    return out


def _account_variables():
    """Variables saved in the Windows account; empty elsewhere."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            values = [winreg.EnumValue(key, n) for n in range(winreg.QueryInfoKey(key)[1])]
    except (ImportError, OSError):
        return {}
    return {name.upper(): value for name, value, kind in values if kind == winreg.REG_SZ}      # as os.environ names them


def environment():
    """The variables of this process, completed by those of the Windows account: a key just saved or replaced there works
    at once, even when the program that launched this one was started before."""
    account = _account_variables()
    return account | dict(os.environ) | {name: value for name, value in account.items() if name.endswith("KEY")}


def state(root, claude):
    """Which AI answers now, whether it can, and its ``backup`` or None, for the local service. ``claude``: Claude Code is on
    this computer."""
    choice = chosen(root)
    session = {"provider": "session", "model": "claude", "usable": claude, "reason": None if claude else "Claude Code introuvable"}
    if choice is None:
        return session | {"backup": None}
    reason = adapters.unusable_reason(choice["provider"], choice["table"], environment())
    model = {"provider": choice["provider"], "model": choice["model"], "usable": reason is None, "reason": reason}
    return model | {"backup": None} if choice["main"] else session | {"backup": model}


# --- limits and prices -------------------------------------------------------------------------------------------

def _prices(entry):
    """Dollars per million tokens of a catalogue entry, with the second card of the long prompts when it has one."""
    def price(key):                                    # a negative price means that it varies: unknown
        return round(float(entry[key]) * MTOK, 6) if entry.get(key) is not None and float(entry[key]) >= 0 else None
    card = {"input": price("input_cost_per_token"), "output": price("output_cost_per_token"),
            "cache_read": price("cache_read_input_token_cost"), "cache_write": price("cache_creation_input_token_cost")}
    steps = sorted(int(m[1]) for m in (re.fullmatch(r"input_cost_per_token_above_(\d+)k_tokens", key) for key in entry) if m)
    if steps:
        above = "_above_" + str(steps[0]) + "k_tokens"
        card |= {"long_threshold": steps[0] * 1000, "long_input": price("input_cost_per_token" + above),
                 "long_output": price("output_cost_per_token" + above) or card["output"],
                 "long_cache_read": price("cache_read_input_token_cost" + above)}
    return {key: value for key, value in card.items() if value is not None}


def _from_openrouter(entry):
    cost, top = entry["pricing"], entry.get("top_provider") or {}
    return {"max_input_tokens": entry["context_length"],
            "max_output_tokens": top.get("max_completion_tokens") or entry["context_length"],
            "input_cost_per_token": cost["prompt"], "output_cost_per_token": cost["completion"],
            "cache_read_input_token_cost": cost.get("input_cache_read"),
            "cache_creation_input_token_cost": cost.get("input_cache_write")}


def published(name, model, get=fetch):
    """Limits and prices that a public catalogue gives for a model; empty when it is unknown or out of reach."""
    try:
        url = OPENROUTER if name == "openrouter" else CATALOGUE
        data = json.loads(get(url, allowed_hosts=[url.split("/")[2]], max_bytes=40_000_000).body)
        if name == "openrouter":
            entry = next((_from_openrouter(item) for item in data["data"] if item["id"] == model), {})
        else:
            entry = data.get(name + "/" + model) or data.get(model) or {}
        prices = _prices(entry)
    except (FetchError, ValueError, KeyError, TypeError):
        return {}
    found = {"max_context_tokens": entry.get("max_input_tokens"), "max_output_tokens": entry.get("max_output_tokens"),
             "prices": prices if {"input", "output"} <= set(prices) else None}
    return {key: int(value) if key != "prices" else value for key, value in found.items() if value}


# --- connection --------------------------------------------------------------------------------------------------

def _table(cfg, name, args):
    """Provider table of a known service, or of any compatible service given by its address."""
    table = dict(cfg["ai"]["providers"].get(name) or {})
    if not table and not args.adresse:
        raise NotConnected("service inconnu : " + name + ". Donner son adresse : --adresse https://…/v1 (et --cle "
                           "VARIABLE s'il demande une clé)")
    table = table or {"adapter": "openai_compat", "max_tokens_param": "max_tokens", "data_classes": ["public"]}
    given = {"base_url": args.adresse, "api_key_env": args.cle}
    return table | {key: value for key, value in given.items() if value} | {"enabled": True}


def _limits(name, model, table, args, get):
    """Declared capabilities: the options first, then the configuration, then the catalogue."""
    given = {"max_context_tokens": args.contexte, "max_output_tokens": args.sortie,
             "prices": dict(zip(("input", "output"), args.prix)) if args.prix else None}
    known = ((table.get("capabilities") or {}) | ((table.get("models") or {}).get(model) or {})
             | {key: value for key, value in given.items() if value})
    if args.prix or args.adresse:
        known["free"] = False                          # said of a server of this computer, at its usual address
    wanted = {"max_context_tokens": "--contexte JETONS", "max_output_tokens": "--sortie JETONS",
              "prices": "--prix ENTRÉE SORTIE (dollars par million de jetons ; 0 0 si gratuit)"}
    if any(key not in known for key in wanted if not (key == "prices" and known.get("free"))):
        known = published(name, model, get) | known
    missing = [option for key, option in wanted.items() if key not in known and not (key == "prices" and known.get("free"))]
    if missing:
        raise NotConnected("modèle absent du catalogue public. Ajouter ce que publie le fournisseur : " + ", ".join(missing))
    return known


def _answer(name, model, table, env):
    """(accepted form of request, latency in ms) of the first answer that respects its schema."""
    last = "aucune réponse conforme"
    for form in FORMS:
        tried = table | {"capabilities": table["capabilities"] | form}
        provider, reason = adapters.create(name, tried, env)
        if provider is None:
            raise NotConnected(reason)
        try:
            result = provider.run(QUESTION, model, timeout_s=120)
        except (InvalidRequest, ProviderUnavailable) as exc:
            last = str(exc)
            if last.startswith("404"):
                raise NotConnected("modèle ou adresse inconnus du service : " + last) from exc
            if isinstance(exc, ProviderUnavailable) and not last.startswith("5"):      # a schema breaks some servers: 500
                raise NotConnected("service injoignable : " + last) from exc
            continue
        except AuthError as exc:
            raise NotConnected("clé refusée ou compte sans crédit : " + str(exc)) from exc
        except RateLimited as exc:
            raise NotConnected("limite d'utilisation atteinte chez le fournisseur : " + str(exc)) from exc
        except ProviderError as exc:
            raise NotConnected("appel refusé : " + str(exc)) from exc
        except Exception as exc:                       # an answer of a shape that the adapter does not know
            raise NotConnected("réponse illisible du service (" + type(exc).__name__ + ")") from exc
        if result.status == "ok":
            return form, result.latency_ms
        last = result.error or last
    raise NotConnected("le modèle ne rend pas la réponse demandée : " + last)


def _edition_cost(caps):
    prices = caps.prices_usd_per_mtok
    return 0.0 if caps.free or prices is None else (EDITION_TOKENS[0] * prices.input + EDITION_TOKENS[1] * prices.output) / MTOK


def _summary(name, model, main, caps, budget, latency, used):
    prices, cost = caps.prices_usd_per_mtok, budget["expected_edition_usd"]
    form = "schéma imposé" if caps.structured_output else "format JSON" if caps.json_mode else "consigne écrite"
    lines = ["BRANCHÉ : " + name + ":" + model + " répond pour la newsletter, les études et les questions, sans session Claude." if main else
             "BRANCHÉ EN SECOURS : " + name + ":" + model + " prend le relais quand la session Claude ne répond pas, pour la newsletter, "
             "les études et les questions. Sinon, il ne dépense rien.",
             "Essai : réponse conforme en " + number(latency / 1000, 1) + " s (" + form + (", effort réglé)." if caps.effort else ")."),
             "Limites : " + number(caps.max_context_tokens, 0) + " jetons de contexte, " + number(caps.max_output_tokens, 0)
             + " en sortie.",
             "Prix : gratuit." if not cost else
             "Prix : " + number(prices.input, 2) + " $ par million de jetons en entrée, " + number(prices.output, 2)
             + " $ en sortie, soit environ " + number(cost, 2) + " $ par édition, le double si le modèle réfléchit longuement."]
    if cost:
        lines.append("Plafonds : " + number(budget["day_usd"], 2) + " $ par jour et " + number(budget["month_usd"], 2)
                     + " $ par mois, newsletter, études et questions ensemble.")
    # What a session does, or what is written block by block when one answer cannot hold it, asks for nothing here.
    output = max(load_task(task).max_output_tokens for task in TASKS if task not in ("research_press", "write_edition"))
    if caps.max_context_tokens < CONTEXT or caps.max_output_tokens < output:
        lines.append("ATTENTION : modèle trop petit, des parties manqueront. Il faut environ " + number(CONTEXT, 0)
                     + " jetons de contexte et " + number(output, 0) + " en sortie.")
    both = 2 * cost / max(1 - budget["critical_reserve"], 0.01)        # a study costs up to as much, and stops at the reserve
    if cost > budget["day_usd"] or MONTH * cost > budget["month_usd"]:
        lines.append("ATTENTION : une édition par jour ouvré dépasserait un plafond et s'arrêterait en route. "
                     "Les relever ensemble avec --plafond DOLLARS (par jour).")
    elif both > budget["day_usd"]:
        lines.append("Une étude coûte jusqu'à autant qu'une édition : pour une étude le même jour, ajouter --plafond " + str(math.ceil(both)) + ".")
    if cost and used:
        lines.append("Déjà dépensé aujourd'hui : " + number(used, 2) + " $." if used + cost <= budget["day_usd"] else
                     "ATTENTION : " + number(used, 2) + " $ déjà dépensés aujourd'hui, il ne reste pas de quoi faire une édition "
                     "avant demain. Relever le plafond avec --plafond DOLLARS (par jour).")
    return lines + ([] if main else ["Pour lui confier tout, sans Claude : la même commande avec --principal."]) \
        + ["Pour le débrancher : python -m market_intelligence.ai.connect session"]


def _connect(cfg, args, env, get, now):
    from ..run import folders_from                     # which imports this module
    name, _, model = args.choix.partition(":")
    if not model:
        raise NotConnected("attendu : service:modèle, par exemple mistral:mistral-large-latest, ou « session »")
    for option, values in (("--plafond", [args.plafond]), ("--contexte", [args.contexte]), ("--sortie", [args.sortie]), ("--prix", args.prix or [])):
        if not all(value is None or 0 < value < math.inf or value == 0 and option == "--prix" for value in values):
            raise NotConnected(option + " attend un nombre " + ("positif ou nul" if option == "--prix" else "plus grand que zéro"))
    table = _table(cfg, name, args)
    reason = adapters.unusable_reason(name, table, env)
    if reason:
        raise NotConnected(reason)
    table["capabilities"] = _limits(name, model, table, args, get)
    table.pop("models", None)                          # what they say of this model is in its capabilities
    form, latency = _answer(name, model, table, env)
    table["capabilities"] |= form | {"json_mode": form["structured_output"] or form["json_mode"]}      # left if a schema is refused
    caps = adapters.capabilities_of(name, table, model)
    usual = cfg["ai"]["budget"]
    budget = {"day_usd": args.plafond or usual["day_usd"], "month_usd": max(usual["month_usd"], MONTH * (args.plafond or 0)),
              "expected_edition_usd": round(_edition_cost(caps), 2)}
    journal = CallJournal(folders_from(cfg, args.root, env).ai_calls, clock=now)
    used = Budget(usual | budget, journal, clock=now).spent_day()
    control.folder(args.root)
    write_json(_file(args.root), {"provider": name, "model": model, "main": args.principal, "table": table, "budget": budget,
                                  "checked_at": now().isoformat(timespec="seconds")})
    return _summary(name, model, args.principal, caps, usual | budget, latency, used)


def _shown(cfg, root, env):
    choice, session = chosen(root), "la session Claude de l'abonnement"
    model = choice and choice["provider"] + ":" + choice["model"]
    lines = ["IA actuelle : " + (session + ", sans secours" if not choice else model if choice["main"] else session + ", avec " + model + " en secours")
             + (" (branché le " + choice["checked_at"][:10] + ")" if choice else "")]
    if not choice and _file(root).exists():
        lines.append("ATTENTION : control/ai.json est illisible ou incomplet. Rebrancher le modèle.")
    lines.append("Services connus :")
    for name, table in cfg["ai"]["providers"].items():
        if table["adapter"] == "session":
            continue
        variable = table.get("api_key_env")
        lines.append("  " + name + " : " + ("clé " + variable + " : " + ("présente" if (env.get(variable) or "").strip() else "absente")
                                            if variable else "sans clé, " + table["base_url"]))
    return lines + ["Brancher : python -m market_intelligence.ai.connect service:modèle"]


def _parser():
    parser = argparse.ArgumentParser(description="Choisir l'IA de la newsletter et des études : la session Claude, un modèle d'API en "
                                                 "secours de la session, ou ce modèle seul.")
    parser.add_argument("choix", nargs="?", help="service:modèle, ou « session » (sans secours) ; sans argument, montre le choix actuel")
    parser.add_argument("--principal", action="store_true", help="le modèle fait tout, sans attendre de session Claude")
    parser.add_argument("--adresse", metavar="URL", help="adresse d'un service compatible OpenAI qui n'est pas connu")
    parser.add_argument("--cle", metavar="VARIABLE", help="variable d'environnement qui contient la clé (jamais la clé)")
    parser.add_argument("--prix", type=float, nargs=2, metavar=("ENTRÉE", "SORTIE"), help="dollars par million de jetons")
    parser.add_argument("--contexte", type=int, metavar="JETONS", help="taille du contexte du modèle")
    parser.add_argument("--sortie", type=int, metavar="JETONS", help="sortie maximale du modèle")
    parser.add_argument("--plafond", type=float, metavar="DOLLARS", help="dépense maximale par jour")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="dossier des données (défaut : dossier courant)")
    return parser


def main(argv=None, *, env=None, get=fetch, say=cli._say, now=lambda: datetime.now(PARIS)):
    """0 done, 1 not connected: the former choice is kept."""
    args = _parser().parse_args(argv)
    cfg, env = load_config(args.config), environment() if env is None else env
    if args.choix is None:
        say(_shown(cfg, args.root, env))
        return 0
    if args.choix == "session":
        _file(args.root).unlink(missing_ok=True)
        say(["La session Claude de l'abonnement recherche et rédige, sans IA de secours."])
        return 0
    try:
        say(_connect(cfg, args, env, get, now))
    except (NotConnected, ValueError) as exc:
        say(["NON BRANCHÉ : " + str(exc) + ".", "Le choix précédent est conservé."])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
