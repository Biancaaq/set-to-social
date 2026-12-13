"""Run in Blender 5.2 with -b --factory-startup -P build.py -- [source.glb]"""
import bpy as b, math, sys, json, struct, random, numpy as np
from pathlib import Path
from math import sin,cos,pi,tau,atan2
from mathutils import Vector as V, Matrix
root=Path(__file__).parent
args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
source=Path(args[0]) if args else Path.home()/'Downloads/Stade+de+France+(2).glb'
b.ops.wm.read_factory_settings(use_empty=True)
sc=b.context.scene
def group(name):
 global col
 col=b.data.collections.new(name)
 sc.collection.children.link(col)
def obj(name,data):
 o=b.data.objects.new(name,data)
 col.objects.link(o)
 return o
def mat(name,c,m=0,r=.55,e=0):
 a=b.data.materials.new(name)
 a.use_nodes=True
 a.diffuse_color=(*c,1)
 p=next(n for n in a.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
 for k,v in [('Base Color',(*c,1)),('Roughness',r),('Metallic',m),('Emission Color',(*c,1)),('Emission Strength',e)]:p.inputs[k].default_value=v
 return a
black=mat('Carbon',(.009,.011,.018),.28)
steel=mat('Titanium',(.15,.17,.22),.7,.32)
roof=mat('Canopy',(.22,.24,.31),.35)
deck=mat('Graphite',(.048,.041,.05),.42,.38)
slate=mat('Asphalt',(.033,.037,.053))
fire=mat('Vermilion',(1,.023,.004),e=7)
ice=mat('Flash',(.58,.78,1),e=8)
lamp=mat('Tungsten',(1,.48,.19),e=9)
gold=mat('Polished gold',(.94,.405,.027),.86,.2,.11)
brass=mat('Antique gold',(.44,.15,.016),.8,.29)
void=mat('Obsidian',(.014,.007,.009),.65,.18)
verts=[]; faces=[]; colors=[]
def add(v,f,c):
 n=len(verts);verts.extend(v);faces.extend([tuple(n+i for i in t) for t in f]);colors.extend([c]*len(f))
def finish(name,smooth=False):
 mesh=b.data.meshes.new(name)
 mesh.from_pydata(verts,[],faces)
 palette=list(dict.fromkeys(colors))
 for c in palette:mesh.materials.append(c)
 mesh.polygons.foreach_set('material_index',np.array([palette.index(c) for c in colors],dtype='i'))
 if smooth:mesh.polygons.foreach_set('use_smooth',np.ones(len(faces),dtype=bool))
 mesh.update()
 verts.clear();faces.clear();colors.clear()
 return obj(name,mesh)
def loft(rings,c,n=16):
 v=[(x+rx*cos(t*tau/n),y+ry*sin(t*tau/n),z) for x,y,z,rx,ry in rings for t in range(n)]
 f=[tuple(reversed(range(n))),tuple(range(len(v)-n,len(v)))]
 for j in range(len(rings)-1):
  for i in range(n):
   a=j*n+i;d=j*n+(i+1)%n;f.append((a,d,d+n,a+n))
 add(v,f,c)
def box(x,y,z,w,d,h,c,angle=0):
 add([(x+i*w/2*cos(angle)-j*d/2*sin(angle),y+i*w/2*sin(angle)+j*d/2*cos(angle),z+k*h/2) for k in (-1,1) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]],[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)],c)
def rod(a,d,r,c,n=6,end=None):
 a=V(a);d=V(d);axis=(d-a).normalized();u=axis.orthogonal().normalized();v=axis.cross(u)
 add([p+rad*(u*cos(i*tau/n)+v*sin(i*tau/n)) for p,rad in [(a,r),(d,end or r)] for i in range(n)],[tuple(reversed(range(n))),tuple(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)],c)
def oval(x,y,z,w,d,h,c,n=16):
 loft([(x,y,z+h*sin(i*pi/8),w*cos(i*pi/8),d*cos(i*pi/8)) for i in range(-4,5)],c,n)
def disc(z,r,h,c,n=64):
 loft([(0,0,k,r,r) for k in (z,z+h)],c,n)
group('01  Saint-Denis  /  envelope')
raw=source.read_bytes()
size=struct.unpack_from('<I',raw,12)[0]
doc=json.loads(raw[20:20+size])
def read(i):
 a=doc['accessors'][i];v=doc['bufferViews'][a['bufferView']]
 return np.frombuffer(raw,{5126:'<f4',5123:'<u2',5125:'<u4'}[a['componentType']],count=a['count']*(3 if a['type']=='VEC3' else 1),offset=28+size+v.get('byteOffset',0)+a.get('byteOffset',0))
