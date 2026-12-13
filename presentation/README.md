# SetToSocial presentation

On the site or local dev server, open /presentation. For offline use, open index.html in a browser. The folder includes the fonts, festival photography and GSAP 3.13.0, so playback works offline without a build or server.

- Use the arrow buttons, arrow keys, Page Up / Page Down or a horizontal swipe.
- F toggles fullscreen. Home or the wordmark returns to the stage.
- Slide 5 accepts a local demo video for the current browser session. While the video has focus, use Page Down to advance. No file is uploaded.
- The system reduced motion setting skips the camera movement.

Edit the slides array in stage.js to change the story. The screen numbers are 0 for left, 1 for center and 2 for right. The intermediate focus value controls how far the camera pulls back. Higher values stay closer.

The photos and favicon come from frontend/public. Archivo and Figtree are bundled with their licenses. The local GSAP distribution is copied from node_modules/gsap/dist/gsap.min.js after npm ci in this folder.
