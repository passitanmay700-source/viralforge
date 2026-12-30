// 2D cartoon puppets drawn from the model sheet. Units: sheet pixels (person = 775 tall). Origin = ground between the feet, up is negative y.
export const INK='#2c125c';
export const PAL={red:['#e4302f','#b3242c','#f47d6c'],burgundy:['#8f2338','#6b1729','#b8465a'],coral:['#ea5a50','#c23f3f','#f58b7c'],navy:['#30486f','#24365a','#4a6796'],dark:['#343a52','#262b40','#50587a'],jeans:['#3d5a85','#2c4469','#5c7cab'],yellow:['#f6c12f','#d1961a','#ffdd76'],green:['#3f9b57','#2c7541','#6cc283'],teal:['#2b8f8c','#1f6c6b','#5bb9b4'],purple:['#7d55b5','#5d3d8d','#a583d3'],orange:['#ee8a30','#c56a1b','#f8b06b'],grey:['#8d93a3','#6a7080','#b6bbc8'],white:['#fbf7ef','#ddd3e2','#ffffff'],black:['#2b2c38','#1b1c26','#494b5c'],pink:['#f08fb0','#cf6b8f','#f9bccf'],brown:['#8a5736','#65402a','#b07c55']};
// hair: none|short|bowl|bob|bun|long|spiky|curly   hat: cap|straw|beanie|crown|none   top: hoodie|jacket|cardigan|tee|plaid|suit|coat
export const CAST={
 hero:{top:'hoodie',topC:'red',pant:'navy',shoe:'sneaker'},
 boy:{top:'tee',topC:'red',pant:'navy',shoe:'black',hair:'spiky',hairC:['#f3c64a','#d39e28'],scale:.84},
 grandma:{top:'cardigan',topC:'burgundy',pant:'dark',shoe:'black',hair:'bun',hairC:['#9b98a3','#7c7985'],glasses:true,wrinkles:true,lash:true,scale:.95},
 postman:{top:'jacket',topC:'red',pant:'dark',shoe:'boot',hair:'short',hairC:['#7d4a28','#5b341b'],hat:'postcap',tache:true,goatee:true,strap:true},
 man:{top:'plaid',topC:'red',pant:'jeans',shoe:'boot',hair:'bowl',hairC:['#6b3f22','#4c2b16'],tache:true},
 woman:{top:'cardigan',topC:'coral',pant:'dark',skirt:true,shoe:'black',hair:'bob',hairC:['#8a4c28','#66361b'],clip:true,lash:true,scale:.95}};
const R=142,TAU=Math.PI*2,D=Math.PI/180;let c;export const setCtx=x=>{c=x};export const ctx=()=>c;
export const lerp=(a,b,t)=>a+(b-a)*t,clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x)),ease=t=>{t=clamp(t);return t*t*(3-2*t)};
export function cel(p,base,shade,dx=7,dy=-6,lw=8){c.fillStyle=shade;c.fill(p);c.save();c.clip(p);c.translate(dx,dy);c.fillStyle=base;c.fill(p);c.restore();if(lw){c.strokeStyle=INK;c.lineWidth=lw;c.lineJoin=c.lineCap='round';c.stroke(p);}}
export function line(p,w,col=INK){c.strokeStyle=col;c.lineWidth=w;c.lineCap=c.lineJoin='round';c.beginPath();c.moveTo(p[0],p[1]);if(p.length==6)c.quadraticCurveTo(p[2],p[3],p[4],p[5]);else for(let i=2;i<p.length;i+=2)c.lineTo(p[i],p[i+1]);c.stroke();}
export function at(x,y,r,f,s=1,sy=s){c.save();c.translate(x,y);c.rotate(r);c.scale(s,sy);f();c.restore();}
export const box=(x,y,w,h,r,col,colD,dx=8,dy=-7,lw=8)=>{const p=new Path2D();p.roundRect(x,y,w,h,r);cel(p,col,colD,dx,dy,lw);return p;};
export const oval=(x,y,a,b,col,colD,rot=0,lw=8)=>{const p=new Path2D();p.ellipse(x,y,a,b,rot,0,TAU);cel(p,col,colD,a*.09,-b*.1,lw);return p;};
export const poly=(pts,col,colD,dx=8,dy=-7,lw=8)=>{const p=new Path2D();pts.forEach((q,i)=>p[i?'lineTo':'moveTo'](q[0],q[1]));p.closePath();cel(p,col,colD,dx,dy,lw);return p;};
function tube(a,b,d,w0,w1,w2=w1){const m={x:2*b.x-(a.x+d.x)/2,y:2*b.y-(a.y+d.y)/2},q={x:lerp(b.x,m.x,.62),y:lerp(b.y,m.y,.62)},L=[],Q=[],n=18;let ang,ew,a0,sw;
 for(let i=0;i<=n;i++){const t=i/n,u=1-t,x=u*u*a.x+2*u*t*q.x+t*t*d.x,y=u*u*a.y+2*u*t*q.y+t*t*d.y;let tx=u*(q.x-a.x)+t*(d.x-q.x),ty=u*(q.y-a.y)+t*(d.y-q.y);const l=Math.hypot(tx,ty)||1;tx/=l;ty/=l;const w=(t<.5?lerp(w0,w1,t*2):lerp(w1,w2,t*2-1))/2;L.push([x-ty*w,y+tx*w]);Q.push([x+ty*w,y-tx*w]);if(i==n){ang=Math.atan2(ty,tx);ew=w;}if(!i){a0=Math.atan2(ty,tx);sw=w;}}
 const p=new Path2D();p.moveTo(...L[0]);L.forEach(v=>p.lineTo(...v));Q.reverse().forEach(v=>p.lineTo(...v));p.arc(a.x,a.y,sw,a0-Math.PI/2,a0+Math.PI/2,true);p.closePath();return{p,ang,ew};}
export function ik(a,b,l1,l2,dir){const dx=b.x-a.x,dy=b.y-a.y,d=clamp(Math.hypot(dx,dy),20,l1+l2-.5),A=Math.atan2(dy,dx),g=Math.acos(clamp((l1*l1+d*d-l2*l2)/(2*l1*d),-1,1));return{x:a.x+Math.cos(A+dir*g)*l1,y:a.y+Math.sin(A+dir*g)*l1};}

