"use strict";
const $=id=>document.getElementById(id);
let data=window.ARENA;
const el=(tag,value)=>{const n=document.createElement(tag);n.textContent=value;return n};
function row(parent,values){
  const tr=document.createElement("tr");
  for(const v of values){const td=document.createElement("td");td.append(v);tr.append(td)}
  $(parent).append(tr);
}
function label(text,detail){const d=el("strong",text);d.append(el("small",detail));return d}
function board(mode){
  $("board").replaceChildren();
  for(const k of ["overall","open"]) $(k).setAttribute("aria-pressed",String(k===mode));
  data[mode].forEach((p,i)=>{
    const n=p.wins+p.losses;
    const name=label(p.id,p.author+" · v"+p.version);
    if(p.source && /^https:\/\/github\.com\//.test(p.source)){
      const a=el("a"," 源码 ↗");a.href=p.source;name.append(a);
    }
    row("board",[String(i+1).padStart(2,"0"),name,p.track==="open"?"开源":"闭源",p.elo.toFixed(1),p.wins+" / "+p.losses,n?(100*p.wins/n).toFixed(1)+"%":"—",p.stalls]);
  });
}
const mapName=m=>m==="XNewHghts.MAP"?"新高度":m.replace(".MAP","");
function matches(){
  $("games").replaceChildren();
  data.games.forEach((g,i)=>{
    if($("maps").value && $("maps").value!==g.map)return;
    const win=g.reason==="victory"?g.players[0]:g.reason==="defeat"?g.players[1]:null;
    const result=el("span",win || (g.reason==="stalemate"?"僵局":"未计分"));
    if(win)result.className="win";
    let file="未公开";
    if(g.file && /^matches\/[0-9TZ]+\/[0-9]+\/match\.jsonl\.gz$/.test(g.file)){
      file=el("a","下载 ↓");file.href=g.file;file.download="arena-"+i+".jsonl.gz";file.title=g.sha256;
    }
    row("games",[i+1,label(mapName(g.map),g.seed),...g.players,result,g.tick,file]);
  });
}
function monthly(){
 const m=data.months[$("month").value];
 $("seasonRows").replaceChildren();
 m.rows.filter(r=>$("open").getAttribute("aria-pressed")!=="true"||r.track==="open").forEach((p,i)=>row("seasonRows",[i+1,label(p.bot,"v"+p.version),p.track==="open"?"开源":"闭源",p.elo.toFixed(1),p.wins+" / "+p.losses,p.stalls]));
 $("monthEvents").textContent="本月 "+m.events+" 场赛事 · "+m.games+" 局 · 按 UTC 自然月计分";
}
function display(){
 const mode=$("open").getAttribute("aria-pressed")==="true"?"open":"overall";
 const map=$("maps").value;
 $("metrics").replaceChildren();
 $("maps").replaceChildren();
 $("maps").add(new Option("全部地图",""));
 $("month").replaceChildren();
 $("date").textContent=(data.pr?"PR #"+data.pr+" / ":data.category==="weekly"?"WEEKLY / ":"ARENA / ")+data.season.slice(0,8)+" UTC · "+data.seed;
 for(const [k,n] of [["参赛选手",data.overall.length],["开源选手",data.open.length],["对局",data.games.length],["僵局",data.games.filter(g=>g.reason==="stalemate").length]]){
 const box=el("span",k);box.append(el("strong",n));$("metrics").append(box)}
 for(const m of new Set(data.games.map(g=>g.map)))$("maps").add(new Option(mapName(m),m));
 $("maps").onchange=matches;
 for(const k of ["overall","open"])$(k).onclick=()=>board(k);
 if(map && data.games.some(g=>g.map===map))$("maps").value=map;
 else $("maps").value="";
 board(mode);matches();
 if(data.months && Object.keys(data.months).length){
  $("seasonPanel").hidden=false;
  for(const m of Object.keys(data.months).sort().reverse())$("month").add(new Option(m.slice(0,4)+" / "+m.slice(4),m));
  $("month").value=Object.keys(data.months).sort().reverse()[0];
  $("month").onchange=monthly;
  for(const k of ["overall","open"])$(k).onclick=()=>{board(k);monthly()};
  monthly();
 }
}
if(data)display();
else $("note").textContent="本赛季尚未发布成绩。";
async function refresh(){
 try{
   const res=await fetch("data.js?v="+Math.floor(Date.now()/60000),{cache:"no-store"});
   if(!res.ok)throw Error();
   const raw=(await res.text()).trim();
   if(!raw.startsWith("window.ARENA=")||!raw.endsWith(";"))throw Error();
   const next=JSON.parse(raw.slice(13,-1));
   if(!data || next.season>=data.season){
     if(JSON.stringify(next)!==JSON.stringify(data)){data=next;display()}
   }
   $("refresh").textContent="已检查 "+new Date().toLocaleTimeString()+" · 每分钟检查一次 · 换边对局完成后计分";
 }catch{$("refresh").textContent="暂未获取最新赛果，保留上次排名，稍后自动重试"}
}
if(typeof location!=="undefined" && /^https?:$/.test(location.protocol)){
 refresh();setInterval(refresh,60000);
}
