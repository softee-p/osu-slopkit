"use strict";
// Polls the local server only. Use as an OBS "Browser source": http://127.0.0.1:8727/overlay (420 x 140, transparent).
const SPECTRUM = [[0.1,"#4290fb"],[1.25,"#4fc0ff"],[2,"#4fffd5"],[2.5,"#7cff4f"],[3.3,"#f6f05c"],[4.2,"#ff8068"],[4.9,"#ff4e6f"],[5.8,"#c645b8"],[6.7,"#6563de"],[7.7,"#18158e"],[9,"#000000"]];
function starColor(s){if(s==null)return"#85858b";if(s<=SPECTRUM[0][0])return SPECTRUM[0][1];
  for(let i=1;i<SPECTRUM.length;i++){const[a,ca]=SPECTRUM[i-1],[b,cb]=SPECTRUM[i];if(s<=b){const t=(s-a)/(b-a);
  return"#"+[1,3,5].map(j=>{const p=parseInt(ca.slice(j,j+2),16),q=parseInt(cb.slice(j,j+2),16);return Math.round(p+(q-p)*t).toString(16).padStart(2,"0")}).join("")}}return"#000000"}
const $=id=>document.getElementById(id);
async function tick(){
  try{
    const d=await (await fetch("/api/overlay",{cache:"no-store"})).json();
    if(d.latest){const l=d.latest;
      $("ov-title").textContent=`${l.artist||"Unknown"} - ${l.title||l.beatmap_md5}`;
      $("ov-sub").textContent=`[${l.version||"?"}] ${l.stars?l.stars.toFixed(2)+" stars":""} ${l.mods_str!=="NM"?"+"+l.mods_str:""}`;
      $("ov-dot").style.background=starColor(l.stars);
      $("ov-acc").textContent=(l.accuracy*100).toFixed(2)+"%";
      $("ov-grade").textContent=l.grade;
      $("ov-combo").textContent=l.max_combo+"x";
      $("ov-session").textContent=d.session?`${d.session.plays} plays`:"–";
    }
  }catch(e){/* server not running; keep last values */}
}
tick();setInterval(tick,3000);
