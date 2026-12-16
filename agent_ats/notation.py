"""Note ATS sur 100, calculée par le code (le modèle ne donne que la note de rédaction, bornée) :

- mots-clés de l'annonce : 40 (obligatoires comptés double ; synonymes et sigles acceptés ; bourrage pénalisé) ;
- lisibilité par une machine : 25 (lecture du .docx comme un ATS simple ; défauts du modèle Word) ;
- structure : 15 (titre proche du poste 6, rubriques classiques 5, dates lisibles 4) ;
- preuves : 10 (mots-clés appuyés par une expérience 6, résultats chiffrés 4) ;
- rédaction : 10 (jugée par le modèle).
"""
import re

from agent_ats import textes

MAX = {"mots_cles": 40, "lisibilite": 25, "structure": 15, "preuves": 10, "redaction": 10}
POINTS_TITRE, POINTS_RUBRIQUES, POINTS_DATES = 6, 5, 4
POINTS_APPUYES, POINTS_CHIFFRES = 6, 4
SEUIL_BOURRAGE = 6            # au-delà, un mot-clé est répété pour l'ATS, pas pour le lecteur
PENALITE_BOURRAGE, PENALITE_BOURRAGE_MAX = 3, 12
PENALITE_TEXTE_MASQUE = 10    # mots-clés cachés (texte blanc, minuscule ou masqué)
RUBRIQUES_ESSENTIELLES = ("experience", "formation", "competences")

# Premier mot d'un intitulé de rubrique -> rubrique
_RUBRIQUES = {
    "experience": "experience", "parcours": "experience", "emplois": "experience", "carriere": "experience",
    "work": "experience", "professional": "experience", "employment": "experience",
    "formation": "formation", "formations": "formation", "diplomes": "formation", "diplome": "formation",
    "education": "formation", "etudes": "formation", "cursus": "formation",
    "competences": "competences", "competence": "competences", "skills": "competences", "savoir": "competences",
    "expertises": "competences", "expertise": "competences", "outils": "competences",
    "langues": "langues", "languages": "langues", "certifications": "certifications",
    "interets": "interets", "centres": "interets", "loisirs": "interets", "profil": "profil", "summary": "profil",
}
_RUBRIQUES = {textes.jetons(k)[0]: v for k, v in _RUBRIQUES.items()}
_POSSESSIFS = {"mes", "mon", "ma", "nos", "my"}
_FORMATION = {textes.jetons(m)[0] for m in ("diplôme", "master", "licence", "bac", "bts", "dut", "école", "université",
                                             "formation", "ingénieur", "doctorat", "mba", "certification", "degree")}
_DATES_AMBIGUES = [re.compile(r"'\d{2}\b"),
                   re.compile(r"\b(?:19|20)\d{2}\s*[-–—/]\s*\d{2}\b(?![\d/])"),
                   re.compile(r"(?<![\d/])\b(?:0?[1-9]|1[0-2])/\d{2}\b(?![\d/])")]
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TELEPHONE = re.compile(r"(?:\+\d{1,3}[\s.]?|\b0)[1-9](?:[\s.-]?\d{2}){4}\b")


def arrondi(x, maximum):
    return int(min(max(x, 0), maximum) + 0.5)


def poids(mot_cle):
    return 2 if mot_cle["obligatoire"] else 1


def rubrique(texte):
    """Rubrique d'un paragraphe qui en est l'intitulé (court, premier mot connu), sinon None."""
    if len((texte or "").strip()) > 60:
        return None
    mots = textes.jetons(texte)
    if mots and mots[0] in _POSSESSIFS:
        mots = mots[1:]
    if not mots or len(mots) > 6:
        return None
    return _RUBRIQUES.get(mots[0])


def _sections(paragraphes):
    """(rubriques trouvées, paragraphes d'expérience, paragraphes du haut du CV avant la première rubrique)."""
    courante, trouvees, experience, haut = None, [], [], []
    for p in paragraphes:
        r = rubrique(p["texte"])
        if r:
            courante = r
            if r not in trouvees:
                trouvees.append(r)
            continue
        if not p["texte"].strip():
            continue
        if courante is None:
            haut.append(p)
        elif courante == "experience":
            experience.append(p)
    if "experience" not in trouvees:   # pas d'intitulé : les paragraphes longs hors compétences, formation, langues
        experience = [p for p in paragraphes if len(p["texte"].strip()) >= 60 and not rubrique(p["texte"])
                      and p not in haut[:2]]
    return trouvees, experience, haut


def _proximite_titre(paragraphes, haut, criteres):
    """Part (0 à 1) des mots du poste visé présents dans le titre du CV (meilleur paragraphe du haut du CV ou de
    l'en-tête)."""
    candidats = haut[:6] or [p for p in paragraphes if p["texte"].strip()][:6]
    candidats = candidats + [p for p in paragraphes if str(p["id"]).startswith("entete")]
    candidats = [p["texte"] for p in candidats if len(p["texte"]) <= 150 and not _EMAIL.search(p["texte"])]
    meilleur = 0.0
    for cible in [criteres["poste"], *criteres.get("titres_proches", [])]:
        voulus = set(textes.jetons(cible)) - textes.MOTS_VIDES
        if not voulus:
            continue
        for c in candidats:
            meilleur = max(meilleur, len(voulus & set(textes.jetons(c))) / len(voulus))
    return meilleur