// ---------------------------------------------------------------- hands. rot = direction of the forearm; m mirrors thumb side
const W=['#ffffff','#e6d7ea'];
export function hand(kind,x,y,rot,m=1,s=.92){at(x,y,rot,()=>{const cap=(X,Y,l,w,r)=>at(X,Y,r,()=>box(0,-w/2,l,w,w/2,W[0],W[1],3,-4,6));
 if(kind=='open'){cap(4,-22,52,19,-.42);cap(14,-8,58,20,-.12);cap(14,8,56,20,.16);cap(6,22,48,18,.46);cap(-12,-20,48,20,-1.25);const p=new Path2D();p.ellipse(4,2,32,32,0,0,TAU);c.fillStyle=W[0];c.fill(p);c.strokeStyle=INK;c.lineWidth=6;c.beginPath();c.arc(4,2,32,1.0,5.0);c.stroke();}
 else if(kind=='point'){box(-30,-30,54,60,24,...W,4,-4,7);cap(8,-18,66,21,0);for(let i=0;i<3;i++)box(0,-8+i*14,30,17,8,...W,2,-3,6);box(-16,-42,40,19,9,...W,2,-3,6);}
 else if(kind=='peace'){cap(6,-14,66,20,-.25);cap(6,4,66,20,.18);box(-30,-28,54,58,24,...W,4,-4,7);box(0,6,28,17,8,...W,2,-3,6);box(-4,20,28,16,8,...W,2,-3,6);}
 else if(kind=='thumb'){box(-30,-28,54,58,24,...W,4,-4,7);cap(-6,-24,52,22,-1.5);for(let i=0;i<4;i++)box(0,-26+i*14,30,17,8,...W,2,-3,6);}
 else{box(-30,-31,54,62,24,...W,4,-4,7);for(let i=0;i<4;i++)box(-2,-34+i*16,34-Math.abs(i-1.4)*4,18,9,...W,2,-3,6);box(-22,-40,42,19,10,...W,2,-3,6);}
 },s,s*m);}
function arm(ch,sh,h,side,behind){const [col,colD]=PAL[ch.topC],dx=h.x-sh.x;let e1=ik(sh,h,104,104,1),e2=ik(sh,h,104,104,-1);const sc=e=>e.y+side*e.x*.75;const el=h.el||(sc(e1)>sc(e2)?e1:e2);
 const v=Math.atan2(h.y-el.y,h.x-el.x),wr={x:h.x-Math.cos(v)*32,y:h.y-Math.sin(v)*32},w=ch.top=='tee'?50:68;
 const go=(W,cl,ox=0,oy=0,end=wr,cut)=>{c.strokeStyle=cl;c.lineWidth=W;c.lineCap=cut?'butt':'round';c.lineJoin='round';c.beginPath();c.moveTo(sh.x+ox,sh.y+oy);c.quadraticCurveTo(lerp(sh.x,el.x,.5)+side*6+ox,lerp(sh.y,el.y,.5)+oy,el.x+ox,el.y+oy);if(end)c.lineTo(end.x+ox,end.y+oy);c.stroke();};
 if(ch.top=='tee'){go(w+4,INK);go(w-10,W[1]);go(w-20,W[0],3,-3);const m={x:lerp(sh.x,el.x,.72),y:lerp(sh.y,el.y,.72)};c.lineCap='round';for(const[W2,cl]of[[78,INK],[64,colD],[52,col]]){c.strokeStyle=cl;c.lineWidth=W2;c.beginPath();c.moveTo(sh.x,sh.y);c.lineTo(m.x,m.y);c.stroke();}}
 else{go(w+8,INK);go(w-8,colD);go(w-22,col,4,-5);
  if(ch.top=='plaid'){c.save();c.globalAlpha=.55;go(5,colD,-12,0);go(5,colD,12,0);c.restore();}
  at(wr.x,wr.y,v,()=>{const e=w*.4;box(-14,-e-4,26,2*e+8,8,col,colD,3,-4,7);if(ch.top=='jacket'){c.fillStyle='#f3bd32';c.fillRect(-27,-e+3,8,2*e-6);}else if(ch.top=='hoodie')for(let i=-1;i<2;i++)line([-6,i*e*.55,6,i*e*.55],3,colD);else if(ch.top=='suit')box(4,-e-1,12,2*e+2,5,...W,1,-2,5);});}
 hand(h.kind||'fist',h.x,h.y,h.r??v,h.m??(side>0?-1:1));}

