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


class Groups:
    def __init__(self):
        self.items = {}

    def add(self, key, label, uid, clip, start, end):
        group = self.items.setdefault(key, (label, set(), defaultdict(list)))
        group[1].add(uid)
        group[2][clip].append((start, end))

    def rank(self, metric, limit, only=None):
        rows = [
            {**label, "value": len(people), "clips": len(clips),
             "seconds": round(sum(wrapped.duration(parts) for parts in clips.values()), 1)}
            for key, (label, people, clips) in self.items.items()
            if len(people) >= MINIMUM_GROUP and (only is None or key == only)
        ]
        field = {"contributors": "value", "clips": "clips", "time": "seconds"}[metric]
        return sorted(
            rows, key=lambda row: (-row[field], row["name"].casefold(), row.get("artist", "").casefold())
        )[:limit]

    def options(self):
        return [
            {"id": key, "name": label["name"]}
            for key, (label, people, _) in sorted(self.items.items())
            if len(people) >= MINIMUM_GROUP
        ]


def summarize(conn, event, genre=None, metric="contributors"):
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
    artists, tracks, genres = Groups(), Groups(), Groups()
    selected = genre.strip().casefold() if genre else None
    for row in rows:
        uid = row["firebase_uid"]
        matches = json.loads(row["matches"] or "[]")
        if matches:
            matched.add(uid)
            matched_clips += 1
        for match in matches:
            start, end = max(0, match["start"]), match["end"]
            if row["duration_s"] is not None:
                end = min(end, row["duration_s"])
            length = end - start
            if length <= 0:
                continue
            names = [name.strip() for name in match.get("artists", []) if name.strip()]
            seconds[uid] += length
            if any(name.casefold() in ROMANIAN_LINEUP for name in names):
                romanian[uid] += length
            tags = {name.strip().casefold(): name.strip() for name in match.get("genres", []) if name.strip()}
            for key, name in tags.items():
                genres.add(key, {"name": name}, uid, row["id"], start, end)
            if selected is not None and selected not in tags:
                continue
            for name in names:
                artists.add(name.casefold(), {"name": name}, uid, row["id"], start, end)
            title = match.get("title", "").strip()
            if title and names:
                primary = names[0]
                key = (primary.casefold(), title.casefold())
                tracks.add(key, {"artist": primary, "name": title}, uid, row["id"], start, end)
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

    return {
        "event": event["name"],
        "contributors": visible(len(cohort)),
        "match_contributors": visible(len(matched)),
        "matched_clips": matched_clips if visible(len(matched)) is not None else None,
        "artists": artists.rank(metric, 10),
        "genres": genres.rank(metric, 12, only=selected),
        "genre_options": genres.options(),
        "tracks": tracks.rank(metric, 8),
        "age_bands": [{"name": band, "value": count} for band, count in sorted(bands.items()) if visible(count) is not None],
        "promotion": {"opted_in": visible(len(opted_in)), "romanian_artist_interest": visible(local_interest)},
        "minimum_group": MINIMUM_GROUP,
    }
