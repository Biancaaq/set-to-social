import { type CSSProperties, useEffect, useRef, useState } from 'react'

/*
 * The hero's room of words: the camera stands in the doorway of a wide, shallow room
 * whose four walls are covered edge to edge in huge violet words, each stretched to
 * fill its band. Scrolling flies the camera in (see .room-box in landing.css).
 *
 * Geometry. With perspective P, a point at depth z is drawn at scale P / (P + z).
 * The back wall sits at depth D, where that scale is BACK, so the back wall is a
 * small dark rectangle in the middle of the screen. The room is as tall as the
 * screen and much wider, so the ceiling and floor fill the top and bottom from the
 * screen's edge, while the side walls come into view a little way in.
 *
 * Each wall is painted once into a canvas: the GPU then only moves and scales it,
 * where real text would be re-rasterized on every frame of the flight.
 */

const P = 500
const BACK = 0.26
const D = P / BACK - P

type Wall = 'ceiling' | 'floor' | 'left' | 'right'

/**
 * A line of words on a wall. `along` is where it starts and ends on the way from the
 * wall's edge on screen (0) to the back wall (1), measured on screen, as you'd lay it
 * out by eye. `across` is the band it fills across the wall (0..1), for side walls
 * from the top, for the ceiling and floor centred on the room.
 */
type Line = { text: string; along: [number, number]; across: [number, number] }

const WALLS: Record<Wall, Line[]> = {
  ceiling: [
    { text: 'SET TO', along: [0, 0.44], across: [0, 1] },
    { text: 'SOCIAL', along: [0.47, 1], across: [0, 1] },
  ],
  floor: [
    { text: 'ON THE FEED', along: [0, 0.73], across: [0, 1] },
    { text: 'TONIGHT', along: [0.76, 1], across: [0, 1] },
  ],
  left: [
    { text: 'EVERY', along: [0.2, 1], across: [0.04, 0.34] },
    { text: 'PHONE', along: [0, 1], across: [0.36, 0.97] },
  ],
  right: [
    { text: 'ONE', along: [0.42, 1], across: [0.04, 0.34] },
    { text: 'STAGE', along: [0, 1], across: [0.36, 0.97] },
  ],
}

type Size = { w: number; h: number }

/** The room is as tall as the screen and about half as wide again. */
const roomWidth = ({ w, h }: Size) => Math.max(w * 1.15, Math.min(3.4 * h, 1.55 * w))

/** Depth at which a wall that is `half` from the centre is drawn `screenHalf` from it. */
const depthFor = (half: number, screenHalf: number) => Math.max(0, (P * half) / screenHalf - P)

/**
 * Depth of a point `t` of the way from where the wall meets the screen's edge (0) to
 * the back wall (1), spaced evenly on screen.
 */
function depthAlong(t: number, half: number, screenEdge: number) {
  const edge = Math.min(screenEdge, half) // where the wall first shows on screen
  const back = half * BACK
  return depthFor(half, edge - t * (edge - back))
}

/** Draws `text` stretched to fill the rectangle exactly. */
function fillBox(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, w: number, h: number) {
  if (w <= 0 || h <= 0) return
  const m = ctx.measureText(text)
  const left = m.actualBoundingBoxLeft
  const width = m.actualBoundingBoxLeft + m.actualBoundingBoxRight
  const height = m.actualBoundingBoxAscent + m.actualBoundingBoxDescent
  ctx.save()
  ctx.translate(x, y)
  ctx.scale(w / width, h / height)
  ctx.fillText(text, left, m.actualBoundingBoxAscent)
  ctx.restore()
}

function paint(canvas: HTMLCanvasElement, wall: Wall, screen: Size) {
  const flat = wall === 'ceiling' || wall === 'floor'
  const roomW = roomWidth(screen)
  const roomH = screen.h
  // Canvas size in CSS px: the ceiling and floor are room-wide and D deep; the side
  // walls are D deep and room-tall.
  const cw = flat ? roomW : D
  const ch = flat ? D : roomH
  // The walls are big, so cap the resolution to keep GPU memory in check.
  const ratio = Math.min(window.devicePixelRatio || 1, 1.25)
  canvas.width = Math.round(cw * ratio)
  canvas.height = Math.round(ch * ratio)
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  ctx.scale(ratio, ratio)
  ctx.fillStyle = getComputedStyle(canvas).getPropertyValue('--violet').trim() || '#6e60ee'
  ctx.font = '900 200px "Archivo Variable", "Arial Black", sans-serif'
  ctx.textBaseline = 'alphabetic'

  const half = (flat ? roomH : roomW) / 2
  const screenEdge = (flat ? screen.h : screen.w) / 2
  const gap = 0.012 * (flat ? cw : ch)

  for (const line of WALLS[wall]) {
    const z0 = depthAlong(line.along[0], half, screenEdge)
    const z1 = depthAlong(line.along[1], half, screenEdge)
    if (flat) {
      // Across the room: as wide as the view at the line's near edge, so it fills the
      // screen without running off it.
      const visible = Math.min(roomW, screen.w * ((P + z0) / P)) * 0.96
      const x = (roomW - visible) / 2
      // The ceiling's near edge is at the top of its canvas, the floor's at the bottom.
      const y = wall === 'ceiling' ? z0 : D - z1
      fillBox(ctx, line.text, x, y, visible, z1 - z0)
    } else {
      // Along the wall: the left wall's near end is at the left of its canvas, the
      // right wall's at the right, so both read from left to right on screen.
      const x = wall === 'left' ? z0 : D - z1
      const y = line.across[0] * ch + gap / 2
      fillBox(ctx, line.text, x, y, z1 - z0, (line.across[1] - line.across[0]) * ch - gap)
    }
  }
}

function WallCanvas({ wall, screen, style }: { wall: Wall; screen: Size; style: CSSProperties }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    if (!canvas || !screen.w) return
    let cancelled = false
    // Paint once the display font is in, so the words aren't drawn in a fallback.
    document.fonts.load('900 200px "Archivo Variable"').finally(() => {
      if (!cancelled) paint(canvas, wall, screen)
    })
    return () => {
      cancelled = true
    }
  }, [wall, screen])
  return <canvas ref={ref} className={`room-wall room-${wall}`} style={style} />
}

export function Room() {
  const ref = useRef<HTMLDivElement>(null)
  const [screen, setScreen] = useState<Size>({ w: 0, h: 0 })

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(() => {
      const w = el.clientWidth
      const h = el.clientHeight
      setScreen((s) => (s.w === w && s.h === h ? s : { w, h }))
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const roomW = screen.w ? roomWidth(screen) : 0
  const side = (screen.w - roomW) / 2 // negative: the room is wider than the screen

  return (
    <div className="room" ref={ref} aria-hidden style={{ perspective: `${P}px`, '--depth': `${D}px` } as CSSProperties}>
      {screen.w > 0 && (
        <div className="room-box">
          <WallCanvas wall="ceiling" screen={screen} style={{ left: side, width: roomW, height: D }} />
          <WallCanvas wall="floor" screen={screen} style={{ left: side, width: roomW, height: D }} />
          <WallCanvas wall="left" screen={screen} style={{ left: side, width: D }} />
          <WallCanvas wall="right" screen={screen} style={{ right: side, width: D }} />
        </div>
      )}
    </div>
  )
}