// ---------------------------------------------------------------- head
// expression = eyes(open 0 half-lid..1 wide) , brow [l,r] 0 flat 1 raised -1 angry -2 worried , mouth , extras
export const FACE={smirk:{open:0,brow:[0,1],mouth:'smirk'},flat:{open:0,brow:[0,0],mouth:'flat'},happy:{open:.7,brow:[1,1],mouth:'grin'},smile:{open:0,brow:[1,1],mouth:'smile'},laugh:{shut:1,brow:[1,1],mouth:'grin'},sad:{open:.55,brow:[-2,-2],mouth:'frown'},cry:{open:.55,brow:[-2,-2],mouth:'frown',tears:1},puppy:{open:1,brow:[-2,-2],mouth:'smile',blush:1},angry:{open:0,brow:[-1,-1],mouth:'frown'},rage:{open:.5,brow:[-1,-1],mouth:'teeth'},shock:{open:1,brow:[1,1],mouth:'o'},scared:{open:1,brow:[-2,-2],mouth:'teeth',sweat:1},worried:{open:.6,brow:[-2,-2],mouth:'flat',sweat:1},think:{open:0,brow:[-1,1],mouth:'flat'},sleep:{shut:1,brow:[0,0],mouth:'flat'},calm:{shut:1,brow:[1,1],mouth:'smile'},proud:{shut:1,brow:[1,1],mouth:'smirk'},tired:{open:0,brow:[-2,-2],mouth:'frown',sweat:1},evil:{open:0,brow:[-1,-1],mouth:'smirk'},curious:{open:.7,brow:[0,1],mouth:'flat'}};
const px=a=>Math.sin(clamp(a,-90,90)*D)*R,kk=a=>Math.max(0,Math.cos(a*D));
export function head(ch,x,y,f){const{yaw=0,pitch=0,tilt=0,open=0,shut=0,talk=0,mouth='smirk',brow=[0,0],look=0}=f;at(x,y,tilt*D,()=>{
 const HC=ch.hairC||['#6b3f22','#4c2b16'],circ=new Path2D();circ.arc(0,0,R,0,TAU);const back=Math.abs(yaw)>100,oy=pitch*R,sgn=Math.sign(yaw)||1;
 if(ch.hair=='bun'){oval(-Math.sin(yaw*D)*18,-R-26,46,40,...HC);line([-Math.sin(yaw*D)*18-70,-R-4,-Math.sin(yaw*D)*18+66,-R-44],9,'#6b2a2a');oval(-Math.sin(yaw*D)*18+68,-R-46,8,8,'#d8485a','#a5303f',0,4);line([-Math.sin(yaw*D)*18-24,-R-50,-Math.sin(yaw*D)*18+20,-R-10],4,HC[1]);}
 if(ch.hair=='bob'||ch.hair=='long'){const L=ch.hair=='long'?260:112,o=-Math.sin(yaw*D)*20,p=new Path2D();p.moveTo(-R-18+o,L);p.bezierCurveTo(-R-34+o,-40,-R-6+o,-R-22,o,-R-20);p.bezierCurveTo(R+6+o,-R-22,R+34+o,-40,R+18+o,L);p.quadraticCurveTo(R-20+o,L+22,R*.55+o,L-6);p.lineTo(-R*.55+o,L-6);p.quadraticCurveTo(-R+20+o,L+22,-R-18+o,L);p.closePath();cel(p,HC[0],HC[1],10,-8);}
 if(ch.hair=='curly')for(let i=0;i<9;i++){const a=-Math.PI*(i/8);oval(Math.cos(a)*(R-4),Math.sin(a)*(R-8)-14,46,44,...HC);}
 c.fillStyle=W[1];c.fill(circ);c.save();c.clip(circ);const g=c.createRadialGradient(24,-24,R*.55,16,-16,R*1.02);g.addColorStop(0,ch.skin||'#fff');g.addColorStop(.86,ch.skin||'#fff');g.addColorStop(1,'#efe4f2');c.fillStyle=g;c.beginPath();c.arc(16,-14,R,0,TAU);c.fill();
 if(ch.wrinkles&&!back)for(const s of[-1,1]){const a=yaw+s*48;if(Math.abs(a)<80){const X=px(a);line([X,26,X+s*10,34,X+s*8,48],3,'#cdbdd4');line([X-s*16,58,X-s*8,70,X-s*12,82],3,'#cdbdd4');}}
 if(!back){for(const s of[-1,1]){const a=yaw+s*21;if(Math.abs(a)>70)continue;const X=px(a),w=lerp(1,kk(a),.75),br=brow[s<0?0:1],ew=36*w,op=open;
  if(shut)line([X-ew,4+oy,X,(mouth=='grin'||mouth=='smile'?-16:14)+oy,X+ew,4+oy],9);
  else if(op<.4){c.fillStyle='#2f1262';c.beginPath();c.moveTo(X-27*w,-6+oy);c.lineTo(X+27*w,-6+oy);c.bezierCurveTo(X+29*w,36+oy,X-29*w,36+oy,X-27*w,-6+oy);c.fill();line([X-ew,-7+oy,X+ew,-7+oy],10);c.fillStyle='rgba(120,92,170,.55)';c.beginPath();c.ellipse(X+look*7,15+oy,12*w,8,0,0,TAU);c.fill();}
  else{const H=lerp(28,38,op);c.fillStyle='#2f1262';c.beginPath();c.ellipse(X,4+oy,lerp(22,27,op)*w,H,0,0,TAU);c.fill();c.fillStyle='#fff';c.beginPath();c.ellipse(X-7*w+look*6,-10+oy,9*w,11,0,0,TAU);c.fill();c.beginPath();c.ellipse(X+8*w+look*4,18+oy,4.5*w,5.5,0,0,TAU);c.fill();}
  if(ch.lash&&!shut)for(const q of[0,1])line([X+s*(ew-6),-8+oy-q*9,X+s*(ew+12),-16+oy-q*12],6);
  const by=-48+oy-(op>.4?16:0);if(br==-1)line([X-31*w,by+(s<0?-6:13),X,by+3,X+31*w,by+(s<0?13:-6)],13,'#331266');else if(br==-2)line([X-31*w,by+(s<0?10:-8),X,by-6,X+31*w,by+(s<0?-8:10)],12,'#331266');else line([X-31*w,by+(br>0?-2:3)-br*6,X,by-br*24,X+31*w,by-br*5],13,'#331266');
  if(f.blush){c.fillStyle='rgba(244,125,130,.5)';c.beginPath();c.ellipse(px(yaw+s*34),46+oy,20*w,11,0,0,TAU);c.fill();}
  if(f.tears){const q=(f.t*1.3+(s+1)*.25)%1;c.fillStyle='#8fd0f4';c.strokeStyle='#4a86c4';c.lineWidth=3;c.beginPath();c.ellipse(X+s*8,40+oy+q*62,8,12,0,0,TAU);c.fill();c.stroke();}}
 const ma=Math.abs(yaw)>40?yaw*.8:yaw+Math.sign(yaw)*Math.min(4,Math.abs(yaw)*.2);if(Math.abs(ma)<78){const X=px(ma),w=lerp(1,kk(ma),.85),Y=(ch.tache?62:66)+oy,dk=()=>{c.fillStyle='#2f1262'};
  if(talk>.12){const h=8+talk*22,Q=(24-talk*10)*w,sm=(mouth=='grin'||mouth=='smile'||mouth=='smirk')?1.25:1,p=new Path2D();p.moveTo(X-Q*sm,Y-h*.35);p.quadraticCurveTo(X,Y-h*.6,X+Q*sm,Y-h*.45);p.quadraticCurveTo(X+Q*.9,Y+h,X,Y+h);p.quadraticCurveTo(X-Q,Y+h*.8,X-Q*sm,Y-h*.35);dk();c.fill(p);c.save();c.clip(p);c.fillStyle='#ef7a72';c.beginPath();c.ellipse(X,Y+h*.95,Q*.9,h*.45,0,0,TAU);c.fill();c.restore();}
  else if(mouth=='grin'){const p=new Path2D();p.moveTo(X-44*w,Y-12);p.quadraticCurveTo(X,Y-2,X+44*w,Y-12);p.bezierCurveTo(X+40*w,Y+44,X-40*w,Y+44,X-44*w,Y-12);dk();c.fill(p);c.save();c.clip(p);c.fillStyle='#fff';c.fillRect(X-50,Y-16,100,15);c.fillStyle='#ef7a72';c.beginPath();c.ellipse(X,Y+32,24*w,13,0,0,TAU);c.fill();c.restore();c.strokeStyle='#2f1262';c.lineWidth=7;c.lineJoin='round';c.stroke(p);}
  else if(mouth=='teeth'){box(X-34*w,Y-8,68*w,28,12,'#fff','#e6d7ea',2,-3,7);line([X-30*w,Y+6,X+30*w,Y+6],4);for(const i of[-1,0,1])line([X+i*17*w,Y-6,X+i*17*w,Y+18],4);}
  else if(mouth=='o'){dk();c.beginPath();c.ellipse(X,Y+6,15*w,20,0,0,TAU);c.fill();c.fillStyle='#ef7a72';c.beginPath();c.ellipse(X,Y+17,9*w,7,0,0,TAU);c.fill();}
  else if(mouth=='smirk')line([X-30*w,Y-2,X+2,Y+19,X+32*w,Y-12],8);else if(mouth=='smile')line([X-28*w,Y-6,X,Y+22,X+28*w,Y-6],8);else if(mouth=='frown')line([X-24*w,Y+10,X,Y-10,X+24*w,Y+10],8);else line([X-20*w,Y+3,X+18*w,Y],8);
  const TC=ch.tacheC||HC;if(ch.tache){const m=new Path2D(),M=Y-19;m.moveTo(X,M-4);m.bezierCurveTo(X+14*w,M-14,X+40*w,M-6,X+56*w,M+12);m.bezierCurveTo(X+36*w,M+16,X+14*w,M+14,X,M+7);m.bezierCurveTo(X-14*w,M+14,X-36*w,M+16,X-56*w,M+12);m.bezierCurveTo(X-40*w,M-6,X-14*w,M-14,X,M-4);cel(m,TC[0],TC[1],0,-4,4);}
  if(ch.goatee){const q=new Path2D(),G=Y+30+talk*8;q.moveTo(X-26*w,G-4);q.quadraticCurveTo(X,G+8,X+26*w,G-4);q.quadraticCurveTo(X+20*w,G+24,X+2,G+36);q.quadraticCurveTo(X-18*w,G+24,X-26*w,G-4);cel(q,TC[0],TC[1],0,-4,4);}
  if(ch.beard){const q=new Path2D();q.moveTo(-R,20);q.quadraticCurveTo(X-60,40,X-40*w,Y-4);q.quadraticCurveTo(X,Y+46,X+40*w,Y-4);q.quadraticCurveTo(X+60,40,R,20);q.lineTo(R,R);q.lineTo(-R,R);q.closePath();c.save();c.globalCompositeOperation='destination-over';c.restore();cel(q,TC[0],TC[1],6,-6,6);}}}
 // hair as a cap with a window for the face
 if(ch.hair&&ch.hair!='none'){const A={bob:58,long:58,bun:70}[ch.hair]||64,hy={spiky:-58,bowl:-66,bun:-66,bob:-62,long:-62,curly:-60,short:-92}[ch.hair],sb={bun:34,bob:150,long:150}[ch.hair]??30;c.fillStyle=HC[0];let win=null;
  if(Math.abs(yaw)-A<90&&!back){const l=px(yaw-A)-(yaw-A<=-90?20:0),r=px(yaw+A)+(yaw+A>=90?20:0);win=new Path2D();win.moveTo(l,sb+170);win.lineTo(l+4,-20);win.quadraticCurveTo(l+8,hy+6,lerp(l,r,.3),hy);if(ch.hair=='bob'||ch.hair=='long')win.quadraticCurveTo(lerp(l,r,.5),hy+4,lerp(l,r,.62),hy-34);win.quadraticCurveTo(r-6,hy-4,r-4,-20);win.lineTo(r,sb+170);win.closePath();}
  c.fillStyle=HC[0];c.save();if(win){const q=new Path2D();q.rect(-R-9,-R-9,2*R+18,2*R+18);q.addPath(win);c.clip(q,'evenodd');}const hp=new Path2D();hp.rect(-R-9,-R-9,2*R+18,R+9+sb);c.fill(hp);c.clip(hp);for(let i=-5;i<6;i++)line([i*12-Math.sin(yaw*D)*20,-R,i*26,-60,i*29,sb],3,HC[1]);c.strokeStyle=INK;c.restore();c.save();{const q=new Path2D();q.rect(-R-9,-R-9,2*R+18,R+9+sb);c.clip(q);}c.strokeStyle=INK;c.lineWidth=6;if(win)c.stroke(win);c.restore();if(sb<120){c.save();const q=new Path2D();q.rect(-R-9,-R-9,2*R+18,2*R+18);if(win)q.addPath(win);c.clip(q,'evenodd');line([-R,sb-4,0,sb+10,R,sb-4],6);c.restore();}
  if(ch.clip&&!back){const X=px(clamp(yaw+40,-70,70));at(X,-70,.7,()=>box(-22,-7,44,14,6,'#f2803c','#c95c1f',1,-2,4));}}
 c.restore();c.strokeStyle=INK;c.lineWidth=9;c.stroke(circ);
 if(ch.hair=='spiky')for(const[a,b,r]of[[-34,-R-2,-.5],[0,-R-8,0],[32,-R-3,.45]])at(a-Math.sin(yaw*D)*14,b,r,()=>{const p=new Path2D();p.moveTo(-26,14);p.quadraticCurveTo(-16,-24,10,-28);p.quadraticCurveTo(8,-6,24,14);p.closePath();cel(p,HC[0],HC[1],3,-3,6);});
 if(ch.glasses&&!back)for(const s of[-1,1]){const a=yaw+s*21;if(Math.abs(a)>74)continue;const X=px(a),w=lerp(1,kk(a),.7);c.fillStyle='rgba(255,255,255,.16)';c.strokeStyle='#7a5324';c.lineWidth=7;c.beginPath();c.ellipse(X,4+oy,43*w,43,0,0,TAU);c.fill();c.stroke();line([X+s*43*w,oy-4,px(clamp(yaw+s*66,-84,84)),oy-14],6,'#7a5324');if(s<0&&Math.abs(yaw+21)<74)line([X+43*w,oy,px(yaw+21)-43*lerp(1,kk(yaw+21),.7),oy],6,'#7a5324');}
 if(ch.shades&&!back)for(const s of[-1,1]){const a=yaw+s*21;if(Math.abs(a)>74)continue;const X=px(a),w=lerp(1,kk(a),.7);box(X-44*w,-20+oy,88*w,46,16,'#23232d','#111118',4,-6,6);line([X+s*40*w,oy-8,px(clamp(yaw+s*66,-84,84)),oy-14],8);}
 if(f.sweat){const q=(f.t*.8)%1;c.globalAlpha=1-q*.6;const X=-sgn*R*.62,Y=-R*.5+q*46;const p=new Path2D();p.moveTo(X,Y-20);p.quadraticCurveTo(X+15,Y+4,X,Y+12);p.quadraticCurveTo(X-15,Y+4,X,Y-20);cel(p,'#a9defa','#6fb6e4',2,-2,5);c.globalAlpha=1;}
 hat(ch,yaw);});}