def contenu(paragraphes, criteres, masque=()):
    """Mots-clés, structure et preuves, d'après le texte des paragraphes. `masque` : textes cachés du .docx."""
    texte = "\n".join(p["texte"] for p in paragraphes)
    jt = textes.jetons(texte)
    mots = criteres["mots_cles"]
    total = sum(poids(m) for m in mots) or 1
    trouves, absents, bourrage = [], [], []
    for m in mots:
        n = textes.occurrences(m, texte, jt)
        (trouves if n else absents).append(m)
        if n > SEUIL_BOURRAGE:
            bourrage.append(m["terme"])
    penalite = min(PENALITE_BOURRAGE * len(bourrage), PENALITE_BOURRAGE_MAX)
    texte_masque = "\n".join(masque)
    masques = [m["terme"] for m in mots if texte_masque and textes.present(m, texte_masque)]
    if masques:
        penalite += PENALITE_TEXTE_MASQUE
    points_mc = 40 * sum(poids(m) for m in trouves) / total - penalite

    trouvees, experience, haut = _sections(paragraphes)
    proximite = _proximite_titre(paragraphes, haut, criteres)
    essentielles = [r for r in RUBRIQUES_ESSENTIELLES if r in trouvees]
    zone_dates = "\n".join(p["texte"] for p in (experience or paragraphes))
    if not textes.a_une_annee(zone_dates):
        dates, points_dates = "absentes", 0
    elif any(r.search(texte) for r in _DATES_AMBIGUES):
        dates, points_dates = "ambiguës", POINTS_DATES / 2
    else:
        dates, points_dates = "lisibles", POINTS_DATES
    points_structure = (POINTS_TITRE * proximite + POINTS_RUBRIQUES * len(essentielles) / 3 + points_dates)

    texte_exp = "\n".join(p["texte"] for p in experience)
    jt_exp = textes.jetons(texte_exp)
    appuyes = [m for m in trouves if textes.present(m, texte_exp, jt_exp)]
    part = sum(poids(m) for m in appuyes) / (sum(poids(m) for m in trouves) or 1) if trouves else 0
    chiffres = sum(1 for p in experience if textes.a_un_resultat_chiffre(p["texte"]))
    points_preuves = POINTS_APPUYES * part + _points_chiffres(chiffres)

    return {
        "mots_cles": {"points": arrondi(points_mc, 40), "max": 40,
                      "trouves": [m["terme"] for m in trouves],
                      "absents": [m["terme"] for m in absents],
                      "obligatoires_absents": [m["terme"] for m in absents if m["obligatoire"]],
                      "bourrage": bourrage, "mots_cles_masques": masques},
        "structure": {"points": arrondi(points_structure, 15), "max": 15,
                      "titre": arrondi(POINTS_TITRE * proximite, POINTS_TITRE),
                      "rubriques": essentielles,
                      "rubriques_manquantes": [r for r in RUBRIQUES_ESSENTIELLES if r not in trouvees],
                      "dates": dates},
        "preuves": {"points": arrondi(points_preuves, 10), "max": 10,
                    "mots_cles_appuyes": [m["terme"] for m in appuyes],
                    "mots_cles_sans_experience": [m["terme"] for m in trouves if m not in appuyes],
                    "resultats_chiffres": chiffres},
    }


def _points_chiffres(n):
    return {0: 0, 1: 2, 2: 3}.get(n, POINTS_CHIFFRES)


def points_contenu(analyse):
    return sum(analyse[c]["points"] for c in ("mots_cles", "structure", "preuves"))


def _contacts(texte):
    return bool(_EMAIL.search(texte) or _TELEPHONE.search(texte))


