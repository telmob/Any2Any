# Fidélité des imports Anytype

**[Français](IMPORT-FIDELITE.fr.md) · [English](IMPORT-FIDELITE.en.md)**

Ce document décrit le comportement actuel du convertisseur. Le [guide d’utilisation Anytype](NOTES-TECHNIQUES.fr.md) présente la sélection et les accès. Le [changelog](../CHANGELOG.md) conserve l’historique des changements.

## Propriétés et collections

Les membres d’une collection source reçoivent le supertag de la collection cible. Les propriétés sont écrites dans cette collection. Un supertag de type sert de repli aux objets hors collection lorsque leurs propriétés le nécessitent. Une propriété globale source peut être portée par plusieurs collections cibles sans devenir plusieurs identités source.

Les colonnes déclarées sans valeur sont créées. Les options de choix utilisent les libellés et couleurs du vocabulaire source. `lime` est normalisé vers `green` et `gray` vers `grey`. Lorsqu’une colonne cible existe, les différences de paramètres ou de couleurs sont signalées. Les options manquantes peuvent être ajoutées.

Les paramètres compatibles, notamment la présence d’heure et les options de choix, sont transposés. Les paramètres non appliqués sont archivés dans `xFormat.any2any.sourceSettings` avec un avertissement. Les restrictions de relations sont appliquées seulement lorsque leurs types cibles sont résolus.

Une date avec heure est stockée dans un descripteur datetime, même si la source annonce une simple date. Ce choix est effectué avant l’écriture des valeurs et préserve les tris. Les dates système source nécessaires aux vues sont conservées dans des colonnes distinctes des nouvelles dates de création de la destination.

Les propriétés fichiers/images ne deviennent pas des colonnes texte. Lorsque la récupération est activée, leur contenu est ajouté au début de la page sous le libellé de la propriété. Les images utilisent leur rendu intégré et les autres fichiers un lien de pièce jointe. Cette adaptation figure au bilan.

La comptabilité interne d’Anytype (`source_object`, `template_name_prefill_type` et les autres champs système de la liste interne) n’est jamais importée comme colonne. Ces clés sont reconnues par identifiant, jamais par libellé ni par préfixe : une propriété utilisateur nommée `template_notes`, dont la clé est un identifiant généré, reste importée. Un réglage de template non transposable est signalé dans le bilan.

## Liens et fichiers

Les liens de collections ciblent directement les collections Anytwo. Les collections ne sont pas dupliquées en pages de navigation. Les mentions deviennent des liens inline vers les objets importés. La réécriture des liens internes retire les paramètres et échappements de l’adresse Anytype d’origine.

Les fichiers liés comme objets source sont reconnus, y compris les PDF. Le nom et l’extension sont recherchés dans les métadonnées avant le transfert. Le préfixe technique d’import est retiré lorsqu’il est identifiable et qu’un nom lisible le suit. Les noms constitués uniquement d’un hash sont conservés. Le type MIME CSV est explicitement envoyé comme `text/csv`.

La bibliothèque de fichiers cible est lue une fois par import. La réutilisation d’un fichier existant vérifie le nom normalisé, la taille et le SHA-256 des octets. Les variantes et miniatures sont exclues. Un même fichier source référencé par plusieurs pages réutilise le même transfert dans cet espace. Le bilan détaille les transferts et réutilisations.

Les images emploient le Markdown natif et leurs largeurs en pixels utilisent le marqueur `any:image-width`. Les largeurs relatives sont approximées sur une référence de 720 px, avec le minimum natif de 96 px et un avertissement. Le résultat n’est pas proportionnel à toutes les tailles de fenêtre.

## Vues

Les collections sélectionnées et celles référencées par des vues sont résolues avant la création des pages. Une collection référencée archivée côté source peut recevoir ses propres vues compatibles. Les configurations de collection sont stockées dans les datasets natifs `dataviews` et `views`, avec la table `default` et ses vues ordonnées.

