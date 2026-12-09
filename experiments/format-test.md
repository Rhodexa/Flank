# Format test: can a fresh session edit a character?

Part of Flank's format experiments (Handbook question #6). The same
character, Twilight Sparkle, is stored in two layouts:

- **A**: one JSON file (`checks/runs/format-test/A/twilight.json`), today's format.
- **B**: a folder with one small file per symbol and per drawing, named
  after where they're used (`checks/runs/format-test/B/twilight/`).

Each layout gets its own **fresh Claude Code session**, started by Rhode in
that layout's folder, so it knows nothing about Flank and Rhode can watch.
The session gets only the brief below, saved in each folder as `BRIEF.md`.
Open the session in the folder and say: *Read BRIEF.md and do what it asks.*

Afterwards, Flank's side checks the result:

```
python3 experiments/check_edit.py checks/runs/format-test/originals/twilight.json \
    checks/runs/format-test/B/twilight  checks/results/<date>_format-test-B.png
```

It lists every drawing and symbol that changed and renders before/after
poses. A run passes when exactly the asked-for things changed.

The right answers (don't put these in the brief):

1. The pink streak `#ED438D` is in the mane, hair and tail drawings
   (`TS_Mane`, `TS_Hair_*`, `TS_Tail`). The cutie mark uses a near-identical
   pink, `#EC448C`, which must **not** change.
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
