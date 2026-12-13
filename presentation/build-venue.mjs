// node build-venue.mjs (needs ffmpeg on PATH)
// file:// pages can run scripts but cannot fetch, and their video textures are
// blocked, so the model and the fan clips travel as base64.
import {build} from 'esbuild'
import {execFileSync} from 'node:child_process'
import {readFileSync as read, writeFileSync} from 'node:fs'
import {gzipSync} from 'node:zlib'

await build({entryPoints:['venue.src.js'],outfile:'assets/venue.js',bundle:true,minify:true,format:'iife',
 alias:{three:'./node_modules/three/build/three.module.js','three/addons':'./node_modules/three/examples/jsm'}})

// The same 12 seconds of one song from three seats. Start times follow frontend/src/replay/paris.csv.
const clips=[['B',55.09],['C',42.1],['D',11.02]].map(([name,start])=>execFileSync('ffmpeg',[
 '-v','error','-ss',start,'-i',`../frontend/public/arena/paris/05-Blinding-Lights/${name}.mp4`,'-t','12','-an',
 '-vf','scale=640:360,fps=25','-c:v','libx264','-crf','29','-preset','slow','-pix_fmt','yuv420p',
 '-movflags','frag_keyframe+empty_moov','-f','mp4','-'],{maxBuffer:2**26}).toString('base64'))
const model=gzipSync(read('../concert/stade.glb'),{level:9}).toString('base64')
writeFileSync('assets/venue-data.js','window.venueData='+JSON.stringify({model,clips}))