for node in doc['nodes']:
 i=node['mesh']
 if i in (0,7,19,29,52,53):continue
 M=np.array(node['matrix']).reshape(4,4)
 for p in doc['meshes'][i]['primitives']:
  xyz=read(p['attributes']['POSITION']).reshape(-1,3)@M[:3,:3]+M[3,:3]
  xyz=xyz[:,[0,2,1]]*[1,-1,1]+[33.36,-11.23,-4.58]
  f=read(p['indices']) if 'indices' in p else np.arange(len(xyz))
  f=f.reshape(-1,3)
  centers=xyz[f].mean(axis=1)
  f=f[(centers[:,2]>43)|((centers[:,0]/116)**2+(centers[:,1]/140)**2>1)]
  if not len(f):continue
  add(xyz.tolist(),f.tolist(),roof if i in (26,27,30) else steel if i in (5,21,22,32,33,34) else black)
finish('Stade de France')
loft([(0,0,z,90,111) for z in (-.35,0)],slate,128)
finish('Field cover')
rng=random.Random(44)
R=rng.uniform
group('02  Tribunes')
seats=[]
for tier,(a,d,z,rows,slope) in enumerate([(62,85,.5,25,.39),(80,104,13,16,.51),(91,115,23,26,.67)]):
 for row in range(rows):
  A=a+row*.79;D=d+row*.79;Z=z+row*slope
  N=192
  for i in range(N):
   t=i*tau/N;u=(i+1)*tau/N
   add([((A+k)*cos(q),(D+k)*sin(q),h) for k,h in [(-.4,Z-slope),(-.4,Z),(.41,Z)] for q in (t,u)],[(0,2,3,1),(2,4,5,3)],deck)
   if row==0:
    for h,c,w in [(Z-.6,fire,.055),(Z-.95,steel,.26),(Z+.69,steel,.039)]:
     rod(((A-.5)*cos(t),(D-.5)*sin(t),h),((A-.5)*cos(u),(D-.5)*sin(u),h),w,c,4)
  for i in range(720):
   if i%20<2 or R(0,1)<.09:continue
   t=(i+R(-.26,.26))*tau/720;x=A*cos(t);y=D*sin(t)
   if y>61 and abs(x)<36:continue
   seats.append((x,y,Z))
   if R(0,1)<.071:box(x,y,Z+R(1.38,2.1),.115,.115,.104,rng.choice([ice,ice,lamp]))
 finish('Balcony %d'%(tier+1))
for i in range(160):
 t=i*tau/160
 def pt(a,z):return (a*cos(t),(a+23)*sin(t),z)
 rod(pt(92,45.9),pt(147,45.9),.12,steel)
 rod(pt(92,45.7),pt(92,43.7),.09,steel)
 for h in (43.7,45.7):rod(pt(92,h),(92*cos(t+tau/160),115*sin(t+tau/160),h),.11,steel)
 for j in range(3):box(*pt(92,44.1+j*.42),.24,2.7,.19,ice if i%8<3 else steel,t)
finish('Roof lighting ring')

group('03  Show deck')
box(0,55,1.48,69,16,2.96,black)
for y,l in [(28,39),(-23,29)]:
 box(0,y,1.33,5.4,l,2.66,black)
 for i in range(l):box(0,y-l/2+i+.5,2.732,5.38,.976,.16,deck)
 for s in (-1,1):
  box(s*2.7,y,2.77,.077,l,.064,fire)
  for j in range(0,l,2):
   box(s*2.85,y-l/2+j,2.81,.34,.68,.26,black)
   box(s*2.85,y-l/2+j,2.96,.21,.53,.04,ice)
for z,r,h,c in [(0,10,2.68,black),(2.68,10.18,.14,deck),(2.59,10.01,.05,fire),(2.82,2,.25,brass),(3.07,1.9,.05,lamp),(3.12,1.8,.26,void)]:disc(z,r,h,c,12)
for i in range(72):
 t=(i+.5)*tau/72
 if abs(cos(t))>.31:box(9.73*cos(t),9.73*sin(t),2.86,.13,.51,.08,ice,t)
for i in range(14):
 y=-37.7-i*.38;h=2.82-i*.2;w=5.5+i*.32
 box(0,y,h/2,w,.39,h,deck)
 box(0,y-.2,h-.045,w,.025,.048,fire)
 for s in (-1,1):box(s*w/2,y,h,.22,.35,.11,lamp)
for s in (-1,1):
 for j in range(23):
  y=-44+j*4
  x=7 if abs(y)>16 else 15
  box(x*s,y,.46,.12,3.98,.92,black)
  rod((x*s,y-2,1.02),(x*s,y+2,1.02),.055,steel)
  for k in (-1.9,0,1.9):box(x*s,y+k,.52,.16,.13,1.04,steel)
  if y in (-16,12):box(11*s,y+2,.5,8,.13,1,black)
