import json
import time

from test_uploads import EVENT, mock_fan_identity  # noqa: F401
from test_wrapped import add_clip

from app import db, wrapped
from app.audience_analytics import Groups
from app.audience_preferences import CONSENT_VERSION
from app.main import app


def test_audience_counts_unique_people_and_hides_small_groups(staff):
    cutoff = int(time.time())
    with db.connect(app.state.db_path) as conn:
        event = conn.execute("SELECT id FROM events WHERE hashtag = ?", (EVENT,)).fetchone()[0]
        for i in range(7):
            uid = f"synthetic-{i}"
            add_clip(conn, event, f"clip-{i}", uid, cutoff - 5, duration=60)
            name = "INNA" if i < 6 else "Rare artist"
            matches = [{"start": 0, "end": 45, "artists": [name], "title": "Sun Is Up", "genres": ["Dance" if i < 6 else "Rare genre"]}]
            if i == 0:
                matches.append({**matches[0], "start": 20, "end": 50})
            conn.execute(
                "INSERT INTO wrapped_clips (clip_id, status, matches, completed_at) VALUES (?, ?, ?, ?)",
                (f"clip-{i}", "matched", json.dumps(matches), cutoff),
            )
            version = CONSENT_VERSION if i < 6 else None
            conn.execute(
                "INSERT INTO audience_preferences VALUES (?, ?, ?, ?, ?, ?)",
                (uid, "18-24" if i < 5 else "25-34", int(i < 6), db.now(), version, db.now() if version else None),
            )
        add_clip(conn, event, "repeat", "synthetic-0", cutoff - 5, duration=60)
        conn.execute(
            "INSERT INTO wrapped_clips (clip_id, status, matches, completed_at) "
            "SELECT 'repeat', status, matches, completed_at FROM wrapped_clips WHERE clip_id='clip-0'"
        )

    route = f"/api/admin/events/{EVENT}?view=analytics"
    response = staff.get(route)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    result = response.json()
    assert result["contributors"] == 7
    assert result["matched_clips"] == 8
    assert result["artists"] == [{"name": "INNA", "value": 6, "clips": 7, "seconds": 325}]
    assert result["tracks"] == [{"artist": "INNA", "name": "Sun Is Up", "value": 6, "clips": 7, "seconds": 325}]
    assert result["age_bands"] == [{"name": "18-24", "value": 5}]
    assert result["promotion"] == {"opted_in": 6, "romanian_artist_interest": 6}
    assert result["genre_options"] == [{"id": "dance", "name": "Dance"}]
    assert result["genres"] == [{"name": "Dance", "value": 6, "clips": 7, "seconds": 325}]
    filtered = staff.get(route + "&genre=DANCE&metric=time").json()
    assert filtered["artists"] == result["artists"]
    assert staff.get(route + "&genre=Rare+genre").json()["genres"] == []
    assert staff.get(route + "&genre=Rare+genre").json()["tracks"] == []
    assert "synthetic-" not in response.text
    staff.cookies.clear()
    assert staff.get(route).status_code == 401


def test_shared_favorite_is_thresholded_and_only_counts_other_contributors(staff):
    cutoff = int(time.time())
    fan = "test-fan"
    with db.connect(app.state.db_path) as conn:
        event = conn.execute("SELECT id FROM events WHERE hashtag = ?", (EVENT,)).fetchone()[0]
        conn.execute("INSERT INTO wrapped_events (event_id, cutoff) VALUES (?, ?)", (event, cutoff))
        for i in range(6):
            add_clip(conn, event, f"favorite-{i}", fan if not i else f"demo-{i}", cutoff - 3)
            matches = [{"start": 2, "end": 10, "artists": ["INNA"], "title": "Hot", "genres": ["Pop"]}]
            conn.execute(
                "INSERT INTO wrapped_clips (clip_id, status, matches, completed_at) VALUES (?, ?, ?, ?)",
                (f"favorite-{i}", "matched", json.dumps(matches), cutoff),
            )
        conn.commit()
        wrapped.publish(conn, cutoff + 5, 5, 5, 0.5)

    response = staff.get(f"/api/events/me/clips?wrapped_event={EVENT}", headers={"Authorization": f"Bearer {fan}"})
    assert response.status_code == 200
    assert response.json()["tracks"] == [{"name": "Hot", "artist": "INNA", "value": 8}]
    assert response.json()["shared_favorite"] == {"artist": "INNA", "others": 5, "matched_contributors": 6}
    assert "_favorite_counts" not in response.text


def test_rankings_sort_by_selected_metric_and_suppress_small_groups():
    groups = Groups()
    for i in range(6):
        groups.add("short", {"name": "Short"}, str(i), f"short-{i}", 0, 5)
    for i in range(5):
        groups.add("long", {"name": "Long"}, str(i), f"long-{i}", 0, 30)
    for i in range(3):
        groups.add("rare", {"name": "Rare"}, str(i), f"rare-{i}", 0, 120)
    assert [r["name"] for r in groups.rank("contributors", 10)] == ["Short", "Long"]
    assert [r["name"] for r in groups.rank("clips", 10)] == ["Short", "Long"]
    assert [r["name"] for r in groups.rank("time", 10)] == ["Long", "Short"]
