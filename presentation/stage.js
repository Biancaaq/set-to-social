const $ = selector => document.querySelector(selector);
const screens = [...document.querySelectorAll('.screen')];
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const strips = [...document.querySelectorAll('.strip')];
const site = 'https://set-to-social.thrivesolution.ro/';
const report = 'https://newsroom.spotify.com/2026-02-10/spotify-q4-2025-earnings/';
const demo = 'https://youtu.be/CMoIJv2x-Ro';
const host = new URL(site).host;
const link = '<a class="in" href="'+site+'" target="_blank" rel="noopener">'+host+'</a>';
const loop = name => '<video src="assets/'+name+'.mp4" poster="assets/'+name+'-poster.webp" muted loop playsinline preload="auto"></video>';
// Heights follow the bar number, so the same song looks the same on every phone.
const wave = (from,to) => Array.from({length:to-from},(_,i) => {
  const n = i+from, h = 3+15*Math.abs(Math.sin(n*1.7)*Math.cos(n*.43));
  return '<path d="M'+(n*5+2)+' '+(11-h/2)+'v'+h+'"/>';
}).join('');
const track = (from,to) => '<svg viewBox="0 0 250 22">'+wave(from,to)+'</svg>';
const shots = list => '<div>'+list.map(([photo,size,at]) =>
  '<i style="flex:'+size+(photo ? ';background-image:url(assets/'+photo+'.webp);background-position:'+at : ';visibility:hidden')+'"></i>').join('')+'</div>';

