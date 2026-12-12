# From synced clips to finished video

Detailed plan for everything after sync (steps V and VI of [SPEC.md](SPEC.md)).
Status 2026-12-12: built, tested on simulated events only. No real multi-phone footage yet.
Code lives in `backend/app/pipeline/`.

**In:** `event.json` with the reference audio, the setlist and the synced clips (offset, drift, confidence).
**Out:** per moment, an edit plan (`plan_N.json`) and a 1080×1920, 30 fps MP4.

```
reference audio ─► 1 music: beats, bars, energy, drops ─┐
                                                        ├─► 3 moments ─► 4 edit plan ─► 5 render
compressed copies ─► 2 scores: quality per second, crop ┘
```

| Step | File | Needs |
|---|---|---|
| Shared data types, scorer weights | `models.py` | – |
| 1. Music | `music.py` | reference audio only |
| 2. Scores | `scorers.py`, `media.py` | compressed copies only |
| 3. Moments | `moments.py` | 1 and clip coverage |
| 4. Edit plan | `planner.py` | 1, 2, 3 |
| 5. Render | `render.py`, `effects.py`, `templates.py` | edit plan, HD originals |
| Runner | `run.py` | `python -m app.pipeline.run event.json out/` |

Steps 1 and 2 are the slow ones and are cached as JSON in the output folder, so swapping an angle or
changing a mood only repeats 3–5. All times are seconds, on two clocks: *timeline* (reference audio)
and *clip*. Conversion lives only in `SyncedClip.to_clip` / `to_timeline`.

## 1. Music: beats, bars and drops

**Sections.** The file is read once in chunks into small per-frame features, so memory stays bounded on long sets (560 MB measured at 29 minutes).
A sweep of 20 s windows estimates the tempo; where it jumps to another tempo that then holds, the change is
located from the audio (which grid explains the onsets on each side). Setlist starts only help: they may be
5-10 s off, and a detected change near one replaces it. Each section is analyzed alone (own tempo, beats, bars,
drops) and the results are joined, with no doubled beat at the join. Without a setlist the tempo changes alone
cut the file.

**Beats.** Per section, librosa's beat tracker gives a rough pulse and tempo. If one grid `t0 + k*period`, fitted
to the onsets, explains them almost as well as the tracked beats do, the grid is used: exact, no jitter, and it
runs through breaks without drums. Otherwise (a live drummer) the tracked beats are repaired (gaps filled from
the local tempo, doubled beats removed) and fitted with short local lines, which follows drift but not noise.
Either way a constant offset corrects the onset detector's latency, and the grid is moved half a beat if the
bass returns between beats (at a drop) or hits harder there. Target: within 35 ms (one video frame).

**Bars.** We assume 4/4. Of the four possible positions for "the 1", take the one where bass onsets and
chord changes are strongest, with detected drops voting too.

**Energy.** Per beat: loudness (dB) and bass level, scaled 0–1 between the recording's own 10th and 95th
percentile, so a quiet recording isn't "low energy" throughout.

**Drops.** A drop is where the bass and kick *return and stay* after a build-up or break. For every bar line,
compare the bars before and after:

| Signal | Meaning |
|---|---|
| Bass jump (20–150 Hz): the weakest of the next 4 bars vs the louder of the 2 bars before | The kick and bass come back and stay. Main signal; a one-bar gap or fill never passes |
| Loudness jump, same windows | Everything hits at once |
| Build-up: rising treble or denser onsets in the 4 bars before | Risers and snare rolls |

Keep local peaks at least 8 bars apart that pass a minimum bass jump, and put each on the first beat where the
bass is fully back. Each gets a strength from 0 to 1 and a
reason. The start of a song out of silence isn't a drop. A song with no drop is normal (ballads, rock):
then the energy curve alone decides.

## 2. Scores: how good is each second of each clip

Frames are read once per clip from the compressed copy, at 10 fps, and shared by all scorers. Each scorer
returns 0–1 and a short reason per 1-second window. A scorer that crashes or can't tell is left out of the
average, not counted as zero.

| Scorer | Measures | Low score when |
|---|---|---|
| `sharpness` | How crisp edges are, so noise and brightness don't help | Blurred, out of focus |
| `exposure` | Share of crushed and blown pixels, useful range | Black, lens covered, whited out. Dark with lit parts is fine: it's a concert |
| `stability` | Camera motion from global frame alignment | Shaking, whip pans. Smooth pans lose little |
| `framing` | Interest kept by the best 9:16 crop | Action spread wider than the crop |
| `movement` | Motion left after removing camera motion | Static scene |
| `light_show` | Changes in brightness and color | Constant light |

