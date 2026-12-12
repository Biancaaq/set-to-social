const $ = selector => document.querySelector(selector);
const screens = [...document.querySelectorAll('.screen')];
const strips = [...document.querySelectorAll('.strip')];
const slides = [
  {screen:1, label:'Opening stage'},
  {screen:1, label:'The moment', title:'The chorus.<br><span>Every phone<br>goes up.</span>', photo:'01',
    copy:'One fan catches the singer. Another catches the crowd singing back. By morning, those clips are scattered across camera rolls.'},
  {screen:0, label:'Collect', title:'One code.<br><span>Every angle.</span>', photo:'clip-02-poster',
    copy:'Fans scan the festival QR code and send their clips straight from the browser. The crew gets them all in one place.'},
  {screen:1, label:'Sync', title:'Find the<br><span>same beat.</span>', photo:'03',
    copy:'SetToSocial matches the sound in each clip to the soundboard recording. Now the crew can switch angles without losing the beat.'},
  {screen:2, label:'The edit', title:'Cut to<br><span>the crowd.</span>', photo:'04',
    copy:'The team picks a close-up for the verse and a sea of hands for the chorus. The edit keeps the clean stage audio throughout.'},
  {screen:1, label:'Video demo', title:'See it in action.'},
  {screen:0, label:'The recap', title:'Their night.<br><span>Their cut.</span>', photo:'05',
    copy:'The crew downloads the recap and copies the caption. When the festival shares it, fans get to see the chorus from both sides of the stage.'}
];
const panels = slides.map(({screen,label,title,photo,copy}, index) => {
  if (!index) return null;
  const panel = document.createElement('article');
  panel.hidden = true;
  panel.innerHTML = '<small>'+label+'</small><h2>'+title+'</h2>';
  if (photo) {
    panel.style.setProperty('--photo','url(assets/beach-please-'+photo+'.webp)');
    panel.innerHTML += '<p>'+copy+'</p>';
  } else {
    panel.className = 'demo';
    panel.innerHTML += '<button id="choose">Choose demo video</button><input type="file" accept="video/*" hidden><video controls playsinline hidden></video><p role="alert"></p>';
  }
  screens[screen].append(panel);
  return panel;
});

for (let i=0; i<32; i++) {
  const light = document.createElement('i');
  light.style.setProperty('--tilt', (i%2 ? 19 : -41)+'deg');
  light.style.setProperty('--delay', (-i%7)+'s');
  $('#rig').append(light);
}
[7,13,22,12,29,44,21,34,17,26,12,19,7].forEach((height,i) => {
  const bar = document.createElement('i');
  bar.style.height = height+'px';
  bar.style.animationDelay = -i*.37+'s';
  $('.wave').append(bar);
});

