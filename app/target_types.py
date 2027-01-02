"""Miroir des types : un type source devient un vrai type de destination.

Anytype déclare ce qu'un objet EST sur son type. L'importeur, lui, créait
chaque objet en `page` et transformait le type source en collection : tout
arrivait identique, et seule l'appartenance disait Note, Livre ou Film.

Ce module crée le type côté Anytwo quand le build de destination le
permet, le réutilise quand il existe déjà, et se déclare indisponible
sinon — l'import continue alors exactement comme avant. Il ne décide
d'aucune organisation : il recopie le vocabulaire de la source, quel que
soit l'Anytype importé et dans quelque langue qu'il soit rédigé.

La correspondance elle-même n'est pas devinée. Anytype donne la même mise
en page à des types différents — Objectif et Tâche sont tous deux
« action » — et seul l'utilisateur sait si sa Tâche est la Task d'Anytwo,
un type neuf du même nom, ou un type neuf sous un autre nom. L'écran
décide type par type, ce module applique.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata

import target_contract
from anytwo_backend import (APIError, _segment, declare_type_body, dress_type,
                            list_columns, local_get, target_write, unwrap_list)

# Un type listé doit porter une icône, et l'icône d'un type est un glyphe
# Lucide — jamais un emoji : le sélecteur de types du client n'en affiche
# aucun. L'emoji du type source reste donc dans le rapport.
FALLBACK_GLYPH = 'shapes'

# Le glyphe d'un type ne voyage pas dans un champ « icon » : la route des
# types ne connaît que `iconCid`, et le client y lit cette enveloppe-là.
LUCIDE_PACK = 'io.anyproto.lucide'


def icon_cid(glyph):
    # Mesuré sur un type créé par le client : icon:v2: puis l'assignation
    # du glyphe dans le pack Lucide. Sans enveloppe, le champ est refusé.
    if not glyph:
        return ''
    payload = {'assignment': {'kind': 'pack',
                              'ref': {'packId': LUCIDE_PACK, 'glyphId': str(glyph)}},
               'color': 'grey'}
    return 'icon:v2:' + json.dumps(payload, separators=(',', ':'), ensure_ascii=False)

# Clé de type source -> glyphe. Les clés sont celles d'Anytype ; les mots
# couvrent les noms rédigés en anglais, français, portugais, espagnol et
# allemand, car la source peut être l'Anytype de n'importe qui.
GLYPH_TABLE = (
    ('sticky-note', 'note', 'notes', 'nota', 'notas', 'notiz', 'notizen', 'anotacao'),
    ('file-text', 'page', 'pages', 'pagina', 'paginas', 'seite', 'document', 'documento', 'dokument'),
    ('list-checks', 'task', 'tasks', 'tache', 'taches', 'tarefa', 'tarefas', 'tarea', 'aufgabe', 'todo'),
    ('bookmark', 'bookmark', 'bookmarks', 'favori', 'favoris', 'favorito', 'favoritos', 'lesezeichen', 'marcador'),
    ('library', 'collection', 'collections', 'colecao', 'sammlung'),
    ('layers', 'set', 'sets', 'ensemble', 'conjunto'),
    ('user', 'profile', 'person', 'people', 'human', 'participant', 'perfil', 'pessoa', 'pessoas',
     'personne', 'persona', 'profil', 'person_de', 'kontakt_person'),
    ('contact', 'contact', 'contacts', 'contato', 'contatos', 'contacto', 'kontakt'),
    ('building', 'company', 'companies', 'organization', 'organisation', 'empresa', 'empresas',
     'entreprise', 'unternehmen', 'firma'),
    ('folder', 'project', 'projects', 'projet', 'projeto', 'projetos', 'proyecto', 'projekt'),
    ('target', 'goal', 'goals', 'objective', 'objectif', 'meta', 'metas', 'objetivo', 'ziel'),
    ('lightbulb', 'idea', 'ideas', 'idee', 'ideia', 'ideias', 'idea_es'),
    ('book', 'book', 'books', 'livre', 'livres', 'livro', 'livros', 'libro', 'buch', 'reading'),
    ('film', 'movie', 'movies', 'film', 'films', 'filme', 'filmes', 'pelicula', 'cinema'),
    ('tv', 'series', 'serie', 'series_tv', 'show', 'shows'),
    ('video', 'video', 'videos', 'videoclip'),
    ('music', 'audio', 'music', 'musique', 'musica', 'musik', 'song', 'album'),
    ('image', 'image', 'images', 'imagem', 'imagen', 'bild', 'photo', 'foto', 'fotos'),
    ('file', 'file', 'files', 'file', 'arquivo', 'arquivos', 'datei', 'archivo'),
    ('utensils', 'recipe', 'recipes', 'recette', 'receita', 'receitas', 'rezept', 'meal', 'refeicao'),
    ('plane', 'travel', 'trip', 'voyage', 'viagem', 'viagens', 'viaje', 'reise', 'vacation', 'ferias'),
    ('map-pin', 'place', 'places', 'location', 'lieu', 'local', 'locais', 'lugar', 'ort'),
    ('map', 'area', 'areas', 'zone', 'gebiet'),
    ('dumbbell', 'workout', 'training', 'treino', 'treinos', 'entrainement', 'exercise',
     'exercicio', 'sport', 'gym'),
    ('graduation-cap', 'course', 'courses', 'cours', 'curso', 'cursos', 'class', 'classe', 'aula',
     'aulas', 'lesson', 'licao', 'kurs', 'study', 'estudo'),
    ('users', 'meeting', 'meetings', 'reunion', 'reuniao', 'reunioes', 'besprechung', 'call'),
    ('calendar-days', 'diary', 'journal', 'daily', 'tagebuch', 'diario', 'agenda'),
    ('calendar', 'event', 'events', 'evenement', 'evento', 'eventos', 'veranstaltung'),
    ('newspaper', 'article', 'articles', 'artigo', 'artigos', 'artikel', 'post', 'blog'),
    ('link', 'link', 'links', 'lien', 'enlace'),
    ('quote', 'quote', 'quotes', 'citation', 'citacao', 'zitat'),
    ('repeat', 'habit', 'habits', 'habitude', 'habito', 'routine', 'review', 'revisao', 'cycle', 'ciclo'),
    ('receipt', 'expense', 'expenses', 'invoice', 'facture', 'despesa', 'fatura', 'rechnung'),
    ('wallet', 'budget', 'orcamento', 'finance', 'financa', 'konto'),
    ('package', 'product', 'produit', 'produto', 'produkt', 'inventory', 'inventario'),
    ('gamepad-2', 'game', 'games', 'jeu', 'jogo', 'jogos', 'juego', 'spiel'),
    ('mic', 'podcast', 'podcasts', 'interview'),
    ('archive', 'resource', 'resources', 'ressource', 'recurso', 'recursos', 'material'),
    ('git-branch', 'pipeline', 'pipelines', 'workflow', 'processo', 'process'),
    ('landmark', 'pillar', 'pilar', 'pilares', 'pillars', 'domain', 'dominio'),
    ('server', 'server', 'serveur', 'servidor', 'infra'),
    ('cpu', 'device', 'devices', 'appareil', 'dispositivo', 'gerat', 'hardware'),
    ('code', 'code', 'snippet', 'script', 'repository', 'repo'),
    ('sprout', 'plant', 'plante', 'planta', 'garden', 'jardim', 'pflanze'),
    ('globe', 'country', 'pays', 'pais', 'land', 'website', 'site'),
    ('heart-pulse', 'health', 'sante', 'saude', 'salud', 'gesundheit'),
    ('pill', 'medicine', 'medicament', 'remedio', 'medikament'),
    ('car', 'car', 'voiture', 'carro', 'auto', 'vehicle', 'veiculo'),
    ('house', 'home', 'maison', 'casa', 'haus', 'property', 'imovel'),
    ('key-round', 'password', 'motdepasse', 'senha', 'credential', 'passwort'),
    ('help-circle', 'question', 'questions', 'pergunta', 'frage', 'faq'),
    ('gavel', 'decision', 'decisions', 'decisao', 'entscheidung'),
)

KEY_GLYPHS = {word: glyph for glyph, *words in GLYPH_TABLE for word in words}

# Dernier recours : la mise en page que la source déclare, quand ni la clé
# ni le nom ne disent rien.
LAYOUT_GLYPHS = {'note': 'sticky-note', 'todo': 'list-checks', 'bookmark': 'bookmark',
                 'profile': 'user', 'participant': 'user', 'collection': 'library',
                 'set': 'layers', 'file': 'file', 'image': 'image', 'video': 'video',
                 'audio': 'music', 'pdf': 'file-text', 'basic': 'file-text'}

# Poignées déjà prises dans l'espace de noms partagé types / collections :
# un xKey qui en heurte une est refusé par le serveur.
RESERVED_KEYS = {'any', 'spaceindex', 'type', 'collection', 'page', 'dataview', 'miniapp',
                 'bin', 'template', 'id', 'author', 'createdat', 'modifiedat', 'modifiedby',
                 'spaceid', 'task', 'wiki', 'person', 'contact', 'profile', 'bookmark',
                 'meeting', 'journal', 'deal', 'crm', 'general', 'overview',
                 # Collections the mini apps install (Tasks, Bookmarks, Contacts
                 # and the people / CRM family). A type named "Area" used to
                 # ask for the xKey "area" and collide with the Tasks app.
                 'area', 'project', 'organization', 'bookmark_folder', 'general_chat',
                 'meetings', 'investor', 'customer', 'partner', 'vendor', 'cofounder',
                 'candidate', 'tasks', 'bookmarks', 'contacts'}

# "xKey already in use by another type": the engine names the type that holds
# it. The hashed candidates are derived from the source type key, so such a
# type is this import's own, left by an earlier attempt or by a request whose
# answer was lost, and it is reused instead of aborting the import.
CONFLICT_TYPE_ID = re.compile(r"existingTypeId['\"]?\s*:\s*['\"]([^'\"]+)")

# Un type n'a pas de sens pour ces objets : le client ne propose jamais de
# bouton de création pour un fichier ou un objet système.
UNMIRRORED_TYPES = {'template', 'objecttype', 'object_type', 'relation', 'relationoption',
                    'space', 'dashboard', 'date', 'chat', 'chatderived', 'participant',
                    'spaceview', 'missingobject', 'bundledrelation', 'bundledtype'}


# Ce que l'écran peut décider d'un type source. « same » recrée le type sous
# le nom de la source, « rename » sous le nom saisi, « existing » adopte un
# type déjà présent dans l'espace de destination, « page » renonce au type.
TYPE_MODES = ('same', 'rename', 'existing', 'page')

# Types every Anytwo space has, reachable by their xKey.
CORE_HANDLES = {'task': 'Task', 'bookmark': 'Bookmark', 'profile': 'Profile', 'page': 'Page'}

# Anytype's built-in Page type ("Page", "Página", "Seite"... by language).
# Anytwo has its own Page, the default type of every new page: an Anytype
# page becomes an Anytwo Page, never a new type named after it. Only an
# explicit choice on the screen (another name, an existing type) overrides it.
SOURCE_PAGE_KEYS = {'page', 'otpage'}


def is_source_page(key) -> bool:
    """True for the source key of Anytype's built-in Page type."""
    return re.sub(r'[^a-z0-9]+', '', str(key or '').casefold()) in SOURCE_PAGE_KEYS


