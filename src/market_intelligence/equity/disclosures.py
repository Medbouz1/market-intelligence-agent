"""Declarations of the report, inspired by the European rules on investment recommendations (Regulation 2016/958)."""
from __future__ import annotations

from . import ledger
from . import texts as t
from .universe import settings

NOT_ADVICE = ("Résultat d'une méthode écrite, le même pour tout lecteur : ni conseil personnalisé, ni offre, ni ordre, ni taille "
              "de position. L'auteur n'est pas conseiller en investissement agréé. Une action peut perdre toute sa valeur.")


def build(report, entries, cfg):
    """{"rows": [[element, content]], "history"} of a report; ``entries``: ledger, this rating included."""
    day, price, conf = report["produced_at"][:10], report["price"], settings(cfg)["rating"]
    spread, rate = ledger.distribution(entries, day), report["rate"]["source"] if report["rate"] else "absent"
    rows = [
        ["Nature", NOT_ADVICE],
        ["Production", "Programme market-intelligence-equity " + report["code_version"] + ", méthode " + report["method"]
         + ", paramètres " + report["parameters"] + ", le " + t.moment(report["produced_at"]) + " (heure de Paris)."],
        ["Cours utilisé", t.money(price["value"], price["currency"]) + ", dernière clôture connue, le "
         + t.moment(price["time"]) + " (heure de Paris)."],
        ["Sources", "Yahoo Finance par yfinance (cours, comptes, consensus) ; taux sans risque : " + rate + "."],
        ["Méthode", "Valeur intrinsèque et valeur relative en trois scénarios, rendement attendu à douze mois contre coût des "
         "fonds propres, cours contre fourchette, trois portes (qualité, dégradation, risque), confirmation d'une vente, "
         "hystérésis. Écart exigé " + t.points(conf["excess_return"], 0) + ", convergence vers la juste valeur "
         + t.pct(conf["convergence"], 0) + " en douze mois (hypothèse)."],
        ["Horizon et mise à jour", "Douze mois. Aucune mise à jour programmée : une nouvelle étude donne une nouvelle note, datée."],
        ["Sens de BUY, HOLD, SELL", "BUY : rendement attendu supérieur au rendement exigé d'au moins l'écart, cours sous la "
         "fourchette, portes ouvertes. SELL : l'inverse, confirmé. HOLD : le reste."],
        ["Sensibilité et risques", "Voir « Les scénarios », « Risque » et « Ce qui invaliderait les scénarios »."],
        ["Répartition des notes", t.plural(spread["companies"], "société") + (
            " notée" if spread["companies"] < 2 else " notées") + " sur douze mois : "
         + ", ".join(rating + " " + str(spread[rating]) for rating in ledger.RATED) + "."],
        ["Conflits d'intérêts", "À déclarer par l'utilisateur avant toute diffusion (positions, relations, rémunérations). Le "
         "programme n'en connaît aucun."]]
    return {"rows": rows, "history": ledger.history(entries, report["ticker"], day)}