function hat(ch,yaw){const h=ch.hat;if(!h||h=='none')return;const s=Math.sin(yaw*D),k=Math.cos(yaw*D),sh=s*26,HC=PAL[ch.hatC||'red'];
 if(h=='postcap'||h=='cap'){const vx=s*R*.82,vw=lerp(74,118,Math.abs(k)),v=new Path2D();v.moveTo(vx-vw,-86);v.quadraticCurveTo(vx,-62,vx+vw,-86);v.quadraticCurveTo(vx+vw*(1+.16*s),-52+Math.abs(s)*4,vx+vw*.7*(1+.35*s),-46);v.quadraticCurveTo(vx,-34-10*Math.abs(s),vx-vw*.72*(1-.3*s),-52);v.closePath();
  const p=new Path2D();p.moveTo(-R*.92,-78);if(h=='postcap'){p.bezierCurveTo(-R*1.22+sh*.2,-112,-R*1.1+sh,-150,-R*.6+sh,-172);p.bezierCurveTo(-30+sh,-196,50+sh,-196,R*.62+sh,-170);p.bezierCurveTo(R*1.12+sh,-146,R*1.2+sh*.2,-110,R*.92,-78);}else p.bezierCurveTo(-R*.9,-R*1.35,R*.9,-R*1.35,R*.92,-78);p.quadraticCurveTo(0,-52,-R*.92,-78);p.closePath();
  if(k>-.2)cel(v,h=='cap'?HC[1]:'#262c40','#171b2b',4,-8,7);cel(p,HC[0],HC[1],8,-9);
  if(h=='postcap'){c.save();c.clip(p);const b=new Path2D();b.moveTo(-R*1.2,-104);b.quadraticCurveTo(0,-74,R*1.2,-104);b.lineTo(R*1.2,-84);b.quadraticCurveTo(0,-54,-R*1.2,-84);b.closePath();c.fillStyle='#f3bd32';c.fill(b);line([-R*1.2,-104,0,-74,R*1.2,-104],4);c.restore();c.strokeStyle=INK;c.lineWidth=8;c.stroke(p);
   if(k>.2){const ex=s*R*.95;const g=new Path2D();for(const d of[-1,1]){g.moveTo(ex,-142);g.lineTo(ex+d*44*k,-146);g.lineTo(ex+d*36*k,-134);g.lineTo(ex+d*28*k,-126);g.lineTo(ex,-124);g.closePath();}c.fillStyle='#f3bd32';c.fill(g);c.strokeStyle='#8a5b12';c.lineWidth=3;c.stroke(g);oval(ex,-134,18*lerp(k,1,.3),19,'#f8cf4d','#f3bd32',0,4);}}}
 if(h=='straw'){oval(0,-88,R*1.42,34,'#f0cf7c','#cfa650');const p=new Path2D();p.moveTo(-86,-92);p.bezierCurveTo(-90,-190,90,-190,86,-92);p.quadraticCurveTo(0,-70,-86,-92);cel(p,'#f0cf7c','#cfa650',8,-8);c.save();c.clip(p);line([-90,-104,0,-84,90,-104],18,HC[0]);c.restore();}
 if(h=='beanie'){const p=new Path2D();p.moveTo(-R*.98,-52);p.bezierCurveTo(-R,-R*1.45,R,-R*1.45,R*.98,-52);p.quadraticCurveTo(0,-34,-R*.98,-52);cel(p,HC[0],HC[1],8,-9);box(-R*1.02,-76,R*2.04,34,14,HC[2],HC[1],4,-5);oval(0,-R*1.2,22,20,HC[2],HC[1]);}
 if(h=='crown'){poly([[-84,-98],[-96,-190],[-46,-146],[0,-206],[46,-146],[96,-190],[84,-98]],'#f8cf4d','#d99f1e');for(const x of[-46,0,46])oval(x,-116,10,10,'#e4302f','#b3242c',0,4);}}

