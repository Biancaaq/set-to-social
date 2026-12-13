# /// script
# dependencies = ["reportlab", "pypdf", "fonttools", "brotli", "playwright", "pillow"]
# ///
"""Run uv run presentation/handout.py [https://host/path] with Chrome installed."""

import os

import sys
from playwright.sync_api import sync_playwright
from pathlib import Path
from urllib.parse import urlsplit

os.chdir(Path(__file__).resolve().parents[1])
target = (
    sys.argv[1]
    if len(sys.argv) > 1
    else "https://set-to-social.thrivesolution.ro/presentation"
)
if len(sys.argv) > 1 and (
    urlsplit(target).scheme != "https" or not urlsplit(target).hostname
):
    raise SystemExit("Supply the full HTTPS presentation URL.")
Path("docs").mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page(
        viewport=dict(width=1600, height=900), reduced_motion="reduce"
    )
    page.goto(Path("presentation/index.html").resolve().as_uri())
    page.evaluate("document.fonts.ready")
    page.add_style_tag(content=".center .poster p, .count {display:none!important}")
    screenshot = page.screenshot(type="jpeg", quality=96)

    browser.close()
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import ImageReader
from fontTools.ttLib import TTFont as Font
from fontTools.varLib.instancer import instantiateVariableFont

from io import BytesIO
from pypdf import PdfReader

a = Path("presentation/assets")
for name, face, axes in [
    ("H", "archivo", dict(wght=900, wdth=125)),
    ("B", "figtree", dict(wght=800)),
    ("R", "figtree", dict(wght=500)),
]:
    f = Font(a / (face + ".woff2"))
    instantiateVariableFont(f, axes, inplace=True)
    f.flavor = None
    f["name"].setName("SetToSocial" + name, 6, 3, 1, 1033)
    buf = BytesIO()
    f.save(buf)
    buf.seek(0)
    fm.registerFont(TTFont(name, buf))
out = "docs/SetToSocial.pdf"
c = Canvas(out, pagesize=(595, 842))
c.setTitle("SetToSocial | Festival production workflow")
c.setAuthor("SetToSocial")
violet = "#5540bb"


def rect(x, y, w, h, color, r=0):
    c.setFillColor(color)
    c.roundRect(x, 842 - y - h, w, h, r, fill=1, stroke=0)


def txt(x, y, s, font="R", size=12, color="#202031", space=0):
    t = c.beginText(x, 842 - y)
    t.setFont(font, size)
    t.setFillColor(color)
    t.setCharSpace(space)
    t.textOut(s)
    c.drawText(t)
    end = x + fm.stringWidth(s, font, size) + len(s) * space
    assert end < 561, (s, end)
    return end


ink = "#19182b"
muted = "#565568"
line = "#d9d6e5"
width = 495
x0 = 50


def wrap(s, w, size, font="R"):
    lines = []
    for word in s.split():
        if not lines or fm.stringWidth(lines[-1] + " " + word, font, size) > w:
            lines.append(word)
        else:
            lines[-1] += " " + word
    return lines


def para(s, x=50, w=495, size=12.4, leading=17.4, color=ink, font="R", gap=12):
    global y
    for row in wrap(s, w, size, font):
        txt(x, y, row, font, size, color)
        y += leading
    y += gap


def sub(s):
    global y
    y += 6
    txt(50, y, s, "B", 16, ink)
    y += 23


def section(title, s):
    sub(title)
    para(s)


