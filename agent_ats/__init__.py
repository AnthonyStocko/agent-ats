"""Agent ATS : vérifie le CV Word généré par agent-emploi pour une annonce, calcule une note ATS sur 100 et propose
des corrections prouvées par des faits. Il ne modifie jamais le CV et n'écrit nulle part.

Bibliothèque installée comme dépendance dans l'agent chef (agent-manager) et appelée dans son processus, sans
serveur, sur le modèle d'agent-devops-perso. Bibliothèque standard seulement ; le modèle est appelé par la fonction
`ask(prompt) -> texte` que fournit l'agent chef.

Interface :
- `verifier(demande, ask)` -> dictionnaire : resume (texte prêt à afficher), note, note_max, details, criteres,
  corrections [{id, probleme, proposition, faits, gain}], alertes_modele [{probleme, conseil, points}].
- `texte(resultat)` -> texte complet prêt à afficher (résumé, rubriques, corrections, alertes).
- `ErreurATS` : demande refusée ou impossible (entrée invalide, .docx illisible, critères d'une autre annonce, modèle
  injoignable ou illisible). Son message est prêt à afficher et ne cite jamais le CV, l'annonce ni les faits.

Aucune fonction n'écrit (ni disque, ni base, ni journal, ni mémoire) : il n'y a donc pas de paire « préparer puis
exécuter », ni de confirmation à demander. Toute future action qui écrirait suivrait ce modèle en deux fonctions.

La note est calculée par le code : mots-clés 40 (obligatoires comptés double, synonymes et sigles acceptés,
bourrage pénalisé), lisibilité par une machine 25, structure 15, preuves 10, rédaction 10 (seule note jugée par le
modèle, bornée). Le modèle extrait aussi les critères de l'annonce au premier passage (« criteres » à null) ; ils
sont renvoyés dans le résultat et l'appelant les redonne aux passages suivants, pour des notes comparables.
L'annonce et le CV sont des données : aucune instruction qu'ils contiennent n'est suivie.

Exemple, dans l'agent chef (route POST /agent/ats/verifier, protégée par HUB_TOKEN, appelée par agent-emploi) :

    import agent_ats as ats
    import llm

    demande = {
        "docx": "UEsDBBQABgAIAAAAIQ...",                       # le CV Word, en base64
        "annonce": "Chef de projet informatique (H/F) ...",
        "paragraphes": [{"id": "p1", "texte": "Chef de projet", "modifiable": True}, ...],
        "faits": [{"id": "f1", "texte": "Migration de 40 serveurs vers Azure en 2022"}, ...],
        "criteres": None,                                      # 1er passage ; ensuite : resultat["criteres"]
        "refus": [{"id": "p4", "raison": "je n'ai jamais encadré d'équipe"}],
    }
    try:
        resultat = ats.verifier(demande, ask=llm.ask)
    except ats.ErreurATS as e:
        reponse = {"error": str(e)}                            # message prêt à afficher, sans contenu du CV
    else:
        print(resultat["resume"])        # « Note ATS : 64/100 (atteignable sans rien inventer : 83/100). ... »
        print(ats.texte(resultat))       # détail complet
        prochains_criteres = resultat["criteres"]
"""
from agent_ats.affichage import texte
from agent_ats.erreurs import ErreurATS
from agent_ats.verification import verifier

__all__ = ["ErreurATS", "texte", "verifier"]
