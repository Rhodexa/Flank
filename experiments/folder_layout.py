"""Format experiment B: a symbol object as a folder instead of one file.

  python3 experiments/folder_layout.py split OBJECT.json FOLDER
  python3 experiments/folder_layout.py join FOLDER OBJECT.json

    FOLDER/
      object.json                    flank, source, root, notes, brushes
      symbols/<symbol name>.json     one per symbol: length and keys
      drawings/<symbol>/<piece>.json one per drawing, named where it's first used

Same content as the single file (draft 0), only arranged differently:
pieces point at drawings by path ("TS_Eye/pupil") instead of fingerprints
("d17ab3c90e"). `join` puts it back into one file, so the renderers
need no changes. Experiment only: nothing else reads this layout yet.
"""
import json
import re
import sys
from pathlib import Path


def short(name):
    """A symbol's name without its library folders: 'Body/TS_Eye' → 'TS_Eye'."""
    return name.split('/')[-1]


def safe(text):
    """Usable as a file name on any system."""
    return re.sub(r'[<>:"\\|?*\x00-\x1f]', '_', text).strip() or '_'


def name_drawings(doc):
    """{fingerprint: readable path}, named after the symbol and piece that
    first show each drawing."""
    names, taken = {}, set()

    def give(drawing_id, wanted):
        if drawing_id in names:
            return
        name, n = wanted, 2
        while name.lower() in taken:
            name, n = f'{wanted}_{n}', n + 1
        names[drawing_id] = name
        taken.add(name.lower())

    for symbol_name, symbol in doc['symbols'].items():
        for key in symbol['keys']:
            for piece in key['pieces']:
                where = f'{safe(short(symbol_name))}/{safe(piece.get("id", "drawing"))}'
                if 'drawing' in piece:
                    give(piece['drawing'], where)
                for i, morph in enumerate(piece.get('tween', {}).get('morph', [])):
                    give(morph, f'{where} morph {"ab"[i]}')
    for brush_id, brush in doc.get('brushes', {}).items():
        for i, art in enumerate(brush['art'], 1):
            give(art, f'brushes/{brush_id} art {i}')
    for drawing_id in doc['drawings']:
        give(drawing_id, f'unused/{drawing_id}')
    return names


def dump(value, indent=0):
    """JSON with one thing per line, but short lists (matrices, edges,
    colors) kept on one line so a drawing or a piece reads at a glance."""
    pad = ' ' * indent
    if isinstance(value, dict):
        if not value:
            return '{}'
        inner = ',\n'.join(f'{pad} {json.dumps(k)}: {dump(v, indent + 1)}' for k, v in value.items())
        return '{\n' + inner + '\n' + pad + '}'
    if isinstance(value, list):
        if all(not isinstance(v, (dict, list)) for v in value):
            return json.dumps(value)               # a matrix, an edge, a color: one line
        inner = ',\n'.join(pad + ' ' + dump(v, indent + 1) for v in value)
        return '[\n' + inner + '\n' + pad + ']'
    return json.dumps(value)


def split(object_path, folder):
    doc = json.loads(Path(object_path).read_text())
    folder = Path(folder)
    names = name_drawings(doc)

    def rename(piece):
        piece = dict(piece)
        if 'drawing' in piece:
            piece['drawing'] = names[piece['drawing']]
        if 'tween' in piece and 'morph' in piece['tween']:
            piece['tween'] = dict(piece['tween'], morph=[names[m] for m in piece['tween']['morph']])
        return piece

    files = {}
    for symbol_name, symbol in doc['symbols'].items():
        keys = [dict(key, pieces=[rename(p) for p in key['pieces']]) for key in symbol['keys']]
        files[f'symbols/{"/".join(safe(part) for part in symbol_name.split("/"))}.json'] = \
            {'name': symbol_name, **dict(symbol, keys=keys)}
    for drawing_id, drawing in doc['drawings'].items():
        files[f'drawings/{names[drawing_id]}.json'] = drawing
    top = {k: v for k, v in doc.items() if k not in ('symbols', 'drawings')}
    if 'brushes' in top:
        top['brushes'] = {b: dict(brush, art=[names[a] for a in brush['art']]) for b, brush in top['brushes'].items()}
    files['object.json'] = top

    for path, content in files.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(dump(content) + '\n')
    return len(files)


def join(folder, object_path):
    folder = Path(folder)
    doc = json.loads((folder / 'object.json').read_text())
    drawings = {}
    for path in sorted((folder / 'drawings').rglob('*.json')):
        drawings[path.relative_to(folder / 'drawings').with_suffix('').as_posix()] = json.loads(path.read_text())
    symbols = {}
    for path in sorted((folder / 'symbols').rglob('*.json')):
        symbol = json.loads(path.read_text())
        symbols[symbol.pop('name')] = symbol
    # Keep the root first, then the order the files sort in: renderers don't care.
    doc['symbols'] = symbols
    doc['drawings'] = drawings
    Path(object_path).write_text(json.dumps(doc))


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] not in ('split', 'join'):
        sys.exit(__doc__)
    if sys.argv[1] == 'split':
        print(split(sys.argv[2], sys.argv[3]), 'files')
    else:
        join(sys.argv[2], sys.argv[3])
