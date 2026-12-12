# SetToSocial: product spec

Status: agreed as the ideal demo, 2026-12-12, not yet scoped down. Nothing in this document is built yet.

SetToSocial turns phone footage from a concert, festival or club night into finished vertical videos the same evening. It collects clips from fans and staff, syncs them to the soundboard recording, picks the best angles and cuts them on the beat.

It produces two things from the same footage:

| Output | For | What it is |
|---|---|---|
| **Official clip** | Event organizer | A 15–30 s vertical video cut from many people's footage, approved by swipe, with credit to the authors |
| **Wrapped** | Each fan who uploaded | A personal, shareable recap of their night, including whether they made an official clip |

Wrapped is also the fan's reason to upload, so the two outputs feed each other.

## 1. Scope

This spec describes the **ideal demo**. Every requirement has a tag so it can be scoped down by cutting from the bottom:

- **[M] Must:** without it the demo doesn't make its point.
- **[S] Should:** part of the ideal demo, but the story survives without it.
- **[C] Could:** later iteration.

The tags are a first proposal, not something the team has agreed.

**Not in scope:** live streaming, a native app, cash payments to fans, clearing music rights on the organizer's behalf, and identifying people by face.

## 2. People

| Who | Wants | Does |
|---|---|---|
| **Fan** | To be part of the official video and have something to share | Scans a QR code, uploads, gets Wrapped and a reward |
| **Staff** | Good content without editing work | Uploads footage, enters the setlist, reviews drafts, checks reward codes |
| **Organizer** | Posts out while people still care | Confirms rights, approves and exports clips |
| **Post author** | Credit, and a say in how their video is used | Is invited to submit the original of something they already posted |

## 3. How it works

```
 Fan / staff upload ─┐
                     ├─► HD original ──► compressed copy ──► analysis ──► sync
 Post author invited ┘        │            (II)                           (IV)
 (III)                        │                                            │
                              │                                            ▼
                              │         official clip ◄── edit plan ◄── pick moments
                              └───────► rendered in HD      (VI)         and angles (V)
                                              │
                                  approve ► export ► Wrapped + reward (III)
```

Roman numerals match the original whiteboard list. **All analysis runs on the compressed copy. Only the final render reads the HD original.**

## 4. Requirements

### I. Collecting footage

Each event has one hashtag (for example `#DemoFestMainStage`), which is its public identifier, and an upload page reached by QR code or link.

- **I-1 [M]** A fan uploads from the phone browser. No app and no password.
- **I-2 [M]** The fan gives an email (required) and an Instagram or TikTok handle (optional, used for credit).
- **I-3 [M]** The fan ticks one required consent box before uploading (section 6).
- **I-4 [M]** Accepted files: MP4 or MOV, 5 seconds to 5 minutes, up to 2 GB each, with no limit on the number of clips per fan. A rejected file says which limit it broke.
- **I-5 [M]** Uploads resume after a lost connection instead of restarting, because venue signal is poor.
- **I-6 [M]** Staff upload through the same flow, with their clips marked as staff footage.
- **I-7 [M]** Staff upload the reference audio, ideally the soundboard recording. It is recommended, not required.
- **I-8 [M]** Staff enter a setlist: artist, song and approximate start time.
- **I-9 [S]** Clips are checked automatically for unsafe content. Flagged clips are held until staff review them.
- **I-10 [S]** Posts found on social media appear in a "Discovered posts" list. **How posts get into this list is an open question** (section 9).
- **I-11 [C]** Songs are recognized automatically from audio. Live versions make this unreliable, so the setlist stays the main source.

### II. Compressed copy for analysis

- **II-1 [M]** Every upload keeps its HD original untouched and gets one compressed copy.
- **II-2 [M]** The copy is H.264, 540 px on the short side, at a constant 30 fps, with the audio also extracted separately.
- **II-3 [M]** A moment at time *t* in the copy must be the same moment in the original. Phones often record at a variable frame rate, so cut points are stored as time, never as frame numbers.
- **II-4 [M]** Rotation and HDR are normalized in the copy and handled the same way in the final render.
- **II-5 [M]** If compression fails, the clip is marked failed with a reason and the rest of the event continues.

### III. Contacting people automatically

**Uploaders** (we have their email):

- **III-1 [M]** On upload, send a confirmation with a link to manage or withdraw their clips.
- **III-2 [M]** When Wrapped is ready, send one message with the link, whether they made an official clip, and their reward.

