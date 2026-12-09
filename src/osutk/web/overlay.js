"use strict";
// Polls the local server only. Use as an OBS "Browser source": http://127.0.0.1:8727/overlay (420 x 140, transparent).
// With `osutk serve --tosu`, the server relays tosu's local WebSocket and this switches to live figures while playing.
const SPECTRUM = [[0.1,"#4290fb"],[1.25,"#4fc0ff"],[2,"#4fffd5"],[2.5,"#7cff4f"],[3.3,"#f6f05c"],[4.2,"#ff8068"],[4.9,"#ff4e6f"],[5.8,"#c645b8"],[6.7,"#6563de"],[7.7,"#18158e"],[9,"#000000"]];
function starColor(s){if(s==null)return"#85858b";if(s<=SPECTRUM[0][0])return SPECTRUM[0][1];
  for(let i=1;i<SPECTRUM.length;i++){const[a,ca]=SPECTRUM[i-1],[b,cb]=SPECTRUM[i];if(s<=b){const t=(s-a)/(b-a);
  return"#"+[1,3,5].map(j=>{const p=parseInt(ca.slice(j,j+2),16),q=parseInt(cb.slice(j,j+2),16);return Math.round(p+(q-p)*t).toString(16).padStart(2,"0")}).join("")}}return"#000000"}
const $=id=>document.getElementById(id);
const set=(id,v)=>{$(id).textContent=v};
let live=false,session="–";
async function tickLocal(){
  try{
    const d=await (await fetch("/api/overlay",{cache:"no-store"})).json();
    session=d.session?`${d.session.plays} plays`:"–";
    if(live)return;
    if(d.latest){const l=d.latest;
      set("ov-title",`${l.artist||"Unknown"} - ${l.title||l.beatmap_md5}`);
      set("ov-sub",`[${l.version||"?"}] ${l.stars?l.stars.toFixed(2)+" stars":""} ${l.mods_str!=="NM"?"+"+l.mods_str:""}`);
      $("ov-dot").style.background=starColor(l.stars);
      set("k1","Last");set("ov-acc",(l.accuracy*100).toFixed(2)+"%");
      set("k2","Grade");set("ov-grade",l.grade);
      set("k3","Combo");set("ov-combo",l.max_combo+"x");
      set("k4","Session");set("ov-session",session);
    }
  }catch(e){/* server not running; keep last values */}
}
async function tickLive(){
  try{
    const d=await (await fetch("/api/overlay/live",{cache:"no-store"})).json();
    if(!d.enabled){return false}
    const s=d.live, fresh=d.connected&&s&&d.age_s!=null&&d.age_s<5;
    const playing=fresh&&(s.state===2||s.state_name==="play");
    if(fresh&&s.map.title){
      set("ov-title",`${s.map.artist||"Unknown"} - ${s.map.title}`);
      set("ov-sub",`[${s.map.version||"?"}] ${s.map.stars?s.map.stars.toFixed(2)+" stars":""} ${s.play.mods&&s.play.mods!=="NM"?"+"+s.play.mods:""} · live`);
      $("ov-dot").style.background=starColor(s.map.stars);
    }
    live=playing;
    if(playing){const p=s.play;
      set("k1","Acc");set("ov-acc",p.accuracy!=null?p.accuracy.toFixed(2)+"%":"–");
      set("k2","Combo");set("ov-grade",(p.combo??0)+"x");
      set("k3","pp");set("ov-combo",p.pp!=null?p.pp.toFixed(0):"–");
      set("k4","Misses");set("ov-session",p.misses??0);
    }
    return true;
  }catch(e){return true}
}
tickLocal();setInterval(tickLocal,3000);
(async()=>{if(await tickLive())setInterval(tickLive,500)})();
