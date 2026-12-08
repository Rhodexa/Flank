# The symbol object — draft 0

Status: **experiment** (2026-12-09). Written to get one frame on screen.
Expect it to change: nothing here is promised to stay.

One JSON file holds a symbol and everything it uses: the symbols inside it
and their drawings. Everything is a symbol: a character, a part and a scene
are all the same kind of thing.

## The file

```json
{
  "flank": 0,
  "source": { "file": "stk_c01_twilight_sparkle.fla", "symbol": "~TS_Character" },
  "root": "~TS_Character",
  "symbols": { "<name>": { ... } },
  "drawings": { "<id>": { ... } },
  "notes": [ "things the converter couldn't carry over" ]
}
```

## A symbol

```json
{
  "length": 120,
  "keys": [
    { "frame": 0, "duration": 4, "pieces": [ ... ] },
    { "frame": 4, "duration": 2, "pieces": [ ... ] }
  ]
}
```

- **Frame first.** A *key* says what the symbol shows from `frame` for
  `duration` frames. A key exists wherever anything changes, on any layer.
- **Pieces** are listed **back to front**: list order *is* draw order.
  There are no layers in the file; a layer was only ever a place in the
  draw order.

## A piece

Every piece has an `id`. The same id in two keys means **the same piece**
(the hoof in frame 10 is the hoof in frame 11).

A piece shows a **drawing**:

```json
{ "id": "eye", "drawing": "d17", "matrix": [1, 0, 0, 1, 12.5, -40] }
```

or a **symbol**:

```json
{ "id": "hoof", "symbol": "PTS_FrontLeg_3-4_hoof", "start": 0, "loop": "loop",
  "matrix": [a, b, c, d, tx, ty], "color": [1, 1, 1, 1, 0, 0, 0, 0] }
```

- `matrix`: `[a, b, c, d, tx, ty]`, Flash's convention, pixels, y down.
  Missing means no transform.
- `start`, `loop`: which frame of the symbol shows when the key begins,
  and how it advances after that, as Flash does: `loop` (wraps around),
  `play once` (stops at the end), `single frame` (doesn't advance).
- `color`: a color transform, `[r, g, b, a]` multipliers then `[r, g, b,
  a]` offsets (offsets in 0–255). Missing means none.
- `mask: "m1"`: this piece is not drawn; its shape is mask `m1`.
- `clip: "m1"`: this piece is only visible inside mask `m1`.
- `group: "g3"`: these pieces were one Flash group (kept so it can be
  rebuilt).

## A drawing

Stored as **edges**, exactly as Flash stores them: each edge says which fill
is on its left, which on its right, and which stroke runs along it.

```json
{
  "fills":   { "1": { "color": "#C49FE0" }, "2": { "color": "#000000", "alpha": 0.5 } },
  "strokes": { "1": { "color": "#352A4C", "weight": 1.5, "caps": "round" } },
  "edges": [ [1, 0, 0, "!1220 -340[1300 -360 1380 -300|1400 -100"] ]
}
```

- `edges`: `[fill_left, fill_right, stroke, path]`, `0` meaning none.
  `path` is Flash's own edge string, unchanged: `!x y` move, `|x y` line,
  `[cx cy x y` curve, coordinates in twips (1/20 px), `#` for hex numbers.
  Kept as-is because it's compact and loses nothing.
- Gradients: `{ "linear" | "radial": { "matrix": [...], "stops": [[ratio,
  "#color", alpha], ...] } }`, as Flash defines them.
- Closed shapes are **not** stored. A renderer builds them when it draws.

## Not carried yet

Tweens, bitmaps, text, filters, blend modes. The converter lists anything
it skipped in `notes`.