def begin(n, topic, title, lead):
    global y
    c.bookmarkPage(f"p{n}")
    c.addOutlineEntry(topic, f"p{n}")
    x = txt(50, 43, "SET", "H", 12, ink, -0.35)
    x = txt(x + 1, 43, "TO", "H", 12, violet, -0.35)
    txt(x + 1, 43, "SOCIAL", "H", 12, ink, -0.35)
    label = "Festival and concert guide"
    txt(545 - fm.stringWidth(label, "B", 10), 43, label, "B", 10, muted)
    rect(50, 59, 495, 0.7, line)
    rect(50, 788, 495, 0.7, line)
    txt(50, 810, topic, "B", 10, muted)
    txt(534, 810, str(n), "B", 10, violet)
    if n > 1:
        c.linkRect("Overview", "p1", (48, 790, 176, 818), thickness=0)
    y = 107
    for row in title.split("|"):
        txt(49, y, row, "H", 26, ink, -0.88)
        y += 28
    y += 3
    para(lead, size=14, leading=19.5, color=violet, gap=17)


def end():
    assert y < 800, (c.getPageNumber(), y)
    c.showPage()


def note(title, body):
    global y
    top = y - 12
    txt(64, y, title, "B", 12.5, violet)
    y += 18
    para(body, 64, 478, 11.8, 16, muted, gap=0)
    rect(50, top, 2, y - top - 10, violet)
    y += 18


def table(rows, split=136):
    global y
    y += 3
    for label, desc in rows:
        rect(50, y - 14, 495, 0.65, line)
        old = y
        para(label, 50, split - 12, 11.8, 16, violet, "B", 0)
        left = y
        y = old
        para(desc, 50 + split, 495 - split, 11.8, 16, ink, gap=0)
        y = max(y, left) + 12
    y += 5


def preview():
    global y
    top = y - 8
    c.drawImage(ImageReader(BytesIO(screenshot)), 50, 842 - top - 117, 208, 117)
    txt(280, top + 21, "Interactive presentation", "B", 15, ink)
    y = top + 44
    para(
        "Open the stage view to follow the same performance from fan upload to replay. Use the arrow keys or swipe to move between them.",
        280,
        264,
        11.5,
        15,
        muted,
        gap=0,
    )
    txt(280, top + 113, "Open the presentation", "B", 12, violet)
    rect(280, top + 116, 123, 0.7, violet)
    txt(280, top + 133, target.removeprefix("https://"), "R", 10, muted)
    c.linkURL(target, (50, 842 - top - 138, 545, 842 - top), thickness=0)
    y = top + 158


begin(
    1,
    "Project overview",
    "Where did the clips go?",
    "Any festival or concert can use SetToSocial to turn footage scattered across fans’ camera rolls into Multi Cam replays and original films.",
)
para(
    "When a singer hands the chorus to the audience, one phone catches the gesture and another captures the response. A festival editor needs both views, the right cue in the song and a way to credit each person. By morning, the two recordings may be buried in separate camera rolls or message threads."
)
para(
    "With Multi Cam, viewers can switch from the singer to the crowd mid-chorus. SetToSocial keeps both recordings in sync. The planned 3D view will let viewers choose an angle by picking a spot in the venue."
)
preview()
sub("A replay for fans and a film for organizers")
para(
    "Fans can revisit the chorus from another part of the crowd. Organizers can use those same angles to make a highlight film, even when no official camera crew recorded the show."
)
sub("In this guide")
for n, label in enumerate(
    [
        "Two ways to collect the videos",
        "The engine: syncing the audio",
        "The engine: choosing and cutting shots",
        "Multi Cam and the 3D venue",
        "For organizers: keep editing",
        "For organizers: publish and credit",
        "Why post: rewards and Festival Wrapped",
        "Demo and trying it yourself",
        "Running it at your event, and questions",
    ],
    2,
):
    txt(50, y, label, "R", 11.7, ink)
    txt(533, y, str(n), "B", 11.7, violet)
    c.linkRect(label, f"p{n}", (48, 842 - y - 4, 546, 842 - y + 12), thickness=0)
    y += 19
end()