**Crop.** Interest = movement + local contrast + brightness. The crop center is the peak of interest under a
9:16 window, smoothed over time. It stays fixed within a segment, so the crop never wobbles.

Left for later: crowd jumping, phone lights, selfie, singing, close-up. They need a face or image-text model.

## 3. Moments: which 15–30 seconds

Candidates: every start on a bar line, every length in whole bars between 15 and 30 s. Discard those that

- cross a song boundary,
- at any point have fewer than 2 trusted cameras (confidence ≥ 0.6) from different people,
- contain footage nobody could use (no window above a minimum quality).

Rank the rest:

| Part | Why |
|---|---|
| Different people filming (main part) | The spec's definition of a moment |
| Average energy | Drops and peaks |
| Drop strength, if one falls 2–4 bars after the start | Short build-up, then the payoff. Late drops lose viewers |
| Phrase fit: 8, 12 or 16 bars, or ending at an energy change | Doesn't stop mid-phrase |
| Small bonus for shorter | Ties go to the tighter video |

**This is how the length is chosen:** long enough for build-up plus payoff in whole phrases, extended only if
the added bars hold their energy and coverage. At 128 BPM a bar is 1.9 s: 8 bars = 15 s, 16 bars = 30 s.

Then take the best, drop candidates overlapping it, and repeat for the number of videos wanted. Staff-marked
times go first. Mood is *energetic* or *calm* from tempo, loudness and drops; staff can override it.

## 4. Edit plan: which angle when

**Cut points.** Walk the beats: calm 8 beats; energetic 4, or 2 while energy is high. A cut always lands
exactly on the drop, with 2-beat cuts in the bar before it and a held 4-beat shot after it. 2-beat cuts need at
least 4 different people with usable footage at that point, last at most 4 bars in a row, and are followed by
4 bars of 4-beat cuts (the bar before a drop and the held shot after it are exempt).

**Angles.** Choose the sequence that maximizes total segment score (average of window scores, weighted by
mood) with a beam search. Looking ahead avoids spending the best camera right before the drop. Rules:

- The clip must cover the segment **plus half of each transition**.
- Never the same camera twice in a row if another usable one exists. Black or blurred options are dropped first
  when anything else can cover the segment, so a good camera is reused rather than a bad one let in.
- Each earlier use of an author lowers their next score. Aim for at least 3 authors.
- The worst second counts too, not only the average, so one black second sinks a segment.
- Violent shaking (stability near 0) is a soft penalty on the window, not a ban: handheld footage stays usable.
- Clips under the confidence limit are never used.

**Surplus for staff.** Besides the automatic pick, every slot (the stretch between two cuts) lists up to
`SURPLUS_PER_SLOT` (3) cameras that cover it, best score first and without black or blurred ones while
others cover it, as `EditPlan.candidates`. Fewer when fewer cameras cover that slot. Staff can choose one per
slot (`segments_from_picks`): the cuts, transitions and the half-transition coverage stay those of the slot,
and neighbors on the same camera are merged except at a drop. A video that fails while rendering a choice returns to review (`POST /renders/{id}/retry`) with its decisions kept. See the admin flow in the README.

**Transitions.** Energetic: hard cuts, with a flash, zoom or whip on a drop (in turn by drop order in the event). Calm: crossfades. No
transition is longer than half of its shortest neighbor.

**Templates.** The above is the `classic` template. `quick_cuts`, `moments`, `pulse`, `headliner` and `cinema`
(`templates.py`) choose other transitions, beat pulses, an opening, a look and a title, and a fixed number of
beats per cut. `EditPlan.style` names the template and holds the small edits on top: title, effect strength,
look, and the transition of single slots. Background and sources: [TRANSITIONS_PLAN.md](TRANSITIONS_PLAN.md).

```sh
# all videos with a template
uv run python -m app.pipeline.run event.json out --template headliner --title "Night 2"
# change one finished video: its cuts and cameras stay
uv run python -m app.pipeline.run event.json out --plan out/plan_1.json --intensity 0.5 --transition 3=whip
```

Transitions: `cut`, `crossfade`, `flash`, `zoom`, `whip`, `smear`, `burn`, `invert`, `dip`.

## 5. Render

1. Turn cut times into output frames once, from the start of the moment: `round((t − start) × 30)`. Rounding
   each segment separately would build up drift.
2. Per segment: seek in the HD original by time, apply rotation, HDR → SDR, drift, 30 fps, crop to 9:16,
   scale to 1080×1920. Add half-transition handles. Exact frame count.
