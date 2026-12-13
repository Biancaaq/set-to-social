# Plan: transitions and edit templates

Changes to steps 4 and 5 of [EDIT_PIPELINE.md](EDIT_PIPELINE.md). Written 2026-12-12 from five reference
videos and published video-editing skills.

## What the references do

Measured frame by frame. Four are CapCut templates (30 fps), one is an Instagram reel (24 fps).

| Reference | Length | Cutting | Signature |
|---|---|---|---|
| `download` | 19 s | Long shots | Soft-focus opening. Then a vertical smear on every pulse (every 11 frames), blown out to white after the drop |
| `download (1)` | 16 s | Hard cut about every second | Nothing but cuts, and a small static title in the center |
| `download (2)` | 54 s | 2-3 s shots | Shutter opening, title card, whip, radial zoom, split screen, framed photo |
| `download (3)` | 22 s | Hard cut about every 2.3 s | Large title on the first shot only |
| `SaveClip` | 56 s | Bursts of fast cuts, then holds | 16:9 window on black, window width changes, line of text above, black and white passages, 2-frame negative |

Two findings shape the design:

1. **Most effects don't blend two clips.** They are hard cuts on the beat. The outgoing shot accelerates into the
   cut over 2-6 frames and the incoming one settles over 3-6. So they need no extra footage from either clip.
2. **A beat pulse is the same effect inside one shot.** One mechanism serves both.

## What the published skills say

| Guideline | Source | Used for |
|---|---|---|
| Ease-out cubic, never linear | [video-use](https://github.com/browser-use/video-use), [Remotion](https://github.com/remotion-dev/skills) | Every ramp |
| Clamp every animated value | Remotion | Every ramp |
| Captions go on last | video-use | Title is drawn after all effects |
| Hard cuts between normalized segments | [ecliptic](https://github.com/ecliptic-ai/skills) | Already so |
| -14 LUFS, peak at or under -1 dBTP | video-use | Already so |

None of them covers whips, beat pulses, flash safety or 9:16 safe zones with numbers. Those values come from
the references, or are our own choice: at most one flash per 0.4 s (WCAG 2.3.1 allows three per second),
and text only in the middle of the frame, away from the apps' own buttons.

## Changes

1. **Renderer.** Replace ffmpeg's `xfade` graph with a compositor: ffmpeg decodes each segment to raw frames,
   OpenCV applies the effects, ffmpeg encodes. `xfade` can't do a radial blur, an eased smear or a pulse inside
   a shot. Cut times, frame counts, color handling and sound don't change.
2. **Effects** (`effects.py`). `flash`, `zoom` and `whip` redone to match the references. New: `smear`, `burn`
   (smear blown out to white), `invert`, `dip` (to black). `crossfade` stays the only one that overlaps clips.
3. **Templates** (`templates.py`), as data, so a new one is a few lines:

   | Template | From | Cuts | Effects |
   |---|---|---|---|
   | `classic` | Today's edit | As today | As today. Stays the default |
   | `quick_cuts` | `download (1)` | 2 beats | None. Small title throughout |
   | `moments` | `download (3)` | 4 beats | None. Large title on the first shot |
   | `pulse` | `download` | 8 beats | Focus opening, smear per beat, burn after the drop |
   | `headliner` | `download (2)` | 4 beats | Shutter opening, whip and zoom in turn, title |
   | `cinema` | `SaveClip` | 2 beats | 16:9 window, black and white before the drop, negative on the drop |

4. **Small edits afterwards** (`Style`, saved with the plan): title, effect strength, look, and the transition of
   any single slot. Changing them only repeats the render.
5. **Flash limit.** Always on, whatever the template and edits ask for. It only governs effects we add: a strobe
   in the footage stays.
6. **Ways in.** Command line (`--template`, `--title`, `--plan` to restyle a saved plan) and the staff API
   (`PUT /renders/{id}/style`).
7. **Dropdown for staff**, above the segments of a draft, with the title. It marks one template as suggested and
   says why (`suggest` in `templates.py`: mood, drop, length of the shots). Nothing is applied until staff choose.

## Left out on purpose

- **Strobe** (alternating black frames, in `SaveClip`): 12 flashes a second is a seizure risk.
- CapCut's own assets, fonts and music.

## Next

1. Recut a draft to the template's pace. In the staff flow the cuts are fixed when the draft is made, so a template
   there changes the style and not the cutting speed. The command line does both.
2. Split screen of three synced cameras, opening one by one on the beat (`download (2)`). It suits our footage best
   of all, but a slot must then hold several clips.
3. Framed photo and 3D flip (`download (2)`).
