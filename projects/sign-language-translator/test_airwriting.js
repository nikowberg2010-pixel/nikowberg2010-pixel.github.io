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
process.exit(fail?1:0);