3. Compose frame by frame: look, effect, opening, layout, title. Only a crossfade overlaps two clips, centered on
   the beat. Every other transition is a hard cut on the beat that builds up before it and settles after it, so it
   needs no extra footage. Effects that flash the whole picture are kept at least 12 frames (0.4 s) apart.
4. Sound: the reference audio for exactly that range, loudness set to −14 LUFS, short fades at both ends.
5. H.264 with NVIDIA encoding, or CPU if unavailable. Check the result: size, fps, duration.

## Libraries

Everything runs locally. Full license texts: [THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md).

| Library | For | License |
|---|---|---|
| librosa | Beats, onsets, spectra | ISC |
| NumPy, SciPy | Math, filters, peaks | BSD-3-Clause |
| OpenCV (headless) | Frame analysis | Apache-2.0, bundles FFmpeg libraries (LGPL-2.1) |
| soundfile | Read and write audio | BSD-3-Clause, bundles libsndfile (LGPL) |
| soxr (through librosa) | Resampling | LGPL-2.1+ |
| Pydantic (already used) | Data types | MIT |
| FFmpeg, separate program | Decode, render, encode | GPL-3.0 for the build on this laptop |

FFmpeg is run as a separate program and isn't shipped with the repo. If we ever distribute it, the GPL's
terms apply to that build. H.264 is also covered by patents, which matters commercially, not for a demo.

Deliberately not used: **madmom** (its models are non-commercial) and **Essentia** (AGPL).
**beat_this** (MIT, code and weights) is the upgrade if librosa's beats or bars prove wrong on live
recordings. It needs PyTorch, so it isn't worth it before that.

## How it's tested

No freely licensed set of several phones filming one song turned up, so `backend/tools/simulate_event.py`
builds one from **real** festival phone videos and a **real** dance track (Creative Commons, credited in
`testdata/CREDITS.md`). Each simulated phone gets its own start time, recorder drift, container, rotation
and phone-like sound. Because we place them, we know the right answer.

| Check | Target |
|---|---|
| Beats | 95% within 35 ms on a generated track with known beats |
| Drops | All found on the generated track, at the right bar, with no false ones |
| Bad footage | Black, blurred and badly synced clips never appear |
| Cuts | All on detected beats |
| Render sync | Within 1 frame, read from time codes drawn into test clips |
| Variety | At least 3 authors, no camera twice in a row |
| Output | 1080×1920, 30 fps, 15–30 s, sound and picture equally long |

**Results on the simulated event** (18 clips from 11 people, 2 songs, 10 minutes of footage):

- All drops in the first song found (bars 8, 16, 40 and 72), and the second song's at 38.4 s. There is no
  hand-labelled reference for these: they were checked against the bass and loudness curves.
- Three videos of 15–21 s, every cut on a beat, 3 or more authors each.
- Black, blurred and badly synced clips never used. The violently shaking clip was used once, for 0.86 s.
- Sync: median error under 15 ms. At most 2% of frames are over one frame off, all in clips
  where the simulated phone itself skipped pictures.
- About 2 minutes 15 seconds for everything on the development laptop, without sync.

Repeat it from `backend/`:

```sh
uv run python -m tools.fetch_footage
uv run python -m tools.simulate_event
uv run python -m app.pipeline.run ../testdata/event/event.json ../testdata/out
uv run python -m tools.check_videos ../testdata/event/event.json ../testdata/out
```

Add `--timecode` to the simulator and the checker (folder `event_timecode`) to measure sync frame by frame.

**Known limits**

- Music is assumed to be 4/4. A drop in the last 4 bars of a song is missed.
- Without a correct setlist, beats can be wrong in a song's fade-out, before a song with another tempo.
- Scorer thresholds are tuned on mostly daylight footage, with two stage clips and one club clip.
- HDR was only tested with simulated HLG, not a real iPhone Dolby Vision file.
- The crop follows movement and contrast, not people, so it sometimes picks a passer-by or cuts someone off.

**What the simulation can't show:** the footage isn't really of that song, so artist movement doesn't match
the music, and it doesn't test sync itself.

## Needed from you

1. **Real footage (most important):** one song filmed by 5 or more phones at once, plus the soundboard or a
   good recording, with everyone's permission. Original files, not sent through WhatsApp, which recompresses.
   Include some landscape, some shaky, and an iPhone HDR clip.
2. **Ten minutes of judgment:** for 2–3 songs, the times *you* call the drops, and which rendered videos you
   would post. This tunes the weights.
3. **Event genre:** electronic, pop, rock or a mix? Drop detection is built for electronic music first.
4. **Sync's output** in the `SyncedClip` format (`models.py`), from whoever builds it.
5. **Music rights** for any song in a video you show publicly.
