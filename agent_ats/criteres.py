"""Critères de l'annonce : extraits par le modèle au premier passage, puis renvoyés tels quels par l'appelant aux
passages suivants, pour que les notes restent comparables.

Forme : {"version": 1, "annonce": empreinte, "poste": "...", "titres_proches": [...],
         "mots_cles": [{"terme": "...", "synonymes": [...], "obligatoire": true}]}
"""
import hashlib

from agent_ats import modele, textes
from agent_ats.erreurs import ErreurATS

VERSION = 1
MAX_MOTS_CLES = 25
MAX_SYNONYMES = 6
MAX_LONGUEUR = 80
MAX_TITRES = 5


def empreinte(annonce):
    """Empreinte de l'annonce normalisée : relie les critères à leur annonce, sans en garder le texte."""
    return hashlib.sha256(" ".join(textes.jetons(annonce)).encode("utf-8")).hexdigest()[:16]


def _chaine(valeur):
    if not isinstance(valeur, str):
        return ""
    return " ".join(valeur.split())[:MAX_LONGUEUR]


def _nettoyer(brut):
    """Critères bien formés, bornés et sans doublon, ou None si la forme ne va pas."""
    if not isinstance(brut, dict):
        return None
    poste = _chaine(brut.get("poste"))
    mots = brut.get("mots_cles")
    if not poste or not isinstance(mots, list):
        return None
    titres = brut.get("titres_proches") if isinstance(brut.get("titres_proches"), list) else []
    titres = [t for t in (_chaine(x) for x in titres) if t][:MAX_TITRES]
    vus, propres = set(), []
    for m in mots:
        if not isinstance(m, dict):
            continue
        terme = _chaine(m.get("terme"))
        cle = " ".join(textes.jetons(terme))
        if not terme or not cle or cle in vus:
            continue
        vus.add(cle)
        synonymes = m.get("synonymes") if isinstance(m.get("synonymes"), list) else []
        synonymes = [s for s in (_chaine(x) for x in synonymes) if s and s.lower() != terme.lower()][:MAX_SYNONYMES]
        propres.append({"terme": terme, "synonymes": synonymes, "obligatoire": m.get("obligatoire") is True})
        if len(propres) >= MAX_MOTS_CLES:
            break
    return {"poste": poste, "titres_proches": titres, "mots_cles": propres}


def _prompt(annonce):
    return "\n".join([
        "Tu prépares la vérification d'un CV par un logiciel de tri de candidatures (ATS).",
        modele.CONSIGNE_DONNEES,
        "Extrais de l'annonce ci-dessous les critères qu'un ATS chercherait dans un CV.",
        "Réponds uniquement par un objet JSON, sans texte autour :",
        '{"poste": "intitulé du poste", "titres_proches": ["intitulés équivalents"], '
        '"mots_cles": [{"terme": "...", "synonymes": ["..."], "obligatoire": true}]}',
        "Règles :",
        "- 8 à 20 mots-clés : compétences techniques, outils, méthodes, certifications, diplômes, langues, "
        "savoir-faire métier. Pas de qualités vagues (« dynamique », « rigoureux »).",
        "- « terme » est écrit exactement comme dans l'annonce.",
        "- « synonymes » : au plus 5 formes équivalentes qu'un recruteur accepterait, dont le sigle ou sa forme "
        "développée (« CI/CD » et « intégration continue »), sans élargir le sens.",
        "- « obligatoire » vaut true seulement si l'annonce l'exige (« requis », « indispensable », « impératif », "
        "« maîtrise exigée », « vous avez… ») ; « apprécié », « un plus », « idéalement » : false.",
        "- « titres_proches » : au plus 3 intitulés de poste équivalents.",
        "",
        modele.donnee("ANNONCE", annonce),
    ])


def extraire(annonce, ask):
    """Premier passage : critères demandés au modèle, puis vérifiés par le code (chaque mot-clé doit figurer dans
    l'annonce, sous son terme ou un synonyme)."""
    brut = modele.demander_json(ask, _prompt(annonce), "critères de l'annonce")
    propres = _nettoyer(brut)
    if propres is None:
        raise ErreurATS("Réponse du modèle illisible (critères de l'annonce) : réessaie plus tard.")
    jetons_annonce = textes.jetons(annonce)
    propres["mots_cles"] = [m for m in propres["mots_cles"] if textes.present(m, annonce, jetons_annonce)]
    if not propres["mots_cles"]:
        raise ErreurATS("Aucun mot-clé exploitable n'a été trouvé dans l'annonce.")
    return {"version": VERSION, "annonce": empreinte(annonce), **propres}


def reprendre(criteres, annonce):
    """Passages suivants : les critères renvoyés par l'appelant, vérifiés (forme, et annonce inchangée)."""
    if not isinstance(criteres, dict) or criteres.get("version") != VERSION:
        raise ErreurATS("Critères illisibles : renvoie « criteres » à null pour les extraire de nouveau.")
    if criteres.get("annonce") != empreinte(annonce):
        raise ErreurATS("Les critères fournis ne viennent pas de cette annonce : renvoie « criteres » à null.")
    propres = _nettoyer(criteres)
    if propres is None or not propres["mots_cles"]:
        raise ErreurATS("Critères illisibles : renvoie « criteres » à null pour les extraire de nouveau.")
    return {"version": VERSION, "annonce": criteres["annonce"], **propres}