// room is the colour of the stage lights around the screen.
const slides = [
  {screen:1, label:'Opening stage', room:'#5a41e0'},
  {screen:1, label:'The question', kind:'question', room:'#7a3df0',
    title:'Where did all<br><span>the clips go?</span>',
    body:'<p class="in">Thousands of phones film the same chorus. By morning, every angle is stuck on a different camera roll.</p>'},
  {screen:0, label:'Collecting the videos', kind:'ways', room:'#4a3ff0', title:'Two ways in',
    body:'<section class="scan">'+loop('beach-please-clip-02')
      +'<img class="in" src="assets/site-qr.svg" alt="QR code for '+host+'"><div class="in"><h3>You upload</h3><p>Scan the code or open the event link. Send your clips straight from the browser.</p></div></section>'
      +'<section class="dm">'+loop('beach-please-clip-01')
      +'<ul><li class="in">You mentioned <b>@festival</b> in your story</li><li class="in">Loved that shot! Send us the original here: <u>your upload link</u></li></ul>'
      +'<div class="in"><h3>We reach out</h3><p>Tag us in a story. Our bot replies in your DMs with a personal link. Posts and hashtags come next.</p></div></section>'},
  {screen:2, label:'The engine', kind:'engine', room:'#6e60ee', title:'From raw clips <span>to a cut</span>',
    body:'<ol>'
      +'<li class="sync"><div class="tracks">'+track(8,38)+track(0,31)+track(16,50)+'</div><div class="in"><h3>Sync audio</h3><p>Lines every phone up on the same beat.</p></div></li>'
      +'<li class="sharp"><div class="in"><h3>Detect good footage</h3><p>Skips blurry, shaky and black shots.</p></div></li>'
      +'<li class="cut"><div class="slices"><i></i><i></i><i></i><i></i></div><div class="in"><h3>Auto-cut best moments</h3><p>Picks the strongest angle for each beat.</p></div></li>'
      +'<li class="outside"><div class="in"><h3>Filter out outsiders</h3><p>Clips whose sound doesn’t match the show are left out.</p></div></li></ol>'},
  {screen:1, label:'Multi-cam', kind:'venue', room:'#8a3df0', title:'Pick your<br><span>angle</span>',
    body:'<canvas aria-label="3D model of the venue. Drag to look around."></canvas><div class="pins"></div>'
      +'<div class="views in" role="group" aria-label="Viewing angle"></div>'
      +'<ul class="ideas"><li class="in"><h3>Walk the venue</h3><p>The place it happened, rebuilt in 3D. Drag to look around.</p></li>'
      +'<li class="in"><h3>Change your view</h3><p>Jump to another spot in the crowd. The moment keeps playing.</p></li>'
      +'<li class="in"><h3>No film crew? Still a show.</h3><p>Organizers can relive and promote a night nobody officially recorded, through fan cams.</p></li></ul>'},
  {screen:0, label:'Content for organizers', kind:'outputs', room:'#6e60ee', title:'Post it,<br>or keep editing',
    body:'<section class="post"><div class="phone in">'+loop('beach-please-clip-03')+'</div>'
      +'<div class="in"><h3>Instagram and TikTok</h3><p>Publish the approved cut as a Reel, or send it to TikTok to finish posting.</p></div></section>'
      +'<section class="edit"><div class="timeline in" aria-hidden="true">'
      +shots([['',3],['beach-please-04',3,'50% 22%'],['',4],['beach-please-02',4,'50% 35%']])
      +shots([['beach-please-08',5,'50% 40%'],['',3],['beach-please-01',4,'50% 18%'],['',2]])
      +shots([['',2],['untold-01',4,'50% 80%'],['beach-please-05',5,'50% 70%'],['',3]])
      +'<div class="sound"><svg viewBox="0 0 450 22" preserveAspectRatio="none">'+wave(0,90)+'</svg></div></div>'
      +'<div class="in"><h3>Premiere Pro and DaVinci Resolve</h3><p>Export the timeline with the original footage and take it further.</p></div></section>'},
  {screen:2, label:'Why post?', kind:'why', room:'#7c71f7', title:'What’s in it<br><span>for you?</span>',
    body:'<div class="disc"></div><img class="star" src="assets/performer.webp" alt="">'
      +'<div class="stat in"><b>300M+</b><p>people explored one music recap in 2025. You know the one.</p></div>'
      +'<ul class="perks"><li class="in">Festival passes</li><li class="in">Giveaways</li><li class="in">Merch and perks</li></ul>'
      +'<p class="from in">Rewards from the organizer</p>'},
  {screen:1, label:'Spotify Wrapped, then Festival Wrapped', kind:'wraps', room:'#6e60ee',
    body:'<figure><div class="phone spot" role="img" aria-label="Spotify’s 2025 Wrapped on a phone"></div>'
      +'<figcaption class="in"><h3>Spotify<br>Wrapped</h3><p>Your year in music.<br><a href="'+report+'" target="_blank" rel="noopener">300M+ users</a></p></figcaption></figure>'
      +'<figure class="fest"><video class="phone" src="assets/festival-wrapped.mp4" poster="assets/festival-wrapped-poster.webp" muted loop playsinline preload="auto"></video>'
      +'<figcaption><h3>Festival<br>Wrapped</h3><p>Your night, from<br>your own clips.</p></figcaption></figure>'},
  {screen:2, label:'Demo', kind:'demo', room:'#5a41e0', title:'Watch<br><span>it work</span>',
    body:'<button id="choose" class="in"><svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>Choose demo video</button><input type="file" accept="video/*" hidden><video controls playsinline hidden></video><p role="alert"></p>'
      +'<a class="watch in" href="'+demo+'" target="_blank" rel="noopener">Watch on YouTube</a>'},
  {screen:0, label:'Ready to deploy', kind:'live', room:'#4a3ff0', title:'Try it<br><span>today</span>',
    body:'<p class="in">SetToSocial is live, and you’re invited. Open the site and upload your clips.</p>'+link
      +'<div class="code"><img src="assets/site-qr.svg" alt="QR code for '+host+'"></div>'},
  {screen:1, label:'Thank you and questions', kind:'thanks', room:'#6e60ee', title:'Thank <span>you</span>',
    body:'<p class="in">Questions?</p>'+link
      +'<small>Photos and clips: PinkBeachPlanet, Lucian Nuță, AndreiRO. Creative Commons, some cropped or recoloured.</small>'}
];
$('#total').textContent = String(slides.length-1).padStart(2,'0');
const panels = slides.map(({screen,title,kind,body}, index) => {
  if (!index) return null;
  const panel = document.createElement('article');
  panel.hidden = true;
  panel.className = kind;
  panel.innerHTML = (title ? '<h2 class="in">'+title+'</h2>' : '') + body;
  if (kind==='wraps') {
    // The CSS delay holds back the festival side; its video starts as it appears.
    const fest = panel.querySelector('.fest'), clip = fest.querySelector('video');
    fest.onanimationstart = () => { clip.currentTime = 0; clip.play().catch(()=>{}); };
  }
  screens[screen].append(panel);
  return panel;
});