// The camera and the moving LED wings share a 1600 × 900 stage.
const camera = {focus:0, pan:0, wing:0, bank:0};
let current = 0;
let moving = false;
function draw() {
  const {focus,pan,wing,bank} = camera;
  const w = innerWidth, h = innerHeight;
  const portrait = w/h <= .8;
  const wide = Math.min(w/(portrait ? 1190 : 1600), h/850);
  const close = portrait ? Math.min(w/850,h/1360) : Math.min(w/890, h/585);
  const scale = wide + (close-wide)*focus;
  const x = pan*560;
  $('#world').style.transform = 'scale('+scale+') rotate('+bank+'deg) translateX('+(-x)+'px)';
  $('#rig').style.opacity = 1-focus*.85;
  $('#venue').style.opacity = 1-focus*.65;
  $('#venue').style.transform = 'translateX('+x*.32+'px)';
  screens.forEach((s,i) => {
    const side = i-1;
    const opening = Math.max(0,side*wing);
    const width = side ? 244+556*opening : 800;
    const offset = side ? side*(560+Math.max(0,-side*wing)*278) : -wing*278;
    const height = portrait ? 450+590*focus : 450;
    s.style.height = height+'px';
    s.style.top = (435-height/2)+'px';
    s.style.width = width+'px';
    s.style.transform = 'translateX('+(offset-width/2)+'px) rotateY('+(-side*18*(1-opening))+'deg)';
  });
  strips.forEach((s,i) => {
    const side = i*2-1;
    s.style.transform = 'translateX('+(side*(771+Math.abs(wing)*278)-54)+'px) rotateY('+(-side*25)+'deg)';
  });
}
function controls() {
  $('#number').textContent = String(current).padStart(2,'0');
  $('#track').style.setProperty('--progress',current/(slides.length-1)*100+'%');
  $('#prev').disabled = !current;
  $('#start').hidden = current!==0 && current!==slides.length-1;
  $('#start').firstChild.textContent = current ? 'Back to stage ' : 'Start presentation ';
  $('#next').ariaLabel = current===slides.length-1 ? 'Back to stage' : 'Next slide';
  $('#status').textContent = slides[current].label;
}
function go(index) {
  if (moving || index<0 || index===current) return;
  if (index>=slides.length) index=0;
  moving = true;
  $('video').pause();
  const outgoing = panels[current], incoming = panels[index];
  const side = slides[index].screen-1;
  const direction = side-camera.pan;
  const returning = index===0;
  const opening = current===0;
  current=index;
  controls();
  const timeline = gsap.timeline({onUpdate:draw, onComplete(){
    if (outgoing) outgoing.hidden=true;
    moving=false;
  }});
  if (incoming) {
    incoming.hidden=false;
    gsap.set(incoming,{opacity:0});
  }
  if (opening || returning) {
    timeline.to(camera,{focus:returning?0:1,pan:side,wing:side,duration:1.35,ease:'power2.inOut'},0);
  } else {
    // Stay closer than the establishing shot, with a continuous lateral move.
    timeline.to(camera,{focus:.42,bank:direction*.65,duration:.72,ease:'sine.inOut'},0)
      .to(camera,{focus:1,bank:0,duration:.83,ease:'sine.inOut'},.72)
      .to(camera,{pan:side,wing:side,duration:1.28,ease:'power2.inOut'},.12);
  }
  if (opening || returning) {
    timeline.to('.center .poster > *',{opacity:returning ? 1 : 0,duration:.4},returning ? .65 : .26);
  }
  if (outgoing) timeline.to(outgoing,{opacity:0,duration:.45},.22);
  if (incoming) {
    timeline.to(incoming,{opacity:1,duration:.48},opening ? .44 : .68)
      .fromTo(incoming.children,{y:14,opacity:0},{y:0,opacity:1,stagger:.065,duration:.46,ease:'power2.out'},opening ? .62 : .87);
  }
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) timeline.progress(1);
}
$('#start').onclick = () => go(current ? 0 : 1);
$('#home').onclick = () => go(0);
$('#next').onclick = () => go(current+1);
$('#prev').onclick = () => go(current-1);
$('#full').hidden = !document.fullscreenEnabled;
$('#full').onclick = () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
addEventListener('keydown', e => {
  if (e.target.matches('video,input') && !['PageDown','PageUp','Escape','Home'].includes(e.key)) return;
  if (e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key===' ' && e.target.matches('button:focus-visible')) return;
  if (['ArrowRight','PageDown',' '].includes(e.key)) { e.preventDefault(); go(current+1); }
  if (['ArrowLeft','PageUp'].includes(e.key)) go(current-1);
  if (['Home','Escape'].includes(e.key)) go(0);
  if (e.key==='End') go(slides.length-1);
  if (e.key.toLowerCase()==='f') $('#full').click();
});
let touch;
addEventListener('touchstart', e => { touch=e.target.closest('video') ? null : e.touches[0]; });
addEventListener('touchend', e => {
  if (!touch) return;
  const dx = touch.clientX-e.changedTouches[0].clientX;
  if (Math.abs(dx)>Math.max(50,Math.abs(touch.clientY-e.changedTouches[0].clientY))) go(current+Math.sign(dx));
});
const video = $('video');
$('#choose').onclick = () => $('input').click();
$('input').onchange = e => {
  const file = e.target.files[0];
  if (!file) return;
  if (video.src) URL.revokeObjectURL(video.src);
  video.src = URL.createObjectURL(file);
  $('.demo p').textContent = '';
  video.hidden = false;
  video.focus();
  video.play().catch(()=>{});
};
video.onerror = () => {
  video.hidden = true;
  $('.demo p').textContent = 'Choose a video supported by this browser.';
};
addEventListener('resize',draw);
draw();
controls();
