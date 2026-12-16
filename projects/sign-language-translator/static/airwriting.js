// Original air writing letter recognizer.
// Input strokes: array of strokes, each an array of {x,y} points in any scale.
// Method: segment strokes into letters by horizontal gaps, normalize each letter,
// then template matching by chamfer distance against capital letter templates.
(function(global){
"use strict";
// Capital letter templates as polylines in a 0..1 box, y down.
var T={
A:[[[0,1],[.5,0],[1,1]],[[.25,.65],[.75,.65]]],
B:[[[0,0],[0,1]],[[0,0],[.6,0],[.85,.2],[.6,.48],[0,.48]],[[0,.48],[.65,.48],[.9,.72],[.65,1],[0,1]]],
C:[[[.9,.2],[.55,0],[.15,.25],[0,.55],[.15,.85],[.55,1],[.9,.8]]],
D:[[[0,0],[0,1]],[[0,0],[.55,0],[.95,.35],[.95,.65],[.55,1],[0,1]]],
E:[[[.9,0],[0,0],[0,1],[.9,1]],[[0,.5],[.7,.5]]],
F:[[[.9,0],[0,0],[0,1]],[[0,.5],[.7,.5]]],
G:[[[.9,.2],[.55,0],[.15,.25],[0,.55],[.15,.85],[.55,1],[.95,.85],[.95,.55],[.6,.55]]],
H:[[[0,0],[0,1]],[[1,0],[1,1]],[[0,.5],[1,.5]]],
I:[[[.5,0],[.5,1]],[[.2,0],[.8,0]],[[.2,1],[.8,1]]],
J:[[[.85,0],[.85,.75],[.6,1],[.25,.95],[.05,.7]]],
K:[[[0,0],[0,1]],[[.9,0],[0,.55],[.95,1]]],
L:[[[0,0],[0,1],[.9,1]]],
M:[[[0,1],[0,0],[.5,.55],[1,0],[1,1]]],
N:[[[0,1],[0,0],[1,1],[1,0]]],
O:[[[.5,0],[.9,.15],[1,.5],[.9,.85],[.5,1],[.1,.85],[0,.5],[.1,.15],[.5,0]]],
P:[[[0,1],[0,0],[.65,0],[.95,.25],[.65,.52],[0,.52]]],
Q:[[[.5,0],[.9,.15],[1,.5],[.9,.85],[.5,1],[.1,.85],[0,.5],[.1,.15],[.5,0]],[[.6,.7],[1,1]]],
R:[[[0,1],[0,0],[.65,0],[.95,.25],[.65,.52],[0,.52]],[[.5,.52],[.95,1]]],
S:[[[.9,.18],[.5,0],[.12,.22],[.2,.48],[.8,.58],[.88,.82],[.5,1],[.1,.82]]],
T:[[[0,0],[1,0]],[[.5,0],[.5,1]]],
U:[[[0,0],[0,.7],[.25,1],[.75,1],[1,.7],[1,0]]],
V:[[[0,0],[.5,1],[1,0]]],
W:[[[0,0],[.22,1],[.5,.35],[.78,1],[1,0]]],
X:[[[0,0],[1,1]],[[1,0],[0,1]]],
Y:[[[0,0],[.5,.45],[1,0]],[[.5,.45],[.5,1]]],
Z:[[[0,0],[1,0],[0,1],[1,1]]]
};
function sampleStroke(stroke,step){
  var pts=[];
  for(var i=0;i<stroke.length;i++){
    if(i===0){pts.push(stroke[0]);continue;}
    var a=stroke[i-1],b=stroke[i],dist=Math.hypot(b.x-a.x,b.y-a.y);
    var n=Math.max(1,Math.round(dist/step));
    for(var j=1;j<=n;j++)pts.push({x:a.x+(b.x-a.x)*j/n,y:a.y+(b.y-a.y)*j/n});
  }
  return pts;
}
function normalizePoints(pts){
  var xs=pts.map(function(p){return p.x;}),ys=pts.map(function(p){return p.y;});
  var minX=Math.min.apply(null,xs),maxX=Math.max.apply(null,xs);
  var minY=Math.min.apply(null,ys),maxY=Math.max.apply(null,ys);
  var w=Math.max(maxX-minX,1e-6),h=Math.max(maxY-minY,1e-6);
  var s=Math.max(w,h);
  // Preserve aspect ratio, center in unit box. Narrow letters like I stay narrow.
  return pts.map(function(p){return {x:(p.x-minX)/s+(1-w/s)/2,y:(p.y-minY)/s+(1-h/s)/2};});
}
var templatePoints={};
Object.keys(T).forEach(function(letter){
  var pts=[];
  T[letter].forEach(function(line){
    var stroke=line.map(function(p){return {x:p[0],y:p[1]};});
    pts=pts.concat(sampleStroke(stroke,0.04));
  });
  templatePoints[letter]=normalizePoints(pts);
});
function chamfer(a,b){
  function meanNearest(from,to){
    var sum=0;
    from.forEach(function(p){
      var best=1e9;
      to.forEach(function(q){var d=(p.x-q.x)*(p.x-q.x)+(p.y-q.y)*(p.y-q.y);if(d<best)best=d;});
      sum+=Math.sqrt(best);
    });
    return sum/from.length;
  }
  return (meanNearest(a,b)+meanNearest(b,a))/2;
}
function recognizeLetter(strokes){
  var pts=[];
  strokes.forEach(function(s){pts=pts.concat(sampleStroke(s,0.02));});
  if(pts.length<3)return [];
  var norm=normalizePoints(pts);
  // Thin to at most 220 points for speed.
  if(norm.length>220){var step=norm.length/220,thinned=[];for(var i=0;i<norm.length;i+=step)thinned.push(norm[Math.floor(i)]);norm=thinned;}
  var scored=Object.keys(T).map(function(letter){
    return {letter:letter,distance:chamfer(norm,templatePoints[letter])};
  }).sort(function(a,b){return a.distance-b.distance;});
  var weights=scored.map(function(s){return Math.exp(-s.distance*32);});
  var total=weights.reduce(function(a,b){return a+b;},0)||1;
  return scored.slice(0,3).map(function(s,i){
    return {letter:s.letter,confidence:weights[i]/total,distance:s.distance};
  });
}
// Group strokes into letters: a new letter starts when a stroke begins well
// to the right of everything drawn so far for the current letter.
function segmentStrokes(strokes){
  var clean=strokes.filter(function(s){return s&&s.length>1;});
  if(!clean.length)return [];
  var boxes=clean.map(function(s){
    var xs=s.map(function(p){return p.x;}),ys=s.map(function(p){return p.y;});
    return {stroke:s,minX:Math.min.apply(null,xs),maxX:Math.max.apply(null,xs),
            minY:Math.min.apply(null,ys),maxY:Math.max.apply(null,ys),
            cx:xs.reduce(function(a,b){return a+b;},0)/xs.length};
  });
  var allY=boxes.reduce(function(a,b){return Math.max(a,b.maxY-b.minY);},0)||1;
  boxes.sort(function(a,b){return a.cx-b.cx;});
  var letters=[],current=[boxes[0]],curMaxX=boxes[0].maxX,curMinX=boxes[0].minX;
  for(var i=1;i<boxes.length;i++){
    var b=boxes[i];
    var gap=b.minX-curMaxX;
    var width=Math.max(curMaxX-curMinX,allY*0.3);
    if(gap>Math.max(allY*0.22,width*0.35)){
      letters.push(current.map(function(x){return x.stroke;}));
      current=[b];curMaxX=b.maxX;curMinX=b.minX;
    }else{
      current.push(b);curMaxX=Math.max(curMaxX,b.maxX);curMinX=Math.min(curMinX,b.minX);
    }
  }
  letters.push(current.map(function(x){return x.stroke;}));
  return letters;
}
function recognizeWord(strokes){
  var segments=segmentStrokes(strokes);
  var letters=segments.map(function(seg){return recognizeLetter(seg);});
  var word=letters.map(function(top){return top.length?top[0].letter:"?";}).join("");
  return {word:word,letters:letters,segments:segments.length};
}
var DICTIONARY=["HELLO","WORLD","THANK","PLEASE","YES","NO","LOVE","SIGN","HAND","AIR","WRITE","LETTER","WORD","SCHOOL","FRIEND","FAMILY","HAPPY","GOOD","GREAT","LEARN","TEACH","HELP","NAME","HOME","TEAM","PLAY","WIN","GOAL","SPACE","ROCKET","PILOT","FLY","JET","EARTH","STAR","MOON","LIGHT","WATER","FIRE","TIME","TODAY","TOMORROW"];
function editDistance(a,b){
  var dp=[];for(var i=0;i<=a.length;i++){dp.push([i]);for(var j=1;j<=b.length;j++)dp[i].push(i===0?j:0);}
  for(var x=1;x<=a.length;x++)for(var y=1;y<=b.length;y++)
    dp[x][y]=Math.min(dp[x-1][y]+1,dp[x][y-1]+1,dp[x-1][y-1]+(a[x-1]===b[y-1]?0:1));
  return dp[a.length][b.length];
}
function suggestWord(word){
  if(!word||DICTIONARY.indexOf(word)>=0)return "";
  var best="",bestDist=3;
  DICTIONARY.forEach(function(w){
    if(Math.abs(w.length-word.length)>2)return;
    var d=editDistance(word,w);
    if(d<bestDist){bestDist=d;best=w;}
  });
  return bestDist<=2?best:"";
}
// One coordinate system everywhere: screen coordinates, left to right as the
// user sees them. MediaPipe landmark x is camera coordinates. In mirrored
// selfie view the video is flipped, so a landmark at camera x 0.2 appears on
// screen at x 0.8, and the trail must use that same screen x to sit under
// the fingertip. Mouse and touch already report screen coordinates.
function screenPoint(point,mirror,width,height){
  return {x:(mirror?1-point.x:point.x)*width,y:point.y*height};
}
global.AirWriting={recognizeLetter:recognizeLetter,recognizeWord:recognizeWord,screenPoint:screenPoint,
  segmentStrokes:segmentStrokes,suggestWord:suggestWord,templates:T};
if(typeof module!=="undefined"&&module.exports)module.exports=global.AirWriting;
})(typeof window!=="undefined"?window:globalThis);
