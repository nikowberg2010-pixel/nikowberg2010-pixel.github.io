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
process.exit(fail?1:0);