// ---------------------------------------------------------------- legs
function shoe(ch,x,y,rot,front){const k=ch.shoe||'sneaker',C=k=='sneaker'?PAL[ch.shoeC||ch.topC]:k=='boot'?['#5a3b2c','#3c261c']:['#2b2c38','#1b1c26'];
 if(front){const p=new Path2D();p.moveTo(x-44,y+34);p.bezierCurveTo(x-50,y-24,x+50,y-24,x+44,y+34);p.closePath();cel(p,C[0],C[1],3,-4);if(k=='sneaker'){const t=new Path2D();t.moveTo(x-38,y+36);t.bezierCurveTo(x-36,y-4,x+36,y-4,x+38,y+36);t.closePath();c.fillStyle='#fbf7ef';c.fill(t);c.strokeStyle=INK;c.lineWidth=5;c.stroke(t);}box(x-49,y+28,98,17,8,k=='sneaker'?'#fff':C[1],k=='sneaker'?'#ddd3e2':C[1],0,-3,7);return;}
 at(x,y,rot,()=>{const u=new Path2D();u.moveTo(-34,-16);u.lineTo(28,-16);u.quadraticCurveTo(38,2,64,8);u.quadraticCurveTo(88,16,86,36);u.lineTo(-40,36);u.quadraticCurveTo(-44,4,-34,-16);u.closePath();cel(u,C[0],C[1],4,-5);if(k=='sneaker'){c.save();c.clip(u);const t=new Path2D();t.moveTo(46,-20);t.quadraticCurveTo(34,14,46,50);t.lineTo(100,50);t.lineTo(100,-20);t.closePath();c.fillStyle='#fbf7ef';c.fill(t);c.strokeStyle=INK;c.lineWidth=5;c.stroke(t);c.restore();line([14,0,34,-8],6,'#fff');line([22,12,42,2],6,'#fff');c.strokeStyle=INK;c.lineWidth=8;c.stroke(u);}box(-44,30,133,17,8,k=='sneaker'?'#fff':C[1],k=='sneaker'?'#ddd3e2':C[1],0,-3,7);});}
