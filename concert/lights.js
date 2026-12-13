import * as T from 'three'

// Keep the lighting rig outside the venue so audience picking ignores the haze.
export function createShow(scene){
 const rig=new T.Group()
 scene.add(rig)
 const cone=new T.CylinderGeometry(1,.035,1,32,1,true)
 cone.translate(0,.5,0)
 const up=new T.Vector3(0,1,0)
 const direction=new T.Vector3()
 const fixtures=[]
 const canvas=document.createElement('canvas')
 canvas.width=canvas.height=128
 const ctx=canvas.getContext('2d')
 const gradient=ctx.createRadialGradient(64,64,0,64,64,64)
 for(const [at,alpha] of [[0,1],[.08,1],[.18,.48],[.4,.15],[1,0]]){
  gradient.addColorStop(at,`rgba(255,255,255,${alpha})`)
 }
 ctx.fillStyle=gradient
 ctx.fillRect(0,0,128,128)
 const glow=new T.CanvasTexture(canvas)

 function fixture(position,color,spread,power,aim){
  const haze=new T.ShaderMaterial({
   uniforms:{tint:{value:new T.Color(color)},opacity:{value:0}},
   transparent:true,depthWrite:false,blending:T.AdditiveBlending,
   vertexShader:`
    varying float strength;
    void main(){
     vec4 p=modelViewMatrix*vec4(position,1.);
     vec3 n=normalize(normalMatrix*normal);
     vec3 axis=normalize(modelViewMatrix[1].xyz);
     vec3 viewDir=normalize(-p.xyz);
     float crossView=length(cross(viewDir,axis));
     float edge=clamp(dot(n,viewDir)/max(.35,crossView),0.,1.);
     strength=edge*edge*(1.-smoothstep(.65,1.,uv.y))/(1.+2.*uv.y);
     gl_Position=projectionMatrix*p;
    }`,
   fragmentShader:`
    uniform vec3 tint;
    uniform float opacity;
    varying float strength;
    void main(){
     gl_FragColor=vec4(tint,opacity*strength);
     #include <colorspace_fragment>
    }`
  })
  const beam=new T.Mesh(cone,haze)
  beam.position.copy(position)
  const flare=new T.Sprite(new T.SpriteMaterial({
   map:glow,color,transparent:true,depthWrite:false,
   blending:T.AdditiveBlending,toneMapped:false
  }))
  flare.position.copy(position)
  rig.add(beam,flare)
  // Only the four main moving heads need real-time surface lighting.
  const spot=power?new T.SpotLight(color,power,115,spread, .72):null
  if(spot){
   spot.position.copy(position)
   rig.add(spot,spot.target)
  }
  const target=new T.Vector3()
  fixtures.push(t=>{
   const pulse=aim(t,target)
   direction.subVectors(target,position)
   const length=direction.length(), radius=length*Math.tan(spread)
   beam.scale.set(radius,length,radius)
   beam.quaternion.setFromUnitVectors(up,direction.normalize())
   haze.uniforms.opacity.value=pulse*(power ? .78 : .95)
   flare.scale.setScalar((power?6:3)*pulse)
   if(spot){
    spot.target.position.copy(target)
    spot.intensity=power*pulse
   }
  })
 }
 for(const side of [-1,1]){
  fixture(new T.Vector3(side*28,32,-45.7),0x82caff,.115,42000,(t,p)=>{
   p.set(side*(21+19*Math.sin(.63*t)),0,17+22*Math.cos(.47*t+side))
   return .86+.14*Math.sin(t*1.6)
  })
  fixture(new T.Vector3(side*46.5,31.7,18.9),0xff814a,.098,32000,(t,p)=>{
   p.set(side*(12+19*Math.cos(.52*t)),1,-9+21*Math.sin(.69*t))
   return .8+.2*Math.cos(t*1.2)
  })
  for(let i=0;i<3;i++){
   fixture(new T.Vector3(side*(18+i*4),4.15,-46.5),0xffb77e,.031,0,(t,p)=>{
    p.set(side*(13+i*14+13*Math.sin(.7*t)),38+7*Math.cos(.61*t+i*.45),-8)
    return .66+.31*Math.sin(t*1.45-i*.58)
   })
  }
 }
 return time=>fixtures.forEach(update=>update(time))
}
