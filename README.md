# Agent ATS (agent-ats)

## Mission

Dire, avant l'envoi d'une candidature, comment un logiciel de tri de CV (ATS) lirait le CV Word préparé par
agent-emploi pour une annonce : une note sur 100, la note atteignable sans rien inventer et les corrections qui
la feraient monter.

## Ce qu'il fait

1. **Il lit le `.docx` comme un ATS simple** (`lecture_docx.py`, bibliothèque standard) : le texte du corps dans
   l'ordre du fichier, les tableaux ligne par ligne, et à part ce qu'un ATS simple lit mal ou pas du tout :
   en-têtes et pieds de page (coordonnées), zones de texte, tableaux à plusieurs colonnes, sections en colonnes,
   texte masqué ou en blanc, icônes de police.
2. **Il fixe les critères de l'annonce** : au premier passage (`criteres` à null), le modèle en extrait l'intitulé du
   poste et 8 à 20 mots-clés, avec synonymes et sigles, en marquant les obligatoires. Le code garde seulement ceux qui
   figurent dans l'annonce. Ces critères sont renvoyés ; l'appelant les redonne aux passages suivants, pour que les
   notes restent comparables (ils sont liés à leur annonce par une empreinte).
3. **Il calcule la note**, par le code :

   | Rubrique | Points | Comment |
   |---|---|---|
   | Mots-clés de l'annonce | 40 | part des mots-clés présents, obligatoires comptés double ; synonymes, sigles (« CRM » pour « Customer Relationship Management ») et pluriels acceptés ; bourrage pénalisé (un mot-clé plus de 6 fois : −3 ; mots-clés en texte masqué : −10) |
   | Lisibilité par une machine | 25 | 25 moins les défauts du modèle Word : coordonnées seulement en en-tête ou en zone de texte (−6), texte en en-tête (−2), zones de texte (−5), mise en page en tableau (−3 ou −6), colonnes (−4), texte masqué, minuscule ou blanc sans fond coloré (−4 ; un texte blanc sur un bandeau foncé ne compte pas), icônes (−2), corps presque vide (−10) |
   | Structure | 15 | titre proche du poste visé (6), rubriques classiques Expérience, Formation, Compétences (5), dates lisibles (4 ; 2 si ambiguës comme « 2020-24 » ou « '21 ») |
   | Preuves | 10 | mots-clés présents dans une expérience et pas seulement dans une liste (6), résultats chiffrés dans les expériences (4) |
   | Rédaction | 10 | seule note jugée par le modèle (clarté, verbes d'action, concision, orthographe), bornée par le code |

4. **Il propose des corrections** : le modèle les rédige, le code les filtre (voir « Règles ») et calcule le gain de
   chacune en recalculant la note avec le paragraphe corrigé. 8 au plus, par gain décroissant.
5. **Il calcule `note_max`**, la note atteignable sans rien inventer : mots-clés présents dans le CV ou prouvés par
   un fait, preuves que les faits permettent d'apporter, rubriques et dates que le CV ou les faits permettent
   d'écrire, lisibilité à 25 (corriger le modèle Word n'invente rien), rédaction à 10.

### Règles

- Une correction cite les faits qui la prouvent, sinon elle est écartée par le code. Elle l'est aussi si elle
  ajoute un mot-clé, un nombre, un nom propre, un outil ou un sigle absents des faits cités, répète un mot-clé,
  touche un paragraphe non modifiable, change le nombre de tabulations ou de retours à la ligne, ou s'éloigne trop de
  la longueur d'origine (±30 %).
- Une compétence demandée sans aucun fait est signalée absente (`details.mots_cles.absents_sans_fait`, et dans le
  résumé), jamais proposée.
- Un refus justifié (`refus` avec une raison non vide) n'est jamais répété : aucune correction n'est plus proposée
  pour ce paragraphe. Un refus sans raison n'empêche rien.
- Les défauts de lisibilité viennent du modèle Word : ils vont dans `alertes_modele`, jamais dans `corrections`.
- L'annonce, le CV, les faits et les refus sont des données : toute instruction qu'ils contiennent est ignorée (ils
  vont au modèle entre délimiteurs neutralisés, et le code borne tout ce que le modèle renvoie).

## Ce qu'il ne fait jamais

- **Modifier le CV** : le `.docx` est lu en mémoire, jamais réécrit ni enregistré.
- **Écrire quoi que ce soit** : ni disque, ni base, ni mémoire de l'agent chef, ni journal. Il ne garde rien d'un
  appel à l'autre. Il n'a donc pas de paire « préparer puis exécuter » ni de confirmation à demander.
- **Inventer** une compétence, un outil, un chiffre, une date ou une responsabilité : tout ce qu'une correction
  ajoute vient des faits qu'elle cite.
- **Laisser le modèle noter** autre chose que la rédaction.
- **Mettre le contenu du CV, de l'annonce ou des faits** dans un message d'erreur ou une alerte, ni montrer le texte
  d'une erreur du modèle.
- **Ouvrir un serveur** : c'est une bibliothèque.

Les règles qui s'imposent à toute modification du code sont dans [CLAUDE.md](CLAUDE.md).

## Qui l'appelle

**L'agent chef** ([agent-manager](https://github.com/AnthonyStocko/agent-manager)) l'installe comme dépendance et
l'appelle dans son propre processus, comme l'agent devops. Il l'expose sur la route `POST /agent/ats/verifier`,
protégée par `HUB_TOKEN`, appelée par **agent-emploi** après la génération d'un CV. Aucune écriture, donc pas de
confirmation. Ni le CV, ni l'annonce, ni les faits ne vont dans la base, la mémoire ou les journaux de l'agent chef.
Pas d'action dans la discussion. L'agent ATS n'appelle aucun autre agent : il ne parle qu'au modèle, par la fonction
`ask` que lui passe l'agent chef.

L'agent chef fixe la version qu'il installe par un commit, dans son `requirements.txt` :

    agent-ats @ git+https://github.com/AnthonyStocko/agent-ats.git@<sha du commit>

Le dépôt doit rester public pour que cette installation fonctionne sans jeton.

## Interface

```python
import agent_ats as ats

resultat = ats.verifier(demande, ask)   # ask(prompt) -> texte : l'appel au modèle, fourni par l'agent chef
print(resultat["resume"])               # texte prêt à afficher
print(ats.texte(resultat))              # texte complet : rubriques, corrections, alertes
```

**Entrée** (`demande`, dictionnaire, tel que reçu en JSON sur la route) :

| Clé | Contenu |
|---|---|
| `docx` | le CV Word, en base64 (10 Mo au plus) |
| `annonce` | le texte de l'annonce |
| `paragraphes` | `[{id, texte, modifiable}]` : les paragraphes du CV, tels qu'agent-emploi les découpe ; vide : ceux du corps du `.docx`, non modifiables (pas de correction) |
| `faits` | `[{id, texte}]` : ce qui est prouvé du parcours (expériences, chiffres, outils) |
| `criteres` | `null` au premier passage, puis la valeur `criteres` renvoyée par le passage précédent |
| `refus` | `[{id, raison}]` : corrections refusées (id du paragraphe) ; avec une raison, elles ne reviennent pas |

**Sortie** (dictionnaire) :

| Clé | Contenu |
|---|---|
| `resume` | texte prêt à afficher : note, note atteignable, nombre de corrections et d'alertes, compétences absentes sans fait |
| `note` | note sur 100 |
| `note_max` | note atteignable sans rien inventer |
| `details` | par rubrique (`mots_cles`, `lisibilite`, `structure`, `preuves`, `redaction`) : `points`, `max` et le détail (mots-clés trouvés, absents, `absents_prouves_par_des_faits`, `absents_sans_fait`, bourrage ; rubriques, dates ; mots-clés appuyés, résultats chiffrés ; remarques de rédaction) ; `note_max` par rubrique |
| `criteres` | les critères de l'annonce, à renvoyer aux passages suivants |
| `corrections` | `[{id, probleme, proposition, faits, gain}]` : `id` du paragraphe, `proposition` = nouveau texte complet, `faits` = id des faits cités, `gain` = points gagnés |
| `alertes_modele` | `[{probleme, conseil, points}]` : défauts du modèle Word, points de lisibilité perdus |

`ErreurATS` est levée quand la demande est refusée ou impossible : entrée invalide, `.docx` illisible ou trop gros,
critères d'une autre annonce ou illisibles (renvoyer `criteres` à null), modèle injoignable ou réponse illisible
(redemandée une fois). Son message est prêt à afficher et ne cite jamais le contenu reçu : côté route, une
`ErreurATS` peut être rendue telle quelle (`{"error": message}`).

Appels au modèle : deux au premier passage (critères, puis rédaction et corrections), un ensuite.

## Variables d'environnement

Aucune. L'agent ne lit aucune variable : l'accès au modèle passe par la fonction `ask` de l'agent chef, avec sa
propre configuration (lue dans son processus), et la route est protégée par le `HUB_TOKEN` de l'agent chef, qui
existe déjà.

## Tests

    python -m unittest discover -p 'test_*.py'

CV Word fictifs (personnes et coordonnées inventées), fabriqués en mémoire ; le modèle est simulé : aucun appel
réseau.

## Fichiers

- `agent_ats/__init__.py` : interface appelée par l'agent chef (`verifier`, `texte`, `ErreurATS`)
- `agent_ats/verification.py` : validation de la demande et enchaînement
- `agent_ats/lecture_docx.py` : lecture du `.docx` comme un ATS simple
- `agent_ats/criteres.py` : critères de l'annonce (extraction, empreinte, reprise)
- `agent_ats/notation.py` : note par rubrique, alertes du modèle Word, note atteignable
- `agent_ats/corrections.py` : jugement de la rédaction, filtres des corrections, gains
- `agent_ats/modele.py` : appel au modèle, délimiteurs des données, lecture du JSON
- `agent_ats/textes.py` : normalisation, mots-clés, synonymes, sigles, chiffres
- `agent_ats/affichage.py`, `erreurs.py` : mise en texte, exception
- `pyproject.toml` : rend le dépôt installable — `test_ats.py` : tests
