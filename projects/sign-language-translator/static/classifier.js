// Original rule based ASL fingerspelling classifier.
// Input: 21 MediaPipe hand landmarks {x,y,z}. Output {label, confidence, features}.
// MediaPipe supplies pretrained landmark detection. This classifier logic is original.
(function(global){
"use strict";
function d(a,b){return Math.hypot(a.x-b.x,a.y-b.y);}
function angle(a,b,c){var v1={x:a.x-b.x,y:a.y-b.y},v2={x:c.x-b.x,y:c.y-b.y};var m=Math.hypot(v1.x,v1.y)*Math.hypot(v2.x,v2.y)||1;return Math.acos(Math.max(-1,Math.min(1,(v1.x*v2.x+v1.y*v2.y)/m)))*180/Math.PI;}
var FINGERS={thumb:[1,2,3,4],index:[5,6,7,8],middle:[9,10,11,12],ring:[13,14,15,16],pinky:[17,18,19,20]};
function features(lm){
  var wrist=lm[0], scale=d(wrist,lm[9])||1;
  // Normalize relative to wrist and hand scale (wrist to middle knuckle).
  var n=lm.map(function(p){return {x:(p.x-wrist.x)/scale,y:(p.y-wrist.y)/scale,z:((p.z||0)-(wrist.z||0))/scale};});
  var ext={},curl={},tipDist={};
  Object.keys(FINGERS).forEach(function(name){
    var ids=FINGERS[name],mcp=lm[ids[0]],pip=lm[ids[1]],dip=lm[ids[2]],tip=lm[ids[3]];
    var straight=angle(mcp,pip,tip); // near 180 when straight
    var reach=d(wrist,tip)/scale, pipReach=d(wrist,pip)/scale;
    curl[name]=Math.max(0,Math.min(1,(180-straight)/130));
    tipDist[name]=reach;
    if(name==="thumb"){
      ext[name]=(d(tip,lm[5])/scale>0.55 && straight>120);
    }else{
      ext[name]=(reach>pipReach*1.12 && straight>135);
    }
  });
  var half={};
  ["index","middle","ring","pinky"].forEach(function(name){
    half[name]=!ext[name] && curl[name]>0.18 && curl[name]<0.78 && tipDist[name]>0.95;
  });
  var spread=d(lm[8],lm[12])/scale;
  var pinch=d(lm[4],lm[8])/scale;
  var thumbIndexMcp=d(lm[4],lm[5])/scale;
  var thumbMiddle=d(lm[4],lm[10])/scale;
  var thumbAcross=d(lm[4],lm[13])/scale;
  var thumbUp=(lm[4].y<lm[5].y-0.08*scale && ext.thumb);
  var thumbOut=(Math.abs(lm[4].x-lm[5].x)/scale>0.55);
  var pointAngle=Math.atan2(lm[5].y-lm[8].y,lm[8].x-lm[5].x)*180/Math.PI; // 90 up, 0 right, -90 down
  var palmWidth=d(lm[5],lm[17])/scale;
  return {n:n,ext:ext,curl:curl,half:half,tipDist:tipDist,spread:spread,pinch:pinch,
    thumbIndexMcp:thumbIndexMcp,thumbMiddle:thumbMiddle,thumbAcross:thumbAcross,
    thumbUp:thumbUp,thumbOut:thumbOut,pointAngle:pointAngle,palmWidth:palmWidth,scale:scale};
}
function classify(lm,history){
  if(!lm||lm.length<21)return {label:"",confidence:0,features:null};
  var f=features(lm),e=f.ext;
  var bits=[e.thumb,e.index,e.middle,e.ring,e.pinky].map(function(v){return v?1:0;}).join("");
  var label="",conf=0.72;
  // Common signs first where shape is distinctive.
  if(bits==="11001"){label="I LOVE YOU";conf=0.94;}
  else if(bits==="11111"){
    var motion=motionLabel(history);
    if(motion==="HELLO"){label="HELLO";conf=0.9;}
    else if(motion==="PLEASE"){label="PLEASE";conf=0.82;}
    else if(motion==="THANK YOU"){label="THANK YOU";conf=0.82;}
    else {label="B";conf=0.8;} // open flat hand held still reads as B in fingerspelling
  }
  else if(bits==="10001"){label="Y";conf=0.93;}
  else if(bits==="11000"){label=f.pinch<0.45?"F":"L";conf=0.9;}
  else if(bits==="01100"){
    if(f.pointAngle<-35)label="P";
    else if(Math.abs(f.pointAngle)<35)label="H";
    else label=f.spread>0.42?"V":"U";
    conf=0.88;
  }
  else if(bits==="11100"){label=f.pointAngle<-35?"P":"W";conf=0.88;}
  else if(bits==="01110"){label="W";conf=0.9;}
  else if(bits==="01000"){
    if(f.pointAngle<-35)label="Q";
    else if(Math.abs(f.pointAngle)<35)label="G";
    else label="D";
    conf=0.86;
  }
  else if(bits==="00001"){label="I";conf=0.9;}
  else if(bits==="01001"){label="R";conf=0.55;} // crossed fingers hard from landmarks alone
  else if(bits==="01111"){label="B";conf=0.9;}
  else if(bits==="00111"){label="F";conf=0.85;}
  else if(bits==="00000"){
    var motion2=motionLabel(history);
    if(motion2==="YES"){label="YES";conf=0.84;}
    else if(f.half.index&&f.half.middle&&f.half.ring&&f.half.pinky){label="C";conf=0.84;}
    else if(f.thumbUp||f.thumbIndexMcp>0.75){label="A";conf=0.82;}
    else if(f.thumbAcross<0.55){label="S";conf=0.68;}
    else if(f.thumbMiddle<0.5){label="T";conf=0.66;}
    else {label="A";conf=0.62;}
  }
  else if(bits==="10000"){label=f.thumbUp?"A":"S";conf=0.7;}
  else if(bits==="00100"){label="D";conf=0.55;}
  else if(bits==="00011"){label="M";conf=0.5;}
  else if(bits==="00110"){label="N";conf=0.5;}
  else {
    // Fallbacks by count of extended fingers.
    var count=bits.split("1").length-1;
    if(f.half.index&&f.half.middle&&f.half.ring&&f.half.pinky){label="C";conf=0.78;}
    else if(count>=4){label="B";conf=0.7;}
    else if(count===3){label="W";conf=0.62;}
    else if(count===2){label="V";conf=0.6;}
    else if(count===1){label="D";conf=0.58;}
    else {label="A";conf=0.55;}
  }
  // Motion letters override static I and U shapes.
  var m=motionLabel(history);
  if(label==="I"&&m==="J"){label="J";conf=0.8;}
  if((label==="D"||label==="G")&&m==="Z"){label="Z";conf=0.78;}
  if(label==="V"&&m==="NO"){label="NO";conf=0.8;}
  return {label:label,confidence:conf,features:f,bits:bits};
}
function motionLabel(history){
  if(!history||history.length<8)return "";
  var pts=history.slice(-24);
  var xs=pts.map(function(p){return p.x;}),ys=pts.map(function(p){return p.y;});
  var xRange=Math.max.apply(null,xs)-Math.min.apply(null,xs);
  var yRange=Math.max.apply(null,ys)-Math.min.apply(null,ys);
  var turns=0,prev=0;
  for(var i=1;i<xs.length;i++){var s=Math.sign(xs[i]-xs[i-1]);if(s&&prev&&s!==prev)turns++;if(s)prev=s;}
  var yTurns=0;prev=0;
  for(var j=1;j<ys.length;j++){var sy=Math.sign(ys[j]-ys[j-1]);if(sy&&prev&&sy!==prev)yTurns++;if(sy)prev=sy;}
  var dx=xs[xs.length-1]-xs[0],dy=ys[ys.length-1]-ys[0];
  if(xRange>0.12&&turns>=2&&yRange<xRange*0.8)return "HELLO";
  if(yRange>0.08&&yTurns>=2&&xRange<yRange)return "YES";
  if(xRange>0.08&&yRange>0.08&&turns>=2&&yTurns>=2)return "PLEASE";
  if(dy>0.14&&Math.abs(dx)<0.1)return "THANK YOU";
  if(yRange>0.1&&dy>0.05&&xRange>0.05)return "J";
  if(xRange>0.14&&yRange>0.06&&turns>=1)return "Z";
  return "";
}
// Smoothing and debounce: emit a label only after it is stable, then require a gap or change.
function Smoother(holdFrames){
  this.hold=holdFrames||10;this.current="";this.count=0;this.lastEmitted="";this.gap=0;
}
Smoother.prototype.push=function(label,confidence){
  if(!label||confidence<0.55){this.gap++;if(this.gap>8){this.lastEmitted="";this.current="";this.count=0;}return "";}
  this.gap=0;
  if(label===this.current)this.count++;else{this.current=label;this.count=1;}
  if(this.count>=this.hold&&label!==this.lastEmitted){this.lastEmitted=label;return label;}
  return "";
};
global.SignClassifier={classify:classify,features:features,motionLabel:motionLabel,Smoother:Smoother};
if(typeof module!=="undefined"&&module.exports)module.exports=global.SignClassifier;
})(typeof window!=="undefined"?window:globalThis);
