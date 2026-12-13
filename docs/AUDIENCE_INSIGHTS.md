# Audience analytics and Wrapped demo

Run the isolated project with `npm run setup` followed by `npm run dev`.
Open `/staff/analytics` for the dashboard and `/w/festival` for the sample
fan story. The demo builds 240 fictional profiles in memory; it does not
create Firebase accounts, upload real media, contact anyone, or write to a
production database. [Beach, Please! 2026 lineup](https://beach-please.ro/previous-editions)
artists and real released tracks are used for realism; the tracks do not
claim to be a verified setlist. The Under 18 age band is simulated for the
demo only; it is not collected from real accounts, and simulated minors
are excluded from the campaign audience.

Staff admins and owners can see per-event live aggregates after deployment.
Artist and track ranks count distinct verified contributors with eligible
Wrapped footage, not plays, attendance or listening history. Live audience
groups smaller than five are omitted. The Romanian lineup interest estimate
requires at least 30 identified seconds and more than half of identified
recording time associated with the curated catalog. It intersects with
current, versioned opt-ins; no recipient data, export, or sender is provided.

After verified sign-in fans can optionally save an adult age range and
opt into personalized promotional email. They can remove the age range or
withdraw consent from account preferences. The app does not infer a birthday,
check the box by default, or require preferences to upload.

Live Wrapped shows up to five artists and tracks by identified recording
time. Shared favorite uses the event's frozen recognition cohort; it is
omitted if fewer than five *other* contributors share it, if the fan was not
in that cohort, or for snapshots published before this version.

## Production prerequisites

No Cloudflare changes are made by this branch. Analytics reuses the already
allowlisted staff event GET with `?view=analytics`. For fan preferences, add
the exact path `/api/me/audience-preferences` to the existing backend Tunnel
route allowlist as part of the reviewed rollout; the Pages worker forwards
only GET/PUT, and the backend requires a verified Firebase bearer. Leave
Cloudflare Access, staff roles and public uploads unchanged. Verify with a
non-production account before offering real promotions; this PR sends none.

### Music breakdowns

Staff can filter music rankings by genre. A single dropdown switches the bars for genres, artists, and tracks between distinct contributed clips and identified minutes of footage.
Durations are limited to recognized spans inside each clip; overlapping
spans in one grouping are counted once per clip. Different clips can
include the same moment, and a clip can count in several genres or artist
rows. Categories are not additive. Age and promotion summaries remain
event-wide; suppressed small groups do not become visible through a filter.