Les filtres ET/OU imbriqués, comparaisons simples, comparaisons de select simple, conditions de vide compatibles, listes `in`/`not_in`/`all_in`, présence et comparaisons texte compatibles sont remappés. Les options et références sont remplacées par leurs identifiants cible. Les tris ascendants/descendants, regroupements, propriétés visibles et ordre des colonnes sont repris lorsque leur configuration est transposable.

Les conditions inconnues, dates relatives, filtres contextuels, tris personnalisés ou règles de vide incompatibles provoquent un refus explicite de la vue concernée. La vue active n’est pas remplacée silencieusement par une vue moins filtrée. Les définitions et erreurs restent dans le bilan JSON.

Les vues inline utilisent l’enveloppe `any:block` de type `inline-view`. Leur configuration principale est stockée sous `<instance>.list`, avec la source, les filtres et le tri dans `query.anyUi`. Elles réutilisent leur collection source ou la collection représentant leur type source. Une source composée de plusieurs collections est refusée.

Les versions compatibles d’Anytwo acceptent les dispositions table et kanban inline. Les clients plus anciens peuvent utiliser une liste de remplacement. Les regroupements et les vues secondaires gardent les limites propres au client. Une collection cible préexistante contenant des objets hors périmètre ne sert pas à élargir silencieusement les résultats d’une vue importée.

Les réglages de largeur, d’ordre manuel et de présentation non appliqués sont archivés dans `layoutSettings.any2any.sourceView`. Les vues, propriétés et valeurs de la collection restent distinctes de la liste de colonnes visibles dans un affichage particulier.

## Templates et sommaires

Les templates des types concernés et ceux explicitement référencés par les vues de collection sont lus dans l’API source. Ils deviennent des templates natifs Anytwo avec leur contenu, leur icône, leurs propriétés et leurs collections. Une collection vide peut également recevoir son template.

Le défaut de la vue active prend priorité sur le défaut du type. Anytwo conserve un défaut par collection. Des défauts concurrents ou des défauts différents selon les vues sont signalés. Un défaut déjà présent dans une collection cible existante est conservé lorsqu’il diffère.

Sur les versions compatibles, les sommaires de premier niveau deviennent des blocs dynamiques `table-of-contents`. Les sommaires eux-mêmes placés dans un autre bloc sont déplacés après le bloc englobant, au niveau de la page : l’extension Anytwo déclare un emplacement `top-level`. Ils restent natifs et dynamiques, avec tous les niveaux de titres. Le bilan signale uniquement le déplacement.

## Blocs, mise en forme et médias

Les toggles et titres repliables utilisent les marqueurs natifs `any:collapsible`. Les colonnes utilisent `any:columns` et `any:column`, avec leur contenu imbriqué. Une disposition mal formée conserve son contenu en séquence avec avertissement. Les tableaux conservent leurs cellules et leurs cases à cocher. Les paragraphes vides utilisent un caractère sans largeur afin d’éviter leur fusion par le Markdown.

Les vidéos YouTube utilisent une enveloppe native `embed`. Les fichiers audio utilisent les liens de fichiers reconnus par le lecteur du client. Les icônes utilisent la propriété universelle `any.icon`, avec un emoji ou une référence de fichier. Les bookmarks enrichis deviennent des liens titrés.

Le client Anytwo actuel interprète ces marqueurs natifs, même lorsque le serveur les stocke en blocs `html`. Ils sont transmis sans nettoyage global : les retirer ferait perdre la structure des colonnes, les vues en ligne, les propriétés intégrées, les légendes et la synchronisation des blocs. Les éléments réellement non pris en charge restent adaptés individuellement et signalés dans le bilan.

Le soulignement dépend du support Markdown de la version Anytwo. Les couleurs de texte, de fond, de blocs, de cellules et de callouts, l’alignement et les mises en page avancées avec vues dans des callouts ou colonnes restent des limites. Les balises de code sont conservées littéralement, y compris à l’intérieur des blocs de code.

## Widgets et chats

Les widgets basés sur une page ou une collection importée sont ajoutés à l’Overview partagé dans l’ordre source. Link reste Link et les autres modes deviennent Views. Les sections et entrées système, dont Recently edited, sont ignorées. Les doublons de cible entre widgets partagés et personnels sont évités.

