"""Aucun module ne doit importer un fichier qui n'existe plus.

La suppression de la source Notion a emporté un fichier dont le nom parlait
de Notion mais dont le contenu décrivait des blocs natifs d'Anytwo. Les deux
`from notion_native import ...` restés dans le moteur faisaient échouer tout
import à l'exécution, et aucun test ne le voyait : ce test le voit.
"""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'app'
STDLIB_OR_OPTIONAL = {
    'json', 're', 'os', 'sys', 'io', 'time', 'math', 'html', 'http', 'ssl', 'csv',
    'uuid', 'enum', 'copy', 'glob', 'stat', 'queue', 'shlex', 'types', 'socket',
    'base64', 'typing', 'urllib', 'pathlib', 'hashlib', 'sqlite3', 'logging',
    'shutil', 'signal', 'string', 'struct', 'random', 'secrets', 'inspect',
    'zipfile', 'tarfile', 'tempfile', 'textwrap', 'platform', 'argparse',
    'datetime', 'mimetypes', 'functools', 'itertools', 'threading', 'traceback',
    'subprocess', 'webbrowser', 'collections', 'contextlib', 'dataclasses',
    'unicodedata', 'importlib', 'email', 'warnings', 'difflib', 'binascii',
    'configparser', 'abc', 'decimal', 'fractions', 'statistics', 'locale',
    'gettext', 'pickle', 'operator', 'socketserver', 'smtplib', 'imaplib',
    'select', 'multiprocessing', 'ctypes', 'winreg', 'gzip', 'zlib', 'bisect',
    'heapq', 'calendar', 'asyncio', 'unittest', 'fnmatch', 'ipaddress',
    '__future__',
    # Dépendances facultatives, importées sous garde.
    'psutil', 'msvcrt', 'fcntl',
}


def local_modules():
    return {path.stem for path in APP.glob('*.py')}


class ModuleWiringTests(unittest.TestCase):
    def test_every_imported_app_module_exists(self):
        known = local_modules() | STDLIB_OR_OPTIONAL
        missing = []
        for path in sorted(APP.glob('*.py')):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name.split('.')[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [] if node.level else [str(node.module or '').split('.')[0]]
                else:
                    continue
                for name in names:
                    if name and name not in known:
                        missing.append(f'{path.name}:{node.lineno}: {name}')
        self.assertEqual(missing, [], 'imports sans module : ' + ', '.join(missing))

    def test_native_block_envelope_is_reachable(self):
        from native_blocks import envelope, native_toc
        body = envelope('table-of-contents', 'instance-1', {}, '')
        self.assertIn('<!-- any:block ', body)
        self.assertIn('"kind":"table-of-contents"', body)
        self.assertNotIn('--"', body.split(' -->')[0].replace('<!-- any:block ', ''))
        self.assertIn('<!-- any:block ', native_toc('page-1', 'block-1'))


if __name__ == '__main__':
    unittest.main()