begin(
    2,
    "Collecting the videos",
    "Two ways in",
    "Fans can start with a QR code at the venue or an Instagram conversation after the show. Both routes lead to a deliberate upload of the original recording.",
)
section(
    "One upload page for the event",
    "A fan opens the link in a phone browser, chooses clips and verifies an email address through Google or a sign-in link. They supply an Instagram username for credit, review the upload terms and tap Upload. Selecting a file alone does not send it. The fan can return to My Videos to see their submissions.",
)
para(
    "This gives the crew a common destination for files that would otherwise arrive in separate conversations. Staff can also add recordings directly, so an official camera angle and a fan’s view can be considered together."
)
section(
    "The Instagram outreach bot",
    "When the Instagram integration is connected, a Story that mentions the festival account can trigger a private reply. SetToSocial sends a signed invitation linked to the sender. The upload page can verify the Instagram username, reducing the risk of a typo when the team prepares credits.",
)
para(
    "The mention starts the conversation. The fan still chooses which original to send. This is especially useful when the Story contains a sticker, a short excerpt or a music overlay that would make it hard to edit."
)
section(
    "Planned search for tags and hashtags",
    "A proposed extension would collect links to posts tagged with the festival account or a campaign hashtag such as #FestivalChorus. A coordinator could review the results, set aside duplicates and invite creators whose footage fills a gap in the edit.",
)
note(
    "What is available today",
    "The project implements Story mention invitations. Automated discovery across tagged posts and hashtags is still a proposal. A team can pilot the same process by finding posts manually and sharing the event link with creators.",
)
end()

begin(
    3,
    "The engine: audio sync",
    "Finding the same beat",
    "Two phones can capture the same lyric at very different points in their files. SetToSocial uses the recorded sound to locate that lyric on a shared timeline.",
)
section(
    "Choosing a reference",
    "A continuous soundboard recording gives the team a common clock and a clean soundtrack. Each phone recording contains a version of that performance, even if the crowd is louder on one side of the venue. SetToSocial compares the audio to estimate where each clip begins and checks whether the timing drifts as it plays.",
)
para(
    "If the board recording is unavailable, the sync view can match clips to one another. That depends on shared, recognizable sound. The resulting edit can draw audio from a clip, so its sound quality depends on the available recording."
)
sub("Example of a shared timeline")
top = y
for i, (label, start, stop, col) in enumerate(
    [
        ("Stage audio", 0, 30, "#38334d"),
        ("Phone A", 2, 21, "#775bc6"),
        ("Phone B", 12, 28, "#775bc6"),
    ]
):
    txt(50, top + i * 24, label, "B", 11, ink)
    rect(160 + start * 12.7, top + i * 24 - 9, (stop - start) * 12.7, 10, col, 2)
for t in [0, 6, 12, 18, 24, 30]:
    x = 160 + t * 12.7
    rect(x, top + 55, 0.7, 5, muted)
    txt(x - 4, top + 73, str(t) + "s", "R", 9.5, muted)
rect(160 + 18 * 12.7, top - 16, 1.5, 70, "#eb9054")
y = top + 102
para(
    "At 18 seconds, the singer turns the microphone toward the audience. That cue is 16 seconds into phone A and 6 seconds into phone B. The editor can switch views on the gesture while the stage recording continues.",
    size=11.6,
    leading=16,
    color=muted,
)
section(
    "What happens when the match is weak",
    "Clips whose sound does not match the show are left out, which keeps footage from elsewhere out of the cut. An edited video that carries the real show audio could still pass, so staff review matters. Crowd noise or a repeated refrain can make a placement ambiguous. The sync view flags uncertain clips for inspection. Check a visible cue against the music and adjust a small offset if needed. If the timing still looks wrong, leave the angle out of the cut.",
)
note(
    "Why overlap matters",
    "In the example, both phones cover only nine seconds together. The angle change works, but the automatic planner needs a longer stretch of shared coverage to build a complete recap. A third recording could extend that interval.",
)
end()