// The 3D venue loads in the background. The slide shows a render until it is ready.
const venuePanel = $('article.venue');
const inVenue = () => slides[current].kind==='venue';
let venue;
function look(seat) {
  venue.go(seat);
  venuePanel.classList.toggle('seated',seat!==null);
  venuePanel.querySelectorAll('.views button').forEach((b,i) => { b.ariaPressed = String(i===(seat===null ? 0 : seat+1)); });
}
const script = src => new Promise((onload,onerror) => document.head.append(Object.assign(document.createElement('script'),{src,onload,onerror})));
addEventListener('load', async () => {
  try {
    await script('assets/venue.js');
    await script('assets/venue-data.js');
    const button = (text,seat) => Object.assign(document.createElement('button'),{textContent:text,onclick:()=>look(seat)});
    const pins = [0,1,2].map(i => button('Cam '+(i+1),i));
    venue = await createVenue(venuePanel.querySelector('canvas'),pins,venueData);
    delete window.venueData;
    $('.pins').append(...pins);
    $('.views').append(button('Whole venue',null),...[0,1,2].map(i => button('Fan cam '+(i+1),i)));
    look(null);
    sized = null;
    draw();
    venuePanel.classList.add('ready');
    venue.play(inVenue());
  } catch (error) {
    venue = null;
    console.warn('3D venue unavailable, keeping the still image.',error);
  }
});
document.addEventListener('visibilitychange',() => venue?.play(inVenue() && !document.hidden));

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
let sized;
let moving = false;
function draw() {
  const {focus,pan,wing,bank} = camera;
  const w = innerWidth, h = innerHeight;
  const portrait = w/h <= .8;
  const wide = Math.min(w/(portrait ? 1190 : 1600), h/850);
  const close = portrait ? Math.min(w/850,h/1360) : Math.min(w/836, h/516);
  const scale = wide + (close-wide)*focus;
  const x = pan*560;
  $('#world').style.transform = 'scale('+scale+') rotate('+bank+'deg) translate('+(-x)+'px,'+(portrait ? 0 : 8*focus)+'px)';
  if (venue && sized!==close) {
    sized = close;
    venue.resize(800,portrait ? 1040 : 450,close);
  }
  $('#rig').style.opacity = 1-focus*.85;
  $('#shade').style.setProperty('--shade',1-focus);
  $('#venue').style.opacity = 1-focus*.45;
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
  $('#next').ariaLabel = current===slides.length-1 ? 'Back to stage' : 'Next slide';
  document.body.style.setProperty('--room',slides[current].room);
  $('#status').textContent = slides[current].label;
}
function go(index) {
  if (moving || index<0 || index===current) return;
  if (index>=slides.length) index=0;
  moving = true;
  document.querySelectorAll('video').forEach(v => v.pause());
  const outgoing = panels[current], incoming = panels[index];
  const side = slides[index].screen-1;
  const direction = side-camera.pan;
  const returning = index===0;
  const opening = current===0;
  current=index;
  controls();
  const timeline = gsap.timeline({onUpdate:draw, onComplete(){
    if (outgoing) outgoing.hidden=true;
    venue?.play(inVenue());
    moving=false;
  }});
  if (incoming) {
    incoming.hidden=false;
    if (inVenue() && venue) {
      look(null);
      venue.play(true);
    }
    if (!reduced.matches) incoming.querySelectorAll('video[loop]').forEach(v => v.play().catch(()=>{}));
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
      .fromTo(incoming.querySelectorAll('.in'),{y:14,opacity:0},{y:0,opacity:1,stagger:.065,duration:.46,ease:'power2.out'},opening ? .62 : .87);
  }
  if (reduced.matches) timeline.progress(1);
}
$('#home').onclick = () => go(0);
$('.center .poster').onclick = () => go(1);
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
addEventListener('touchstart', e => { touch=e.target.closest('video[controls],canvas') ? null : e.touches[0]; });
addEventListener('touchend', e => {
  if (!touch) return;
  const dx = touch.clientX-e.changedTouches[0].clientX;
  if (Math.abs(dx)>Math.max(50,Math.abs(touch.clientY-e.changedTouches[0].clientY))) go(current+Math.sign(dx));
});
const video = $('.demo video[controls]');
$('#choose').onclick = () => $('.demo input').click();
$('.demo input').onchange = e => {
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