def effective_mode(key, choice=None) -> str:
    """The destination mode of a source type once its defaults are applied.

    "same" (the default when the screen sent nothing) means "recreate the
    type", except for Anytype's Page: recreating it would give the space a
    second page type next to Anytwo's own, so it lands on Page instead.
    """
    mode = str((choice or {}).get('mode') or 'same').strip() or 'same'
    if mode not in TYPE_MODES:
        mode = 'same'
    if mode == 'same' and is_source_page(key):
        return 'page'
    return mode


def decisions_from(mappings) -> dict:
    """Les décisions de l'écran, indexées par clé de type source.

    Deux types Anytype peuvent partager une mise en page — Objectif et Tâche
    sont tous deux « action » — et restent deux types distincts. Le choix
    appartient donc à l'utilisateur, type par type, et ce module ne fait que
    l'appliquer ; une clé absente garde le comportement d'avant.
    """
    table = {}
    for row in mappings or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get('key') or '')
        if not key:
            continue
        mode = str(row.get('type_mode') or 'same').strip() or 'same'
        table[key] = {'mode': mode if mode in TYPE_MODES else 'same',
                      'name': str(row.get('type_name') or '').strip(),
                      'target_id': str(row.get('type_id') or '').strip(),
                      'target_name': str(row.get('type_target_name') or '').strip(),
                      'collection_xkey': str(row.get('collection_xkey') or '').strip()}
    return table


