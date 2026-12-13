// Bundled by build-venue.mjs into assets/venue.js so the slide runs from a file:// page.
import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js'
import {createShow} from '../concert/lights.js'

// Venue coordinates in metres. The stage is at negative z.
const seats=[[-26,2.6,-8],[-13,2.6,21],[30,2.6,8]]
const screen=new T.Vector3(0,16,-60)
const home=[new T.Vector3(40,30,82),new T.Vector3(0,10,-14)]

async function unpack(data){
 const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0))
 return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
}

window.createVenue=async function(canvas,pins,data){
 const {scene:venue}=await new GLTFLoader().parseAsync(await unpack(data.model),'')
 const renderer=new T.WebGLRenderer({canvas,antialias:true})
 renderer.toneMapping=T.ACESFilmicToneMapping
 renderer.toneMappingExposure=1.25
 const scene=new T.Scene(), camera=new T.PerspectiveCamera(46,16/9,.5,600)
 scene.background=new T.Color(0x16162c)
 const generator=new T.PMREMGenerator(renderer)
 scene.environment=generator.fromScene(new RoomEnvironment()).texture
 scene.environmentIntensity=.4
 scene.add(venue,new T.HemisphereLight(0xffdfd5,0x443347,1.1))
 for(const x of [-1,1]){
  const light=new T.PointLight(0xff4116,1900,80)
  light.position.set(x*19,14,-37)
  scene.add(light)
 }
 const sky=venue.getObjectByName('SunsetSky')
 const sunset=new T.Scene(), dome=sky.clone()
 dome.scale.setScalar(.05)
 sunset.add(dome)
 const gold=generator.fromScene(sunset,0,.1,100).texture
 generator.dispose()
 venue.traverse(o=>{
  if(['Aurum','Champagne'].includes(o.material?.name)) Object.assign(o.material,{envMap:gold,envMapIntensity:1.6})
 })
 const show=createShow(scene)
 show(0)

 const videos=data.clips.map(clip=>{
  const video=document.createElement('video')
  Object.assign(video,{src:'data:video/mp4;base64,'+clip,muted:true,loop:true,playsInline:true})
  video.preload='auto'
  const map=new T.VideoTexture(video)
  map.colorSpace=T.SRGBColorSpace
  map.flipY=false
  return {video,map}
 })
 const wall=venue.getObjectByName('VideoScreen')
 const eclipse=wall.material, display=new T.MeshBasicMaterial({toneMapped:false})

 const orbit=new OrbitControls(camera,canvas)
 orbit.enablePan=false
 orbit.enableDamping=true
 orbit.minDistance=45
 orbit.maxDistance=106
 orbit.minAzimuthAngle=-.6
 orbit.maxAzimuthAngle=.6
 orbit.minPolarAngle=.75
 orbit.maxPolarAngle=1.4
 camera.position.copy(home[0])
 orbit.target.copy(home[1])
 orbit.addEventListener('start',()=>{orbit.autoRotate=false})

 const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches
 const point=new T.Vector3()
 let seat=null, running=false, last=0, time=0, flight=null, look=[0,0], drag=null
 function aim(){
  camera.lookAt(screen)
  camera.rotateOnWorldAxis(T.Object3D.DEFAULT_UP,look[0])
  camera.rotateX(look[1])
 }
 function render(now){
  if(last && now-last<30) return
  const step=last ? Math.min(now-last,100)/1000 : 0
  last=now
  time+=step
  if(!reduced) show(time)
  if(flight){
   flight.t=Math.min(1,flight.t+(reduced ? 1 : step/1.7))
   const k=flight.t*flight.t*(3-2*flight.t)
   camera.position.lerpVectors(flight.from,flight.to,k)
   camera.position.y+=Math.sin(k*Math.PI)*9
   orbit.target.lerpVectors(flight.look,flight.lookTo,k)
   camera.fov=T.MathUtils.lerp(flight.fov,flight.fovTo,k)
   camera.updateProjectionMatrix()
   camera.lookAt(orbit.target)
   if(flight.t===1){ flight=null; orbit.enabled=seat===null }
  } else if(seat===null){
   // Drift back and forth until someone takes over.
   orbit.autoRotateSpeed=.5*Math.cos(time*.25)
   orbit.update(step)
  }
  else aim()
  sky.position.copy(camera.position)
  renderer.render(scene,camera)
  seats.forEach((s,i)=>{
   point.set(s[0],s[1]+3,s[2]).project(camera)
   const pin=pins[i]
   pin.style.left=(point.x+1)*50+'%'
   pin.style.top=(1-point.y)*50+'%'
   pin.classList.toggle('out',seat!==null || !!flight || point.z>1 || Math.abs(point.x)>.97 || point.y>.95 || point.y<-.48)
  })
 }
 function resize(width,height,ratio){
  // Cap at 1920 across. A projector gains little from more pixels.
  const scale=Math.min(ratio*Math.min(devicePixelRatio,1.5),1920/width)
  renderer.setSize(width*scale,height*scale,false)
  camera.aspect=width/height
  camera.updateProjectionMatrix()
 }
 // In a seat, dragging turns your head. OrbitControls handles the overview.
 canvas.addEventListener('pointerdown',e=>{ if(seat!==null){ drag=[e.clientX,e.clientY,...look]; canvas.setPointerCapture(e.pointerId) } })
 canvas.addEventListener('pointermove',e=>{
  if(!drag) return
  const turn=1.6/canvas.getBoundingClientRect().width
  look=[T.MathUtils.clamp(drag[2]+(e.clientX-drag[0])*turn,-1.2,1.2),T.MathUtils.clamp(drag[3]+(e.clientY-drag[1])*turn,-.4,.4)]
 })
 for(const type of ['pointerup','pointercancel']) canvas.addEventListener(type,()=>{drag=null})
 return {
  resize,
  go(next){
   if(next===seat) return
   look=[0,0]
   drag=null
   flight={t:0,from:camera.position.clone(),look:orbit.target.clone(),fov:camera.fov,
    to:next===null ? home[0] : new T.Vector3(...seats[next]),lookTo:next===null ? home[1] : screen,fovTo:next===null ? 46 : 62}
   seat=next
   orbit.enabled=orbit.autoRotate=false
   if(next===null) return
   display.map=videos[next].map
   display.needsUpdate=true
   wall.material=display
  },
  play(on){
   if(on===running) return
   running=on
   last=0
   orbit.autoRotate=on && !reduced && seat===null
   for(const {video} of videos) on ? video.play().catch(()=>{}) : video.pause()
   if(on && wall.material===eclipse){ display.map=videos[0].map; wall.material=display }
   renderer.setAnimationLoop(on ? render : null)
  }
 }
}
