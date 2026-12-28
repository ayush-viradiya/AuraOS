// A procedural light field. Geometry is drawn once per frame in a fixed coordinate space.
const core=document.querySelector('#core'), ctx=core.getContext('2d')
const {sin,cos,PI}=Math, tau=PI*2
const reduced=matchMedia('(prefers-reduced-motion: reduce)')
let pulseUntil=0,hue=0
function energize(ms=1600){pulseUntil=performance.now()+ms}
function changeColor(){
 hue=(hue+75)%360
 core.parentElement.style.filter='hue-rotate('+hue+'deg)'
 energize()
}
const dust=Array.from({length:1450},()=>[Math.random()*tau,110+Math.random()**1.4*310,Math.random()*2.5,Math.random()])
function arc(r,a,b,color,w=1,dash=[]){
 ctx.beginPath();ctx.setLineDash(dash);ctx.strokeStyle=color;ctx.lineWidth=w
 ctx.arc(0,0,r,a,b);ctx.stroke();ctx.setLineDash([])
}
function glow(r,colors){
 const g=ctx.createRadialGradient(0,0,0,0,0,r)
 for(const [i,c] of colors)g.addColorStop(i,c)
 ctx.fillStyle=g;ctx.fillRect(-r,-r,r*2,r*2)
}
function draw(t,energy){
 ctx.setTransform(1,0,0,1,450,450)
 ctx.clearRect(-450,-450,900,900);ctx.globalCompositeOperation='lighter'
 glow(425,[[0,'#008fbd38'],[.26,'#00275b30'],[.48,'#004bd659'],[.59,'#009cb447'],[.72,'#0047a22c'],[1,'#003c9200']])
 for(const [angle,r,s,k] of dust){
   let a=angle+t*(k-.5)*.24,d=r+sin(t+angle)*10
   ctx.fillStyle=k>.7?'#58faff8a':'#4186ff75'
   ctx.fillRect(cos(a)*d,sin(a)*d,s,s)
 }
 arc(383,0,tau,'#4cdfff33',1,[2,9])
 arc(351,0,tau,'#42bdda55')
 arc(332,0,tau,'#0099df80',4,[1,6])
 for(let i=0;i<120;i++){
   let a=i*tau/120,x=cos(a),y=sin(a),r=i%5?359:370
   ctx.strokeStyle=i%5?'#3adfff63':'#78ebffbb';ctx.lineWidth=i%5?1:2
   ctx.beginPath();ctx.moveTo(352*x,352*y);ctx.lineTo(r*x,r*y);ctx.stroke()
 }
 for(let i=0;i<4;i++){
   let a=PI/2*i+t*.12,b=PI/2*i-t*.17
   arc(351,a,a+.33,'#45eaff',4);arc(318,b,b+1.16,'#00aaff99',2)
   arc(312,b,b+.26,'#60faffaa',6,[3,4]);arc(383,b,b+.008,'#a9ffff',7)
   arc(367,a+.76,a+1.36,'#2e89bb88',2)
 }
 ctx.save();ctx.scale(1+energy*.035,1+energy*.035)
 // Overlapping offset filaments form the blue and cyan ribbons.
 for(let j=0;j<114;j++){
   let u=j/113,ph=u*tau,rot=t*.48+ph*.7
   ctx.beginPath()
   for(let k=0;k<=260;k++){
     let a=k*tau/260
     let r=214+26*sin(3*a+rot)+21*cos(2*a-t*.67+ph)+15*sin(5*a+t+u*3)+8*cos(8*a-rot)+12*sin(a*4+ph-t*.7)
     r+=energy*14*sin(a*13+ph+t*4)
     let x=cos(a)*r,y=sin(a)*r
     if(k)ctx.lineTo(x,y);else ctx.moveTo(x,y)
   }
   ctx.closePath();ctx.lineWidth=j%9===0?2:1.1
   ctx.strokeStyle=j%9===0?'#5cffffad':j<53?'#044fff55':'#06eaff50'
   ctx.stroke()
 }
 for(let i=0;i<5300;i++){
   let a=i*2.39996+t*.16,f=sin(i*48.581)
   let r=215+36*sin(a*3-t+f)+20*sin(a*6+t*.34)+f*32+sin(i*91.41)*18
   ctx.fillStyle=i%3?'#219fff99':'#93ffffbb';let w=i%5===0?2.4:1.45
   ctx.fillRect(cos(a)*r,sin(a)*r,w,w)
 }
 ctx.restore()
 arc(146,0,tau,'#2ea2ff77',2,[1,4]);arc(122,0,tau,'#40dfff55')
 arc(127,t,t+1.1,'#92ffff9a',2);arc(127,t+PI,t+PI+1.1,'#92ffff9a',2)
 glow(172,[[0,'#00ccff38'],[.7,'#0039ff15'],[1,'#005cff00']])
}
let last=-1000
function frame(now){
 requestAnimationFrame(frame)
 if(document.hidden||now-last<(reduced.matches?1000:38)||document.querySelector('dialog').open)return
 last=now
 draw(reduced.matches?0:now/1000,!reduced.matches&&now<pulseUntil?.65+.35*sin(now*.018):0)
}
requestAnimationFrame(frame)

// Rotate and project the MediaPipe wireframe locally. No webcam data is used.
function drawFace(canvas){
 const g=canvas.getContext('2d')
 let request,lastTime=-100
 function render(time){
  if(!canvas.isConnected)return
  if(!reduced.matches)request=requestAnimationFrame(render)
  if(time-lastTime<40)return
  lastTime=time
  const yaw=sin(time*.0012)*.48,tilt=cos(time*.001)*.08
  const points=vertices.map(([x,y,z])=>{
   const ex=x*cos(yaw)+z*sin(yaw),ez=z*cos(yaw)-x*sin(yaw)
   return [215+ex*19,198-(y*cos(tilt)-ez*sin(tilt))*19,ez]
  })
  g.clearRect(0,0,430,420)
  for(let layer=0;layer<3;layer++){
   g.beginPath()
   for(const [i,j] of edges){
    const [x,y,z]=points[i]
    if((z>4?2:z>1?1:0)!==layer)continue
    g.moveTo(x,y);g.lineTo(points[j][0],points[j][1])
   }
   g.strokeStyle=['#279dea50','#37b9ff99','#85fbffce'][layer];g.stroke()
  }
  g.fillStyle='#dafaff'
  for(const [x,y,z] of points)if(z>2)g.fillRect(x-1.5,y-1.5,3,3)
 }
 render(0)
 return ()=>cancelAnimationFrame(request)
}