Les chats et discussions sont exclus de l’import ordinaire. L’option d’archives lit les chats exposés par l’API de l’espace et produit une page par chat, avec auteurs, dates, réponses, modifications, réactions et fichiers selon les options. Les messages deviennent du contenu d’archive. La lecture utilise la pagination par curseur et un historique incomplet provoque un arrêt avant les écritures de destination.

## Références et validation

La suite de tests utilise des sources et destinations simulées. Des relectures d’API, rejeux de conversion et vérifications ciblées du parseur du client complètent cette validation. Le rendu doit être vérifié pour les formats et versions utilisés.

- [API Anytype v2](https://developers.anytype.io/docs/reference/v2/)
- [Format AnyBlock v2](https://github.com/anyproto/any-block/blob/main/format/v2/SPEC.md)
- [API HTTP Anytwo](https://docs.any.org/reference/http-api.html)
- [Lecture et filtres Anytwo](https://docs.any.org/database/reading-data.html)
- [Éditeur Anytwo](https://docs.any.org/types/editor.html)

La date de création système utilise le champ natif `createdAt` d’Anytwo. Aucun doublon « Creation date » n’est créé et aucune date système n’est forcée. Les vues et tris utilisent la date Anytwo, correspondant à la création lors de l’import ; cette différence est signalée. Une propriété personnalisée homonyme reste importée selon son identité.

## Correspondances dans une collection cible existante

Une seule fenêtre par collection présente les propriétés Anytype et Anytwo (nom et type) et une case « Réutiliser ». Les correspondances uniques compatibles sont cochées par défaut ; les cas ambigus nécessitent un choix. Les propriétés sans correspondance figurent en fin de table, sans case. Des commandes globales permettent de réutiliser toutes les correspondances non ambiguës ou de tout créer séparément. La validation reprend l’import. Une propriété cible ne peut recevoir deux identités source distinctes. Les correspondances déjà enregistrées sont conservées lors d’une reprise.

Décocher une correspondance crée une nouvelle propriété, avec `(Anytype)`, puis un numéro si le nom existe déjà. Sans collision, le nom source est conservé. Une nouvelle collection conserve tous les noms source, doublons compris, sans cette fenêtre. Les paramètres des propriétés réutilisées restent inchangés ; les choix select manquants peuvent être ajoutés par le traitement existant. L’analyse réutilise les documents déjà lus. L’import attend avant la définition et le remplissage des propriétés ; certaines pages peuvent déjà être créées. Arrêter utilise le bilan partiel et le mécanisme de reprise habituels.

## Bilan et reprise après 0.11.1

Les prochains imports de collections utilisent une vue basée sur l’appartenance à la collection, sans liste fixe d’identifiants. Les filtres source compatibles restent repris.

Le bilan affiche les erreurs en tête, un compteur d’objets déjà importés et deux vues filtrables : objets et incompatibilités avec objets concernés. Collections et fichiers rejoignent la liste. Une infobulle précise la catégorie, l’ID et la provenance typée (espace, collection, type, page, vue ou template). Le journal technique est replié à la fin.

Le nettoyage peut effacer toutes les correspondances ou celles du dernier import Anytype terminé. Une table d’utilisation conserve les correspondances partagées avec d’autres imports ; les journaux antérieurs à ce suivi sont protégés comme données historiques. Ce nettoyage ne supprime ni document Anytwo, ni bilan, ni autorisation. Le contrôle apparaît aussi dans la configuration lorsqu’un journal correspond aux espaces source et cible sélectionnés.

L’option chats crée des objets chat natifs sans importer titre, icône ou messages, avec vérification du type cible ; les anciennes archives restent disponibles pour les anciens plans techniques mais ne sont plus proposées par cette option. Les icônes de collection emoji et fichier image sont reprises. Les identités techniques object_type et target_object_type sont écartées sans supprimer les propriétés personnalisées homonymes. Le mode synchronisation est désactivé. Les restrictions de relations non reproduites précisent les noms des types sans collection cible.

L’erreur audio_genre venait d’un autre PC : l’utilisateur a demandé de différer ce diagnostic tant qu’elle ne réapparaît pas. Aucune réparation ni écriture de données réelles effectuée pendant ce travail.

## Correctifs de fidélité issus d’une migration complète

Un espace Anytype complet de 985 objets a été migré puis réparé à la main en décembre 2026. Chaque réparation est devenue un comportement du convertisseur.

Un bloc bookmark affiche un *objet* bookmark. Quand cet objet fait partie du périmètre d’import, le corps pointe désormais vers l’objet : la destination dessine la carte et le lien retour apparaît seul. L’adresse web brute n’est conservée que pour un objet resté hors périmètre, et l’incompatibilité reste signalée.

Un template natif n’affiche que les propriétés qui portent déjà une valeur enregistrée. Après la reprise des valeurs source, chaque colonne restante des collections propriétaires du template reçoit sa valeur vide : un objet créé depuis ce template naît avec ses champs visibles. Rien n’est inventé. Les formats `url`, `email`, `phone`, `number` et `date` sont ignorés, le serveur refusant pour eux une valeur vide au lieu de la négliger.

Un type sans aucun template dans la source laisse vide le bouton de création de sa collection, et l’objet créé à la main naît hors du répertoire et sans ses colonnes. Un template natif vierge est créé pour ce type, classé dans les mêmes collections que les objets du type et portant les mêmes colonnes. Fichiers, collections et types système sont exclus. `plan['blank_templates'] = False` désactive ce comportement.

Un fichier dont les octets n’ont jamais été téléchargés sur ce poste fait tenir la connexion ouverte par Anytype. Les téléchargements abandonnent après quinze secondes et lèvent `FileUnavailable`, qui signifie fichier manquant et non API cassée : l’objet conserve son autre contenu et le fichier est nommé dans `report['files_unavailable']`. Au bout de dix fichiers de ce type, la source ne sert plus le contenu des fichiers : l’import cesse de payer le délai pour les fichiers restants et le dit une fois dans les messages.

Un lien Markdown vers un objet hors import conservait son adresse `anytype://`, morte dans la destination. Il conserve désormais ses mots et perd le lien, exactement comme une mention non reprise. Une ligne d’instruction de template terminée par le marqueur `(@)` est retirée, et un titre portant une vraie étiquette avant ce marqueur conserve l’étiquette. `plan['clean_template_hints'] = False` désactive ce comportement.

Chaque objet naît avec son type. Le type de la source est recréé dans la destination — nom, glyphe Lucide choisi d’après la clé, le nom ou la mise en page, et template par défaut — au lieu d’une page filiée à une collection. Les propriétés restent portées par les collections, ce qui garde les vues intégrées et les sets de la source : un espace importé peut donc montrer un type « Note » et une collection « Note ». `plan['mirror_types'] = False`, une destination sans routes de types ou une destination injoignable ramènent le comportement d’avant, et le rapport dit pourquoi.

Les objets archivés et la corbeille de la source sont importés dans la corbeille Anytwo, visibles et restaurables en un clic, au lieu de disparaître en silence. Une collection archivée reste de côté : c’est un lieu, et un lieu lu dans la corbeille renaîtrait vivant. `plan['import_archived'] = False` les laisse à la source ; l’inventaire les compte dans tous les cas.

Les favoris de la source sont marqués favoris dans la destination. La liste appartient au compte, pas à l’espace : elle se voit depuis tous les espaces. Seul un objet réellement importé peut être marqué, et le nombre annoncé par la source va au rapport dans tous les cas. `plan['import_favorites'] = False` désactive ce comportement.

Les fichiers que la source ne rattache à aucun objet sont importés et rassemblés sur une page de l’espace cible. Un fichier n’arrivait jusqu’ici que parce qu’un bloc, une propriété, une icône ou une couverture le nommait : mesuré le 31 décembre 2026, un espace de 985 objets porte 3305 objets de fichier (2130 images, 929 fichiers, 245 vidéos, 1 audio), qu’aucune charge utile de liste n’annonce. Ils sortent par un passe de recherche par type de fichier, et un type que le build ne déclare pas est sauté au lieu d’arrêter l’import. Seul un import de l’espace entier peut appeler un fichier orphelin : sous une collection, un type ou une sélection d’objets, un fichier resté en arrière n’a simplement pas été sélectionné. `plan['orphan_files'] = False` les laisse à la source ; le nombre annoncé va au rapport dans tous les cas.

Un bookmark de la source devient un favori natif de la destination. Son adresse arrive dans la propriété `source` et son favicon dans une icône de format `file`, que le moteur ne lisait pas : c’était la raison des pages portant un lien nu et sans icône. Les deux graphies d’icône sont lues, le module Favoris est installé une fois si l’espace cible ne l’a pas, et l’URL est écrite comme valeur de l’objet, pas comme ligne de texte. Un build ou un espace qui refuse garde le lien titré d’avant, et refuse une fois, pas une fois par bookmark. `plan['native_bookmarks'] = False` désactive ce comportement.

Un objet de mise en page *Note* n’a pas de nom dans Anytype : son titre est le premier bloc de son corps, et c’est ainsi que le client l’affiche. Importé tel quel, l’objet arrive sans nom — 141 objets « (Sans titre) » dans l’import de test de janvier 2027 — et la ligne reste dupliquée dans le corps. Le titre est remonté : seul un bloc de texte à la racine du corps peut devenir le nom, seulement si le bloc entier y tient, et un objet que la source nomme vraiment n’est jamais touché. La ligne est déplacée, pas copiée, et le nombre va à l’écran et au rapport (`lifted_titles`). Ce n’est pas une option : c’est la lecture fidèle de ce que la source affiche.

Les colonnes sont portées par le type, plus par une collection jumelle. Cette collection par type était un reste du dessin où chaque objet naissait en `page` : le type source devait survivre comme quelque chose, et c’était une collection. Depuis que chaque objet naît avec son type, elle est un lieu, pas un besoin — un type est propriétaire de propriétés de plein droit, mesuré sur la destination. Le propriétaire est donc le type, avec repli sur la collection quand la destination refuse les colonnes sur un type, quand le miroir est désactivé ou quand les routes de types manquent. Une collection est toujours créée là où une vue l’exige : une vue en ligne lit une collection et rien d’autre, et le code de vue y filie lui-même ses membres. `plan['type_properties'] = False` rend le comportement d’avant.

Les sept comportements optionnels sont proposés dans l’écran d’import, sous OPTIONS COMPLÉMENTAIRES : « Nettoyer les restes de template », « Créer un template vierge pour les types sans template », « Recréer les types de la source dans Anytwo », « Importer les objets archivés et la corbeille », « Reprendre les favoris », « Importer les fichiers sans objet » et « Importer les bookmarks en favoris natifs », cochés par défaut. Le test à blanc annonce ce que chacun fera. Un écran antérieur à ces options, ou un plan écrit à la main, garde le comportement du moteur.

## Ce que devient chaque type de la source

Anytype donne la même mise en page à des types différents : dans le vault de test, la mise en page *action* porte Objectif et Tâche, et ce sont deux types que l’utilisateur distingue sans hésiter. Deviner pour lui n’est donc pas possible : ni la mise en page, ni la clé, ni le nom ne disent si sa Tâche est la Task d’Anytwo, un type neuf du même nom, ou un type neuf sous un autre nom.

L’écran d’import demande, pour chaque type de la sélection, sous CORRESPONDANCE DES TYPES :

- **Créer le type « … »** — le type est créé dans Anytwo sous le nom de la source, avec son glyphe Lucide et son template. C’est le comportement par défaut, donc celui d’un écran qui ignore cette section.
- **Créer un type sous un autre nom…** — même chose, sous le nom saisi ; le glyphe suit le nouveau nom, et le template porte lui aussi ce nom.
- **Type Anytwo existant · …** — le type que l’espace de destination possède déjà est adopté tel quel. Ses colonnes ne sont pas touchées : un type appartient à l’espace et à tous ses objets, pas à l’import, et les propriétés venues de la source vont donc sur la collection du type. Rien n’est perdu, rien n’est pollué.
- **Aucun type : importer en page** — les objets de ce type naissent en `page`, exactement comme avant le miroir de types.

La liste des types de destination est lue sur l’espace choisi (`GET /api/types`, lui-même `/v1/spaces/{id}/types`), sans les types cachés ni les objets système. Un espace qui reste à créer n’a pas de types à lister : l’écran le dit, et le repli reste juste — un type créé sous un nom que l’espace porte déjà est réutilisé au lieu d’être dupliqué, puisque le miroir cherche par xKey puis par nom avant de créer.

Le choix voyage dans le plan, une ligne par type, à côté de la destination de collection : `type_mode` (`same`, `rename`, `existing`, `page`), `type_name`, `type_id` et `type_target_name`. Le test à blanc le répète type par type — « TYPE « Tarefa » → type Anytwo existant « Task » (74 objet(s)) ; ses colonnes restent inchangées. » — et refuse un nom vide ou un type de destination disparu avant la moindre écriture. Si le type choisi a disparu entre l’écran et l’import, le rapport le dit et le type de la source est recréé, plutôt que de perdre le type de 74 objets.

Chaque type ainsi créé reçoit un template. Si la source en a un pour ce type, il est reproduit, avec ses valeurs de propriétés et son statut de défaut. Sinon, un template vierge portant le nom du type est créé : Anytype laisse vivre un type sans template, mais le bouton de création d’Anytwo n’offre alors rien, et l’objet naît hors de sa collection et sans ses colonnes. Un type adopté parce qu’il existait déjà garde ses propres templates : on n’en ajoute un que là où une collection en réclame un.

## Faits de destination confirmés par cette migration

Les types intégrés sont statiques. `page` et `dataview` refusent une nouvelle propriété avec `type.registered`. Une page source porteuse de propriétés a besoin de son propre type dans la destination.

Une collection n’a pas de corps : lui en écrire un renvoie `dataset.not_declared`. Une page portail ne peut donc pas être une collection.

L’appartenance se propage aux collections ancêtres : les sous-collections donnent des vues par domaine sans aucun filtre.

Une vue en ligne lit une collection, jamais un type, et a besoin de son enveloppe `<!-- any:block -->` dans le corps, autour du lien vers la collection. L’enregistrement de vue seul ne dessine rien.

Les blocs créés par un import refusent l’édition bloc par bloc avec `blocks.not_found`, même avec l’identifiant renvoyé par le serveur lui-même. Seule l’édition du texte entier fonctionne sur eux.

La page qui s’ouvre au clic sur un espace n’est pas modifiable par l’API.

Il n’existe pas d’état annulé pour une tâche : un statut source annulé devient terminé, plus une note.

La corbeille de la destination est une collection d’identifiant littéral `bin` : filier un objet dedans suffit, et son `collections` contient ensuite `bin`.

Les favoris ne sont pas dans l’espace. `/v1/account` donne le `techSpaceId` du compte ; le module `favorites/v1` y vit et son jeu de données `entries` prend un enregistrement par favori, identifié par l’adresse `any://o/<espace>/<objet>` de l’objet, avec `parentId` et `pos` obligatoires.

L’arbre de pages de la destination est la collection `wiki`, présente seulement si son module est installé, et ses trois propriétés (dossier, parent, position) s’écrivent par identifiant, pas par clé. La source n’a rien d’équivalent à importer : Anytype n’a pas d’arbre de dossiers, sa barre latérale est faite de widgets. Monter cet arbre serait une opinion d’organisation, pas de la fidélité.

Côté source, deux faits mesurés sur une instance appairée : les objets archivés et la corbeille ne sont dans aucune charge utile de liste et ne sortent que par une recherche filtrée, un passe par état ; et le favori est une propriété case à cocher nommée `starred`, elle aussi absente des listes.

Un type personnalisé ne se résout que par son identifiant : les routes de l’espace répondent `type.not_found` à un xKey miroir, et seuls les types du noyau (`page`, `template`, `dataview`) ont un xKey égal à leur id. C’était la cause des objets nés en page malgré les types créés, et des templates perdus. La route des types refuse par ailleurs le champ `icon` : le glyphe Lucide voyage dans `iconCid`, sous la forme `icon:v2:` suivie de l’assignation du glyphe dans le pack `io.anyproto.lucide`.