def lisibilite(lu):
    """Points de lisibilité (sur 25) et alertes sur le modèle Word, d'après la lecture du .docx par un ATS simple.
    Les alertes ne citent jamais le texte du CV : seulement le défaut, le conseil et les points perdus."""
    alertes = []

    def alerte(probleme, conseil, points):
        alertes.append({"probleme": probleme, "conseil": conseil, "points": points})

    corps = "\n".join(lu["corps"])
    marge = "\n".join(lu["entete"] + lu["pied"])
    zones = "\n".join(lu["zones_texte"])
    if len(corps.strip()) < 100:
        alerte("Le corps du document ne contient presque pas de texte lisible.",
               "Mettre le contenu du CV dans le corps du document, en paragraphes simples.", 10)
    if not _contacts(corps):
        if _contacts(marge) or _contacts(zones):
            alerte("Les coordonnées (e-mail, téléphone) ne sont que dans l'en-tête, le pied de page ou une zone de "
                   "texte : un ATS simple ne les lit pas.",
                   "Dans le modèle Word, écrire l'e-mail et le téléphone dans le corps du document, en texte simple.", 6)
        else:
            alerte("Aucune adresse e-mail ni aucun numéro de téléphone lisible.",
                   "Ajouter l'e-mail et le téléphone dans le corps du modèle Word, en texte simple.", 6)
    reste_marge = _TELEPHONE.sub(" ", _EMAIL.sub(" ", marge))
    if len([m for m in textes.jetons(reste_marge) if not m.isdigit()]) >= 2:
        alerte("Du texte (nom, titre…) est dans l'en-tête ou le pied de page : un ATS simple l'ignore.",
               "Dans le modèle Word, déplacer ce texte dans le corps du document.", 2)
    if lu["zones_texte"]:
        alerte(f"{len(lu['zones_texte'])} zone(s) de texte : un ATS simple les ignore ou les lit hors de leur place.",
               "Dans le modèle Word, remplacer les zones de texte par des paragraphes du corps.", 5)
    mise_en_page = [t for t in lu["tableaux"] if t["colonnes"] >= 2 and t["lignes_multi"]]
    if mise_en_page:
        dans_tableaux = sum(t["caracteres"] for t in mise_en_page)
        grand = dans_tableaux >= 0.4 * max(len(corps.strip()), 1)
        alerte("Le CV est mis en page dans un tableau à plusieurs colonnes : un ATS simple mélange l'ordre du texte."
               if grand else "Un tableau à plusieurs colonnes peut mélanger l'ordre du texte lu par un ATS simple.",
               "Dans le modèle Word, remplacer le tableau par des paragraphes et des tabulations.", 6 if grand else 3)
    if lu["colonnes"] >= 2:
        alerte("Mise en page en colonnes : un ATS simple peut lire les colonnes dans le désordre.",
               "Dans le modèle Word, passer la section sur une seule colonne.", 4)
    if lu["masque"]:
        alerte("Du texte est masqué, écrit en blanc ou en taille minuscule : un ATS le lit, un recruteur non, et "
               "c'est souvent compté comme une tentative de tromperie.",
               "Retirer ce texte du modèle Word.", 4)
    if lu["symboles"]:
        alerte("Des icônes ou symboles de police (téléphone, e-mail, puces spéciales) deviennent des caractères "
               "illisibles pour un ATS.",
               "Dans le modèle Word, remplacer les icônes par des mots (« Tél. », « E-mail ») et des puces simples.", 2)
    perdus = sum(a["points"] for a in alertes)
    return {"points": arrondi(25 - perdus, 25), "max": 25}, alertes


def atteignable(paragraphes, criteres, faits, analyse):
    """Note atteignable sans rien inventer, par rubrique : seulement ce que le CV ou les faits prouvent déjà.
    Lisibilité et rédaction au maximum : corriger le modèle Word ou reformuler n'invente rien."""
    texte_faits = "\n".join(f["texte"] for f in faits)
    jt_faits = textes.jetons(texte_faits)
    mots = criteres["mots_cles"]
    total = sum(poids(m) for m in mots) or 1
    trouves = set(analyse["mots_cles"]["trouves"])
    prouves = {m["terme"] for m in mots if textes.present(m, texte_faits, jt_faits)}
    possibles = [m for m in mots if m["terme"] in trouves | prouves]
    points_mc = 40 * sum(poids(m) for m in possibles) / total

    rubriques = set(analyse["structure"]["rubriques"])
    tout = "\n".join([texte_faits] + [p["texte"] for p in paragraphes])
    if possibles:
        rubriques.add("competences")
    if faits or analyse["preuves"]["mots_cles_appuyes"] or textes.a_une_annee(tout):
        rubriques.add("experience")
    if set(textes.jetons(tout)) & _FORMATION:
        rubriques.add("formation")
    dates = POINTS_DATES if textes.a_une_annee(tout) else 0
    points_structure = POINTS_TITRE + POINTS_RUBRIQUES * len(rubriques & set(RUBRIQUES_ESSENTIELLES)) / 3 + dates

    appuyes = set(analyse["preuves"]["mots_cles_appuyes"]) | prouves
    part = (sum(poids(m) for m in possibles if m["terme"] in appuyes) / (sum(poids(m) for m in possibles) or 1)
            if possibles else 0)
    chiffres = analyse["preuves"]["resultats_chiffres"] + sum(1 for f in faits if textes.a_un_resultat_chiffre(f["texte"]))
    points_preuves = POINTS_APPUYES * part + _points_chiffres(chiffres)
    return {"mots_cles": max(arrondi(points_mc, 40), analyse["mots_cles"]["points"]),
            "lisibilite": MAX["lisibilite"],
            "structure": max(arrondi(points_structure, 15), analyse["structure"]["points"]),
            "preuves": max(arrondi(points_preuves, 10), analyse["preuves"]["points"]),
            "redaction": MAX["redaction"]}