def normalize_word(value) -> str:
    text = unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '', text)


def xkey_slug(value, suffix='') -> str:
    text = unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode().lower()
    text = re.sub(r'[^a-z0-9]+', '_', text).strip('_')[:40] or 'type'
    if suffix:
        text = (text + '_' + hashlib.sha1(str(suffix).encode()).hexdigest()[:7])
    return text[:63]


def glyph_for(key, name='', layout='') -> str:
    """A Lucide glyph that says what the type IS, never a colour."""
    for candidate in (normalize_word(key), normalize_word(name)):
        if candidate and candidate in KEY_GLYPHS:
            return KEY_GLYPHS[candidate]
    for token in re.split(r'[^0-9a-zA-Z\u00c0-\u024f]+', str(name or '')):
        word = normalize_word(token)
        if word and word in KEY_GLYPHS:
            return KEY_GLYPHS[word]
    return LAYOUT_GLYPHS.get(normalize_word(layout).replace('_', ''), FALLBACK_GLYPH)


def mirrored(key, layout='') -> bool:
    return normalize_word(key) not in UNMIRRORED_TYPES and normalize_word(layout) not in UNMIRRORED_TYPES


class TypeMirror:
    """The destination types, created once and reused afterwards."""

    def __init__(self, api, sid, *, create_once=None, warn=None, enabled=True,
                 decisions=None):
        self.api = api
        self.sid = sid
        self.enabled = bool(enabled)
        self.create_once = create_once or (lambda kind, key, operation: operation())
        self.warn = warn or (lambda message: None)
        self.decisions = dict(decisions or {})
        self.rows = {}          # clé de type source -> ligne de destination
        self.owners = {}        # clé de type source -> propriétaire de propriétés
        self._existing = None
        self._state = None
        self._detail = ''

    def decision(self, key) -> dict:
        """Le choix fait par l'interface pour ce type source, sinon rien.

        Une clé absente vaut « same » : un import lancé par un écran plus
        ancien se comporte exactement comme avant.
        """
        value = self.decisions.get(str(key or ''))
        return value if isinstance(value, dict) else {}

    # --- disponibilité ---------------------------------------------------
    def state(self) -> str:
        """'ok', 'absent' (a build without types) or 'off' (option unchecked)."""
        if not self.enabled:
            return 'off'
        if self._state:
            return self._state
        announced = target_contract.supports(self.api, 'types_create')
        if announced is False:
            self._state = 'absent'
            self._detail = 'The local contract does not announce type creation'
            return self._state
        try:
            self.existing()
            self._state = 'ok'
        except APIError as exc:
            if exc.status in (404, 405, 501):
                self._state = 'absent'
                self._detail = 'Types unavailable on this Anytwo build: ' + str(exc)
            else:
                raise
        return self._state

    @property
    def detail(self) -> str:
        return self._detail

    def existing(self) -> dict:
        if self._existing is None:
            rows = unwrap_list(local_get(self.api.port,
                                         f'/v1/spaces/{_segment(self.sid)}/types', timeout=12), 'types')
            index = {}
            for row in rows:
                identifier = str(row.get('id') or row.get('typeId') or '')
                xkey = str(row.get('xKey') or row.get('x_key') or row.get('key') or '')
                name = str(row.get('name') or '')
                entry = {'id': identifier, 'xkey': xkey, 'name': name,
                         'hidden': bool(row.get('hidden'))}
                if not identifier and not xkey:
                    continue
                if identifier:
                    index['id:' + identifier.casefold()] = entry
                if xkey:
                    index['xkey:' + xkey.casefold()] = entry
                if name:
                    index.setdefault('name:' + name.casefold(), entry)
            self._existing = index
        return self._existing

    # --- création --------------------------------------------------------
    def candidates(self, key, name):
        base = xkey_slug(name or key)
        proposals = [base]
        if base.casefold() in RESERVED_KEYS:
            proposals = []
        proposals.append(xkey_slug((name or key), 'type:' + str(key)))
        seen = []
        for proposal in proposals:
            if proposal and proposal not in seen and proposal.casefold() not in RESERVED_KEYS:
                seen.append(proposal)
        return seen or [xkey_slug('type', 'type:' + str(key))]

    def _post(self, name, xkey, glyph):
        body = {'name': name, 'xKey': xkey}
        if glyph:
            body['iconCid'] = icon_cid(glyph)
        answer = target_write(self.api, f'/spaces/{_segment(self.sid)}/types', body)
        identifier = str(answer.get('typeId') or answer.get('id') or answer.get('type_id') or '')
        if not identifier:
            raise APIError('Type creation: ID missing from the response.')
        self.give_body(identifier, name)
        return {'id': identifier,
                'xkey': str(answer.get('xKey') or answer.get('x_key') or xkey),
                'name': name, 'created': True, 'glyph': glyph}

    def give_body(self, handle, label):
        """A type created here must be able to hold the page of its objects.

        Measured against the destination: the types route creates a type
        that declares no dataset, and every markdown write on one of its
        objects comes back `dataset.not_declared` — the imported note keeps
        its columns and loses its whole text. The body part is added once,
        right after creation. A destination that refuses it does not cost
        the type: the report says which types cannot hold a page.
        """
        try:
            if declare_type_body(self.api, self.sid, handle):
                return True
            self.warn('Type “' + str(label) + '” created without a body part: its '
                      'objects cannot hold the content of the page')
        except (APIError, TypeError, ValueError, KeyError) as exc:
            self.warn('Body part not added to the type “' + str(label) + '”: ' + str(exc))
        return False

    def create(self, key, name, glyph):
        """Essaye chaque xKey libre, et le type sans icône si elle est refusée.

        Un refus 400 / 409 / 422 ne dit pas toujours lequel des deux champs
        a déplu : on épuise les icônes pour un xKey avant de passer au
        suivant, et tout autre statut remonte immédiatement.
        """
        last = None
        for xkey in self.candidates(key, name):
            for icon in ([glyph, FALLBACK_GLYPH, ''] if glyph else ['']):
                try:
                    return self._post(name, xkey, icon)
                except APIError as exc:
                    last = exc
                    if exc.status not in (400, 409, 422):
                        raise
                    reused = self.reuse_conflict(exc, xkey, name, key)
                    if reused:
                        return reused
                    if exc.status == 409:
                        # The xKey is taken: another icon will not free it.
                        break
        raise last if last else APIError('Type creation failed.')

    def reuse_conflict(self, exc, xkey, name, key):
        """The type that already holds this xKey, when it is ours to reuse.

        A hashed xKey is derived from the source type key, so whoever holds
        it came from this import. A plain xKey is reused only when the type
        holding it carries the same name; otherwise the next candidate is
        tried.
        """
        text = str(exc)
        if 'xkey_conflict' not in text and 'already in use' not in text:
            return None
        match = CONFLICT_TYPE_ID.search(text)
        self._existing = None
        index = self.existing()
        found = None
        if match:
            found = index.get('id:' + match.group(1).casefold())
        found = found or index.get('xkey:' + str(xkey).casefold())
        hashed = xkey != xkey_slug(name or key)
        if not found and match and hashed:
            found = {'id': match.group(1), 'xkey': xkey, 'name': name}
        if not found or not found.get('id'):
            return None
        if not hashed and str(found.get('name') or '').casefold() != str(name).casefold():
            return None
        self.warn('Type "' + str(name) + '" already existed in Anytwo (xKey ' + str(xkey)
                  + '): reused instead of created again')
        return {'id': str(found['id']), 'xkey': str(found.get('xkey') or xkey),
                'name': str(found.get('name') or name), 'created': False, 'glyph': ''}

    def adopt(self, choice, label):
        """La ligne du type de destination que l'écran a désigné, sinon None.

        L'identifiant d'abord : c'est lui que la liste a montré. Le xKey et le
        nom ne servent qu'au cas où l'espace a changé entre l'écran et
        l'import — un type renommé reste le même type.
        """
        index = self.existing()
        for handle in ('id:' + str(choice.get('target_id') or '').casefold(),
                       'xkey:' + str(choice.get('target_id') or '').casefold(),
                       'name:' + str(choice.get('target_name') or '').casefold(),
                       'name:' + str(label or '').casefold()):
            if handle.split(':', 1)[1]:
                found = index.get(handle)
                if found and found.get('id'):
                    return found
        # A core handle (Task, Bookmark, Profile, Page) resolves by its xKey
        # on every build, even when the list did not show the type.
        handle = str(choice.get('target_id') or '').casefold()
        if handle in CORE_HANDLES:
            return {'id': handle, 'xkey': handle, 'name': CORE_HANDLES[handle]}
        return None

    def shared_glyph(self, row, key, label, layout=''):
        """The glyph of the source type that best describes a shared destination.

        Contato, Empresa and Humano all land on the single Profile of the
        Contacts app: whichever ran first decided the icon, and the picker
        showed a building where the client installs a person. The source
        type whose own key is the destination type wins, so the icon no
        longer depends on the order the objects arrived in.
        """
        handles = {str(row.get('id') or '').casefold(), str(row.get('xkey') or '').casefold()}
        handles.discard('')
        peers = {key: label}
        for other, choice in self.decisions.items():
            if other == key or str(choice.get('mode') or '') != 'existing':
                continue
            if str(choice.get('target_id') or '').casefold() in handles:
                peers[other] = str(choice.get('target_name') or '')
        if len(peers) < 2:
            return glyph_for(key, label, layout)
        target = normalize_word(row.get('xkey') or row.get('name') or '')
        best = sorted(peers, key=lambda peer: (normalize_word(peer) != target, str(peer)))[0]
        glyph = glyph_for(best, peers[best], layout)
        return glyph if glyph != FALLBACK_GLYPH else glyph_for(key, label, layout)

    def dress(self, row, key, label, layout=''):
        """An adopted or reused type without an icon gets its glyph.

        Nothing else of such a type is touched. A blank icon is not a
        choice the destination made: Task, Bookmark and Profile arrive
        from the mini apps with none, and a type picker full of empty
        squares is what the user sees after an import that adopted them.
        """
        handle = str(row.get('id') or row.get('xkey') or '')
        if not handle or row.get('created'):
            return row
        glyph = self.shared_glyph(row, key, label, layout)
        try:
            if dress_type(self.api, self.sid, handle, icon_cid(glyph)):
                row['glyph'] = glyph
                row['dressed'] = True
        except (APIError, TypeError, ValueError, KeyError) as exc:
            self.warn('Icon not added to the type “' + str(label) + '”: ' + str(exc))
        return row

    def ensure(self, key, name='', *, layout='', emoji=''):
        """The destination type for a source type key, or None.

        The screen decides, type by type: recreate the source type, recreate
        it under another name, adopt a type the destination already has, or
        no type at all. Anytype gives Goal and Task the same layout and keeps
        them apart as types, so nothing here may collapse two source types
        into one by itself.
        """
        key = str(key or '')
        if key in self.rows:
            return self.rows[key]
        choice = self.decision(key)
        if effective_mode(key, choice) == 'page':
            # No type of our own: the object is born as an Anytwo Page.
            return None
        if self.state() != 'ok' or not mirrored(key, layout):
            return None
        label = str(name or key).strip() or key
        if choice.get('mode') == 'rename' and choice.get('name'):
            label = str(choice['name']).strip()
        found = None
        adopted = False
        if choice.get('mode') == 'existing':
            found = self.adopt(choice, choice.get('target_name') or label)
            adopted = found is not None
            if not found:
                self.warn('Chosen Anytwo type not found for “' + label
                          + '”: the source type is recreated instead')
        if found is None:
            # The hashed candidate is looked up too: an earlier attempt may
            # have created the type under it (the plain xKey being taken by
            # an app collection such as "area").
            found = (self.existing().get('xkey:' + xkey_slug(label).casefold())
                     or self.existing().get('xkey:' + xkey_slug(label, 'type:' + key).casefold())
                     or self.existing().get('name:' + label.casefold()))
        if found and found.get('id'):
            # « Adopté » ne vaut que pour le type que l'écran a désigné : un
            # homonyme retrouvé par son nom reste une réutilisation ordinaire.
            row = {**found, 'created': False, 'source_key': key, 'emoji': emoji,
                   'adopted': adopted}
            self.dress(row, key, label, layout)
        else:
            glyph = glyph_for(key, label, layout)
            try:
                created = self.create_once('types', key, lambda: self.create(key, label, glyph))
            except (APIError, TypeError, ValueError, KeyError) as exc:
                self.warn('Type “' + label + '” not created in Anytwo: ' + str(exc))
                return None
            row = {**created, 'source_key': key, 'emoji': emoji, 'adopted': False}
            self.existing()['xkey:' + row['xkey'].casefold()] = row
        row['mode'] = choice.get('mode') or 'same'
        row['source_name'] = str(name or key)
        self.rows[key] = row
        return row

    # --- propriétés ------------------------------------------------------
    def owner(self, key):
        """Poignée de propriétaire pour les colonnes portées par le type.

        L'identifiant passe en premier : les routes de l'espace ne résolvent
        un type que par son id, et seuls les types du noyau ont un xKey qui
        lui est égal. Le xKey reste en repli pour un build plus ancien, et la
        réponse est mémorisée après lecture réelle des colonnes.
        """
        key = str(key or '')
        if key in self.owners:
            return self.owners[key]
        row = self.rows.get(key)
        if not row:
            return None
        if row.get('adopted'):
            # Un type que l'espace avait déjà appartient à l'espace, pas à
            # l'import : ses colonnes restent intactes et les propriétés de la
            # source vont sur la collection du type.
            self.owners[key] = None
            self.warn('Anytwo type reused “' + str(row.get('name') or key)
                      + '”: its columns stay unchanged, the imported properties '
                        'go on the collection of the type')
            return None
        for handle in (row.get('id'), row.get('xkey')):
            if not handle:
                continue
            try:
                list_columns(self.api, self.sid, 'type:' + str(handle))
            except APIError as exc:
                if exc.status in (400, 404, 405):
                    continue
                raise
            self.owners[key] = 'type:' + str(handle)
            return self.owners[key]
        self.owners[key] = None
        self.warn('Columns carried by the type unavailable: the properties stay on the collection')
        return None

    def report_rows(self):
        return [{'source_key': key, 'target_id': row.get('id'), 'xkey': row.get('xkey'),
                 'name': row.get('name'), 'created': bool(row.get('created')),
                 'glyph': row.get('glyph'), 'source_emoji': row.get('emoji') or '',
                 'mode': row.get('mode') or 'same', 'adopted': bool(row.get('adopted')),
                 'source_name': row.get('source_name') or ''}
                for key, row in sorted(self.rows.items())]
