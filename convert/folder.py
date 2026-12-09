"""Writing a symbol object as a folder (format/symbol-object.md, "The folder").

    <name>/
      object.json                     flank, source, root, brushes, notes
      symbols/<symbol name>.json      one per symbol: its length and keys
      drawings/<symbol>/<piece>.json  one per drawing, named where it's first used

The converter builds the object in memory with drawings keyed by
fingerprint (so identical drawings are stored once); this gives each a
readable path instead and writes the files. render/document.py reads them.
"""
import json
import re
import shutil
from pathlib import Path


def safe(text):
    """Usable as a file or folder name on any system."""
    return re.sub(r'[<>:"\\|?*\x00-\x1f]', '_', text).strip().rstrip('.') or '_'


def drawing_paths(doc):
    """{fingerprint: readable path}: each drawing is named after the symbol and
    piece that first show it ('TS_Eye/pupil'); repeats get _2, _3."""
    paths, taken = {}, set()

    def give(drawing_id, wanted):
        if drawing_id in paths:
            return
        path, n = wanted, 2
        while path.lower() in taken:              # some systems ignore case in file names
            path, n = f'{wanted}_{n}', n + 1
        paths[drawing_id] = path
        taken.add(path.lower())

    for symbol_name, symbol in doc['symbols'].items():
        for key in symbol['keys']:
            for piece in key['pieces']:
                where = f'{safe(symbol_name.split("/")[-1])}/{safe(piece.get("id", "drawing"))}'
                if 'drawing' in piece:
                    give(piece['drawing'], where)
                for i, morph in enumerate(piece.get('tween', {}).get('morph', [])):
                    give(morph, f'{where} morph {"ab"[i]}')
    for brush_id, brush in doc.get('brushes', {}).items():
        for i, art in enumerate(brush['art'], 1):
            give(art, f'_brushes/{brush_id} art {i}')
    return paths


def dump(value, indent=0):
    """JSON with one thing per line, except short lists of plain values (a
    matrix, an edge, a color) which stay on one line."""
    pad = ' ' * indent
    if isinstance(value, dict):
        if not value:
            return '{}'
        return '{\n' + ',\n'.join(f'{pad} {json.dumps(k)}: {dump(v, indent + 1)}'
                                  for k, v in value.items()) + '\n' + pad + '}'
    if isinstance(value, list):
        if all(not isinstance(v, (dict, list)) for v in value):
            return json.dumps(value)
        return '[\n' + ',\n'.join(pad + ' ' + dump(v, indent + 1) for v in value) + '\n' + pad + ']'
    return json.dumps(value)


def write(doc, folder):
    """Write the object as a folder. Replaces symbols/ and drawings/ of an
    earlier conversion in the same place; refuses a folder that isn't one."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()) and not (folder / 'object.json').exists():
        raise SystemExit(f'{folder} exists and is not a converted object: not writing into it')
    for old in ('symbols', 'drawings'):
        if (folder / old).exists():
            shutil.rmtree(folder / old)
    paths = drawing_paths(doc)

    def renamed(piece):
        piece = dict(piece)
        if 'drawing' in piece:
            piece['drawing'] = paths[piece['drawing']]
        if 'morph' in piece.get('tween', {}):
            piece['tween'] = dict(piece['tween'], morph=[paths[m] for m in piece['tween']['morph']])
        return piece

    files = {}
    top = {k: v for k, v in doc.items() if k not in ('symbols', 'drawings')}
    if 'brushes' in top:
        top['brushes'] = {b: dict(brush, art=[paths[a] for a in brush['art']]) for b, brush in top['brushes'].items()}
    files['object.json'] = top
    for name, symbol in doc['symbols'].items():
        keys = [dict(key, pieces=[renamed(p) for p in key['pieces']]) for key in symbol['keys']]
        files['symbols/' + '/'.join(safe(part) for part in name.split('/')) + '.json'] = \
            {'name': name, **dict(symbol, keys=keys)}
    for drawing_id, drawing in doc['drawings'].items():
        if drawing_id in paths:                    # only drawings something uses
            files[f'drawings/{paths[drawing_id]}.json'] = drawing
    for path, content in files.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(dump(content) + '\n')
    return len(files)
