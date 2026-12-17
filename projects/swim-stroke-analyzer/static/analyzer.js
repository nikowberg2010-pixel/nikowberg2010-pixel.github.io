
// Swim Stroke Analyzer original analysis logic.
// MediaPipe Pose supplies pretrained landmarks. Stroke phase, metrics, and feedback here are original.
(function(global){"use strict";
const IDX={nose:0,leftEar:7,rightEar:8,leftShoulder:11,rightShoulder:12,leftElbow:13,rightElbow:14,leftWrist:15,rightWrist:16,leftHip:23,rightHip:24,leftKnee:25,rightKnee:26,leftAnkle:27,rightAnkle:28};
function dist(a,b){return Math.hypot(a.x-b.x,a.y-b.y)}
function angle(a,b,c){const v1={x:a.x-b.x,y:a.y-b.y},v2={x:c.x-b.x,y:c.y-b.y};const m=Math.hypot(v1.x,v1.y)*Math.hypot(v2.x,v2.y)||1;return Math.acos(Math.max(-1,Math.min(1,(v1.x*v2.x+v1.y*v2.y)/m)))*180/Math.PI}
function clamp(v,a,b){return Math.max(a,Math.min(b,v))}
function phaseFor(wrist,shoulder,prevVy){
  const dy=wrist.y-shoulder.y;
  if(dy<-0.08) return "recovery";
  if(dy>0.10) return "pull";
  return prevVy<0?"recovery":"catch";
}
class StrokeAnalyzer{
 constructor(){this.reset()}
 reset(){this.samples=[];this.events=[];this.lastPhase={left:null,right:null};this.lastWrist={};this.strokeTimes=[];this.leftCount=0;this.rightCount=0;this.startTime=null;this.lastTime=null}
 addFrame(lm,t){
  if(!lm||lm.length<29) return null;
  if(this.startTime===null)this.startTime=t;
  const dt=this.lastTime===null?0:Math.max(0.001,t-this.lastTime);this.lastTime=t;
  const ls=lm[IDX.leftShoulder],rs=lm[IDX.rightShoulder],lw=lm[IDX.leftWrist],rw=lm[IDX.rightWrist];
  const le=lm[IDX.leftElbow],re=lm[IDX.rightElbow],nose=lm[IDX.nose];
  const shoulderMid={x:(ls.x+rs.x)/2,y:(ls.y+rs.y)/2};
  const hipMid={x:(lm[IDX.leftHip].x+lm[IDX.rightHip].x)/2,y:(lm[IDX.leftHip].y+lm[IDX.rightHip].y)/2};
  const bodyRoll=clamp(Math.atan2(rs.y-ls.y,Math.max(0.01,Math.abs(rs.x-ls.x)))*180/Math.PI,-75,75);
  const headOffset=(nose.y-shoulderMid.y);
  const headPosition=headOffset<-0.12?"high":headOffset>0.08?"low":"neutral";
  const leftElbow=angle(ls,le,lw),rightElbow=angle(rs,re,rw);
  const sides=[["left",lw,ls],["right",rw,rs]];
  for(const [side,wrist,shoulder] of sides){
    const prev=this.lastWrist[side];const vy=prev&&dt?(wrist.y-prev.y)/dt:0;
    const phase=phaseFor(wrist,shoulder,vy);
    // A stroke is counted when recovery transitions into catch/pull, like hand entry.
    if(this.lastPhase[side]==="recovery"&&phase!=="recovery"){
      const last=this.strokeTimes[this.strokeTimes.length-1];
      if(!last||t-last>0.35){
        this.strokeTimes.push(t);this.events.push({t,side,type:"hand_entry"});
        if(side==="left")this.leftCount++;else this.rightCount++;
      }
    }
    this.lastPhase[side]=phase;this.lastWrist[side]={x:wrist.x,y:wrist.y};
  }
  const m=this.metrics(t);
  const sample={t,leftPhase:this.lastPhase.left,rightPhase:this.lastPhase.right,bodyRoll,headPosition,headOffset,leftElbow,rightElbow,strokeRate:m.strokeRate,strokeCount:m.strokeCount,symmetry:m.symmetry};
  this.samples.push(sample);if(this.samples.length>5000)this.samples.shift();
  return {...sample,...m,feedback:this.feedback(sample,m)};
 }
 metrics(t){
  const recent=this.strokeTimes.filter(x=>t-x<=20);
  let strokeRate=0;
  if(recent.length>=2){const span=recent[recent.length-1]-recent[0];strokeRate=span>0?60*(recent.length-1)/span:0}
  const total=this.leftCount+this.rightCount;
  const symmetry=total?100*(1-Math.abs(this.leftCount-this.rightCount)/total):100;
  const elapsed=this.startTime===null?0:Math.max(0,t-this.startTime);
  return {strokeCount:total,leftCount:this.leftCount,rightCount:this.rightCount,strokeRate,elapsed,symmetry,cycleTime:strokeRate?120/strokeRate:0};
 }
 feedback(s,m){
  const tips=[];
  if(Math.abs(s.bodyRoll)<12)tips.push("Add a little more body roll so recovery clears the water.");
  else if(Math.abs(s.bodyRoll)>55)tips.push("Body roll looks high. Keep the hips steadier.");
  else tips.push("Body roll is in a useful range.");
  if(s.headPosition==="high")tips.push("Head looks high. Try eyes down and a neutral neck.");
  else if(s.headPosition==="low")tips.push("Head looks buried. Keep a neutral line, not tucked hard.");
  else tips.push("Head position looks neutral.");
  const elbow=(s.leftElbow+s.rightElbow)/2;
  if(elbow>165)tips.push("Arms look very straight. Try an earlier forearm catch.");
  else if(elbow<75)tips.push("Elbows look very bent. Reach longer before the pull.");
  else tips.push("Elbow angle is in a reasonable catch range.");
  if(m.symmetry<80&&m.strokeCount>=6)tips.push("Left and right stroke counts are uneven. Check breathing side balance.");
  if(m.strokeRate>0&&m.strokeRate<45)tips.push("Stroke rate is low. Add tempo without shortening the stroke.");
  if(m.strokeRate>95)tips.push("Stroke rate is high. Check distance per stroke before spinning faster.");
  return tips;
 }
 summary(poolLengthMeters,lapTimeSeconds){
  const m=this.metrics(this.lastTime||0);
  const distance=poolLengthMeters>0?poolLengthMeters:0;
  const time=lapTimeSeconds>0?lapTimeSeconds:m.elapsed;
  return {...m,poolLengthMeters:distance,lapTimeSeconds:time,distancePerStroke:m.strokeCount&&distance?distance/m.strokeCount:0,pacePer100:distance&&time?time*100/distance:0,speed:distance&&time?distance/time:0};
 }
}
function splitCalculator(distanceMeters,totalSeconds,splitMeters){
 const n=Math.max(1,Math.round(distanceMeters/splitMeters));const each=totalSeconds/n;
 return Array.from({length:n},(_,i)=>({split:i+1,distance:Math.min(distanceMeters,(i+1)*splitMeters),splitTime:each,cumulative:each*(i+1)}));
}
function syntheticPose(t,rateSpm=72){
 // 33 landmarks, side/front hybrid synthetic swimmer for demo and tests.
 const lm=Array.from({length:33},()=>({x:.5,y:.5,z:0,visibility:1}));
 const cycle=120/rateSpm;const ph=(t%cycle)/cycle*Math.PI*2;
 const roll=Math.sin(ph)*0.035;
 lm[IDX.nose]={x:.38,y:.43+Math.sin(ph*2)*.005,z:0};lm[IDX.leftEar]={x:.40,y:.44,z:0};lm[IDX.rightEar]={x:.42,y:.44,z:0};
 lm[IDX.leftShoulder]={x:.44,y:.48-roll,z:0};lm[IDX.rightShoulder]={x:.50,y:.48+roll,z:0};
 const lwA=ph,rwA=ph+Math.PI;
 function arm(shoulder,ang,forward){
   const wrist={x:shoulder.x+Math.cos(ang)*.20+(forward?.03:-.03),y:shoulder.y+Math.sin(ang)*.17,z:0};
   const elbow={x:(shoulder.x+wrist.x)/2+.025,y:(shoulder.y+wrist.y)/2-.045,z:0};
   return [elbow,wrist];
 }
 [lm[IDX.leftElbow],lm[IDX.leftWrist]]=arm(lm[IDX.leftShoulder],lwA,true);
 [lm[IDX.rightElbow],lm[IDX.rightWrist]]=arm(lm[IDX.rightShoulder],rwA,false);
 lm[IDX.leftHip]={x:.58,y:.53,z:0};lm[IDX.rightHip]={x:.62,y:.53,z:0};
 lm[IDX.leftKnee]={x:.74,y:.55+Math.sin(ph*3)*.02,z:0};lm[IDX.rightKnee]={x:.74,y:.57+Math.sin(ph*3+Math.PI)*.02,z:0};
 lm[IDX.leftAnkle]={x:.88,y:.56+Math.sin(ph*3+.6)*.035,z:0};lm[IDX.rightAnkle]={x:.88,y:.58+Math.sin(ph*3+Math.PI+.6)*.035,z:0};
 return lm;
}
const api={IDX,angle,StrokeAnalyzer,splitCalculator,syntheticPose};
if(typeof module!=="undefined")module.exports=api;global.SwimAnalyzer=api;
})(typeof window!=="undefined"?window:globalThis);