begin(
    4,
    "The engine: auto-cut",
    "How the first cut takes shape",
    "The editing engine takes the strongest angles from the same passage, assembles them into a highlight clip for the organizer and adds transitions between shots.",
)
section(
    "Which part of the set can support an edit?",
    "The system looks for passages of 15 to 30 seconds that follow the musical phrasing. It checks for usable coverage from at least two different contributors throughout the passage. Ten uploads of different songs may offer fewer options than three people recording the same chorus.",
)
para(
    "Among eligible passages, the system favors overlapping views, energy in the music, a build into a drop and a natural ending. It can propose up to three distinct moments. If coverage is too thin, the most useful next step is to request footage of the missing section."
)
sub("Which angle should appear next?")
table(
    [
        (
            "Picture quality",
            "The core engine checks sharpness and exposure to filter out blurry shots and black frames.",
        ),
        (
            "Camera movement",
            "The engine favors steady shots and filters out excessive camera shake while keeping movement in the crowd.",
        ),
        (
            "Vertical framing",
            "A wide shot may lose the performer in a portrait crop. The system assesses how much of the action would remain visible.",
        ),
        (
            "Rhythm and variety",
            "The planner considers upcoming beats and other usable cameras. It can save a strong angle for the drop and avoid repeating one viewpoint.",
        ),
    ]
)
note(
    "An editorial trade-off",
    "A sharp close-up may score well through the whole chorus. The strongest storytelling choice might still be a slightly rougher shot of the front row singing back. That distinction is why the crew reviews a draft before rendering.",
)
end()

begin(
    5,
    "Multi Cam",
    "Multi Cam in the real venue",
    "Imagine watching the singer from the center of the stadium, then switching to the side stands as the chorus begins. The song keeps playing while you change seats.",
)
top = y
for i, angle in enumerate(["center", "side"]):
    x = 50 + i * 251
    c.drawImage(ImageReader(a / f"venue-{angle}.png"), x, 842 - top - 152.5, 244, 152.5)
    txt(x, top + 170, ["Center view", "Side view"][i], "B", 11, muted)
y = top + 200
section(
    "A 3D view of the venue",
    "These views show the Saint-Denis prototype. In the planned Multi Cam experience, viewers will pick a position in a 3D model of the actual venue to watch footage from that spot. The available angles will depend on where fans filmed each passage.",
)
section(
    "When there was no official live recording",
    "Two phones that captured the same chorus can supply both the picture and the sound. SetToSocial uses shared audio to line them up. The organizer can release a highlight even if nobody filmed the entire set. Gaps in coverage still limit the replay.",
)
section(
    "An invitation to next year’s show",
    "An organizer could share the moment the whole crowd sings back when next year’s tickets go on sale. Returning fans can revisit their section. First-time visitors can explore the venue and imagine where they would like to stand.",
)
end()

begin(
    6,
    "For organizers: editing",
    "Keeping the editor in control",
    "A producer who needs a quick social cut and an editor preparing an artist-approved film can start with the same draft. They can choose different finishing paths.",
)
section(
    "Review the sequence in context",
    "The review screen lets staff work through suggested shots by swiping or choosing from a list. A useful first pass is to watch for the story. Does the singer invite a response before the audience appears? On the next pass, listen for timing and check whether the vertical crop keeps the subject in view.",
)
para(
    "Keep the proposed shots that work and change the others. When the crew is satisfied, render the sequence. The finished video view brings the result, its source clips and its caption together for the next reviewer."
)
section(
    "For a social post on a short deadline",
    "The built-in render produces a vertical 1080 × 1920 MP4 at 30 frames per second. The producer can download the result for the existing approval process. If the cut needs a different angle, staff can reopen an eligible video and return to the draft.",
)
section(
    "For Premiere Pro or DaVinci Resolve",
    "Choose the target editor in the export menu. The ZIP contains an XML timeline, the full original files used in the cut and the finished render, which supplies the timeline audio. Extract the package and import the timeline into the chosen editor. If media needs relinking, point the editor to the included media folder.",
)
note(
    "What carries over",
    "An editor can move cut points because the package includes source material beyond the selected frames. Rendered effects appear as timeline markers. Recreate those effects in the editing application when a matching finish matters.",
)
para(
    "For example, an artist might ask to hold the close-up for one more beat before showing the crowd. With the original angles on the timeline, the editor can extend the shot where coverage allows and keep the soundtrack in place."
)
end()

