"""Rédaction et corrections : le modèle juge la rédaction et propose des corrections ; le code écarte toute
correction qui ne cite pas les faits qui la prouvent, qui ajoute un mot-clé, un chiffre, un nom propre, un outil ou
un sigle absents de ces faits, qui touche un paragraphe non modifiable ou qui répète un refus justifié, puis calcule le gain de chacune.
"""
from agent_ats import modele, notation, textes

MAX_CORRECTIONS = 8
MAX_PROPOSITIONS = 15           # propositions du modèle examinées
ECART_LONGUEUR = 0.3            # la proposition garde une longueur proche (±30 %, 20 caractères au moins)
REPETITION_MAX = 2              # un mot-clé au plus deux fois dans un même paragraphe proposé
MAX_REMARQUES = 3
MAX_TEXTE = 300


def _court(valeur, limite=MAX_TEXTE):
    return " ".join(valeur.split())[:limite] if isinstance(valeur, str) else ""


def refus_justifies(refus):
    """Identifiants des paragraphes dont une correction a été refusée avec une raison."""
    return {str(r["id"]) for r in refus if r["raison"].strip()}


def _prompt(criteres, analyse, paragraphes, faits, refus, prouves):
    mots = criteres["mots_cles"]
    absents = [m for m in mots if m["terme"] in analyse["mots_cles"]["absents"]]
    a_ajouter = [{"mot_cle": m["terme"], "obligatoire": m["obligatoire"], "faits": prouves[m["terme"]]}
                 for m in absents if prouves.get(m["terme"])]
    interdits = [m["terme"] for m in absents if not prouves.get(m["terme"])]
    a_appuyer = [{"mot_cle": t, "faits": prouves.get(t, [])} for t in analyse["preuves"]["mots_cles_sans_experience"]]
    refuses = [{"id": r["id"], "raison": r["raison"]} for r in refus if r["raison"].strip()]
    return "\n".join([
        "Tu relis un CV pour qu'il passe mieux un logiciel de tri de candidatures (ATS), sans jamais rien inventer.",
        modele.CONSIGNE_DONNEES,
        "1. Juge la rédaction du CV sur 10 : clarté, verbes d'action, concision, cohérence des temps, orthographe.",
        "2. Propose au plus 12 corrections de paragraphes, les plus utiles d'abord.",
        "Réponds uniquement par un objet JSON, sans texte autour :",
        '{"redaction": {"note": 7, "remarques": ["au plus 3 remarques courtes"]}, '
        '"corrections": [{"id": "id du paragraphe", "probleme": "ce qui coince, en une phrase", '
        '"proposition": "nouveau texte complet du paragraphe", "faits": ["id des faits qui prouvent la correction"]}]}',
        "Règles des corrections :",
        "- seulement des paragraphes dont « modifiable » vaut true ; « proposition » remplace tout le paragraphe, "
        "dans la même langue, avec une longueur proche et le même nombre de tabulations et de retours à la ligne ;",
        "- chaque correction cite dans « faits » les identifiants des faits qui prouvent ce qu'elle dit ; n'ajoute "
        "aucune compétence, aucun outil, aucun chiffre, aucune date ni aucune responsabilité absents de ces faits ;",
        "- ne propose jamais les mots-clés de « absents_sans_fait » : ils sont signalés absents à la candidate, pas "
        "ajoutés ;",
        "- ne refais pas une correction refusée pour une raison donnée (« refus ») ;",
        "- pas de bourrage : un mot-clé une fois par paragraphe, dans une phrase naturelle ;",
        "- priorités : mots-clés obligatoires prouvés par un fait, mots-clés appuyés par une expérience, résultats "
        "chiffrés tirés des faits, titre proche du poste visé, intitulés de rubriques classiques (« Expérience "
        "professionnelle », « Formation », « Compétences »), dates lisibles (« 03/2021 – 06/2023 »).",
        "",
        modele.donnee("POSTE_ET_MOTS_CLES", {"poste": criteres["poste"],
                                             "mots_cles": [{"terme": m["terme"], "synonymes": m["synonymes"],
                                                            "obligatoire": m["obligatoire"]} for m in mots]}),
        modele.donnee("ANALYSE", {"absents_prouves_par_des_faits": a_ajouter, "absents_sans_fait": interdits,
                                  "presents_sans_experience": a_appuyer,
                                  "rubriques_manquantes": analyse["structure"]["rubriques_manquantes"],
                                  "dates": analyse["structure"]["dates"]}),
        modele.donnee("CV", [{"id": p["id"], "texte": p["texte"], "modifiable": p["modifiable"]} for p in paragraphes]),
        modele.donnee("FAITS", [{"id": f["id"], "texte": f["texte"]} for f in faits]),
        modele.donnee("REFUS", refuses),
    ])


def mots_cles_prouves(criteres, faits):
    """{terme: [id des faits qui contiennent le mot-clé ou un de ses synonymes]}"""
    out = {}
    for m in criteres["mots_cles"]:
        out[m["terme"]] = [f["id"] for f in faits if textes.present(m, f["texte"])]
    return out


