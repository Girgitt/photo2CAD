export const views=['front','top','left','right','rear','bottom'];
export const defaults=()=>({pairs:[],mode:'axis',pixels_per_mm:20,tolerance_mm:.2,rotation_deg:0,crop:null});
export function pointFromClient(clientX,clientY,rect,width,height){
  const clamp=(n,max)=>Math.max(0,Math.min(max,n));
  return {x:Math.round(clamp((clientX-rect.left)*width/rect.width,width-1)*100)/100,y:Math.round(clamp((clientY-rect.top)*height/rect.height,height-1)*100)/100};
}
// Same positive, clockwise, y-down frame as backend/calibration.py.
export function orientedFrame(width,height,angle=0){
  const snap=n=>Math.abs(n)<1e-12?0:n;
  const c=snap(Math.cos(angle*Math.PI/180)),s=snap(Math.sin(angle*Math.PI/180));
  const points=[[0,0],[width,0],[width,height],[0,height]].map(([x,y])=>[c*x-s*y,s*x+c*y]);
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  const tx=-Math.min(...xs),ty=-Math.min(...ys);
  return {c,s,tx,ty,width:Math.max(...xs)+tx,height:Math.max(...ys)+ty};
}
export function orientedPoint(p,f){return {x:f.c*p.x-f.s*p.y+f.tx,y:f.s*p.x+f.c*p.y+f.ty};}
export function sourcePoint(p,f){const x=p.x-f.tx,y=p.y-f.ty;return {x:f.c*x+f.s*y,y:-f.s*x+f.c*y};}
export function framePoint(clientX,clientY,rect,f){
  return {x:Math.max(0,Math.min(f.width,(clientX-rect.left)*f.width/rect.width)),y:Math.max(0,Math.min(f.height,(clientY-rect.top)*f.height/rect.height))};
}
export function selectSourcePoint(clientX,clientY,rect,width,height,angle=0){
  const f=orientedFrame(width,height,angle),p=sourcePoint(framePoint(clientX,clientY,rect,f),f);
  if(p.x< -1e-7||p.y< -1e-7||p.x>width+1e-7||p.y>height+1e-7)return null;
  const clip=(v,max)=>Math.round(Math.max(0,Math.min(max,v))*100)/100;
  return {x:clip(p.x,width-1),y:clip(p.y,height-1)};
}
export function normalizeAngle(angle){return ((angle+180)%360+360)%360-180;}
// Quarter turns change the physical axes of already calibrated measurements.
export function swapsAxes(previous,next){
  return Math.abs(Math.abs(normalizeAngle(next-previous))-90)<1e-9;
}
export const oppositeAxis=axis=>axis==='X'?'Y':'X';
export function rotationPending(input,applied){
  return String(input).trim()===''||!Number.isFinite(Number(input))||Math.abs(normalizeAngle(Number(input)-applied))>1e-9;
}
// A calibration axis is defined in the rotated viewer, not in source pixels.
const validPoint=p=>p&&['x','y'].every(k=>p[k]!=null&&String(p[k]).trim()!==''&&Number.isFinite(Number(p[k])));
const validAxis=axis=>axis==='X'||axis==='Y';
export function axisSpan(a,b,axis,angle=0){
  if(!validPoint(a)||!validPoint(b)||!validAxis(axis)||!Number.isFinite(angle))return NaN;
  const f=orientedFrame(0,0,angle),dx=Number(b.x)-Number(a.x),dy=Number(b.y)-Number(a.y);
  return Math.abs(axis==='X'?f.c*dx-f.s*dy:f.s*dx+f.c*dy);
}
export function axisDeviation(a,b,axis,angle=0){
  if(!validPoint(a)||!validPoint(b)||!validAxis(axis)||!Number.isFinite(angle))return Infinity;
  const f=orientedFrame(0,0,angle),dx=Number(b.x)-Number(a.x),dy=Number(b.y)-Number(a.y);
  return Math.abs(axis==='X'?f.s*dx+f.c*dy:f.c*dx-f.s*dy);
}
export function snapAxisPoint(a,b,axis,width,height,angle=0){
  if(!validPoint(a)||!validPoint(b)||!validAxis(axis)||!Number.isFinite(angle)||!Number.isFinite(width)||!Number.isFinite(height)||width<1||height<1)return null;
  if([a,b].some(p=>Number(p.x)<0||Number(p.y)<0||Number(p.x)>width-1||Number(p.y)>height-1))return null;
  const f=orientedFrame(0,0,angle),pa=orientedPoint({x:Number(a.x),y:Number(a.y)},f),pb=orientedPoint({x:Number(b.x),y:Number(b.y)},f);
  const p=sourcePoint(axis==='X'?{x:pb.x,y:pa.y}:{x:pa.x,y:pb.y},f);
  // Do not clamp an off-image projection independently on each axis:
  // that would break the alignment. Reject it instead.
  if(p.x< -1e-7||p.y< -1e-7||p.x>width-1+1e-7||p.y>height-1+1e-7)return null;
  const clip=(n,max)=>Math.round(Math.max(0,Math.min(max,n))*1e6)/1e6;
  return {x:clip(p.x,width-1),y:clip(p.y,height-1)};
}
// A line has no direction: reversing endpoints produces identical choices.
// Positive angles rotate clockwise in the y-down viewer.
export function straightenDelta(a,b,angle,target,direction){
  if(!validPoint(a)||!validPoint(b)||Math.hypot(Number(b.x)-Number(a.x),Number(b.y)-Number(a.y))<1)throw Error('Select two distinct points at least one pixel apart.');
  if(!Number.isFinite(angle)||!validAxis(target)||!['left','right'].includes(direction))throw Error('Invalid straightening direction.');
  const lineAngle=Math.atan2(Number(b.y)-Number(a.y),Number(b.x)-Number(a.x))*180/Math.PI+angle;
  const right=(((target==='X'?0:90)-lineAngle)%180+180)%180;
  if(right<1e-9||180-right<1e-9)return 0;
  return direction==='right'?right:right-180;
}
export function dragCrop(start,end,frame,original=null,handle='new'){
  const clip=(n,max)=>Math.max(0,Math.min(max,n));
  const a={x:clip(start.x,frame.width),y:clip(start.y,frame.height)},b={x:clip(end.x,frame.width),y:clip(end.y,frame.height)};
  if(!original||handle==='new'){
    const width=Math.abs(b.x-a.x),height=Math.abs(b.y-a.y);
    return width>=1&&height>=1?{x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),width,height}:null;
  }
  let {x,y,width,height}=original;
  if(handle==='move')return {x:clip(x+b.x-a.x,frame.width-width),y:clip(y+b.y-a.y,frame.height-height),width,height};
  let right=x+width,bottom=y+height;
  if(handle.includes('w'))x=Math.max(0,Math.min(right-1,x+b.x-a.x));
  if(handle.includes('e'))right=Math.min(frame.width,Math.max(x+1,right+b.x-a.x));
  if(handle.includes('n'))y=Math.max(0,Math.min(bottom-1,y+b.y-a.y));
  if(handle.includes('s'))bottom=Math.min(frame.height,Math.max(y+1,bottom+b.y-a.y));
  return {x,y,width:Math.max(1,right-x),height:Math.max(1,bottom-y)};
}
export const exportFilename=(view,result)=>`${view}_W${result.width_mm.toFixed(6)}mm_H${result.height_mm.toFixed(6)}mm.png`;
export function makePair(id,axis,a,b,distance,role='fit',angle=0){
  const n=Number(distance);
  if(!a||!b||!Number.isFinite(n)||n<0.001||n>10000) throw Error('Select two points and enter a measured distance from 0.001 to 10,000 mm.');
  if(!['X','Y'].includes(axis)||!['fit','check'].includes(role)) throw Error('Invalid pair axis or purpose.');
  const parse=p=>Object.fromEntries(['x','y'].map(k=>{
    if(p[k]===''||p[k]===null||p[k]===undefined||!Number.isFinite(Number(p[k]))||Number(p[k])<0) throw Error('Enter valid coordinates for both endpoints.');
    return [k,Number(p[k])];
  }));
  a=parse(a); b=parse(b);
  if(!(axisSpan(a,b,axis,angle)>=1)) throw Error('Points must be separated by at least 1 pixel along the selected axis.');
  return {id,axis,a,b,distance_mm:n,role};
}
export function upsertPair(pairs,pair,editingId=null){
  if(editingId===null)return [...pairs,pair];
  if(!pairs.some(p=>p.id===editingId)||pair.id!==editingId)throw Error('Reference to edit no longer exists.');
  return pairs.map(p=>p.id===editingId?pair:p);
}
export function download(blob,name){const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
export async function api(path,options={}){
  const res=await fetch('/api'+path,options);
  if(!res.ok){let detail;try{detail=(await res.json()).detail;}catch{}throw Error(typeof detail==='string'?detail:detail?JSON.stringify(detail):`HTTP ${res.status}`);}
  return res;
}
export const json=(method,body)=>({method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