finish('Runway • thrust • barricades')
group('04  Cinema')
box(0,61,21.5,65,1,36.9,black)
for s in (-1,1):
 for k in range(5):
  x=s*(33+k*1.95);h=36-k*4
  box(x,59,3+h/2,1.72,2,h,black)
  box(x,57.96,3+h/2,.095,.07,h,fire)
  for j in range(4):box(x,57.9,4+j*.65,1.33,.16,.22,lamp)
 for x,y in [(s*29,48),(s*48,-17)]:
  for a in (-1,1):
   for d in (-1,1):rod((x+a,y+d,0),(x+a,y+d,32),.123,steel)
   for i in range(16):
    l=(-1)**i
    rod((x+l,y+a,2*i),(x-l,y+a,2*i+2),.068,steel)
    rod((x+a,y+l,2*i),(x+a,y-l,2*i+2),.068,steel)
  box(x,y,32,3.8,3.8,.55,black)
  for j in range(12):
   box(x,y-1.6,31-j*.73,2.2,1.19,.67,black)
   box(x,y-2.21,31-j*.73,1.9,.05,.49,deck)
  for a in (-1,0,1):box(x+a,y-1.9,32,.65,.25,.32,ice)
for i in range(-15,16):
 box(i*2,47,3.3,1,.85,.66,black)
 rod((i*2,47,3.56),(i*2,46.6,3.97),.265,steel,12)
 rod((i*2,46.6,3.97),(i*2,46.57,4),.217,lamp,12)
finish('PA • towers • footlights')
wall=mat('LED • replace with video',(0,0,0),e=1.5)
add([(-32,60.46,3.5),(32,60.46,3.5),(32,60.46,39.5),(-32,60.46,39.5)],[(0,1,2,3)],wall)
screen=finish('VideoScreen')
uv=screen.data.uv_layers.new()
for l,p in zip(uv.data,[(0,0),(1,0),(1,1),(0,1)]):l.uv=p
W,H=1536,864
Y,X=np.mgrid[-.5625:.5625:H*1j,-1:1:W*1j]
Y-=.02
rad=np.hypot(X,Y)
g=np.random.default_rng(42)
def clouds(x,y):
 out=0
 for n in (3,6,12,24,48,96,192,384):
  a=g.normal(size=(n*4+10,n*4+10))
  u=(x+2)*n;v=(y+2)*n;i=u.astype(int);j=v.astype(int)
  u-=i;v-=j
  out=out+((1-u)*((1-v)*a[i,j]+v*a[i,j+1])+u*((1-v)*a[i+1,j]+v*a[i+1,j+1]))*(3/n)**.56
 return out