begin(
    7,
    "For organizers: publishing",
    "What happens after approval",
    "The handoff to social includes the finished video, a caption and a record of the clips used. A producer can check the credits while looking at the actual cut.",
)
section(
    "Close the loop with contributors",
    "Suppose the final sequence uses a close-up from one contributor and a crowd shot from another. Compare the usernames on those submissions with the draft caption. If an editor swaps a shot during external finishing, update the credits to match the delivered version.",
)
para(
    "For the person who filmed the chorus, a visible credit connects their point of view to the festival’s account of the night. For the producer, keeping the source clips beside the render makes it easier to answer a question about who supplied a particular shot."
)
sub("Choose the release path")
table(
    [
        (
            "Existing scheduler",
            "Download the MP4 and copy the caption into the festival’s regular review or scheduling tool. Use this path when another team owns the publishing calendar.",
        ),
        (
            "Instagram",
            "With the publishing connection configured, the producer can confirm publication of the video and caption as a Reel. Complete sign-off before confirming.",
        ),
        (
            "TikTok",
            "With the account connected, send the video to the TikTok inbox. Finish the post in the app and paste the approved caption there.",
        ),
    ]
)
section(
    "A final viewing on a phone",
    "Watch once at normal size with sound on. Check the first frame, the timing of the crowd response and the caption. If the editor delivered a revised master outside SetToSocial, confirm that the approved file is the one queued for release.",
)
note(
    "Example caption",
    "“We handed you the chorus and you took it all the way to the back row. Where were you singing from?” Add the verified contributor handles and the event hashtag before posting.",
)
end()

begin(
    8,
    "Why post?",
    "What’s in it for you?",
    "User-generated content gives organizers angles their crews miss. What does the person holding the phone get in return?",
)
section(
    "A reward for contributing",
    "Organizers could offer festival passes, giveaways, merchandise or other perks. Fans can follow a link from Instagram and choose which clips to send. Each contributor can also get a personal recap when the event enables Wrapped.",
)
sub("More than 300 million people took part in 2025")
para("You probably know this annual music recap. Can you name it?")
top = y - 10
c.drawImage(ImageReader(a / "spotify-wrapped-2025.png"), 50, 842 - top - 162, 288, 162)
y = top + 23
para("Spotify Wrapped", 355, 190, 15, 20, ink, "B", 7)
para("Spotify reported more than 300 million engaged users for its 2025 Wrapped campaign.", 355, 185, 11.8, 16, muted)
txt(355, top + 149, "Spotify’s 2025 results", "B", 11, violet)
c.linkURL("https://newsroom.spotify.com/2026-02-10/spotify-q4-2025-earnings/", (350, 842-top-159, 545, 842-top-132), thickness=0)
c.linkURL("https://newsroom.spotify.com/2025-12-03/2025-wrapped-user-experience/", (50, 842-top-162, 338, 842-top), thickness=0)
y = top + 197
section(
    "Festival Wrapped",
    "Which artist did you film the longest? With music recognition enabled, SetToSocial checks your clips against a song library. Your Wrap ranks artists and genres by recording time across the clips it can match.",
)
note(
    "How your night compares with the crowd’s",
    "You might have spent most of the night filming the opening act. After the show, you can compare your favorites with the festival rankings when enough fans have contributed matches.",
)
end()

