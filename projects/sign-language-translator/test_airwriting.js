const AW=require('./static/airwriting.js');
// Synthetic strokes: template polylines scaled, translated, with jitter.
function synth(letter,scale=200,ox=50,oy=40,jitter=2){
  let seed=letter.charCodeAt(0)*7+3;
  const rand=()=>{seed=(seed*1103515245+12345)%2147483648;return seed/2147483648-0.5;};
  return AW.templates[letter].map(line=>{
    const pts=[];
    for(let i=0;i<line.length;i++){
      if(i>0){
        const [ax,ay]=line[i-1],[bx,by]=line[i];
        for(let j=1;j<8;j++)pts.push({x:ox+(ax+(bx-ax)*j/8)*scale+rand()*jitter,y:oy+(ay+(by-ay)*j/8)*scale+rand()*jitter});
      }
      pts.push({x:ox+line[i][0]*scale+rand()*jitter,y:oy+line[i][1]*scale+rand()*jitter});
    }
    return pts;
  });
}
let fail=0;
for(const letter of ['H','I','L','O','A','T','E']){
  const top=AW.recognizeLetter(synth(letter));
  const ok=top[0].letter===letter; if(!ok)fail++;
  console.log(letter,'->',top.map(t=>t.letter+' '+Math.round(t.confidence*100)+'%').join(', '),ok?'OK':'FAIL');
}
// Whole word segmentation: H I side by side with a gap
const wordStrokes=[...synth('H',150,20,20),...synth('I',150,260,20)];
const r=AW.recognizeWord(wordStrokes);
console.log('word HI ->',r.word,'segments',r.segments);
if(r.word!=='HI')fail++;
console.log('suggest HELLO from HELL0 ->',AW.suggestWord('HELL0'));
if(AW.suggestWord('HELL0')!=='HELLO')fail++;
// Coordinate mapping: mirrored selfie view
const spMirror=AW.screenPoint({x:0.2,y:0.5},true,960,540);
const spPlain=AW.screenPoint({x:0.2,y:0.5},false,960,540);
console.log('landmark x0.2 mirror -> screen',spMirror.x,'plain ->',spPlain.x);
if(spMirror.x!==768||spPlain.x!==192)fail++;
// Simulate camera: user draws HI left to right on screen facing camera.
// Camera landmark x is mirrored, converting back must restore screen strokes.
const camStrokes=wordStrokes.map(s=>s.map(p=>({x:1-p.x/960,y:p.y/540})));
const restored=camStrokes.map(s=>s.map(p=>AW.screenPoint(p,true,960,540)));
const r2=AW.recognizeWord(restored);
console.log('camera HI restored ->',r2.word,'segments',r2.segments);
if(r2.word!=='HI')fail++;
// --- Pen gesture: fist must stop, point must resume ---
function pose(ext){
  const lm=new Array(21);lm[0]={x:.5,y:.92,z:0};
  const mcpX={index:.40,middle:.48,ring:.56,pinky:.64},ids={index:5,middle:9,ring:13,pinky:17};
  for(const name of ['index','middle','ring','pinky']){const b=ids[name],x=mcpX[name];lm[b]={x,y:.64,z:0};
    if(ext[name]){lm[b+1]={x,y:.50,z:0};lm[b+2]={x,y:.38,z:0};lm[b+3]={x,y:.26,z:0};}
    else{lm[b+1]={x,y:.56,z:0};lm[b+2]={x:x+.02,y:.60,z:0};lm[b+3]={x:x+.03,y:.66,z:0};}}
  // Thumb tucked across fist, tip near index tip: old pinch logic drew here.
  lm[1]={x:.42,y:.78,z:0};lm[2]={x:.40,y:.72,z:0};lm[3]={x:.42,y:.68,z:0};lm[4]={x:.44,y:.65,z:0};
  return lm;
}
const fistPose=pose({}),pointPose=pose({index:1}),openPose=pose({index:1,middle:1,ring:1,pinky:1});
console.log('gesture fist ->',AW.gesture(fistPose).name,'curled',AW.gesture(fistPose).curledCount);
console.log('gesture point ->',AW.gesture(pointPose).name);
console.log('gesture open ->',AW.gesture(openPose).name);
if(AW.gesture(fistPose).name!=='fist')fail++;
if(AW.gesture(pointPose).name!=='point')fail++;
if(AW.gesture(openPose).name==='point')fail++;
const pc=new AW.PenController();
const seq=['point','point','fist','fist','point','point'].map(g=>pc.update(g).pen);
console.log('pen sequence ->',seq.join(','));
if(seq.join(',')!=='pending-down,down,pending-up,up,pending-down,down')fail++;
if(pc.lost().pen!=='up')fail++;
// HI with a fist lift between letters: strokes stay separate, word reads HI
const hiStrokes=[...synth('H',150,20,20),...synth('I',150,300,20)];
const hi2=AW.recognizeWord(hiStrokes);
console.log('fist-lift HI ->',hi2.word,'segments',hi2.segments);
if(hi2.word!=='HI'||hi2.segments!==2)fail++;
// --- Cover crop mapping ---
const c1=AW.coverPoint({x:0.5,y:0.5},true,640,480,960,540);
const c2=AW.coverPoint({x:0.2,y:0},true,640,480,960,540);
const c3=AW.coverPoint({x:0.25,y:0.5},false,1280,720,960,540);
console.log('cover 4:3 center',c1,'top mirrored',c2,'16:9',c3);
if(c1.x!==480||c1.y!==270)fail++;
if(Math.round(c2.x)!==768||Math.round(c2.y)!==-90)fail++;
if(c3.x!==240||c3.y!==270)fail++;
// --- Smoothing lag and interpolation ---
const sm=new AW.PointSmoother();sm.push({x:0,y:0});
const fast=sm.push({x:200,y:0});
console.log('smoother fast jump ->',Math.round(fast.x),'of 200');
if(fast.x<170)fail++;
const interp=AW.interpolate({x:0,y:0},{x:70,y:0},7);
if(interp.length!==10||interp[9].x!==70)fail++;
console.log(fail?('FAILURES '+fail):'ALL AIRWRITING TESTS PASS');
process.exit(fail?1:0);