noise=clouds(X,Y)
dist=rad-.364
a=np.exp(-np.abs(dist)*5+noise*.69)*np.where(dist<0,.027,1)
a+=np.exp(-np.abs(dist)*185)*3+np.maximum(0,g.normal(size=X.shape)-3.4)*4
rgb=np.stack([a,a**1.8*.105,a*.026,np.ones_like(a)],-1)
rgb[:,:,:3]*=(.78+.22*np.cos(Y*935))[:,:,None]
img=b.data.images.new('Eclipse',W,H)
img.colorspace_settings.name='Non-Color'
img.pixels.foreach_set(np.clip(rgb,0,1).astype('f').ravel())
img.pack()
tree=wall.node_tree;tex=tree.nodes.new('ShaderNodeTexImage');tex.image=img
tree.links.new(tex.outputs[0],next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED').inputs['Emission Color'])
group('05  Gilded sentinel')
gold=mat('Aurum',(.98,.56,.105),.97,.145,.028)
edge=mat('Champagne',(.99,.74,.29),.94,.17)
blue=mat('Ion blue',(.065,.56,1),e=18)
def curve(P,steps=4):
 p=np.array([P[0],*P,P[-1]],float)
 return [tuple(b+.5*t*(c-a+t*(2*a-5*b+4*c-d+t*(3*(b-c)+d-a)))) for a,b,c,d in zip(p,p[1:],p[2:],p[3:]) for t in np.arange(steps)/steps]+[P[-1]]
def shell(P,c=gold,n=36):
 loft(curve(P),c,n)
def line(P,r=.025,c=edge):
 pts=curve(P)
 for a,d in zip(pts,pts[1:]):rod(a,d,r,c,8)
# Pelvis, waist and cuirass
shell([(0,0,9.64,.36,.38),(0,0,10,1.04,.71),(0,.03,10.48,1.2,.77),(0,.04,10.94,1.03,.66),(0,.09,11.56,.74,.52),(0,.13,12.12,.84,.59),(0,.16,12.82,1.09,.69),(0,.2,13.43,1.21,.71),(0,.24,13.96,1.33,.6),(0,.24,14.18,1.19,.47),(0,.19,14.47,.52,.39),(0,.12,14.89,.36,.35)],gold,56)
for s in (-1,1):
 shell([(s*.55,-.21,12.84,.12,.17),(s*.57,-.39,13.02,.46,.39),(s*.59,-.41,13.34,.59,.56),(s*.6,-.33,13.59,.55,.49),(s*.62,-.23,13.97,.52,.25),(s*.57,-.16,14.19,.3,.14)])
 line([(s*.09,-.58,13.14),(s*.43,-.75,12.97),(s*.85,-.639,13.05),(s*1.1,-.38,13.34)],.036,brass)
 line([(0,-.415,13.98),(s*.59,-.42,14.16),(s*1.03,-.31,14.21),(s*1.45,-.27,14.12)],.045)
 for j in range(4):
  z=11.69+.247*j;w=.744+.065*j
  line([(s*w,.26,z+.14),(s*w,.03,z),(s*w*.84,-.25,z-.15),(s*.42,-.45,z-.26)],.044,brass)
 for j in range(2):
  line([(0,-.744,10.32+j*.18),(s*.43,-.71,10.41+j*.18),(s*.92,-.442,10.65+j*.18),(s*1.09,.06,10.76+j*.18)],.039,edge)
 line([(s*.1,-.49,12.77),(s*.41,-.49,12.5),(s*.47,-.39,11.83),(s*.34,-.42,11.23),(s*.53,-.57,10.65)],.029,brass)
oval(0,-.586,10.94,.19,.085,.23,brass,24)
oval(0,-.657,10.94,.11,.047,.145,gold)
for j in range(5):loft([(0,.13,z,.44-j*.011,.415-j*.01) for z in (14.41+j*.114,14.5+j*.114)],edge,40)
finish('Helios - cuirass',True)
# Raised chin, wraparound visor, temple disks
shell([(0,-.41,14.87,.21,.23),(0,-.28,15.01,.36,.45),(0,-.026,15.32,.561,.684),(0,.01,15.8,.67,.761),(0,.047,16.25,.653,.721),(0,.062,16.62,.49,.549),(0,.06,16.82,.225,.241),(0,.06,16.86,.015,.015)],gold,48)
def lens(z0,z1,width,c,r):
 pts=[]
 for j in range(3):
  for i in range(49):
   t=width*(i/24-1)
   pts.append((.69*r*sin(t),.012-.801*r*cos(t),z0+(z1-z0)*j/2+.065*cos(t)))
 add(pts,[(i,i+1,i+50,i+49) for i in range(98) if i%49!=48],c)
lens(15.56,16.03,1.51,void,1)
lens(15.68,15.83,1.22,blue,1.017)
lens(16.02,16.083,1.55,edge,1.015)
for s in [-1,1]:
 for x,r,c in [(.57,.326,brass),(.7,.282,gold),(.759,.167,void),(.784,.127,edge)]:
  rod((s*x,.01,15.69),(s*(x+.1),.01,15.69),r,c,36)
 rod((s*.86,.01,15.69),(s*1.27,.01,15.69),.056,edge,14,.01)
 line([(s*.64,-.2,15.54),(s*.48,-.491,15.32),(s*.28,-.608,15.01),(s*.08,-.612,14.92)],.036)
 line([(s*.46,-.534,16.1),(s*.4,-.54,16.46),(s*.18,-.21,16.788),(s*.1,.26,16.808)],.018,brass)
oval(0,-.71,15.45,.089,.092,.166,gold)
line([(-.22,-.689,15.2),(0,-.747,15.185),(.22,-.689,15.2)],.021,void)
head=finish('Helios - ion mask',True)
head.rotation_euler.z=.22
# Articulated limbs
for s in [-1,1]:
 ky=-1.24 if s==1 else -.07
 kx=.77 if s==1 else -.43
 ax=.23 if s==1 else -.39
 ay=.28 if s==1 else 0
 lift=.86 if s==1 else 0
 az=4.02+lift
 kz=6.9+lift*.51
 shell([(ax,ay-.33,3.38+lift,.21,.46),(ax,ay-.31,3.51+lift,.274,.54),(ax,ay-.15,3.72+lift,.252,.414),(ax,ay,az,.205,.226)],gold)
 oval(ax,ay,az,.241,.266,.227,brass)
 shell([(ax,ay,az,.186,.193),(ax,ay,az+.22,.218,.221),(.6*kx+.4*ax,ky*.5+.5*ay+.11,(kz+az)/2,.354,.403),(.86*kx+.14*ax,ky*.76+.24*ay+.074,kz-.685,.423,.437),(kx,ky,kz-.15,.308,.32)])
 oval(kx,ky,kz,.347,.366,.377,brass,28)
 oval(kx,ky-.226,kz,.282,.197,.355,edge,24)
 shell([(kx,ky,kz+.065,.281,.266),(kx,ky,kz+.36,.367,.389),(kx*.6+s*.24,ky*.68,kz+1.05,.506,.568),(s*.65,ky*.29,9.41,.63,.694),(s*.63,.01,10.21,.587,.695),(s*.58,0,10.61,.457,.581)])
 line([(kx+s*.3,ky,kz+.3),(kx*.6+s*.72,ky*.68-.12,kz+1.05),(s*1.193,ky*.29-.32,9.41),(s*1.15,-.3,10.23)],.029,edge)
 line([(ax,ay-.196,az+.1),(.6*kx+.4*ax,ky*.5+.5*ay-.286,(kz+az)/2),(kx,ky-.31,kz-.18)],.027,edge)
 # Tapered pauldrons, forearms and individual digits
 ex=s*1.93;wx=s*2.35;wy=-.42 if s==1 else .27
 shell([(ex,.25,11.56,.229,.23),(s*1.79,.215,12.22,.303,.357),(s*1.58,.22,13.28,.378,.42),(s*1.38,.22,13.9,.412,.459),(s*1.37,.23,14.14,.229,.31)])
 shell([(s*1.48,.21,13.55,.37,.391),(s*1.43,.22,13.95,.49,.506),(s*1.37,.21,14.13,.492,.485),(s*1.22,.21,14.23,.287,.303)],edge)
 oval(ex,.25,11.56,.258,.278,.269,brass,24)
 shell([(wx,wy,9.45,.16,.17),(s*2.29,wy*.86+.035,9.82,.184,.207),(s*2.09,wy*.31+.17,10.89,.313,.348),(s*2,.24,11.31,.27,.273),(ex,.25,11.54,.18,.21)])
 rod((wx,wy,9.38),(wx,wy,9.52),.202,edge,28)
 shell([(s*2.46,wy-.09,8.85,.133,.237),(s*2.41,wy-.056,9.16,.159,.265),(wx,wy,9.41,.121,.149)])
 for i in range(4):
  y=wy-.269+.122*i
  a=(s*2.46,y,8.89);d=(s*2.51,y-.025,8.59+abs(i-1)*.039)
  rod(a,d,.064,gold,12,.052)
  rod(d,(s*2.46,y-.05,d[2]-.235+.032*abs(i-1)),.055,edge,12,.033)
 rod((s*2.37,wy-.184,9.18),(s*2.24,wy-.426,8.825),.089,gold,12,.047)
 finish('Helios - '+('stride' if s==1 else 'support'),True)
group('06  Audience')
batches={}
def fan(i):
 c=mat('Jersey %02d'%i,rng.choice([(.022,.016,.03),(.056,.05,.058),(.12,.13,.18),(.39,.34,.3),(.22,.012,.016),(.012,.012,.017),(.03,.055,.092)]))
 skin=mat('Skin %02d'%i,rng.choice([(.32,.15,.085),(.55,.29,.17),(.17,.064,.03),(.72,.4,.29)]))
 hair=rng.choice([void,black,brass if i%7==0 else black])
 n=7 if i<16 else 5
 loft([(0,0,z,w,d) for z,w,d in [(.73,.18,.135),(1.05,.164,.125),(1.36,.222,.139),(1.44,.196,.1),(1.49,.082,.084)]],c,n)
 loft([(0,0,z,w,d) for z,w,d in [(1.44,.069,.069),(1.52,.07,.07),(1.56,.092,.11),(1.69,.105,.122),(1.76,.085,.09)]],skin,n)
 loft([(0,-.021,z,w,d) for z,w,d in [(1.64,.114,.106),(1.74,.116,.127),(1.8,.07,.08)]],hair,n)
 if i%4==0:rod((0,-.095,1.67),(0,-.155,1.28),.103,hair,6,.157)
 for s in (-1,1):
  if i<16:
   rod((.094*s,0,.8),(.134*s,s*.042,.06),.099,black,6,.065)
   box(.134*s,.05+s*.042,.057,.14,.25,.107,deck)
  up=(i%3==0 or (s==1 and i%3==1))
  elbow=(.31*s,.13,1.61 if up else 1.09)
  wrist=(s*(.22+.055*(i%4)),.26,1.97 if up else (.86 if i%2 else 1.35))
  rod((.176*s,0,1.365),elbow,.089,c,5,.059)
  rod(elbow,wrist,.059,skin,5,.04)
  rod(wrist,V(wrist)+V((0,.026,.13 if up else -.09)),.049,skin,5)
  if up and s==1 and i%2:
   box(.01+wrist[0],.26,2.1,.093,.027,.175,black)
   box(.01+wrist[0],.245,2.1,.077,.007,.159,ice)
 if i>=16:rod((0,0,.78),(0,0,0),.18,black,5,.133)
 return finish('Fans_%02d'%i)
for i in range(22):batches[fan(i)]=[]
models=list(batches)
def place(x,y,z,upper):
 i=rng.randrange(16,22) if upper else rng.randrange(16)
 angle=atan2(x,-y+R(3,36))+R(-.29,.29)
 batches[models[i]].append((x,y,z,angle,R(.87,1.083)))
for x,y,z in seats:place(x,y,z,True)
for j in range(165):
 y=-76+j*.73
 for k in range(164):
  x=(k-82)*.683+R(-.135,.135);yy=y+R(-.14,.14)
  if (x/59)**2+(yy/81)**2>1 or (yy>-46.5 and abs(x)<(15.6 if abs(yy)<14.45 else 7.55)):continue
  if abs(yy+49)<1 or abs(abs(x)-33)<.92 or abs(yy-19)<1 or (abs(abs(x)-48)<2 and abs(yy+17)<2.7):continue
  if R(0,1)>.058:place(x,yy,0,False)
print('Audience',sum(map(len,batches.values())),flush=True)
group('Sunset')
def sunset():
 # Project turbulent cloud layers onto the hemisphere. Independent seed keeps audience IDs intact.
 w,h=2048,1024
 u,v=np.meshgrid(np.linspace(-pi,pi,w,dtype='f'),np.linspace(-pi/2,pi/2,h,dtype='f'))
 x=np.sin(u)*np.cos(v);y=np.cos(u)*np.cos(v);z=np.sin(v)
 gen=np.random.default_rng(907)
 def noise(x,y):
  a=gen.standard_normal((256,256),dtype='f')
  i=np.floor(x).astype('i');j=np.floor(y).astype('i')
  x=x-i;x=x*x*(3-2*x);y=y-j;y=y*y*(3-2*y)
  return ((1-x)*((1-y)*a[i%256,j%256]+y*a[i%256,(j+1)%256])+x*((1-y)*a[(i+1)%256,j%256]+y*a[(i+1)%256,(j+1)%256])).astype('f')
 a=x/(.2+np.maximum(0,z));d=y/(.2+np.maximum(0,z))
 warp=noise(a*.92,d*1.1)
 cloud=sum(noise((a+.15*warp)*2**i,(d*1.9+.3*warp)*2**i)*.59**i for i in range(8))
 def sat(x):return np.clip(x,0,1)
 def mix(a,b,x):return a+(b-a)*sat(x)[...,None]
 sun=np.arccos(np.clip(-.46*x+.85*y+.256*z,-1,1))
 rgb=mix(np.array([1.,.345,.092]),np.array([.37,.122,.215]),(z-.13)*2.5)
 rgb=mix(rgb,np.array([.025,.049,.153]),(z-.38)*1.68)
 light=np.exp(-sun*3)
 rgb+=light[...,None]*[1.1,.78,.34]
 under=mix(np.array([.235,.071,.11]),np.array([.024,.019,.082]),(z-.12)*2+cloud*.3)
 under+=((.09+light)*np.exp(-abs(cloud-.14)*1.8))[...,None]*[1.8,.47,.12]
 rgb=mix(rgb,under,(cloud+.24)*1.47*sat(z*14))
 rgb+=np.exp(-sun*11)[...,None]*[1.7,.84,.42]
 rgb=mix(rgb,np.array([.082,.031,.053]),-z*5)
 # Store in sRGB for the glTF emissive channel.
 img=b.data.images.new('Afterglow',w,h)
 img.pixels.foreach_set(np.concatenate([sat(rgb),np.ones((h,w,1))],axis=2).astype('f').ravel())
 img.pack()
 dusk=mat('Afterglow',(0,0,0),e=1.65)
 nodes=dusk.node_tree.nodes
 tex=nodes.new('ShaderNodeTexImage');tex.image=img
 dusk.node_tree.links.new(tex.outputs[0],next(n for n in nodes if n.type=='BSDF_PRINCIPLED').inputs['Emission Color'])
 U,D=128,64
 coords=[(i/U,j/D) for j in range(D+1) for i in range(U+1)]
 add([(390*sin(t)*cos(q),390*cos(t)*cos(q),390*sin(q)) for a,d in coords for t,q in [((a-.5)*tau,(d-.5)*pi)]],[(k,k+1,k+U+2,k+U+1) for j in range(D) for k in range(j*(U+1),j*(U+1)+U)],dusk)
 o=finish('SunsetSky',True)
 uv=o.data.uv_layers.new()
 for l in o.data.loops:uv.data[l.index].uv=coords[l.vertex_index]
 o.visible_shadow=False;o.visible_diffuse=False
sunset()
group('07  Lighting and views')
sc.world=b.data.worlds.new('Nightfall')
sc.world.use_nodes=True
tree=sc.world.node_tree
env=tree.nodes.new('ShaderNodeTexEnvironment')
env.image=b.data.images.load(str(Path(b.utils.resource_path('LOCAL'))/'datafiles/studiolights/world/studio.exr'))
env.image.pack()
bg=next(n for n in tree.nodes if n.type=='BACKGROUND')
tree.links.new(env.outputs[0],bg.inputs[0]);bg.inputs[1].default_value=.32
mix=tree.nodes.new('ShaderNodeMixShader')
tree.links.new(tree.nodes.new('ShaderNodeLightPath').outputs[0],mix.inputs[0])
tree.links.new(bg.outputs[0],mix.inputs[1])
sky=tree.nodes.new('ShaderNodeBackground');sky.inputs[0].default_value=(.018,.024,.062,1)
tree.links.new(sky.outputs[0],mix.inputs[2])
tree.links.new(mix.outputs[0],next(n for n in tree.nodes if n.type=='OUTPUT_WORLD').inputs[0])
def aim(o,pos,target):
 o.location=pos;o.rotation_euler=(V(target)-V(pos)).to_track_quat('-Z','Y').to_euler()
 return o
def light(pos,target,power,color,size):
 data=b.data.lights.new('Wash','AREA');data.energy=power;data.color=color;data.size=size
 aim(obj('Wash',data),pos,target)
for s in (-1,1):
 light((s*24,42,18),(s*20,0,0),24000,(1,.045,.009),18)
 light((s*45,-18,32),(s*25,-15,0),29000,(.41,.57,1),12)
 light((s*8,-7,17),(0,0,12),1450,(1,.79,.43),5)
 light((s*3,-36,5),(s*9,-34,0),2300,(1,.021,.005),5)
light((0,9,21),(0,0,10),4500,(1,.5,.18),7)
def camera(name,pos,target,lens):
 cam=b.data.cameras.new(name);cam.lens=lens;cam.clip_end=600
 return aim(obj(name,cam),pos,target)
sc.camera=camera('Centerline',(0,-76,22),(0,0,7),28)
side=camera('Grandstand',(52,-70,33),(0,0,7),26)
portrait=camera('Golden hour',(5.6,-14,5.25),(0,0,10.48),34)
sc.render.engine='CYCLES';sc.cycles.samples=6;sc.cycles.max_bounces=3;sc.cycles.use_denoising=True
sc.render.resolution_x=1440;sc.render.resolution_y=900;sc.render.resolution_percentage=100
sc.view_settings.exposure=-.52
sc.render.filepath=str(root/'center.png')
sc.compositing_node_group=b.data.node_groups.new('Halation','CompositorNodeTree')
tree=sc.compositing_node_group
tree.interface.new_socket(name='Image',in_out='OUTPUT',socket_type='NodeSocketColor')
glow=tree.nodes.new('CompositorNodeGlare');glow.inputs['Type'].default_value='Fog Glow'
tree.links.new(tree.nodes.new('CompositorNodeRLayers').outputs[0],glow.inputs[0])
tree.links.new(glow.outputs[0],tree.nodes.new('NodeGroupOutput').inputs[0])
path=root/'stade.glb'
# Use simplified variants for web, preserving the same positions and batch IDs.
originals=[]
for i,model in enumerate(models):
 originals.append(model.data)
 jersey,skin,hair=list(model.data.materials)[:3]
 def limb(a,d,r,c):
  rod(a,d,r,c,3)
  del faces[-5:-3],colors[-5:-3]
 loft([(0,0,.72,.198,.136),(0,0,1.43,.245,.15)],jersey,4)
 loft([(0,0,1.43,.079,.087),(0,0,1.69,.13,.14)],skin,4)
 loft([(0,0,1.68,.132,.142),(0,0,1.8,.074,.081)],hair,4)
 for side_sign in [-1,1]:
  s=side_sign
  limb((.095*s,0,.78),(.13*s,.03*s,0),.11,black)
  raised=i%3==0 or (s==1 and i%3==1)
  elbow=(.31*s,.13,1.61 if raised else 1.09)
  wrist=(s*(.22+.055*(i%4)),.26,2.09 if raised else (.86 if i%2 else 1.35))
  limb((.176*s,0,1.37),elbow,.1,jersey)
  limb(elbow,wrist,.067,skin)
  if raised and s==1 and i%2:box(wrist[0],.26,2.1,.09,.025,.164,ice)
 proxy=finish('Proxy')
 model.data=proxy.data
 b.data.objects.remove(proxy,do_unlink=True)
b.ops.export_scene.gltf(filepath=str(path),export_cameras=True,export_yup=True,export_animations=False)
for model,orig in zip(models,originals):model.data=orig
raw=path.read_bytes()
size=struct.unpack_from('<I',raw,12)[0]
doc=json.loads(raw[20:20+size]);buf=bytearray(raw[28+size:])
def accessor(arr):
 while len(buf)%4:buf.append(0)
 data=np.array(arr,dtype='<f4')
 doc['bufferViews'].append(dict(buffer=0,byteOffset=len(buf),byteLength=data.nbytes))
 buf.extend(data.tobytes())
 doc['accessors'].append(dict(bufferView=len(doc['bufferViews'])-1,componentType=5126,count=len(data),type='VEC%d'%data.shape[1],min=data.min(0).tolist(),max=data.max(0).tolist()))
 return len(doc['accessors'])-1
ext='EXT_mesh_gpu_instancing'
for k in ['extensionsUsed','extensionsRequired']:doc.setdefault(k,[]).append(ext)
group('08  Crowd placements')
for model,points in batches.items():
 node=next(n for n in doc['nodes'] if n['name']==model.name)
 node['extensions']={ext:{'attributes':dict(TRANSLATION=accessor([(x,z,-y) for x,y,z,a,s in points]),ROTATION=accessor([(0,sin(a/2),0,cos(a/2)) for x,y,z,a,s in points]),SCALE=accessor([(s,s,s) for x,y,z,a,s in points]))}}
 node['extras']={'section':'floor' if model in models[:16] else 'stands','batch':model.name}
 mesh=b.data.meshes.new('Locations')
 mesh.from_pydata([p[:3] for p in points],[],[])
 for j,key in [(3,'yaw'),(4,'height')]:
  attr=mesh.attributes.new(key,'FLOAT','POINT')
  attr.data.foreach_set('value',np.array([p[j] for p in points],dtype='f'))
 o=obj('Section '+model.name,mesh)
 tree=b.data.node_groups.new(model.name,'GeometryNodeTree')
 for io in ['INPUT','OUTPUT']:tree.interface.new_socket(name='Geometry',in_out=io,socket_type='NodeSocketGeometry')
 def new(kind,x,y):
  a=tree.nodes.new(kind);a.location=(x,y);return a
 link=tree.links.new
 inst=new('GeometryNodeInstanceOnPoints',150,0)
 link(new('NodeGroupInput',-400,200).outputs[0],inst.inputs['Points'])
 info=new('GeometryNodeObjectInfo',-400,0);info.inputs[0].default_value=model
 link(info.outputs['Geometry'],inst.inputs['Instance'])
 for key in ['yaw','height']:
  attr=new('GeometryNodeInputNamedAttribute',-400,-240 if key=='yaw' else -450)
  attr.data_type='FLOAT';attr.inputs['Name'].default_value=key
  if key=='yaw':
   vec=new('ShaderNodeCombineXYZ',-100,-230);link(attr.outputs[0],vec.inputs[2]);link(vec.outputs[0],inst.inputs['Rotation'])
  else:link(attr.outputs[0],inst.inputs['Scale'])
 link(inst.outputs[0],new('NodeGroupOutput',400,0).inputs[0])
 o.modifiers.new('Audience','NODES').node_group=tree
 model.hide_render=True;model.hide_set(True)
doc['buffers'][0]['byteLength']=len(buf)
js=json.dumps(doc,separators=(',',':')).encode()
js+=b' '*(-len(js)%4)
path.write_bytes(struct.pack('<4sIII4s',b'glTF',2,28+len(js)+len(buf),len(js),b'JSON')+js+struct.pack('<I4s',len(buf),b'BIN\0')+buf)
for area in b.context.screen.areas:
 if area.type=='VIEW_3D':
  space=area.spaces.active;space.region_3d.view_perspective='CAMERA';space.clip_end=700
  space.shading.color_type='MATERIAL';space.overlay.show_overlays=False
b.context.preferences.filepaths.save_version=0
b.ops.wm.save_as_mainfile(filepath=str(root/'Saint-Denis.blend'),compress=True)
main=sc.camera
sc.camera=portrait;sc.render.filepath=str(root/'statue.png')
sc.render.resolution_x=880;sc.render.resolution_y=1180
b.ops.render.render(write_still=True)
sc.camera=main;sc.render.filepath=str(root/'center.png')
sc.render.resolution_x=1440;sc.render.resolution_y=900
b.ops.render.render(write_still=True)
sc.camera=side;sc.render.filepath=str(root/'side.png')
b.ops.render.render(write_still=True)


