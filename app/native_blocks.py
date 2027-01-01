"""Enveloppes de blocs natifs Anytwo, vérifiées contre le client installé.

Le pont Markdown HTTP ne décrit pas ces formats : ils appartiennent au client
de destination. Une table des matières est un bloc dynamique natif, et une
propriété affichée dans le corps est une enveloppe de bloc.

Ce module ne concerne que la destination. Son contenu vivait dans un fichier
au nom trompeur (« notion_native ») : le nom venait d'une autre source
d'import, jamais le code.
"""
import json

from inline_views import instance_id


def envelope(kind, instance, data, body):
    """Le couple de commentaires « any:block » que le client lit comme un bloc."""
    header = {'v': 1, 'kind': kind, 'schema': 1, 'instance': instance, 'data': data}
    # -- est interdit dans le JSON d'une enveloppe par l'analyseur canonique.
    opening = json.dumps(header, ensure_ascii=False, separators=(',', ':')).replace('--', r'\u002d\u002d')
    closing = json.dumps({'instance': instance}, separators=(',', ':'))
    return '<!-- any:block ' + opening + ' -->\n\n' + body + '\n\n<!-- /any:block ' + closing + ' -->'


def native_toc(page, block):
    """La table des matières native retrouve les titres de la page de destination."""
    return envelope('table-of-contents', instance_id(page, block), {}, '')
