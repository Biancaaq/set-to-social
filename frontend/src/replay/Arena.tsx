import { useEffect, useRef, useState, type RefObject } from 'react'
import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { FullScreenQuad } from 'three/addons/postprocessing/Pass.js'

function disposeVenue(root: T.Object3D) {
  const materials = new Set<T.Material>()
  root.traverse(obj => {
    if (!(obj instanceof T.Mesh)) return
    obj.geometry.dispose()
    if (obj instanceof T.InstancedMesh) obj.dispose()
    for (const mat of [obj.material].flat()) materials.add(mat)
  })
  for (const mat of materials) {
    for (const value of Object.values(mat)) {
      if (value instanceof T.Texture) {
        value.dispose()
        value.image?.close?.()
      }
    }
    mat.dispose()
  }
}

// Stable floor locations in the venue's metre coordinates. The same point
// drives both the projected marker and the lens at audience height.
const floor = [[-26, -10], [11, -18], [26, 5], [-17, 19]]
function seat(index: number) {
  const [x, z] = floor[index % floor.length]
  return new T.Vector3(x, 2.55, z + Math.floor(index / floor.length) * 7)
}

function createArena(canvas: HTMLCanvasElement, venue: T.Group) {
  const wall = venue.getObjectByName('VideoScreen')
  if (!(wall instanceof T.Mesh)) throw new Error('Missing arena screen')
  const renderer = new T.WebGLRenderer({ canvas, antialias: false })
  const camera = new T.PerspectiveCamera(42, 1, 0.1, 600)
  const scene = new T.Scene()
  const sky = venue.getObjectByName('SunsetSky')
  scene.add(venue, new T.HemisphereLight(0xffdfd5, 0x443347, 1.15))
  for (const side of [-1, 1]) {
    const light = new T.PointLight(0xff511e, 1650, 75)
    light.position.set(side * 19, 14, -37)
    scene.add(light)
  }
  const generator = new T.PMREMGenerator(renderer)
  const room = new RoomEnvironment()
  const reflection = generator.fromScene(room)
  room.dispose()
  const sunset = new T.Scene()
  if (sky) {
    const dome = sky.clone()
    dome.scale.setScalar(0.05)
    sunset.add(dome)
  }
  const gold = generator.fromScene(sunset, 0, 0.1, 100)
  venue.traverse(obj => {
    if (obj instanceof T.Mesh && ['Aurum', 'Champagne'].includes(obj.material.name)) {
      obj.material.envMap = gold.texture
      obj.material.envMapIntensity = 1.6
    }
  })
  generator.dispose()
  scene.environment = reflection.texture
  scene.environmentIntensity = 0.36

  // Keep the crowd and its depth buffer between frames. Only the LED wall
  // needs redrawing while the viewpoint is still, even behind the statue.
  const background = new T.WebGLRenderTarget(1, 1, { colorSpace: T.SRGBColorSpace })
  const copy = new T.MeshBasicMaterial({ map: background.texture })
  const quad = new FullScreenQuad(copy)
  const screen = new T.Scene()
  screen.attach(wall)
  const original = wall.material
  const display = new T.MeshBasicMaterial({ color: 0x101010, toneMapped: false })
  wall.material = display
  const orbit = new OrbitControls(camera, canvas)
  orbit.enablePan = false
  orbit.minDistance = 70
  orbit.maxDistance = 111
  orbit.minPolarAngle = 1.14
  orbit.maxPolarAngle = 1.41
  orbit.minAzimuthAngle = -0.5
  orbit.maxAzimuthAngle = 0.5
  orbit.target.set(0, 10, -22)
  let position: number | null = null
  let markers: HTMLDivElement | null = null

  function lens() {
    const overview = position === null
    camera.near = overview ? 0.1 : 1.2
    const width = overview ? 0.58 : 0.76
    camera.fov = Math.max(overview ? 46 : 71, T.MathUtils.radToDeg(2 * Math.atan(width / camera.aspect)))
    camera.updateProjectionMatrix()
  }

  function projectMarkers() {
    if (!markers || position !== null) return
    Array.from(markers.children).forEach((element, index) => {
      const point = seat(index).project(camera)
      const button = element as HTMLButtonElement
      button.style.left = (point.x + 1) * 50 + '%'
      button.style.top = (1 - point.y) * 50 + '%'
    })
  }

  // Each audience batch spans the entire stadium. Cull individual fans
  // outside the lens on cuts so a floor view skips most of the 52k crowd.
  const audience: { mesh: T.InstancedMesh; matrices: Float32Array }[] = []
  venue.traverse(mesh => {
    if (mesh instanceof T.InstancedMesh && mesh.parent?.userData.batch) {
      audience.push({ mesh, matrices: new Float32Array(mesh.instanceMatrix.array) })
    }
  })
  const frustum = new T.Frustum()
  const bounds = new T.Sphere(new T.Vector3(), 1.7)
  let filtered = false
  function cullAudience() {
    if (position === null && !filtered) return
    filtered = position !== null
    frustum.setFromProjectionMatrix(new T.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse))
    for (const { mesh, matrices } of audience) {
      const buffer = mesh.instanceMatrix
      let visible = 0
      if (!filtered) {
        buffer.array.set(matrices)
        visible = matrices.length / 16
      } else {
        for (let i = 0; i < matrices.length; i += 16) {
          bounds.center.fromArray(matrices, i + 12).applyMatrix4(mesh.matrixWorld)
          bounds.center.y += 1
          if (!frustum.intersectsSphere(bounds)) continue
          buffer.array.set(matrices.subarray(i, i + 16), visible++ * 16)
        }
      }
      mesh.count = visible
      mesh.frustumCulled = false
      buffer.needsUpdate = true
    }
  }

  let frame = 0
  let dirty = true
  let texture: T.VideoTexture | undefined

  function draw() {
    frame = 0
    renderer.setRenderTarget(background)
    if (dirty) {
      camera.updateMatrixWorld()
      cullAudience()
      projectMarkers()
      sky?.position.copy(camera.position)
      renderer.render(scene, camera)
      dirty = false
    }
    renderer.autoClear = false
    renderer.render(screen, camera)
    renderer.autoClear = true
    renderer.setRenderTarget(null)
    quad.render(renderer)
    if (texture && !texture.image.paused && !('requestVideoFrameCallback' in texture.image)) schedule()
  }
  function schedule() {
    if (!frame) frame = requestAnimationFrame(draw)
  }
  function refresh() {
    dirty = true
    schedule()
  }
  orbit.addEventListener('change', refresh)
  const resize = new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = canvas
    if (!w || !h) return
    const scale = Math.min(devicePixelRatio, 1.5, 1920 / Math.max(w, h))
    renderer.setSize(w * scale, h * scale, false)
    background.setSize(canvas.width, canvas.height)
    camera.aspect = w / h
    lens()
    refresh()
  })
  resize.observe(canvas)

  let callback = 0
  function videoFrame() {
    schedule()
    callback = texture?.image.requestVideoFrameCallback(videoFrame)
  }
  function detach() {
    const video = texture?.image as HTMLVideoElement | undefined
    video?.cancelVideoFrameCallback?.(callback)
    video?.removeEventListener('play', schedule)
    video?.removeEventListener('seeked', schedule)
    video?.removeEventListener('loadeddata', fit)
    texture?.dispose()
  }
  function fit() {
    if (!texture) return
    const { videoWidth, videoHeight } = texture.image
    if (!videoWidth) return
    const ratio = videoWidth / videoHeight / (16 / 9)
    // Keep portrait clips intact and letterbox wide recordings.
    texture.repeat.set(Math.max(1, 1 / ratio), Math.max(1, ratio))
    texture.center.set(0.5, 0.5)
    texture.needsUpdate = true
    schedule()
  }
  display.onBeforeCompile = shader => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', `
      #include <map_fragment>
      #ifdef USE_MAP
        if(any(lessThan(vMapUv, vec2(0.))) || any(greaterThan(vMapUv, vec2(1.)))) diffuseColor.rgb = vec3(0.);
      #endif
    `)
  }
  return {
    select(video: HTMLVideoElement) {
      detach()
      texture = new T.VideoTexture(video)
      texture.colorSpace = T.SRGBColorSpace
      texture.flipY = false
      display.color.set(0xffffff)
      display.map = texture
      display.needsUpdate = true
      callback = video.requestVideoFrameCallback?.(videoFrame)
      video.addEventListener('play', schedule)
      video.addEventListener('seeked', schedule)
      video.addEventListener('loadeddata', fit)
      fit()
    },
    move(index: number | null, dots: HTMLDivElement | null) {
      position = index
      markers = dots
      orbit.enabled = index === null
      if (index === null) {
        camera.position.set(0, 34, 72)
        orbit.update()
      } else {
        camera.position.copy(seat(index))
        camera.lookAt(0, 17, -60)
      }
      lens()
      refresh()
    },
    dispose() {
      cancelAnimationFrame(frame)
      resize.disconnect()
      orbit.dispose()
      detach()
      display.dispose()
      wall.material = original
      venue.add(wall)
      disposeVenue(venue)
      reflection.dispose()
      gold.dispose()
      background.dispose()
      copy.dispose()
      quad.dispose()
      renderer.dispose()
    },
  }
}

type Props = {
  videos: RefObject<Map<string, HTMLVideoElement>>
  shown: string | null
  position: number | null
  markers: RefObject<HTMLDivElement | null>
  count: number
}

export default function Arena({ videos, shown, position, markers, count }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [arena, setArena] = useState<ReturnType<typeof createArena>>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let cancelled = false
    let view: ReturnType<typeof createArena> | undefined
    const controller = new AbortController()
    async function load() {
      const response = await fetch('/arena/stade.glb', { signal: controller.signal })
      if (!response.ok) throw new Error('Venue unavailable')
      const { scene } = await new GLTFLoader().parseAsync(await response.arrayBuffer(), '')
      if (cancelled || !canvas.current) return disposeVenue(scene)
      view = createArena(canvas.current, scene)
      setArena(view)
    }
    load().catch(() => { if (!cancelled) setFailed(true) })
    return () => {
      cancelled = true
      controller.abort()
      view?.dispose()
    }
  }, [])
  useEffect(() => {
    const video = shown && videos.current.get(shown)
    if (video) arena?.select(video)
  }, [arena, videos, shown])
  useEffect(() => {
    arena?.move(position, markers.current)
  }, [arena, position, markers, count])
  return <>
    <canvas ref={canvas} hidden={!arena || failed} aria-label="Concert arena. Drag to rotate and pinch to zoom." />
    {!arena && <span className="rp-status">{failed ? 'Video only · Arena unavailable' : 'Loading arena…'}</span>}
  </>
}