const legC=ch=>ch.skirt?W:PAL[ch.pant],legW=ch=>ch.skirt?40:88;
function leg(ch,h,k,f,bk){const C=legC(ch),w=legW(ch),T=tube(h,k,f,w,w*.96,w*.92);cel(T.p,bk&&!ch.skirt?C[1]:C[0],bk&&!ch.skirt?'#1a2036':C[1],8,-4);if(!ch.skirt)at(f.x,f.y,T.ang-Math.PI/2,()=>box(-T.ew-2,-9,2*T.ew+4,18,8,bk?C[1]:C[0],C[1],4,-3,7));}
function foot(p,st,lift){p=((p%1)+1)%1;if(p<.55){const t=p/.55;return{x:lerp(st,-st,t),y:-50-(t>.8?(t-.8)*70:0),r:t<.12?lerp(-.35,0,t/.12):t>.7?(t-.7)/.3*.62:0};}const t=(p-.55)/.45,e=ease(t);return{x:lerp(-st,st,e),y:-50-14*(1-t)-Math.sin(t*Math.PI)*lift,r:lerp(.62,-.35,e)};}
function legs(ch,st,hip){const{gait,ph,b}=st,side=b>.45;
 if(gait=='sit'){if(side){for(const[bk,o]of[[1,16],[0,-6]]){const kx=170+o,fx=168+o;shoe(ch,fx,-46,0);leg(ch,{x:o*.6,y:hip+4},{x:kx+26,y:hip+6},{x:fx,y:-56},bk);}}else for(const s of[-1,1]){shoe(ch,s*66,-44,0,1);leg(ch,{x:s*48,y:hip+30},{x:s*74,y:-130},{x:s*66,y:-56});oval(s*62,hip+34,52,44,legC(ch)[0],legC(ch)[1]);}return;}
 if(gait=='floor'){for(const s of[-1,1]){leg(ch,{x:s*30,y:hip},{x:s*120,y:-60},{x:s*60,y:-34});at(s*46,-34,0,()=>oval(0,0,46,34,...(ch.shoe=='sneaker'?['#fff','#ddd3e2']:['#4b342b','#35241e'])));}return;}
 if(side&&(gait=='walk'||gait=='run')){const S=gait=='run'?122:92,L=gait=='run'?104:66,A=foot(ph,S,L),B=foot(ph+.5,S,L);for(const[F,bk,hx]of[[B,1,13],[A,0,-13]]){shoe(ch,hx+F.x,F.y+4,F.r);const h={x:hx,y:hip},f={x:hx+F.x-Math.sin(F.r)*6,y:F.y-6};leg(ch,h,ik(h,f,104,104,-1),f,bk);}return;}
 if(side){for(const[bk,x]of[[1,30],[0,-22]]){shoe(ch,x,-46,0);leg(ch,{x:x*.6,y:hip},{x:x+4,y:hip/2-20},{x,y:-56},bk);}return;}
 const mv=gait=='walk'||gait=='run';for(const s of[-1,1]){const q=mv?Math.sin(ph*TAU+(s>0?Math.PI:0)):0,up=Math.max(0,q),X=s*50,Y=-44-up*(gait=='run'?70:46);shoe(ch,X,Y,0,1);const f={x:X,y:Y-8},h={x:s*46,y:hip};leg(ch,h,{x:s*50,y:(hip+Y)/2},f);}}

// ---------------------------------------------------------------- poses: hand targets for screen-left (l) and screen-right (r) arm, facing right
const H=(x,y,kind,o)=>({x,y,kind,...o});
export const POSE={
 idle:s=>({l:H(-122,-268),r:H(122,-268)}),
 walk:s=>({l:H(-60-s*70,-286-Math.abs(s)*18),r:H(66+s*78,-290-Math.max(0,s)*50)}),
 run:s=>({l:H(-40-s*110,-340-Math.max(0,-s)*60),r:H(60+s*100,-350-Math.max(0,s)*70)}),
 hips:s=>({l:H(-86,-292,'fist',{el:{x:-172,y:-366},r:.6}),r:H(86,-292,'fist',{el:{x:172,y:-366},r:Math.PI-.6})}),
 wave:(s,t)=>({l:H(-122,-268),r:H(190+Math.sin(t*11)*16,-540,'open',{r:-1.35+Math.sin(t*11)*.3})}),
 point:s=>({l:H(-92,-292,'fist',{el:{x:-172,y:-362},r:.6}),r:H(232,-430,'point',{r:-.05})}),
 pointup:s=>({l:H(-122,-268),r:H(150,-560,'point',{r:-1.45})}),
 pointself:s=>({l:H(-122,-268),r:H(24,-400,'point',{r:Math.PI-.3})}),
 cheer:(s,t)=>({l:H(-182,-700+Math.sin(t*14)*16,'fist',{r:-1.8}),r:H(182,-700-Math.sin(t*14)*16,'fist',{r:-1.35})}),
 up:s=>({l:H(-108,-790,'open',{r:-1.57}),r:H(108,-790,'open',{r:-1.57})}),
 shrug:s=>({l:H(-196,-420,'open',{r:Math.PI+.5}),r:H(196,-420,'open',{r:-.5})}),
 think:s=>({l:H(40,-346,'fist',{r:.1}),r:H(36,-500,'fist',{r:-2.2,front:1})}),
 cross:s=>({l:H(64,-388,'fist',{r:-.1}),r:H(-58,-368,'fist',{r:Math.PI})}),
 cheeks:s=>({l:H(-104,-566,'open',{r:-1.2,front:1}),r:H(104,-566,'open',{r:-1.94,front:1})}),
 facepalm:s=>({l:H(-122,-268),r:H(34,-640,'open',{r:-2.2,front:1})}),
 carry:s=>({l:H(44,-372,'open',{r:-.1}),r:H(150,-372,'open',{r:-.2})}),
 hold:s=>({l:H(-122,-268),r:H(138,-400,'fist',{r:-.6})}),
 show:s=>({l:H(-122,-268),r:H(176,-500,'fist',{r:-1.0})}),
 phone:s=>({l:H(-20,-360,'fist',{r:-.2}),r:H(72,-412,'fist',{r:-1.8})}),
 push:s=>({l:H(150,-430,'open',{r:-.3}),r:H(206,-446,'open',{r:-.3})}),
 pull:s=>({l:H(110,-372),r:H(190,-384)}),
 thumb:s=>({l:H(-92,-292,'fist',{el:{x:-172,y:-362},r:.6}),r:H(178,-452,'thumb',{r:-.2,m:1})}),
 peace:s=>({l:H(-122,-268),r:H(160,-520,'peace',{r:-1.35})}),
 plead:s=>({l:H(-14,-420,'fist',{r:-.9}),r:H(34,-420,'fist',{r:-2.2})}),
 sneak:s=>({l:H(70+s*20,-410,'open',{r:-.2}),r:H(150-s*20,-440,'open',{r:-.4})}),
 ride:s=>({l:H(150,-330),r:H(180,-335)}),
 lap:s=>({l:H(-34,-250),r:H(40,-250)}),
 shoulder:s=>({l:H(-24,-404,'fist',{r:-.2}),r:H(66+s*78,-290-Math.max(0,s)*50)})};
