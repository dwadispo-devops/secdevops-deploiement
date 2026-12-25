import argparse
import datetime as dt
import json
import re
import statistics
import subprocess

MOTIF_DEPLOIEMENT = re.compile(r"staging : secdevops ([0-9a-f]{7,40})")
MOTIF_RETOUR = re.compile(r'Revert "staging : secdevops ([0-9a-f]{7,40})"')
FENETRES = {"7 jours": 7, "30 jours": 30, "Depuis le début": None}


def git(depot, *arguments):
    return subprocess.run(["git", "-C", depot, *arguments], check=True, capture_output=True, text=True).stdout


def est_ancetre(depot, ancetre, descendant):
    commande = ["git", "-C", depot, "merge-base", "--is-ancestor", ancetre, descendant]
    return subprocess.run(commande, capture_output=True).returncode == 0


def lire_deploiements(depot, branche):
    deploiements, retours = [], []
    for ligne in git(depot, "log", branche, "--format=%H|%cI|%s").splitlines():
        _, date, sujet = ligne.split("|", 2)
        date = dt.datetime.fromisoformat(date)
        if trouve := MOTIF_DEPLOIEMENT.fullmatch(sujet.strip()):
            deploiements.append({"date": date, "version": trouve.group(1), "changements": 0, "echec": False})
        elif trouve := MOTIF_RETOUR.fullmatch(sujet.strip()):
            retours.append({"date": date, "version": trouve.group(1)})
    deploiements.sort(key=lambda d: d["date"])
    for retour in retours:
        precedents = [d for d in deploiements if d["version"] == retour["version"] and d["date"] <= retour["date"]]
        if precedents:
            precedents[-1]["echec"] = True
            precedents[-1]["retablissement_heures"] = (retour["date"] - precedents[-1]["date"]).total_seconds() / 3600
    return deploiements


