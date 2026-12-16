"""Vérification d'un CV Word pour une annonce : entrée validée, lecture du .docx, critères, note, corrections.

Rien n'est écrit nulle part (ni disque, ni base, ni journal) : tout reste en mémoire le temps de l'appel.
"""
import base64
import binascii

from agent_ats import corrections, criteres as criteres_mod, lecture_docx, notation
from agent_ats.erreurs import ErreurATS

MAX_ANNONCE = 60_000
MAX_PARAGRAPHES, MAX_TEXTE_PARAGRAPHE = 1000, 5000
MAX_FAITS, MAX_TEXTE_FAIT = 500, 3000
MAX_REFUS, MAX_RAISON = 200, 1000
MAX_BASE64 = 14_000_000


def _ident(valeur, quoi):
    if isinstance(valeur, bool) or not isinstance(valeur, (str, int)) or str(valeur).strip() == "":
        raise ErreurATS(f"« {quoi} » : chaque élément doit avoir un identifiant « id » (texte ou nombre).")
    return valeur


def _liste(demande, cle, maximum):
    valeur = demande.get(cle)
    if valeur is None:
        return []
    if not isinstance(valeur, list) or not all(isinstance(x, dict) for x in valeur):
        raise ErreurATS(f"« {cle} » doit être une liste d'objets.")
    if len(valeur) > maximum:
        raise ErreurATS(f"« {cle} » : {maximum} éléments au plus.")
    return valeur


def _texte(valeur, quoi, maximum):
    if not isinstance(valeur, str):
        raise ErreurATS(f"« {quoi} » : chaque élément doit avoir un texte.")
    if len(valeur) > maximum:
        raise ErreurATS(f"« {quoi} » : un texte dépasse {maximum} caractères.")
    return valeur


def _docx(valeur):
    if not isinstance(valeur, str) or not valeur.strip():
        raise ErreurATS("« docx » manquant : le CV Word, encodé en base64.")
    if len(valeur) > MAX_BASE64:
        raise ErreurATS(f"Le CV Word dépasse {lecture_docx.MAX_DOCX // 1_000_000} Mo.")
    if valeur.lstrip().startswith("data:") and "," in valeur:
        valeur = valeur.split(",", 1)[1]
    try:
        return base64.b64decode("".join(valeur.split()), validate=True)
    except (binascii.Error, ValueError):
        raise ErreurATS("« docx » n'est pas un base64 valide.") from None


def valider(demande):
    """Entrée vérifiée et normalisée ; ErreurATS avec un message qui ne cite jamais le contenu reçu."""
    if not isinstance(demande, dict):
        raise ErreurATS("La demande doit être un objet JSON.")
    octets = _docx(demande.get("docx"))
    annonce = demande.get("annonce")
    if not isinstance(annonce, str) or not annonce.strip():
        raise ErreurATS("« annonce » manquante : le texte de l'annonce.")
    if len(annonce) > MAX_ANNONCE:
        raise ErreurATS(f"« annonce » dépasse {MAX_ANNONCE} caractères.")
    paragraphes, vus = [], set()
    for p in _liste(demande, "paragraphes", MAX_PARAGRAPHES):
        ident = _ident(p.get("id"), "paragraphes")
        if str(ident) in vus:
            raise ErreurATS("« paragraphes » : deux paragraphes ont le même identifiant.")
        vus.add(str(ident))
        paragraphes.append({"id": ident, "texte": _texte(p.get("texte"), "paragraphes", MAX_TEXTE_PARAGRAPHE),
                            "modifiable": p.get("modifiable") is True})
    faits = [{"id": _ident(f.get("id"), "faits"), "texte": _texte(f.get("texte"), "faits", MAX_TEXTE_FAIT)}
             for f in _liste(demande, "faits", MAX_FAITS)]
    refus = []
    for r in _liste(demande, "refus", MAX_REFUS):
        raison = r.get("raison")
        refus.append({"id": _ident(r.get("id"), "refus"),
                      "raison": raison[:MAX_RAISON] if isinstance(raison, str) else ""})
    criteres = demande.get("criteres")
    if criteres is not None and not isinstance(criteres, dict):
        raise ErreurATS("« criteres » doit être null (premier passage) ou l'objet renvoyé par le passage précédent.")
    return octets, annonce, paragraphes, faits, criteres, refus


