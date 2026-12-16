"""Lecture du CV Word (.docx) comme un ATS simple : le texte du corps dans l'ordre du fichier (paragraphes, puis
tableaux ligne par ligne), et à part ce qu'un ATS simple lit mal ou pas du tout (en-têtes et pieds de page, zones de
texte, colonnes, texte masqué, symboles d'icônes).

Bibliothèque standard seulement (zipfile, ElementTree). Le document n'est jamais modifié ni écrit sur disque.
"""
import io
import re
import zipfile
import xml.etree.ElementTree as ET
import zlib

from agent_ats.erreurs import ErreurATS

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
MAX_DOCX = 10_000_000            # octets du fichier .docx
MAX_PARTIE = 30_000_000          # une partie de l'archive, décompressée
MAX_TOTAL = 120_000_000          # toute l'archive, décompressée
MAX_ENTREES = 2000
_PARTIES_MARGE = re.compile(r"^word/(header|footer)\d*\.xml$")
_USAGE_PRIVE = re.compile("[-]")   # icônes de polices (Font Awesome, Wingdings…)


def _illisible():
    return ErreurATS("Le CV Word est illisible : ce n'est pas un fichier .docx valide.")


def _lire_parties(octets):
    if len(octets) > MAX_DOCX:
        raise ErreurATS(f"Le CV Word dépasse {MAX_DOCX // 1_000_000} Mo.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(octets))
        noms = archive.namelist()
        if len(noms) > MAX_ENTREES or "word/document.xml" not in noms:
            raise _illisible()
        voulues = ["word/document.xml"] + sorted(n for n in noms if _PARTIES_MARGE.match(n))
        parties, total = {}, 0
        for nom in voulues:
            with archive.open(nom) as f:
                contenu = f.read(MAX_PARTIE + 1)
            total += len(contenu)
            if len(contenu) > MAX_PARTIE or total > MAX_TOTAL:
                raise ErreurATS("Le CV Word est trop volumineux une fois décompressé.")
            if b"<!DOCTYPE" in contenu or b"<!ENTITY" in contenu:
                raise _illisible()
            parties[nom] = ET.fromstring(contenu)
        return parties
    except ErreurATS:
        raise
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError, EOFError, OSError, RuntimeError,
            NotImplementedError, zlib.error):
        raise _illisible() from None


def _active(elem, nom):
    """Propriété booléenne de run (w:vanish…) : présente et pas à « 0 » ni « false »."""
    e = elem.find(W + nom)
    return e is not None and e.get(W + "val", "true").lower() not in ("0", "false", "off")


def _fond_colore(proprietes):
    """Vrai si des propriétés (rPr, pPr, tcPr) posent un fond coloré : ombrage ou surlignage non blanc."""
    if proprietes is None:
        return False
    shd = proprietes.find(W + "shd")
    if shd is not None:
        remplissage = (shd.get(W + "fill") or "").upper()
        if shd.get(W + "themeFill") or remplissage not in ("", "AUTO", "FFFFFF"):
            return True
    surlignage = proprietes.find(W + "highlight")
    return surlignage is not None and (surlignage.get(W + "val") or "none").lower() not in ("none", "white")


def _run_masque(run, fond):
    """Texte qu'un ATS lit et qu'un recruteur ne voit pas : masqué, minuscule, ou blanc sans fond coloré (un texte
    blanc sur un bandeau ou une colonne foncée est lisible : il n'est pas compté)."""
    rpr = run.find(W + "rPr")
    if rpr is None:
        return False
    if _active(rpr, "vanish") or _active(rpr, "specVanish"):
        return True
    couleur = rpr.find(W + "color")
    if (couleur is not None and (couleur.get(W + "val") or "").upper() == "FFFFFF"
            and not fond and not _fond_colore(rpr)):
        return True
    taille = rpr.find(W + "sz")
    try:
        return taille is not None and int(taille.get(W + "val", "24")) <= 4   # demi-points : 2 pt au plus
    except ValueError:
        return False