begin(
    9,
    "Demo and try it",
    "Ready to deploy",
    "SetToSocial is live, and you are invited. Choose “Upload your clips” and try two recordings of the same chorus from different parts of the audience.",
)
demo = "https://youtu.be/CMoIJv2x-Ro"
note(
    "Watch the demo",
    "Open it on YouTube here or from slide 8 of the presentation.",
)
txt(50, y - 2, demo, "B", 13, violet)
c.linkURL(demo, (50, 842 - y - 3, 340, 842 - y + 15), thickness=0)
y += 20
site = "https://set-to-social.thrivesolution.ro/"
txt(50, y, site, "B", 13, violet)
c.linkURL(site, (50, 842-y-5, 340, 842-y+16), thickness=0)
y += 26
section(
    "Run a comparison on one set",
    "Give the usual workflow and SetToSocial the same recordings, the same brief and the same approval criteria. Ask for a vertical clip of the chorus. Record active staff time separately from upload, processing and rendering time. A faster first draft is useful only if it also gets the team closer to an approved post.",
)
sub("Evidence to collect")
table(
    [
        (
            "Participation",
            "Count invitations, completed uploads and distinct contributors covering the target passage. Track QR and Instagram invitations separately where possible.",
        ),
        (
            "Sync quality",
            "Check placements against visible cues. Count clips accepted immediately, corrected by hand and excluded because the timing was unclear.",
        ),
        (
            "Editorial effort",
            "Record minutes to the first reviewable cut, the number of proposed shots retained and the time spent replacing or reframing the others.",
        ),
        (
            "Delivery",
            "Compare time to approval, credit corrections and work needed after importing the timeline. Ask the same producer to judge both cuts.",
        ),
    ]
)
section(
    "When to expand",
    "Use the workflow on more sets if it reduces hands-on preparation while meeting the team’s quality bar. If gaps in coverage dominate, change the fan invitation or capture plan first. If the edit needs extensive finishing, assess the value of the synchronized timeline separately from the rendered video.",
)
end()
begin(
    10,
    "At your event",
    "Any festival or concert",
    "A club show can collect clips through a link in an Instagram Story. A festival can put a different QR code at each stage. Both can keep their existing editing and approval process.",
)
section(
    "Before doors open",
    "Choose one performance and agree on the deliverable. For example, the social producer wants a vertical clip of the final chorus, the artist team wants approval before release and the editor will finish the piece in Premiere Pro. That brief determines what to collect and who needs to see the result.",
)
para(
    "Share the event upload page through a QR code on venue screens or a link in the festival’s social channels. Ask the sound engineer to retain a continuous recording of the set. Confirm who will add it to the event and who will monitor incoming footage."
)
sub("During the set and after the encore")
table(
    [
        (
            "Community team",
            "Direct fans to the upload page. If the team needs a wider view of the chorus, ask for that shot while the performance is still fresh.",
        ),
        (
            "Media coordinator",
            "Add crew footage alongside fan submissions. Check processing status and investigate clips that need attention.",
        ),
        (
            "Editor",
            "Review the proposed moments, listen across the cuts and replace angles where a different view tells the story better.",
        ),
        (
            "Social producer",
            "Check contributor credits, route the cut through the usual approvals and choose the appropriate publishing channel.",
        ),
    ]
)
section(
    "A practical division of work",
    "The camera crew can stay focused on the stage. Audience footage supplies perspectives that would otherwise require another operator, such as a view from the middle of the crowd. The editor can decide whether those perspectives add enough to earn a place in the official recap.",
)
sub("Thank you. Questions?")
para("Try it at https://set-to-social.thrivesolution.ro/")
c.linkURL("https://set-to-social.thrivesolution.ro/", (50, 842-y+10, 400, 842-y+34), thickness=0)
end()

c.save()
pages = PdfReader(out).pages
assert len(pages) == 10
assert len(pages[0]["/Annots"]) == 10
assert pages[0]["/Annots"][0].get_object()["/A"]["/URI"] == target
for p in pages:
    assert "SetToSocial" in p.extract_text() or "SET" in p.extract_text()