def _resume(note, note_max, retenues, gain_total, alertes, absents_sans_fait, obligatoires):
    phrases = [f"Note ATS : {note}/100 (atteignable sans rien inventer : {note_max}/100)."]
    if retenues:
        phrases.append(f"{len(retenues)} correction(s) proposée(s), +{gain_total} point(s) si toutes sont appliquées.")
    else:
        phrases.append("Aucune correction prouvée par les faits à proposer.")
    if alertes:
        phrases.append(f"{len(alertes)} alerte(s) sur le modèle Word (lisibilité).")
    if absents_sans_fait:
        liste = ", ".join(f"{t} (obligatoire)" if t in obligatoires else t for t in absents_sans_fait)
        phrases.append(f"Absent du CV et des faits, donc à ne pas ajouter : {liste}.")
    return " ".join(phrases)


def verifier(demande, ask):
    """Vérifie le CV Word pour l'annonce : note ATS sur 100, note atteignable, détails, critères (à renvoyer aux
    passages suivants), corrections prouvées par des faits et alertes sur le modèle Word. N'écrit nulle part."""
    octets, annonce, paragraphes, faits, criteres, refus = valider(demande)
    lu = lecture_docx.lire(octets)
    if not paragraphes:   # sans paragraphes fournis : ceux du corps, lus dans le .docx, non modifiables
        paragraphes = [{"id": f"p{i}", "texte": t, "modifiable": False}
                       for i, t in enumerate((t for t in lu["corps"] if t.strip()), 1)]
    if criteres is None:
        criteres = criteres_mod.extraire(annonce, ask)
    else:
        criteres = criteres_mod.reprendre(criteres, annonce)

    analyse = notation.contenu(paragraphes, criteres, lu["masque"])
    lisibilite, alertes = notation.lisibilite(lu)
    note_redaction, remarques, propositions = corrections.juger(ask, criteres, analyse, paragraphes, faits, refus)
    if note_redaction is None:
        raise ErreurATS("Réponse du modèle illisible (rédaction) : réessaie plus tard.")
    retenues = corrections.filtrer(propositions, paragraphes, faits, refus, criteres, lu["masque"])

    details = {**analyse, "lisibilite": lisibilite,
               "redaction": {"points": note_redaction, "max": notation.MAX["redaction"], "remarques": remarques}}
    note = sum(details[c]["points"] for c in notation.MAX)
    avec_toutes = notation.points_contenu(
        notation.contenu(corrections.appliquer(paragraphes, retenues), criteres, lu["masque"]))
    gain_total = max(avec_toutes - notation.points_contenu(analyse), 0)
    possible = notation.atteignable(paragraphes, criteres, faits, analyse)
    note_max = min(100, max(sum(possible.values()), note + gain_total))
    details["note_max"] = possible

    prouves = corrections.mots_cles_prouves(criteres, faits)
    absents = analyse["mots_cles"]["absents"]
    details["mots_cles"]["absents_prouves_par_des_faits"] = [t for t in absents if prouves.get(t)]
    details["mots_cles"]["absents_sans_fait"] = [t for t in absents if not prouves.get(t)]
    return {
        "resume": _resume(note, note_max, retenues, gain_total, alertes, details["mots_cles"]["absents_sans_fait"],
                          set(analyse["mots_cles"]["obligatoires_absents"])),
        "note": note,
        "note_max": note_max,
        "details": details,
        "criteres": criteres,
        "corrections": retenues,
        "alertes_modele": alertes,
    }
