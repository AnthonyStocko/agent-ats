"""Normalisation du texte et recherche des mots-clés (synonymes, sigles, pluriels simples), sans modèle."""
import re
import unicodedata

# Mots vides ignorés quand on compare un titre au poste visé
MOTS_VIDES = {"de", "du", "des", "la", "le", "les", "l", "d", "et", "en", "a", "au", "aux", "un", "une", "pour",
              "par", "sur", "avec", "h", "f", "hf", "fh", "of", "the", "and", "in", "for", "x"}

_SEPARATEURS = re.compile(r"[^a-z0-9+#.]+")
_ANNEE = re.compile(r"\b(?:19|20)\d{2}\b")


def sans_accents(texte):
    decompose = unicodedata.normalize("NFKD", texte or "")
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _racine(mot):
    """Pluriel simple retiré, des deux côtés de la comparaison (« projets » = « projet »)."""
    if len(mot) > 3 and mot.endswith("s") and not mot.endswith("ss"):
        return mot[:-1]
    return mot


def jetons(texte):
    """Mots normalisés : minuscules, sans accents, pluriel simple retiré ; « C++ », « C# », « .NET » gardés."""
    brut = _SEPARATEURS.sub(" ", sans_accents(texte).lower())
    out = []
    for mot in brut.split():
        mot = mot.rstrip(".")
        if mot.startswith(".") and not re.match(r"^\.[a-z]", mot):
            mot = mot.lstrip(".")
        if mot:
            out.append(_racine(mot))
    return out


def _contient(sequence, motif):
    n = len(motif)
    if not n:
        return 0
    return sum(1 for i in range(len(sequence) - n + 1) if sequence[i:i + n] == motif)


def sigle_derive(terme):
    """Sigle tiré d'un terme d'au moins trois mots significatifs (« Customer Relationship Management » -> « CRM »)."""
    mots = [m for m in re.split(r"[\s\-/']+", sans_accents(terme)) if m and m.lower() not in MOTS_VIDES]
    if len(mots) < 3 or not all(m[0].isalpha() for m in mots):
        return ""
    return "".join(m[0].upper() for m in mots)


def variantes(mot_cle):
    """Toutes les formes acceptées d'un mot-clé : terme, synonymes et sigles."""
    formes = [mot_cle["terme"], *mot_cle.get("synonymes", [])]
    sigle = sigle_derive(mot_cle["terme"])
    if sigle:
        formes.append(sigle)
    vues, out = set(), []
    for f in formes:
        cle = f.strip().lower()
        if cle and cle not in vues:
            vues.add(cle)
            out.append(f.strip())
    return out


def _occurrences_forme(forme, texte, jetons_texte):
    """Nombre d'occurrences d'une forme. Les formes très courtes (« R », « Go ») et les sigles en capitales se
    comparent à la casse près, mot entier, pour éviter les faux positifs."""
    compacte = forme.strip()
    if len(compacte) <= 2 or (compacte.isupper() and compacte.isalpha() and len(compacte) <= 6):
        return len(re.findall(r"(?<![\w+#])" + re.escape(compacte) + r"(?![\w+#])", texte or ""))
    motif = jetons(compacte)
    if not motif:
        return 0
    n = _contient(jetons_texte, motif)
    if not n and len(motif) > 1:   # « front-end » = « frontend »
        n = jetons_texte.count("".join(motif))
    return n


def _incluse(courte, longue):
    n = len(courte)
    return 0 < n < len(longue) and any(longue[i:i + n] == courte for i in range(len(longue) - n + 1))


def occurrences(mot_cle, texte, jetons_texte=None):
    """Nombre d'occurrences du mot-clé (toutes formes confondues) dans le texte. Une forme contenue dans une autre
    (« Azure » dans « Microsoft Azure ») n'est pas comptée deux fois."""
    jt = jetons(texte) if jetons_texte is None else jetons_texte
    formes = [(jetons(f), _occurrences_forme(f, texte, jt)) for f in variantes(mot_cle)]
    total = 0
    for motif, n in formes:
        n -= sum(m for autre, m in formes if _incluse(motif, autre))
        total += max(n, 0)
    return total


def present(mot_cle, texte, jetons_texte=None):
    return occurrences(mot_cle, texte, jetons_texte) > 0


def nombres(texte):
    """Nombres écrits dans le texte (« 12 », « 3,5 », « 40 % »…), sous forme de chaînes normalisées."""
    return {n.replace(",", ".").replace(" ", "") for n in re.findall(r"\d+(?:[.,]\d+)?", texte or "")}


def sans_dates(texte):
    """Texte sans les dates (années, mois/année, jours) : reste les chiffres des résultats."""
    t = re.sub(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b", " ", texte or "")
    t = re.sub(r"\b\d{1,2}[/.-](?:19|20)\d{2}\b", " ", t)
    t = re.sub(r"\b\d{1,2}/\d{2}\b", " ", t)
    t = _ANNEE.sub(" ", t)
    t = re.sub(r"'\d{2}\b", " ", t)
    return t


def a_un_resultat_chiffre(texte):
    """Vrai si le texte contient un chiffre qui n'est pas une date (« 12 projets », « -30 % », « 2 M€ »)."""
    return bool(re.search(r"\d", sans_dates(texte)))


def a_une_annee(texte):
    return bool(_ANNEE.search(texte or ""))


_MOT_BRUT = re.compile(r"[^\s,;:()«»\"'’/]+")
_FIN_DE_PHRASE = set(".!?:;\t\n•–—-")


def sigles_possibles(texte):
    """Sigles formés par les initiales de 2 à 5 mots significatifs consécutifs (« système d'information » -> SI)."""
    mots = [m for m in re.split(r"[\s\-/'’,.;:()]+", sans_accents(texte)) if m and m.lower() not in MOTS_VIDES]
    out = set()
    for i in range(len(mots)):
        for n in range(2, 6):
            if i + n <= len(mots):
                out.add("".join(m[0] for m in mots[i:i + n]).upper())
    return out


def termes_marques(texte):
    """Mots qui désignent un nom propre, un outil ou un sigle : capitale hors début de phrase, au moins deux
    capitales, ou chiffre, « + » ou « # » dans le mot (« Kubernetes », « AWS », « ISO27001 », « C++ »)."""
    out = []
    for m in _MOT_BRUT.finditer(texte or ""):
        mot = m.group().strip(".-–—!?")
        if not mot or not re.search(r"[A-Za-zÀ-ÿ]", mot):
            continue
        capitales = sum(c.isupper() for c in mot)
        avant = texte[:m.start()].rstrip(" \u00a0")
        debut = not avant or avant[-1] in _FIN_DE_PHRASE
        if capitales >= 2 or re.search(r"[\d+#]", mot) or (mot[0].isupper() and not debut):
            out.append(mot)
    return out
