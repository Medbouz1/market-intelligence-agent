"""The two orders of an equity study, on the rules and the controls of the newsletter's AI layer.

Research reuses the task ``research_press`` as it is (same rules, same schema, same reading) with the questions of a
company. Writing is the task ``write_equity`` below: one block per part of the report, checked block by block.
"""
from __future__ import annotations

VERSION = "1"
NAME = "write_equity"
BLOCKS = {                                  # block: (fewest items, most items)
    "thesis": (3, 5), "drivers": (2, 5), "changes": (1, 5), "catalysts": (1, 5), "risks": (2, 5), "mind": (2, 4)}

RESEARCH_INSTRUCTION = """
Étude de la société {name} ({ticker}), données arrêtées à {cutoff}. Budget : {page_budget} pages au plus. Sites interdits :
{forbidden_sites}. Il s'agit d'une société, pas d'une édition de marché : `consensus`, `movers` et `resolutions` restent vides. Commence par
la société elle-même (communiqué de résultats, rapport, site {website}), puis les régulateurs, puis une grande agence.
Réponds aux priorités du dossier, dans l'ordre, par des faits prouvés. Rends l'objet JSON décrit plus haut.
"""

QUESTIONS = (
    "Derniers résultats publiés : chiffres, par activité ou par zone, et prévisions données par la société.",
    "Activité : ce qu'elle vend, à qui, poids des activités et des premiers clients, concurrents directs.",
    "Ce qui a changé depuis trois mois : direction, acquisitions, cessions, contrats, réglementation, litiges.",
    "Allocation du capital : dividende, rachats, investissements, émissions, annoncés ou en cours.",
    "Prochains rendez-vous datés : résultats, assemblée, lancements, décisions attendues.",
    "Risques nommés par la société ou par une autorité : demande, concurrence, fournisseurs, droit, financement.")

SYSTEM = """
# Tâche `write_equity`

Tu rédiges les textes d'une étude de société. La note (BUY, HOLD, SELL), la fourchette et les niveaux sont calculés et
imprimés par le code : tu les expliques, tu ne les changes pas, tu ne les écris pas. N'écris jamais les mots BUY, HOLD,
SELL, ni un objectif de cours. Les références sont `F…` (faits prouvés) et `QT…` (mesures calculées par le code).

Blocs, dans cet ordre :

- `thesis` : 3 à 5 phrases, une par élément. Ce que vaut la société, ce que le cours suppose, ce qui décide la règle.
- `drivers` : 2 à 5 éléments. Ce qu'elle vend, ce qui fait bouger son chiffre d'affaires et ses marges.
- `changes` : 1 à 5 éléments. Ce qui a changé, daté.
- `catalysts` : 1 à 5 éléments. Rendez-vous et événements à venir, datés quand ils le sont.
- `risks` : 2 à 5 éléments. Ce qui peut faire perdre de l'argent, du plus fort au plus faible.
- `mind` : 2 à 4 éléments. Ce qui, vérifiable, changerait la lecture : un chiffre du dossier, une publication, une décision.

Chaque élément : `kind` (`fact`, `interpretation`, `hypothesis`), `text` (une ou deux phrases), `refs` (au moins une), et
`alternatives` (une explication de rechange au moins pour une hypothèse, sinon liste vide). Une interprétation nomme son
auteur (« selon … »). Une hypothèse est au conditionnel.
"""

INSTRUCTION = ("Société {name} ({ticker}), données arrêtées à {cutoff}. Rédige les blocs `" + "`, `".join(BLOCKS)
               + "`. Rends l'objet JSON demandé.")

_ITEM = {"type": "object", "additionalProperties": False, "required": ["kind", "text", "refs", "alternatives"],
         "properties": {"kind": {"enum": ["fact", "interpretation", "hypothesis"]},
                        "text": {"type": "string", "minLength": 20, "maxLength": 420},
                        "refs": {"type": "array", "minItems": 1, "maxItems": 8,
                                 "items": {"type": "string", "pattern": "^(F|QT)[0-9]{1,3}$"}},
                        "alternatives": {"type": "array", "maxItems": 3, "items": {"type": "string", "maxLength": 300}}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": list(BLOCKS),
          "properties": {block: {"type": "array", "minItems": low, "maxItems": high, "items": {"$ref": "#/$defs/item"}}
                         for block, (low, high) in BLOCKS.items()},
          "$defs": {"item": _ITEM}}
