import {readFileSync} from 'node:fs'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {Raycaster,Vector3,Matrix4} from 'three'
import assert from 'node:assert/strict'
globalThis.self=globalThis
globalThis.createImageBitmap=async blob=>{assert.equal(blob.type,'image/png');return {}}
const {scene}=await new GLTFLoader().parseAsync(Uint8Array.from(readFileSync(new URL('./stade.glb',import.meta.url))).buffer,'')
scene.updateMatrixWorld(true)
assert.ok(scene.getObjectByName('SunsetSky')?.material.emissiveMap)
assert.ok(scene.children.some(o=>o.name.startsWith('Helios')))
let people=0,triangles=0
const targets=[]
scene.traverse(o=>{
 if(o.userData.batch){
  people+=o.children[0].count
  targets.push(o.children[0])
 }
 if(o.isInstancedMesh)triangles+=o.count*o.geometry.index.count/3
})
console.log({people,triangles})
assert.equal(people,51752)
assert.equal(scene.getObjectByName('VideoScreen').geometry.attributes.uv.count,4)
for(const section of ['floor','stands']){
 const mesh=targets.find(m=>m.parent.userData.section===section)
 const mat=new Matrix4()
 mesh.getMatrixAt(100,mat)
 const point=new Vector3(0,1.08,0).applyMatrix4(mat)
 const ray=new Raycaster(point.add(new Vector3(0,0,.26)),new Vector3(0,0,-1))
 const hit=ray.intersectObject(mesh)[0]
 assert.equal(hit.instanceId,100)
 console.log(section,hit.object.parent.userData.batch,hit.instanceId)
}
