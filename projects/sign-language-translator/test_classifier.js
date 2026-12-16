const C=require('./static/classifier.js');
// Synthetic hand: wrist bottom, knuckles across, fingers extended up or curled into palm.
function pose(ext,opts={}){
  const lm=new Array(21); lm[0]={x:.5,y:.92,z:0};
  const mcpX={index:.40,middle:.48,ring:.56,pinky:.64};
  const ids={index:5,middle:9,ring:13,pinky:17};
  for(const name of ['index','middle','ring','pinky']){
    const b=ids[name],x=mcpX[name];
    lm[b]={x,y:.64,z:0};
    if(ext[name]==='half'){ // C shape, fingertips mid distance, bent
      lm[b+1]={x:x-.02,y:.47,z:0}; lm[b+2]={x:x+.03,y:.40,z:0}; lm[b+3]={x:x+.07,y:.46,z:0};
    }else if(ext[name]){
      const spread=(name==='index'&&opts.spread)?-.06:(name==='middle'&&opts.spread)?.06:0;
      lm[b+1]={x:x+spread*.4,y:.50,z:0}; lm[b+2]={x:x+spread*.7,y:.38,z:0}; lm[b+3]={x:x+spread,y:.26,z:0};
    }else{
      lm[b+1]={x,y:.56,z:0}; lm[b+2]={x:x+.02,y:.60,z:0}; lm[b+3]={x:x+.03,y:.66,z:0};
    }
  }
  if(ext.thumb){ // thumb out to the left and up
    lm[1]={x:.42,y:.78,z:0};lm[2]={x:.34,y:.70,z:0};lm[3]={x:.27,y:.60,z:0};lm[4]={x:.21,y:.48,z:0};
  }else{ // thumb tucked across palm
    lm[1]={x:.42,y:.78,z:0};lm[2]={x:.40,y:.72,z:0};lm[3]={x:.42,y:.68,z:0};lm[4]={x:.46,y:.66,z:0};
  }
  return lm;
}
const cases={
 A:pose({thumb:true}),
 B:pose({index:true,middle:true,ring:true,pinky:true}),
 C:pose({index:'half',middle:'half',ring:'half',pinky:'half'}),
 L:pose({thumb:true,index:true}),
 V:pose({index:true,middle:true},{spread:true}),
 W:pose({index:true,middle:true,ring:true}),
 Y:pose({thumb:true,pinky:true}),
 'I LOVE YOU':pose({thumb:true,index:true,pinky:true}),
};
let fail=0;
for(const [want,lm] of Object.entries(cases)){
  const r=C.classify(lm,[]);
  const ok=r.label===want; if(!ok)fail++;
  console.log(want,'->',r.label,Math.round(r.confidence*100)+'%',ok?'OK':'FAIL','bits',r.bits);
}
// Smoothing: stable label emits once
const s=new C.Smoother(5); let emitted=[];
for(let i=0;i<12;i++){const o=s.push('A',.9); if(o)emitted.push(o);}
console.log('smoother emitted',emitted);
if(emitted.length!==1)fail++;
// Upload processing path mock: frames array through classify+smoother like video loop
const frames=[cases.H||cases.L,cases.L,cases.L,cases.L,cases.L,cases.L,cases.L];
const s2=new C.Smoother(3); let text='';
for(const fr of frames){const r=C.classify(fr,[]); const o=s2.push(r.label,r.confidence); if(o)text+=o;}
console.log('mock upload transcript',text);
if(text!=='L')fail++;
process.exit(fail?1:0);
