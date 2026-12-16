"""Exception de l'agent ATS."""


class ErreurATS(Exception):
    """Demande refusée ou impossible (entrée invalide, .docx illisible, modèle injoignable ou réponse illisible).

    Son message est prêt à afficher : il ne contient jamais le texte du CV, de l'annonce ou des faits, ni le texte
    d'une erreur du modèle."""