export const HOLDS={};// item drawers, filled by props.js: (o)=>draw around the hand
function mixHand(a,b,k){if(k>=1||!a)return b;const o={...b,x:lerp(a.x,b.x,k),y:lerp(a.y,b.y,k)};if(k<.5){o.kind=a.kind;o.front=a.front;}if(a.el&&b.el)o.el={x:lerp(a.el.x,b.el.x,k),y:lerp(a.el.y,b.el.y,k)};else if(k<1)delete o.el;if(a.r!=null&&b.r!=null)o.r=lerp(a.r,b.r,k);else if(k<1)delete o.r;return o;}

// ---------------------------------------------------------------- body
function torso(ch,Wd,b,back,sw){const[col,cD,cL]=PAL[ch.topC],t=new Path2D(),sx=b*24;t.moveTo(-Wd*.62,-500);t.bezierCurveTo(-Wd-10,-470,-Wd-6,-400,-Wd,-262);t.quadraticCurveTo(-Wd,-236,-Wd+16,-234);t.lineTo(Wd-16,-234);t.quadraticCurveTo(Wd,-236,Wd,-262);t.bezierCurveTo(Wd+4,-400,Wd+4,-470,Wd*.62,-500);t.closePath();
 if(ch.skirt){const p=new Path2D();p.moveTo(-Wd+10,-300);p.lineTo(Wd-10,-300);p.lineTo(Wd+6,-128);p.quadraticCurveTo(0,-112,-Wd-6,-128);p.closePath();cel(p,...PAL[ch.pant].slice(0,2),8,-6);}
 cel(t,col,cD,11,-8);c.save();c.clip(t);const X=sx*1.5;
 if(ch.top=='hoodie'){line([-Wd-5,-262,Wd+5,-262],6);for(let i=-4;i<5;i++)line([i*25+sx*.4,-256,i*25+sx*.4,-236],3,cD);if(!back){const q=lerp(1,.78,b),p=new Path2D();p.moveTo(X-52*q,-344);p.lineTo(X+52*q,-344);p.quadraticCurveTo(X+66*q,-300,X+82*q,-286);p.lineTo(X+78*q,-264);p.lineTo(X-78*q,-264);p.lineTo(X-82*q,-286);p.quadraticCurveTo(X-66*q,-300,X-52*q,-344);p.closePath();c.strokeStyle=cD;c.lineWidth=5;c.stroke(p);}}
 if(ch.top=='tee'){c.fillStyle='#fff';for(let i=0;i<4;i++)c.fillRect(-140,-440+i*50,280,20);line([-Wd,-440,-Wd+10,-300,-Wd,-230],16,'rgba(44,18,92,.12)');}
 if(ch.top=='plaid'){c.globalAlpha=.55;for(let i=-5;i<6;i++)line([i*34+X*.6,-510,i*34+X*.6,-230],12,cD);for(let i=0;i<8;i++)line([-120,-490+i*36,120,-490+i*36],12,cD);c.globalAlpha=1;if(!back)line([X*.6,-500,X*.6,-262],4);c.fillStyle='#6b4327';c.fillRect(-130,-256,260,26);line([-130,-256,130,-256],6);if(!back)box(X*.6-14,-254,28,22,4,'#cfd2da','#9ca1ad',1,-2,4);}
 if((ch.top=='cardigan'||ch.top=='suit'||ch.top=='jacket'||ch.top=='coat')&&!back){const o=X*.9,sh=ch.shirt||{cardigan:ch.skirt?'#f58b7c':'#f6e7c6',suit:'#fff',jacket:'#fff',coat:'#fff'}[ch.top];const p=new Path2D();if(ch.top=='cardigan'){p.moveTo(o-44,-520);p.lineTo(o+44,-520);p.lineTo(o+40,-228);p.lineTo(o-40,-228);}else{p.moveTo(o-46,-520);p.lineTo(o+46,-520);p.lineTo(o+3,-372);}p.closePath();cel(p,sh,'rgba(60,30,90,.18)',0,0,6);if(ch.top!='cardigan'&&ch.top!='coat')poly([[o-9,-490],[o+11,-490],[o+16,-410],[o+3,-380],[o-10,-410]],'#262c40','#171b2b',2,0,5);if(ch.top=='cardigan'){for(const y of[-440,-390,-340,-290])oval(o,y,4,4,'#7a5324','#7a5324',0,0);}else line([o+3,-372,o+3,-234],6);for(const y of ch.top=='cardigan'?[-320,-270]:[-336,-286])oval(o+(ch.top=='cardigan'?-54:16),y,9,9,'#f3bd32','#c98f1c',0,4);}
 if(ch.top=='jacket')line([-130,-250,130,-250],12,'#f3bd32');
 if(ch.strap){const a=back?[Wd,-520,0,-380,-Wd,-250]:[-Wd*.6,-520,0,-380,Wd,-250];line(a,28);line(a,17,'#7a4c2f');}
 c.restore();c.strokeStyle=INK;c.lineWidth=8;c.stroke(t);
 if(ch.top=='hoodie'&&!back)for(const s of[-1,1]){const Q=sx*1.7+s*33*lerp(1,.75,b),k=sw*7;line([Q,-492,Q+k*.4,-440,Q+k,-410],15);line([Q,-492,Q+k*.4,-440,Q+k,-410],8,cL);line([Q+k,-404,Q+k,-392],13);line([Q+k,-404,Q+k,-393],6,cL);}}
