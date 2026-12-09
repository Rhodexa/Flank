# Format test: can a fresh session edit a character?

Part of Flank's format experiments (Handbook question #6). The same
character, Twilight Sparkle, is stored in two layouts:

- **A**: one JSON file (`checks/runs/format-test/A/twilight.json`), the format before 2026-12-08.
- **B**: a folder with one small file per symbol and per drawing, named
  after where they're used (`checks/runs/format-test/B/twilight/`).

Each layout gets its own **fresh Claude Code session**, started by Rhode in
that layout's folder, so it knows nothing about Flank and Rhode can watch.
The session gets only the brief below, saved in each folder as `BRIEF.md`.
Open the session in the folder and say: *Read BRIEF.md and do what it asks.*

Afterwards, Flank's side checks the result:

```
python3 experiments/check_edit.py ORIGINAL_FOLDER \
    checks/runs/format-test/B/twilight  checks/results/<date>_format-test-B.png
```

It lists every drawing and symbol that changed and renders before/after
poses. A run passes when exactly the asked-for things changed.

The right answers (don't put these in the brief):

1. The pink streak `#ED438D` is in the mane, hair and tail drawings
   (`TS_Mane`, `TS_Hair_01`, `TS_Hair_02`, `TS_Tail`): 26 drawings, plus one
   tail drawing drawn off-palette in `#ED478C` (27 in all; the first test
   agent found that one, the answer key had missed it). The cutie mark uses
   a near-identical pink, `#EC448C`, which must **not** change.
2. The cutie mark is the symbol `TS_CutieMark`; removing its pieces (or the
   pieces that place it) in every pose hides it.

---

## The brief

> **Who you are working for:** Rhode, an artist and animator, is testing
> how easy a file format is to understand and edit. You know nothing about
> the format yet, and that is the point: work it out from the files.
>
> **What's here:** this folder holds one cartoon character, Twilight
> Sparkle (a purple pony from My Little Pony), converted from an Adobe Flash
> file into JSON: {LOCATION}. Work only inside this folder. Don't look for
> code or documentation elsewhere on the computer.
>
> **Two edits:**
>
> 1. Make the pink streak in her mane and tail gold (`#E8B830`), in every
>    pose. Nothing else should change color.
> 2. Remove her cutie mark (the star symbol on her hip) from every pose,
>    leaving everything else as it is.
>
> Edit the files in place. You may use any command-line tools, including
> small scripts, but keep the files in the same format.
>
> **When you're done, report:**
> - what you changed (files, and how many),
> - how you found the right things to change,
> - anything confusing or ambiguous about the format, and anything you're
>   unsure you got right,
> - roughly how long it took and how much of the data you had to read.

---

## Results

### 2026-12-08, run 1 (one agent per layout, Claude Opus 5.5)

| | A (one file) | B (folder) |
|---|---|---|
| Result | **pass**: 27 drawings recolored, cutie mark removed from 5 leg symbols (19 placements), nothing else | **pass**: identical edits |
| Cutie mark symbol | deleted, with its 23 drawings | left in place, unused |
| Time, tool calls | 1 min 13 s, 10 | 2 min 7 s, 18 |
| Read by hand | small samples of the file | ~5 files |

Both agents treated the data as something to query with scripts, not text
to read, so the layout barely mattered to them. Both found the off-palette
tail pink. Both broke "work only in this folder" by saving a backup
elsewhere.

What confused them is about the **content**, not the layout:

- **Fingerprint drawing names** (A): the only way to know what a drawing is
  was to see which symbol uses it. Readable names don't need a folder;
  the single file could use them too.
- **Layer names** are the artists' own ("Twilight Sparkle_3"), so names say
  little below the symbol level.
- **Color tints are 8 numbers**, not colors (B): the horn magic is tinted
  exactly `#ED438D`, the streak's pink, but nothing makes that visible.
- **Edge strings contain `#` hex numbers** (B), which look like colors to
  any search for `#RRGGBB`.
- **Hide or delete?** One agent deleted the unused cutie mark, the other
  kept it. The format doesn't say whether unused symbols belong.

## Round 2: edits that need understanding (2026-12-08)

Folder layout only. Two tasks, two fresh agents each, Twilight converted
from her stock file. `experiments/check_edit.py` compares each result with
the original: what changed, and a before/after contact sheet.

- **Eyes:** add a new closed-eyes pose to the head chart without breaking
  the existing ones.
- **Freckle:** add a small freckle to her cheek, in every view where that
  cheek shows.

| Run | Result | What it did | Time |
|---|---|---|---|
| eyes-1 | pass | new head frames 300–301 with blink frame 2; read "the pose" as 2 frames | ~4 min |
| eyes-2 | pass | new head frame 300 with blink frame 3 | ~4 min |
| freckle-1 | pass | new `TS_Freckle` drawing and symbol, placed on 21 head keys; back views untouched | ~5 min |
| freckle-2 | pass | same placement, nearly identical | 25–30 min, lost its scratch files to another run |

All four passed. What slowed them down:

- **Chart frames had no names.** Both eyes agents rendered frame after
  frame to learn which blink frame is "closed". Flash had the answer in
  frame labels ("normal", "no top lashes", "a,e,i") that Flank dropped.
  **Fixed:** keys now carry `labels`.
- **Shared frames are invisible.** A head frame used by a later key
  (frame 133 reuses head 100) only shows up by searching the whole folder.
- **Adding frames past a symbol's end** wasn't covered by the spec.
  **Fixed:** the spec now says a symbol can grow.
- **Overlays hide pieces.** `TS_Mouth_front(chin)` is a skin-colored patch
  above the cheek; a freckle placed under it disappears.
- **The folder doesn't explain itself:** edge syntax, `S<n>` style tokens,
  and units (twips in drawings, pixels in matrices) are only in the spec.
- **Brief wording:** "frame" vs "view", and "which cheek is nearest".
- **Shared scratch space:** agents' helper files collided. Next round, each
  agent gets its own scratch folder.

## Round 3: labels and a README in the folder (2026-12-09)

Same folder layout, now with frame labels on keys and a `README.md` in the
folder. Each agent had its own `scratch/` folder. Freckle brief reworded:
"her own left cheek", one freckle that stays on that cheek as she turns.
New task, **blink**: make her blink once from frame 50, with her existing
eye drawings.

| Run | Result | What it did | Time |
|---|---|---|---|
| blink-1 | pass | split the head key; both eyelids play their own blink (frames 1–6 under "normal") with `play once`; frames 50–55 changed | ~3 min |
| blink-2 | pass | same blink, one key per frame with `single frame`; frames 50–54 changed | ~5 min |
| freckle-1 | pass | freckle piece in 34 head keys, incl. unused poses; on the viewer's right in front views; hidden when she faces right and in back views | ~5 min |
| freckle-2 | pass | same views, 16 head keys (skipped unused poses) | ~6 min |

- **Labels worked.** Both blink agents found the blink through "normal" in
  the eyelid charts instead of rendering frame by frame; round 2's eyes
  agents rendered for minutes.
- **The README worked.** Both freckle agents started from it and no one
  asked about edge syntax, units or `S` marks.
- **Clear wording fixed the freckle.** No cheek-switching this time.
- **No collisions** with a scratch folder per agent.
- **README gaps, now filled:** masks and clips, groups, how `play once`
  counts across keys, whole vs decimal numbers.
- **Still hard, and about the art, not the format:** the head turns by
  mirroring the same skull, so "her left" changes meaning per view; and
  skin-colored overlays (chin, squint cheek) hide anything placed under
  them. Both agents worked it out, by rendering.
- **Open question:** should an edit also cover unused poses? One agent
  did, one didn't. Both reasonable; a brief should say.

## Round 4: retiming a scene (2026-12-09)

Shot `MLP924_026` (Tirek, Chrysalis, Cozy Glow, the bell), 239 frames.
Task: a 12-frame pause at frame 120, everything frozen, then carry on.
Exact answer, so `experiments/check_retime.py` compares new frames with the
old frames they should be, pixel for pixel (26 frames: around the pause,
every key after it, the last frame).

| Run | Result | Time |
|---|---|---|
| retime-1 | pass, 26/26 frames identical | ~2 min |
| retime-2 | pass, 26/26; its own check caught a first-pass mistake | ~4 min |

Both made the **same** edit, to one file (`symbols/scene.json`): split the
key that spans frame 120, set the two moving symbols (background, Tirek)
to `single frame` 120 during the pause, `start` 121 after it, and move
every later key, and its tweens, 12 frames later. Neither touched a
character, mouth or eye: freezing a parent freezes all inside it.

- **The trap: `tween.frame`** is a frame of the symbol's timeline, not of
  the key. The README didn't mention tweens at all. retime-2 first missed
  it (the bell glow showed early) and fixed it from its renders. **Fixed:**
  the README explains tweens.
- **What happens past a symbol's end** (`play once`, `single frame`) was
  unwritten. **Fixed** in the README.
- The stock-file worry (symbols on their own clocks) didn't bite: nesting
  makes a pause one edit at the top. A slowdown (every frame twice) would
  be the harder test: `play once` children advance one frame per frame.
