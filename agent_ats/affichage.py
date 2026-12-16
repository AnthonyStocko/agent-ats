"""Mise en texte d'un résultat de `verifier`, pour une discussion ou une page."""

NOMS = {"mots_cles": "Mots-clés de l'annonce", "lisibilite": "Lisibilité par une machine", "structure": "Structure",
        "preuves": "Preuves", "redaction": "Rédaction"}


def texte(resultat):
    """Texte complet : résumé, note par rubrique, corrections, alertes sur le modèle Word."""
    if not isinstance(resultat, dict):
        return str(resultat)
    lignes = [resultat.get("resume", "")]
    details = resultat.get("details") or {}
    if details:
        lignes.append("")
        for cle, nom in NOMS.items():
            d = details.get(cle)
            if isinstance(d, dict) and "points" in d:
                lignes.append(f"- {nom} : {d['points']}/{d['max']}")
    corrections = resultat.get("corrections") or []
    if corrections:
        lignes += ["", "Corrections proposées :"]
        for c in corrections:
            faits = ", ".join(str(f) for f in c["faits"])
            lignes.append(f"- [{c['id']}] (+{c['gain']}) {c['probleme']}\n  → {c['proposition']}\n  faits : {faits}")
    alertes = resultat.get("alertes_modele") or []
    if alertes:
        lignes += ["", "Modèle Word (à corriger dans le modèle, pas dans le texte) :"]
        lignes += [f"- {a['probleme']} {a['conseil']} (−{a['points']})" for a in alertes]
    return "\n".join(lignes).strip()