// st:{t,ph,gait,b(turn 0 front..1 side),back,pose,prev,mix,yaw,face,hold,lean,seat}
export function person(ch,st){const{t=0,ph=0,gait='stand',b=0,back=false,pose='idle',prev,mix=1,face={},hold}=st,mv=gait=='walk'||gait=='run',sw=mv?Math.sin(ph*TAU):0;
 const br=mv?0:Math.sin(t*2.6)*3,bob=mv?Math.abs(sw)*(gait=='run'?-26:-13)+4:gait=='sit'?(st.seat??40):gait=='floor'?170:br*.3,hip=(gait=='floor'?-80:gait=='sit'?-250+(st.seat??40):-250+bob*.6),Wd=lerp(104,84,b);
 legs(ch,{gait,ph,b},hip);
 const P=n=>{const f=POSE[n]||POSE.idle;const q=f(sw,t);return q;};const cur=P(pose),pv=prev?P(prev):null,hl=mixHand(pv?.l,cur.l,mix),hr=mixHand(pv?.r,cur.r,mix),lean=(st.lean||0)+(gait=='run'?9:mv&&b>.4?3:0);
 let hd=null;
 c.save();c.translate(0,hip);c.rotate(lean*D);c.translate(0,-hip+bob);
 const sl={x:-Wd*.72,y:-458},sr={x:Wd*.72+(b>.4?-22:4),y:-460};
 const A=(sd)=>sd<0?arm(ch,sl,hl,-1):arm(ch,sr,hr,1);
 const farFirst=b>.4;
 if(back){if(!hl.front)A(-1);if(!hr.front&&farFirst)A(1);if(hold)holdItem(hold,hr,t,true);}
 else if(farFirst&&!hr.front&&Math.abs(hr.x-hl.x)>40&&pose!='carry'&&pose!='push'&&!hold)A(1);
 const[col,cD]=PAL[ch.topC];
 if(ch.top=='hoodie'&&!back){const p=new Path2D();p.moveTo(-Wd-6,-470);p.bezierCurveTo(-Wd-52-b*26,-520,-Wd-26-b*22,-566,-Wd+30,-560);p.lineTo(Wd-26,-560);p.bezierCurveTo(Wd+26-b*30,-566,Wd+34-b*34,-520,Wd-4,-478);p.closePath();cel(p,col,cD,8,-6);}
 torso(ch,Wd,b,back,sw);
 const drawnR=farFirst&&!hr.front&&(back||(Math.abs(hr.x-hl.x)>40&&pose!='carry'&&pose!='push'&&!hold));
 if(back){if(!farFirst&&!hr.front)A(1);}
 else{ if(hold&&hold.name&&(pose=='shoulder'||pose=='carry')){holdItem(hold,pose=='shoulder'?hl:{x:(hl.x+hr.x)/2,y:hl.y-26,r:0},t);}
  if(!drawnR&&!hr.front){if(hold&&pose!='shoulder'&&pose!='carry')holdItem(hold,hr,t);A(1);}
  if(!hl.front)A(-1);}
 const hy=-630;const hx=b*10;
 c.save();const nk={x:hx,y:hy+bob*.2-br*.5};
 head(ch,nk.x,nk.y,{...face,t,yaw:st.yaw??0,tilt:(st.tilt||0)+sw*1.6-lean*.6});c.restore();
 if(ch.top=='hoodie'&&back){const q=st.b>.4?1:0;const p=new Path2D();if(q){p.moveTo(-2,-540);p.quadraticCurveTo(-60,-516,-128,-560);p.quadraticCurveTo(-150,-500,-128,-452);p.quadraticCurveTo(-108,-404,-76,-398);p.quadraticCurveTo(-24,-416,-6,-480);}else{p.moveTo(-104,-540);p.quadraticCurveTo(0,-500,104,-540);p.quadraticCurveTo(112,-470,60,-428);p.quadraticCurveTo(0,-396,-60,-428);p.quadraticCurveTo(-112,-470,-104,-540);}p.closePath();cel(p,col,cD,9,-7);if(!q)line([0,-512,0,-420],4,cD);}
 if(hl.front)A(-1);if(hr.front){if(hold)holdItem(hold,hr,t);A(1);}
 c.restore();}
function holdItem(h,p,t){const f=HOLDS[h.name];if(f)at(p.x,p.y,h.rot||0,()=>f(h,t),h.scale||1);}

// ---------------------------------------------------------------- riders on the sheet's scooter (coords = mirrored sprite, facing right)
export function riderSide(ch,o,behind){const C=PAL[ch.topC],t=o.t||0,b=Math.sin(t*9)*2,P=PAL[ch.pant];
 if(behind){arm(ch,{x:372,y:20},{x:548,y:146,r:1.2},1);return;}
 shoe({...ch},494,428,0);const T=tube({x:352,y:10+b},{x:332,y:110},{x:330,y:216},150,150,158);cel(T.p,C[0],C[1],14,-6);c.save();c.clip(T.p);if(ch.strap){line([310,-60,372,60,412,190],24);line([310,-60,372,60,412,190],14,'#7a4c2f');}if(ch.top=='jacket')line([250,206,420,206],14,'#f3bd32');c.restore();c.strokeStyle=INK;c.lineWidth=8;c.stroke(T.p);
 const L=tube({x:344,y:232},{x:500,y:250},{x:488,y:400},96,92,80);cel(L.p,P[0],P[1],8,-6);
 if(ch.strap)at(372,250,.12,()=>{box(-46,-34,96,74,12,'#7a4c2f','#573422',5,-6,7);box(-46,-36,96,38,12,'#8a5736','#6a4129',3,-5,6);box(-8,-8,18,22,4,'#a9713f','#7a4c2f',2,-2,4);});
 arm(ch,{x:344,y:22+b},{x:532,y:150,r:1.15,el:{x:424,y:124}},-1);head(ch,376,-160+b*1.6,{...o.face,t,yaw:o.yaw??52});}
export function riderQ(ch,o,front){const C=PAL[ch.topC],t=o.t||0,b=Math.sin(t*9)*2,P=PAL[ch.pant];
 if(front){arm(ch,{x:200,y:26+b},{x:300,y:146,r:.7,el:{x:176,y:128}},-1);return;}
 for(const[h,k,f,bk]of[[290,420,430,1],[222,352,368,0]]){const L=tube({x:h,y:236},{x:k,y:270},{x:f,y:430},96,92,80);cel(L.p,bk?P[1]:P[0],P[1],8,-6);}
 const T=tube({x:276,y:6+b},{x:252,y:110},{x:246,y:226},188,184,186);cel(T.p,C[0],C[1],14,-6);c.save();c.clip(T.p);if(ch.top=='jacket'){poly([[256,-70],[344,-70],[304,62+b]],'#fff','#e6d7ea',0,0,6);poly([[290,-40],[312,-40],[316,30],[303,56],[290,30]],'#262c40','#171b2b',2,0,5);line([303,64,292,140,286,250],6);line([150,206,360,206],14,'#f3bd32');}if(ch.strap){line([176,-80,262,60,330,200],28);line([176,-80,262,60,330,200],17,'#7a4c2f');}c.restore();c.strokeStyle=INK;c.lineWidth=8;c.stroke(T.p);
 arm(ch,{x:344,y:20+b},{x:500,y:128,r:.9,el:{x:440,y:44}},1);head(ch,300,-158+b*1.6,{...o.face,t,yaw:o.yaw??16});}