def documentation_seule(depot, empreinte):
    fichiers = git(depot, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", empreinte).split()
    return bool(fichiers) and all(f.startswith("docs/") or f.endswith(".md") for f in fichiers)


def lire_changements(depot, branche):
    resultat = []
    for ligne in git(depot, "log", branche, "--first-parent", "--format=%H|%cI|%s").splitlines():
        empreinte, date, sujet = ligne.split("|", 2)
        if not documentation_seule(depot, empreinte):
            resultat.append({"empreinte": empreinte, "date": dt.datetime.fromisoformat(date), "sujet": sujet})
    return sorted(resultat, key=lambda c: c["date"])


def associer(depot, changements, deploiements):
    debut = deploiements[0]["date"]
    for changement in changements:
        if changement["date"] < debut:
            continue
        for deploiement in deploiements:
            if deploiement["date"] >= changement["date"] and est_ancetre(depot, changement["empreinte"], deploiement["version"]):
                changement["deploiement"] = deploiement
                changement["delai_heures"] = (deploiement["date"] - changement["date"]).total_seconds() / 3600
                deploiement["changements"] += 1
                deploiement["delai_max_heures"] = max(deploiement.get("delai_max_heures", 0), changement["delai_heures"])
                break


def mediane(valeurs):
    return statistics.median(valeurs) if valeurs else None


def centile_90(valeurs):
    if len(valeurs) >= 2:
        return statistics.quantiles(valeurs, n=10)[8]
    return valeurs[0] if valeurs else None


def niveau_frequence(par_jour):
    if par_jour >= 1:
        return "Élite"
    if par_jour >= 1 / 7:
        return "Élevé"
    if par_jour >= 1 / 30:
        return "Moyen"
    return "Faible"


def niveau_duree(heures, elite, eleve, moyen):
    if heures is None:
        return "—"
    if heures < elite:
        return "Élite"
    if heures < eleve:
        return "Élevé"
    if heures < moyen:
        return "Moyen"
    return "Faible"


def niveau_taux(taux):
    if taux is None:
        return "—"
    if taux <= 0.05:
        return "Élite"
    if taux <= 0.10:
        return "Élevé"
    if taux <= 0.15:
        return "Moyen"
    return "Faible"


def duree(heures):
    if heures is None:
        return "—"
    if heures < 1:
        return f"{round(heures * 60)} min"
    if heures < 48:
        return f"{heures:.1f} h"
    return f"{heures / 24:.1f} j"


def calculer(changements, deploiements, maintenant, jours):
    premier = deploiements[0]["date"]
    debut = max(maintenant - dt.timedelta(days=jours), premier) if jours else premier
    nombre_jours = max((maintenant - debut).total_seconds() / 86400, 1)
    retenus = [d for d in deploiements if d["date"] >= debut]
    delais = [c["delai_heures"] for c in changements if "deploiement" in c and c["deploiement"]["date"] >= debut]
    echecs = [d for d in retenus if d["echec"]]
    retablissements = [d["retablissement_heures"] for d in echecs]
    par_jour = len(retenus) / nombre_jours
    taux = len(echecs) / len(retenus) if retenus else None
    return {
        "debut": debut.isoformat(),
        "deploiements": len(retenus),
        "deploiements_par_semaine": round(par_jour * 7, 1),
        "niveau_frequence": niveau_frequence(par_jour),
        "changements_deployes": len(delais),
        "delai_median_heures": mediane(delais),
        "delai_centile_90_heures": centile_90(delais),
        "niveau_delai": niveau_duree(mediane(delais), 24, 24 * 7, 24 * 30),
        "deploiements_en_echec": len(echecs),
        "taux_echec": taux,
        "niveau_taux_echec": niveau_taux(taux),
        "retablissement_median_heures": mediane(retablissements),
        "niveau_retablissement": niveau_duree(mediane(retablissements), 1, 24, 24 * 7),
    }


def cellules(resultats, fonction):
    return " | ".join(fonction(r) for r in resultats.values())


def rapport_markdown(resultats, deploiements, maintenant):
    lignes = [
        "# Métriques DORA de DwaDispo",
        "",
        f"Calcul du {maintenant:%d/%m/%Y à %H:%M} UTC, à partir de l'historique Git de secdevops (develop) et de secdevops-deploiement (main).",
        "",
        "| Indicateur | " + " | ".join(FENETRES) + " |",
        "|---|" + "---|" * len(FENETRES),
        "| Déploiements | " + cellules(resultats, lambda r: str(r["deploiements"])) + " |",
        "| **Fréquence de déploiement** | " + cellules(resultats, lambda r: f"{r['deploiements_par_semaine']} / semaine ({r['niveau_frequence']})") + " |",
        "| Changements déployés | " + cellules(resultats, lambda r: str(r["changements_deployes"])) + " |",
        "| **Délai des changements** (médiane) | " + cellules(resultats, lambda r: f"{duree(r['delai_median_heures'])} ({r['niveau_delai']})") + " |",
        "| Délai des changements (90e centile) | " + cellules(resultats, lambda r: duree(r["delai_centile_90_heures"])) + " |",
        "| **Taux d'échec des changements** | " + cellules(resultats, lambda r: "—" if r["taux_echec"] is None else f"{r['taux_echec']:.0%} ({r['deploiements_en_echec']} sur {r['deploiements']}, {r['niveau_taux_echec']})") + " |",
        "| **Temps de rétablissement** (médiane) | " + cellules(resultats, lambda r: f"{duree(r['retablissement_median_heures'])} ({r['niveau_retablissement']})") + " |",
        "",
        "## Derniers déploiements",
        "",
        "| Date (UTC) | Version | Changements inclus | Délai le plus long | Résultat |",
        "|---|---|---|---|---|",
    ]
    for deploiement in reversed(deploiements[-10:]):
        resultat = f"retour arrière après {duree(deploiement['retablissement_heures'])}" if deploiement["echec"] else "succès"
        lignes.append(f"| {deploiement['date']:%d/%m/%Y %H:%M} | `{deploiement['version']}` | {deploiement['changements']} | {duree(deploiement.get('delai_max_heures'))} | {resultat} |")
    echecs = [d for d in deploiements if d["echec"]]
    if echecs:
        lignes += ["", "## Déploiements en échec", "", "| Date (UTC) | Version | Temps de rétablissement |", "|---|---|---|"]
        lignes += [f"| {d['date']:%d/%m/%Y %H:%M} | `{d['version']}` | {duree(d['retablissement_heures'])} |" for d in echecs]
    lignes += [
        "",
        "Délai : du merge sur develop au commit de déploiement ; Argo CD l'applique ensuite en moins de 3 minutes.",
        "Échec : déploiement annulé par un retour arrière (Revert) ; rétablissement : du déploiement au retour arrière.",
        "Exclus : les changements de documentation seule (non déployés) et ceux antérieurs au premier déploiement.",
        "Mesure en continu (Argo CD et alertes) : tableau de bord Grafana « DwaDispo · DORA ».",
    ]
    return "\n".join(lignes) + "\n"


def principal():
    analyseur = argparse.ArgumentParser()
    analyseur.add_argument("--app", required=True)
    analyseur.add_argument("--app-branche", default="develop")
    analyseur.add_argument("--deploiement", required=True)
    analyseur.add_argument("--deploiement-branche", default="main")
    analyseur.add_argument("--markdown", required=True)
    analyseur.add_argument("--json", required=True)
    arguments = analyseur.parse_args()
    maintenant = dt.datetime.now(dt.timezone.utc)
    deploiements = lire_deploiements(arguments.deploiement, arguments.deploiement_branche)
    if not deploiements:
        raise SystemExit("Aucun déploiement trouvé")
    changements = lire_changements(arguments.app, arguments.app_branche)
    associer(arguments.app, changements, deploiements)
    resultats = {nom: calculer(changements, deploiements, maintenant, jours) for nom, jours in FENETRES.items()}
    with open(arguments.markdown, "w", encoding="utf-8") as fichier:
        fichier.write(rapport_markdown(resultats, deploiements, maintenant))
    donnees = {
        "calcule_le": maintenant.isoformat(),
        "fenetres": resultats,
        "deploiements": [
            {"date": d["date"].isoformat(), "version": d["version"], "changements": d["changements"], "echec": d["echec"], "retablissement_heures": d.get("retablissement_heures")}
            for d in deploiements
        ],
    }
    with open(arguments.json, "w", encoding="utf-8") as fichier:
        json.dump(donnees, fichier, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    principal()
