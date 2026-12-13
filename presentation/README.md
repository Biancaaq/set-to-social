# SetToSocial presentation

On the site or local dev server, open /presentation. For offline use, open index.html in a browser. The folder includes the fonts, festival photography and GSAP 3.13.0, so playback works offline without a build or server.

- Use the arrow buttons, arrow keys, Page Up / Page Down or a horizontal swipe.
- F toggles fullscreen. Home or the wordmark returns to the stage.
- Slide 4 is a live 3D model of the Saint-Denis venue. Drag to orbit, scroll to zoom, then pick a fan cam to watch from that spot with its footage on the stage screen. It needs WebGL and falls back to a render. The camera positions are illustrative.
- Slide 7 shows Spotify Wrapped, then adds Festival Wrapped a few seconds later by itself.
- Slide 8 links to the [demo on YouTube](https://youtu.be/CMoIJv2x-Ro) and also accepts a local demo video for the current browser session. While the video has focus, use Page Down to advance. No file is uploaded.
- The system reduced motion setting skips the camera movement.

Edit the slides array in stage.js to change the story. The screen numbers are 0 for left, 1 for center and 2 for right. The room value colours the stage lights around the screen. The intermediate focus value controls how far the camera pulls back. Higher values stay closer.

Run `uv run presentation/handout.py` from the repository root with Chrome installed to regenerate `docs/SetToSocial.pdf`. Its opening link points to https://set-to-social.thrivesolution.ro/presentation. Pass another HTTPS presentation URL as the first argument to override it.

The Festival Wrapped video is a smaller copy of a render of Beach, Please! footage. assets/site-qr.svg points to the live site. The venue stills come from concert/center.png and concert/side.png.

assets/venue.js and assets/venue-data.js are generated. After changing venue.src.js, concert/stade.glb or the fan clips, run `npm ci` and `node build-venue.mjs` here with ffmpeg on PATH. The clips come from fan uploads on YouTube listed in frontend/src/replay/paris.csv. Their reuse rights were not checked.

assets/performer.webp is a cutout of beach-please-04.webp. Authors and licences for the festival photos and clips are in frontend/public/media/festivals/CREDITS.md.

Spotify provided the [Wrapped artwork](https://newsroom.spotify.com/2025-12-03/2025-wrapped-user-experience/) and reported [2025 campaign engagement](https://newsroom.spotify.com/2026-02-10/spotify-q4-2025-earnings/).

The photos and favicon come from frontend/public. Archivo and Figtree are bundled with their licenses. The local GSAP distribution is copied from node_modules/gsap/dist/gsap.min.js after npm ci in this folder.
