"""Native Anytwo block envelopes, checked against the installed client.

The HTTP Markdown bridge does not describe these formats: they belong to the
destination client. A table of contents is a native dynamic block, and a
property shown in the body is a block envelope.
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
