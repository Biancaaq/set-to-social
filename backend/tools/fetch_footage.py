"""Download the Creative Commons test footage listed below from Wikimedia Commons.

Run: uv run --directory backend python -m tools.fetch_footage
Media goes to testdata/raw (git-ignored). Licenses and authors go to
testdata/CREDITS.md, which is committed: CC BY / BY-SA require attribution.
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "testdata"
RAW = ROOT / "raw"
AGENT = {"User-Agent": "concert-footage-fetch/1.0 (test data download)"}
MAX_BYTES = 80_000_000
PAUSE = 20  # seconds between files; faster gets a 10-minute block

EUROPA = [69, 70, 65, 50, 61, 77, 80]
PARADE = ["006", "010", "002", "008", "011"]
FILES = {
    "music_revival": "Jake Ryan & DSalva - Revival (Future Rave) (Music video).webm",
    "music_crown": "NEFFEX - Crown (Copyright Free).webm",
    **{f"europa_{n}": f"Europa Plus LIVE (2015-07-25) - {n}.webm" for n in EUROPA},
    **{
        f"parade_{n}": f"Rave the Planet - Love Parade - Berlin 2022 {n}.webm"
        for n in PARADE
    },
    "stage_metal": "Malevolent Creation On The Stage -America -Europe -DeathMetal "
    "-ThrashMetal -Concert -HeavyMetal.webm",
    "club_pulverturm": 'Video of annual revival party of techno club "Pulverturm" in Munich, '
    "25-12-2023, in the Ampere club, Muffathalle.webm",
    "stage_neongods": "Electric-Techno Neon Gods performing in Taipei, Taiwan - "
    "20150521 (full).webm",
}


def get(url: str) -> bytes:
    """GET with polite backoff: Commons rate-limits bursts."""
    for attempt in range(6):
        try:
            request = urllib.request.Request(url, headers=AGENT)
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 5:
                raise
            time.sleep(float(error.headers.get("Retry-After") or 15 * (attempt + 1)))
    raise AssertionError("unreachable")


def describe(titles: list[str]) -> dict[str, dict]:
    query = urllib.parse.urlencode(
        {
            "action": "query",
            "format": "json",
            "titles": "|".join(f"File:{t}" for t in titles),
            "prop": "videoinfo",
            "viprop": "derivatives|extmetadata|url|size",
            "viextmetadatafilter": "Artist|LicenseShortName|LicenseUrl",
        }
    )
    data = json.loads(get(f"https://commons.wikimedia.org/w/api.php?{query}"))
    return {
        p["title"].removeprefix("File:"): p["videoinfo"][0]
        for p in data["query"]["pages"].values()
        if "videoinfo" in p
    }


def pick_url(info: dict) -> str:
    """The original if it is small, else the 1080p (or best smaller) transcode."""
    if info["size"] <= MAX_BYTES and max(info["width"], info["height"]) <= 1920:
        return info["url"]
    options = [
        d
        for d in info["derivatives"]
        if d.get("transcodekey") and min(d["width"], d["height"]) <= 1080
    ]
    return max(
        options, key=lambda d: (d["width"] * d["height"], d.get("bandwidth", 0))
    )["src"]


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    infos = describe(list(FILES.values()))
    rows = []
    for name, title in FILES.items():
        info = infos.get(title)
        if info is None:
            print(f"missing on Commons: {title}")
            continue
        meta = {
            k: re.sub(r"<[^>]+>", "", str(v["value"]))
            for k, v in info["extmetadata"].items()
        }
        author = " ".join(meta.get("Artist", "unknown").split())
        if user := re.search(r"Commons user ([\w.]+?)\. ", author):
            author = user[1]  # this field holds a page of reuse instructions
        rows.append(
            f"| `{name}` | [{title}]({info['descriptionurl'].replace('(', '%28').replace(')', '%29')})"
            f" | {author} | [{meta.get('LicenseShortName')}]({meta.get('LicenseUrl', '')}) |"
        )
        target = RAW / f"{name}.webm"
        if not target.exists():
            part = target.with_suffix(".part")
            part.write_bytes(get(pick_url(info)))
            part.replace(target)
            print(f"{name}: {target.stat().st_size / 1e6:.1f} MB", flush=True)
            time.sleep(PAUSE)
    header = (
        "# Test footage credits\n\nFrom Wikimedia Commons. The test renders made from these are"
        " adaptations:\nkeep them internal, or share them with this list and under CC BY-SA.\n\n"
        "| Name | Source | Author | License |\n|---|---|---|---|\n"
    )
    (ROOT / "CREDITS.md").write_text(header + "\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
