"""Event-level insights from consented Wrapped recordings; no participant rows leave this module."""

import json
from collections import Counter, defaultdict

from app import wrapped
from app.audience_preferences import CONSENT_VERSION

MINIMUM_GROUP = 5
# A conservative reference list, not a classifier of an artist's origins or language.
# Unknown recordings count in the denominator, never as evidence of Romanian interest.
ROMANIAN_LINEUP = frozenset({"inna", "b.u.g. mafia", "ian", "azteca", "deliric", "rava"})


def visible(count):
    return count if count >= MINIMUM_GROUP else None


def summarize(conn, event):
    rows = conn.execute(wrapped.ELIGIBLE, (event["id"],)).fetchall()
    prefs = {
        row["uid"]: row
        for row in conn.execute(
            """
            SELECT p.uid, p.age_band, p.marketing_opt_in, p.consent_version
            FROM audience_preferences p
            WHERE EXISTS (
                SELECT 1 FROM contributors ct
                WHERE ct.firebase_uid = p.uid AND ct.event_id = ?
            )
            """,
            (event["id"],),
        )
    }
    cohort = {row["firebase_uid"] for row in rows}
    matched = set()
    matched_clips = 0
    seconds = defaultdict(float)
    romanian = defaultdict(float)
    grouped_tracks = defaultdict(set)
    grouped_artists = defaultdict(set)
    artist_labels = {}
    track_labels = {}
    for row in rows:
        uid = row["firebase_uid"]
        matches = json.loads(row["matches"] or "[]")
        if matches:
            matched.add(uid)
            matched_clips += 1
        for match in matches:
            duration = max(0, match["end"] - match["start"])
            if not duration:
                continue
            names = [name.strip() for name in match.get("artists", []) if name.strip()]
            seconds[uid] += duration
            if any(name.casefold() in ROMANIAN_LINEUP for name in names):
                romanian[uid] += duration
            for name in names:
                key = name.casefold()
                grouped_artists[key].add(uid)
                artist_labels.setdefault(key, name)
            title = match.get("title", "").strip()
            if title and names:
                primary = names[0]
                key = (primary.casefold(), title.casefold())
                grouped_tracks[key].add(uid)
                track_labels.setdefault(key, {"artist": primary, "name": title})

    bands = Counter(
        prefs[uid]["age_band"] for uid in cohort
        if uid in prefs and prefs[uid]["age_band"] is not None
    )
    opted_in = {
        uid for uid in cohort if uid in prefs and prefs[uid]["marketing_opt_in"]
        and prefs[uid]["consent_version"] == CONSENT_VERSION
    }
    local_interest = sum(
        seconds[uid] >= 30 and romanian[uid] / seconds[uid] > 0.5
        for uid in opted_in
    )

    def rank(groups, labels, limit):
        ordered = sorted(groups, key=lambda key: (-len(groups[key]), key))
        return [
            {**labels[key], "value": len(groups[key])}
            for key in ordered if len(groups[key]) >= MINIMUM_GROUP
        ][:limit]

    return {
        "event": event["name"],
        "contributors": visible(len(cohort)),
        "match_contributors": visible(len(matched)),
        "matched_clips": matched_clips if visible(len(matched)) is not None else None,
        "artists": rank(grouped_artists, {key: {"name": name} for key, name in artist_labels.items()}, 10),
        "tracks": rank(grouped_tracks, track_labels, 8),
        "age_bands": [{"name": band, "value": count} for band, count in sorted(bands.items()) if visible(count) is not None],
        "promotion": {"opted_in": visible(len(opted_in)), "romanian_artist_interest": visible(local_interest)},
        "minimum_group": MINIMUM_GROUP,
    }
