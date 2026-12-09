"""Reading a symbol object folder (format/symbol-object.md) into memory.

The renderers work on one in-memory object: {root, symbols, drawings,
brushes, ...}, drawings keyed by their path in the folder. Color effects
are turned from what the file says ({"tint": "#ED438D", "amount": 1}) into
the numbers the renderers multiply and add with.
"""
import json
from pathlib import Path

NO_COLOR = [1, 1, 1, 1, 0, 0, 0, 0]


def color_transform(effect):
    """A color effect as the file writes it → [r, g, b, a multipliers,
    r, g, b, a offsets (0–255)]."""
    if 'multiply' in effect:
        return list(effect['multiply']) + list(effect['add'])
    transform = list(NO_COLOR)
    if 'tint' in effect:
        amount = effect.get('amount', 1)
        color = effect['tint']
        transform[:3] = [1 - amount] * 3
        transform[4:7] = [int(color[i:i + 2], 16) * amount for i in (1, 3, 5)]
    if 'alpha' in effect:
        transform[3] = effect['alpha']
    return transform


def load(folder, hidden=True):
    """The object in `folder`, ready for the renderers. Pieces on layers the
    artist switched off (`"hidden": true`) are drawn, as Flash's export
    draws them (the show's files say "include hidden layers"); with
    `hidden=False` they're left out, as on Flash's stage."""
    folder = Path(folder)
    if not (folder / 'object.json').exists():
        raise SystemExit(f'{folder}: not a symbol object folder (no object.json)')
    doc = json.loads((folder / 'object.json').read_text())
    doc['drawings'] = {path.relative_to(folder / 'drawings').with_suffix('').as_posix(): json.loads(path.read_text())
                       for path in sorted((folder / 'drawings').rglob('*.json'))}
    doc['symbols'] = {}
    for path in sorted((folder / 'symbols').rglob('*.json')):
        symbol = json.loads(path.read_text())
        for key in symbol['keys']:
            if not hidden:
                key['pieces'] = [piece for piece in key['pieces'] if not piece.get('hidden')]
            for piece in key['pieces']:
                if 'color' in piece:
                    piece['color'] = color_transform(piece['color'])
                end = piece.get('tween', {}).get('to', {})
                if 'color' in end:
                    end['color'] = color_transform(end['color'])
        doc['symbols'][symbol.pop('name')] = symbol
    return doc