class _Lecteur:
    def __init__(self, fond_page=False):
        self.fond = fond_page     # fond coloré en cours : page, cellule, paragraphe ou zone de texte
        self.zones_texte = []     # texte de chaque zone de texte
        self.masque = []          # texte en blanc, minuscule ou masqué
        self.symboles = 0         # symboles w:sym et caractères d'icônes
        self.tableaux = []        # {colonnes, caracteres, lignes_multi}

    def paragraphe(self, p):
        morceaux = []
        fond_paragraphe = self.fond or _fond_colore(p.find(W + "pPr"))

        def visiter(e, masque):
            tag = e.tag
            if tag == MC_FALLBACK:     # double d'une zone de texte (VML) : déjà lu dans mc:Choice
                return
            if tag == W + "txbxContent":   # une zone de texte a souvent son propre fond : texte blanc lisible
                avant, self.fond = self.fond, True
                texte = "\n".join(t for t in self.bloc(e) if t.strip())
                self.fond = avant
                if texte.strip():
                    self.zones_texte.append(texte)
                return
            if tag == W + "r":
                masque = _run_masque(e, fond_paragraphe)
            elif tag == W + "t":
                texte = e.text or ""
                morceaux.append(texte)
                if masque and texte.strip():
                    self.masque.append(texte)
                self.symboles += len(_USAGE_PRIVE.findall(texte))
            elif tag == W + "tab":
                morceaux.append("\t")
            elif tag in (W + "br", W + "cr"):
                morceaux.append("\n")
            elif tag == W + "sym":
                self.symboles += 1
            elif tag in (W + "delText", W + "instrText"):
                return
            for enfant in e:
                visiter(enfant, masque)

        visiter(p, False)
        return "".join(morceaux)

    def bloc(self, conteneur):
        """Paragraphes d'un conteneur (corps, cellule, zone de texte), dans l'ordre où un ATS simple les lit."""
        out = []
        for e in conteneur:
            if e.tag == W + "p":
                out.append(self.paragraphe(e))
            elif e.tag == W + "tbl":
                out.extend(self.tableau(e))
            elif e.tag in (W + "sectPr", W + "tblPr", W + "tblGrid"):
                continue
            else:                       # w:sdt, w:sdtContent, w:customXml…
                out.extend(self.bloc(e))
        return out

    def tableau(self, tbl):
        out, colonnes, caracteres, lignes_multi = [], 0, 0, 0
        for ligne in tbl.findall(W + "tr"):    # lignes directes : un tableau imbriqué est lu par sa cellule
            cellules = ligne.findall(W + "tc")
            colonnes = max(colonnes, len(cellules))
            pleines = 0
            for cellule in cellules:
                avant = self.fond
                self.fond = avant or _fond_colore(cellule.find(W + "tcPr"))
                textes = self.bloc(cellule)
                self.fond = avant
                n = sum(len(t.strip()) for t in textes)
                caracteres += n
                pleines += n > 0
                out.extend(textes)
            lignes_multi += pleines >= 2
        self.tableaux.append({"colonnes": colonnes, "caracteres": caracteres, "lignes_multi": lignes_multi})
        return out


def _colonnes_sections(racine):
    plus = 1
    for cols in racine.iter(W + "cols"):
        try:
            plus = max(plus, int(cols.get(W + "num", "1")))
        except ValueError:
            continue
    return plus


def lire(octets):
    """Ce qu'un ATS simple tire du .docx.

    Renvoie un dictionnaire : corps (paragraphes du corps dans l'ordre de lecture, tableaux compris), entete, pied
    (textes des en-têtes et pieds de page), zones_texte, tableaux, colonnes (nombre maximal de colonnes d'une
    section), masque (textes masqués ou en blanc), symboles."""
    parties = _lire_parties(octets)
    racine = parties["word/document.xml"]
    fond_page = racine.find(W + "background")
    lecteur = _Lecteur(fond_page is not None and (fond_page.get(W + "color") or "").upper() not in ("", "AUTO", "FFFFFF"))
    corps_xml = racine.find(W + "body")
    if corps_xml is None:
        raise _illisible()
    corps = lecteur.bloc(corps_xml)
    zones_corps = list(lecteur.zones_texte)
    entete, pied = [], []
    for nom, partie in parties.items():
        if nom == "word/document.xml":
            continue
        lecteur.zones_texte = []
        textes = lecteur.bloc(partie) + lecteur.zones_texte
        (entete if "/header" in nom else pied).extend(t for t in textes if t.strip())
    return {
        "corps": corps,
        "entete": entete,
        "pied": pied,
        "zones_texte": zones_corps,
        "tableaux": lecteur.tableaux,
        "colonnes": _colonnes_sections(racine),
        "masque": lecteur.masque,
        "symboles": lecteur.symboles,
    }
