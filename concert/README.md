# Saint-Denis concert

Select **Statue** for the runway view of the gold figure. The GLB includes a 360° sunset on the inward-facing SunsetSky mesh. The viewer centers it on the camera and uses it for the gold reflections. In Blender, choose the Golden hour camera for the portrait angle.

From this directory run `npm ci` and `python -m http.server 8765 --bind 127.0.0.1`, then open http://127.0.0.1:8765/. Drag to orbit, scroll to zoom, click a spectator to preview a raised phone view and use Overview to return.

The viewer emits `audience-pov` on window with `event.detail.id` and `event.detail.section`. Map IDs such as `Fans_12-569` to your video records. The IDs combine the glTF batch and zero-based instance index. They are stable for this GLB. Keep this export with any saved mappings as changing the population or order may invalidate IDs.

The plane named VideoScreen is 64 × 36 m. In the Three.js viewer, use a video element with the chosen source and apply its texture after loading the venue.

```js
const texture = new T.VideoTexture(video)
texture.colorSpace = T.SRGBColorSpace
texture.flipY = false
venue.getObjectByName('VideoScreen').material = new T.MeshBasicMaterial({map: texture, toneMapped: false})
function onFrame(){ draw(); video.requestVideoFrameCallback(onFrame) }
video.requestVideoFrameCallback(onFrame)
```

The viewer animates four spotlights and six stage beams in lights.js. Pause lights freezes the rig. The show starts paused for reduced motion and stops rendering while the tab is hidden. When integrating video, use the existing animation loop for lighting and request a draw on video frames when lights are paused. No footage or video records are bundled. The GLB uses EXT_mesh_gpu_instancing. Run `node check.mjs` to test instance picking and screen UVs.

Open Saint-Denis.blend for the detailed scene. Render with F12. The browser export uses simplified people and separate lighting. To regenerate all assets, run Blender 5.2 in background with `-b --factory-startup -P build.py -- "path/to/Stade+de+France+(2).glb"`. This overwrites the generated files, including the blend. The builder reads the supplied stadium geometry and adds the custom seating, stage and audience. Blender's bundled Studio HDRI by Greg Zaal, Poly Haven (CC0), is packed in the blend. The supplied stadium's redistribution license was not verified.