def juger(ask, criteres, analyse, paragraphes, faits, refus):
    """Appel au modèle : (note de rédaction bornée, remarques, propositions brutes)."""
    prouves = mots_cles_prouves(criteres, faits)
    brut = modele.demander_json(ask, _prompt(criteres, analyse, paragraphes, faits, refus, prouves),
                                "rédaction et corrections")
    redaction = brut.get("redaction") if isinstance(brut.get("redaction"), dict) else {}
    try:
        note = float(redaction.get("note"))
        note = notation.arrondi(note, notation.MAX["redaction"])
    except (TypeError, ValueError, OverflowError):
        note = None
    remarques = redaction.get("remarques") if isinstance(redaction.get("remarques"), list) else []
    remarques = [r for r in (_court(x) for x in remarques) if r][:MAX_REMARQUES]
    propositions = brut.get("corrections") if isinstance(brut.get("corrections"), list) else []
    return note, remarques, propositions[:MAX_PROPOSITIONS]


def _ecart_raisonnable(origine, proposition):
    marge = max(len(origine) * ECART_LONGUEUR, 20)
    return abs(len(proposition) - len(origine)) <= marge


def _invente(origine, proposition, cites, criteres):
    """Vrai si la proposition ajoute un mot-clé, un nombre, un nom propre, un outil ou un sigle que les faits cités
    ne contiennent pas, ou répète un mot-clé (bourrage)."""
    texte_faits = "\n".join(f["texte"] for f in cites)
    jt_faits = textes.jetons(texte_faits)
    jt_prop, jt_orig = textes.jetons(proposition), textes.jetons(origine)
    for m in criteres["mots_cles"]:
        n = textes.occurrences(m, proposition, jt_prop)
        if n > REPETITION_MAX and n > textes.occurrences(m, origine, jt_orig):
            return True
        if n and not textes.present(m, origine, jt_orig) and not textes.present(m, texte_faits, jt_faits):
            return True
    nouveaux = textes.nombres(proposition) - textes.nombres(origine)
    if nouveaux - textes.nombres(texte_faits):
        return True
    # Nom propre, outil ou sigle nouveau (même hors des mots-clés de l'annonce) : il doit venir des faits cités,
    # ou être le sigle de mots déjà écrits (« système d'information » -> « SI »).
    connus = set(jt_orig) | set(jt_faits)
    sigles = textes.sigles_possibles(origine) | textes.sigles_possibles(texte_faits)
    for terme in textes.termes_marques(proposition):
        forme = textes.jetons(terme)
        if forme and not set(forme) <= connus and terme.upper() not in sigles:
            return True
    return False


def filtrer(propositions, paragraphes, faits, refus, criteres, masque=()):
    """Corrections retenues : prouvées par des faits cités, sans invention, au plus 8, par gain décroissant."""
    par_id = {str(p["id"]): p for p in paragraphes}
    faits_par_id = {str(f["id"]): f for f in faits}
    refuses = refus_justifies(refus)
    base = notation.points_contenu(notation.contenu(paragraphes, criteres, masque))
    retenues = {}
    for rang, brut in enumerate(propositions):
        if not isinstance(brut, dict):
            continue
        ident = str(brut.get("id", ""))
        paragraphe = par_id.get(ident)
        proposition = brut.get("proposition")
        if paragraphe is None or not paragraphe["modifiable"] or ident in refuses:
            continue
        if not isinstance(proposition, str) or not proposition.strip():
            continue
        origine = paragraphe["texte"]
        if proposition.strip() == origine.strip() or not _ecart_raisonnable(origine, proposition):
            continue
        if proposition.count("\t") != origine.count("\t") or proposition.count("\n") != origine.count("\n"):
            continue
        cites_bruts = brut.get("faits") if isinstance(brut.get("faits"), list) else []
        cites = []
        for x in cites_bruts:
            f = faits_par_id.get(str(x))
            if f is not None and f not in cites:
                cites.append(f)
        if not cites or _invente(origine, proposition, cites, criteres):
            continue
        modifies = [dict(p, texte=proposition) if str(p["id"]) == ident else p for p in paragraphes]
        gain = notation.points_contenu(notation.contenu(modifies, criteres, masque)) - base
        if gain < 0:
            continue
        correction = {"id": paragraphe["id"], "probleme": _court(brut.get("probleme")) or "Formulation à renforcer.",
                      "proposition": proposition, "faits": [f["id"] for f in cites], "gain": gain, "_rang": rang}
        if ident not in retenues or gain > retenues[ident]["gain"]:
            retenues[ident] = correction
    tri = sorted(retenues.values(), key=lambda c: (-c["gain"], c["_rang"]))[:MAX_CORRECTIONS]
    for c in tri:
        del c["_rang"]
    return tri


def appliquer(paragraphes, corrections):
    """Paragraphes avec toutes les corrections appliquées (pour la note atteignable)."""
    nouveaux = {str(c["id"]): c["proposition"] for c in corrections}
    return [dict(p, texte=nouveaux.get(str(p["id"]), p["texte"])) for p in paragraphes]