**Authors found on social media** (we don't):

- **III-3 [S]** *Automatic route.* The organizer posts "comment SET to be in the official video" on Instagram. Each commenter gets one automatic private reply with a personal upload link.
- **III-4 [S]** *Assisted route.* For a discovered post, SetToSocial drafts a message with a personal upload link. Staff open the post and send it themselves.
- **III-5 [S]** A discovered post can be viewed and ranked, but **never enters a video until its author accepts and uploads the original**. Unanswered finds are deleted after 7 days.
- **III-6 [C]** More contact routes in later iterations.

### IV. Multi-camera sync

- **IV-1 [M]** Each clip is placed on the event timeline by matching its audio to the reference audio.
- **IV-2 [M]** With no soundboard recording, clips are matched to each other and the best-sounding one becomes the reference.
- **IV-3 [M]** Each match has a confidence value. Low-confidence clips are left out of automatic edits and listed for staff. They are never silently placed.
- **IV-4 [M]** Sync is checked at both the start and end of a clip to catch recorder drift.
- **IV-5 [S]** Staff can nudge a clip by up to ±200 ms.

> **Why the nudge matters.** Sound travels about 34 m in 100 ms. A phone 34 m from the speakers records sound about 3 frames after the picture. Matching its audio perfectly to the soundboard leaves its *picture* about 3 frames early. Audio matching alone can't detect this.

### V. Picking moments and angles

**Step 1: pick the moment.**

- **V-1 [M]** Rank moments by how many different people filmed them, boosted by audio energy such as drops and crowd noise.
- **V-2 [M]** A moment stays within one song, lasts 15–30 s, and needs at least 2 synced cameras throughout.
- **V-3 [S]** Staff can mark a moment by hand. Marked moments go first.

**Step 2: pick the angle.**

- **V-4 [M]** Each condition is a separate scorer. It takes a stretch of a compressed copy and returns a score from 0 to 1 and a short reason ("steady, artist close-up").
- **V-5 [M]** Adding a condition means adding one scorer and its weights. No other part changes.
- **V-6 [M]** A segment's score is the weighted average of the scorers that returned a result. A failed scorer is skipped, not counted as zero.
- **V-7 [M]** An author's score drops each time they are used in a clip, so the video shows many people.
- **V-8 [M]** Each moment has a mood, *calm* or *energetic*, detected from tempo and loudness. Staff can override it.

Starting weights, to be tuned on real footage (0 = ignored, 3 = strong):

| Scorer | Tag | Energetic | Calm |
|---|---|---|---|
| Sharpness | M | 2 | 2 |
| Exposure | M | 2 | 2 |
| Stability | M | 1 | 3 |
| Framing suits 9:16 | M | 2 | 2 |
| Movement | M | 3 | 0 |
| Crowd jumping | S | 3 | 0 |
| Light show | S | 3 | 1 |
| Phone lights on | S | 0 | 3 |
| Selfie video | S | 1 | 3 |
| People singing along | S | 1 | 3 |
| Artist close-up | S | 1 | 3 |

Selfie and close-up scorers detect that a face is *present*. They never work out whose it is, and store no face data.

### VI. Beat sync, cutting and final video

- **VI-1 [M]** Beats are detected in the reference audio. Cuts happen only on beats.
- **VI-2 [M]** The same camera never appears twice in a row if another usable one exists.
- **VI-3 [M]** Cut pace and transitions follow the mood:

| | Energetic | Calm |
|---|---|---|
| Cut every | 4 beats, or 2 when energy is high | 8 beats |
| Normal transition | Hard cut | Crossfade |
| On a drop | Whip, zoom or flash | Not used |

- **VI-4 [M]** Transitions are centered on the beat and don't shift the sync of the footage around them.
- **VI-5 [M]** The result is one **finished video**, not a cut list: MP4, 1080×1920, 30 fps, rendered from the HD originals with transitions and the reference audio.
- **VI-6 [M]** Horizontal footage is cropped to 9:16 around the main subject.
- **VI-7 [M]** No SetToSocial logo or watermark.
- **VI-8 [S]** Small on-screen author handles, which can be switched off per export. The caption always carries the credits.
- **VI-9 [S]** A little crowd sound from the phones is mixed under the soundboard audio, which otherwise sounds dry.

### Review, approval and publishing

- **R-1 [M]** Drafts appear as a stack. Swipe right approves, swipe left rejects. Buttons do the same.
- **R-2 [M]** Nothing is exported or published without staff approval.
- **R-3 [M]** Tapping a draft shows its segments, each with its author and the reasons it was chosen.
- **R-4 [S]** Staff can swap an angle, change the mood or change the transition style. The draft then re-renders.
- **R-5 [M]** An approved clip downloads as MP4 with a ready caption containing the hashtag and credits.
- **R-6 [S]** Publish to Instagram as a Reel through its API.
- **R-7 [C]** Send to TikTok. Its rules require a separate confirmation screen, so this can't be a pure one-swipe publish.

### Wrapped

Everyone who uploads at least one usable clip gets one, even if none of it was used.

- **W-1 [M]** A swipeable story of five cards:
  1. **Your night in numbers:** clips, minutes filmed, songs covered.
  2. **Songs you filmed:** from the setlist and the clip's place on the timeline.
  3. **Your best shot:** their highest-scoring segment.
  4. **Did you make the cut?** The official clip and their seconds in it, or a friendly alternative such as "you were one of 43 people filming this moment".
  5. **Your reward.**
- **W-2 [M]** Opens from a private link without login.
- **W-3 [S]** Exports as one vertical video. The reward code is never in it.
- **W-4 [M]** Created when staff close the event, or at 12:00 the next day, whichever comes first.

### Rewards

- **RW-1 [S]** The organizer defines the rewards. By default, everyone gets Wrapped, and anyone in an approved official clip also gets credit and a single-use code such as a free drink or ticket discount.
- **RW-2 [S]** Staff check a code on their phone. It shows valid, already used or unknown, and can be redeemed once.

## 5. Screens

| Screen | For | Purpose |
|---|---|---|
| Upload page | Fan | Email, handle, consent, upload with progress |
| My clips | Fan | See status, withdraw a clip |
| Wrapped | Fan | Story, share, reward code |
| Event setup | Staff | Hashtag, QR code, setlist, reference audio, artist rights, rewards |
| Footage | Staff | All clips with status, failures, flagged and unsynced clips |
| Discovered posts | Staff | Ranked finds, drafted messages, replies |
| Review | Staff | Swipe, inspect and adjust drafts |
| Code check | Staff | Redeem rewards |

Fan screens are designed for phones first. Review works on phone and desktop. The UI is in English.

## 6. Consent, rights and privacy

**The consent box** says the fan filmed the clip, is 18 or over, and lets the organizer edit and publish it with credit. The fan keeps ownership.

**Withdrawing.** A withdrawn clip is deleted and never used in a new render. Unpublished drafts that used it are rebuilt. If it's in something already published, staff are told, because SetToSocial can't recall a downloaded file.

**Music.** The organizer confirms, per artist, that they may publish the performance. Export is blocked until they do. An artist can be marked "no publishing", which keeps them out of official clips and exported Wrapped videos.

**Wrapped audio.** An exported Wrapped uses the fan's own phone audio, not the soundboard recording, because the fan publishes it and the organizer's rights may not cover that.

**Data.** HD originals and compressed copies are deleted 90 days after the event. Emails are used only for the messages in III, not marketing.

> **Needs a lawyer before real use:** consent wording, GDPR basis and retention, recognizable bystanders (including minors), and the music confirmation.

## 7. Technical design

### Parts

| Part | Demo choice | Can later become |
|---|---|---|
| Web app | React + TypeScript + Vite (in the repo) | Same |
| API | FastAPI under `/api/` (in the repo) | Same |
| Database | SQLite | Postgres |
| Files | Local disk, behind a storage interface | Cloud object storage |
| Processing | One background worker, behind a queue interface | Many workers |
| Video | ffmpeg with NVIDIA encoding, falling back to CPU | Cloud GPU |

The development laptop has ffmpeg 9.1 and an RTX 3050 with 6 GB of memory. Analysis models must fit in that.

For the visual conditions (phone lights, crowd jumping, light show), an image-text model is worth trying first: a new condition then becomes a new text description rather than a new trained model. This is untested on concert footage.

### Data

| Record | Holds |
|---|---|
| **Event** | name, hashtag, date, status, reward settings |
| **Setlist item** | event, artist, song, start time, publishing allowed |
| **Contributor** | event, email, handle, role (fan, staff, invited author), consent version and time |
| **Clip** | contributor, original file, compressed copy, duration, status, failure reason |
| **Reference audio** | event, file, source (soundboard or chosen clip), beats, energy curve |
| **Sync** | clip, offset, drift, confidence, manual nudge |
| **Segment score** | clip, start, end, scorer, score, reason |
| **Moment** | event, start, end, mood, rank, marked by staff |
| **Official clip** | moment, edit plan, version, status, rendered file, caption |
| **Discovered post** | event, link, platform, rank, contact status, expiry |
| **Wrapped** | contributor, private link, card data, exported video |
| **Reward code** | contributor, code, redeemed at |

The **edit plan** lists the segments in order, each with its clip, start, end, crop and transition. Render output depends only on the edit plan and the HD files, so swapping an angle edits the plan and re-renders without repeating the analysis.

### Statuses

- **Clip:** uploading → compressing → analyzing → synced → ready. Side states: unsynced, flagged, failed, withdrawn.
- **Official clip:** draft → approved → exported → published, or rejected.

Processing steps can be re-run safely, and resume after a restart. A clip arriving late is processed alone, and only unapproved drafts may change because of it.

### What the demo needs beyond the laptop

- A public HTTPS address, so fans' phones can reach the upload page. Instagram publishing also needs the video at a public address.
- An email provider.
- An Instagram professional account and a Meta app, for III-3 and R-6.

## 8. What "working" means

Demo footage: **one song filmed by at least 5 phones, plus a clean audio track.** Real footage is needed early, because sync and scoring can't be judged without it.

| Check | Target |
|---|---|
| Audio sync | Within 1 frame (about 33 ms) of a hand-aligned reference |
| Wrong placement | No badly synced clip enters a draft |
| Speed | First draft within 10 minutes of the last upload, for 20 clips |
| Output | At least 3 clips staff would approve without changes |
| Cuts | Every cut on a detected beat |
| Variety | At least 3 authors in each official clip |
| Wrapped | Every contributor with a usable clip gets one |
| Consent | No clip without consent, withdrawn or unanswered ever appears in a render |

The speed target hasn't been tested on this hardware.

**Suggested demo story:** scan the QR code and upload from a phone, watch the clip land on the timeline, swipe to approve a finished video, then open that fan's Wrapped showing they made the cut.

**Suggested build order:** upload → compressed copy → sync → basic scorers → beat cuts and render → review → Wrapped → mood scorers → messages and rewards → social posts. Sync goes early because it's the riskiest part and everything after depends on it.

## 9. Open questions

**1. How do social posts get into "Discovered posts"?** Left open on purpose. What we know:

| Option | Upside | Problem |
|---|---|---|
| Instagram hashtag search | Official | Needs App Review. Only the last 24 h of recent posts, 30 hashtags per 7 days, no author name, and the video file is sometimes missing |
| TikTok hashtag search | – | No route for commercial apps in the docs we checked. The Research API excludes commercial users |
| Staff paste links | Works for both platforms, no approval | Manual |
| Scraping tools | Broad coverage | Likely breaks platform terms, risks bans |
| Sample posts | Fine for a demo | Not real, and must be presented that way |

The rest of the design only needs a post link, so this choice doesn't block anything else.

**2. Will Meta approve the automatic replies in time?** They need messaging and comment permissions. Limits: one message per commenter, within 7 days of the comment.

**3. Do on-screen handles break TikTok's watermark rule?** It bans added brand names, logos and promotional text. Until confirmed, switch handles off for TikTok exports.

**4. Which unsafe-content check and visual models** are accurate enough on dark, strobing footage and fit in 6 GB?

**5. Where does the demo footage come from,** and do we have permission to use it?

## 10. Defaults chosen while writing

These came up while writing and weren't discussed. Change any that look wrong:

- Compressed copies are 540p at 30 fps.
- A moment needs at least 2 cameras, and the target is 3 authors per clip.
- The scorer weights in section V.
- Wrapped goes out when the event closes, or at noon the next day.
- An exported Wrapped uses phone audio.
- Compressed copies are deleted on the same 90-day schedule as originals.
- Staff share one login per organizer for the demo.
- A fan without a handle is counted in the caption ("and 12 other fans"), never named by email.

## Sources

Platform limits were checked on 2026-12-12 and should be rechecked before building the integrations.

- Instagram: [hashtag search](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/hashtag-search), [recent media](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-hashtag/recent-media), [private replies](https://developers.facebook.com/docs/instagram-platform/private-replies), [publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing)
- TikTok: [posting](https://developers.tiktok.com/doc/content-posting-api-get-started), [sharing rules](https://developers.tiktok.com/doc/content-sharing-guidelines), [Research API FAQ](https://developers.tiktok.com/doc/research-api-faq), [Display API](https://developers.tiktok.com/doc/display-api-overview)
