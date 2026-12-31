"use strict";
const $=id=>document.getElementById(id), canvas=$("radar"), ctx=canvas.getContext("2d");
let data, key=sessionStorage.getItem("seat")||"", selected=[], objects=[],lastResult="",lastSeason="",lastBattle="";
const mapName=m=>m==="XNewHghts.MAP"?"新高度":(m||"").replace(".MAP","");
function say(s){$("notice").textContent=s}
function options(id,items){
 const e=$(id),old=e.value;
 if(e.dataset.last===JSON.stringify(items))return;
 e.dataset.last=JSON.stringify(items);e.replaceChildren();
 for(const [v,t] of items)e.add(new Option(t,v));
 if(items.some(([v])=>v===old))e.value=old;
}
async function api(path,d){
 const r=await fetch("/"+path,{method:d?"POST":"GET",headers:{"X-Player":key,"Content-Type":"application/json"},body:d?JSON.stringify(d):undefined});
 const out=await r.json();if(!r.ok)throw Error(out.error||r.status);return out;
}
let transform,zoom=1;
$("zoom").onclick=()=>{zoom=zoom===1?1.55:1;$("zoom").textContent=zoom===1?"放大战场":"显示全图";draw(data.state)};
const flags={early_tank_loss:"前期坦克耗尽",no_factory_observed:"未观察到重工",construction_yard_lost:"建造厂失守",production_idle:"资金充足但车辆停产",review_engagement:"需复盘交火"};
function draw(state){
 const sides=state.sides||[],own=sides[0], human=!!data?.owner;
 objects=[];ctx.fillStyle="#0a2132";ctx.fillRect(0,0,900,660);
 ctx.strokeStyle="#193c53";ctx.lineWidth=1;
 for(let i=-900;i<1000;i+=44){for(const k of [-1,1]){ctx.beginPath();ctx.moveTo(i+450,0);ctx.lineTo(i+450+k*990,660);ctx.stroke()}}
 $("splash").hidden=!!own;
 if(!own){$("a").textContent="A · 青色";$("b").textContent="B · 橙色";return}
 const list=[...own.units,...(sides[1]?.units||own.contacts||[])];
 const center=data.event.game?.map||data.event.map||$("map").value;
 const span=({"XNewHghts.MAP":126,"XHailMary.MAP":180,"XMP29U2.MAP":143,"BldFeud.MAP":130})[center]||180;
 transform=(x,y)=>[450+(x-y)*390*zoom/span,330+(x+y-span)*300*zoom/span];
 if(human)for(const [txt,c] of [["我方",state.home],["对方",state.goal]]){
 const [x,y]=transform(...c);ctx.fillStyle="#819899";ctx.font="18px sans-serif";ctx.fillText(txt,x+12,y-12)}
 for(const u of list){
 const [x,y]=transform(u.x,u.y),team=human?(u.owner==="Player"?0:u.owner==="enemy"?1:2):(own.units.includes(u)?0:1);
 objects.push({x,y,u,team});
 ctx.fillStyle=["#6de8d2","#ff9e61","#70848a"][team];ctx.strokeStyle="#091419";
 ctx.beginPath();
 const kind=u.category.toLowerCase();
 if(kind==="infantry")ctx.arc(x,y,4,0,7);
 else if(kind==="building"||kind==="defense")ctx.rect(x-8,y-8,16,16);
 else{ctx.moveTo(x,y-8);ctx.lineTo(x+7,y);ctx.lineTo(x,y+8);ctx.lineTo(x-7,y);ctx.closePath()}
 ctx.fill();ctx.stroke();
 if(["NACNST","SMCV","NAWEAP"].includes(u.type_name)){ctx.font="bold 14px sans-serif";ctx.fillText(({NACNST:"基地",SMCV:"基地车",NAWEAP:"重工"})[u.type_name],x+9,y-9)}
 if(selected.includes(u.id)){ctx.strokeStyle="#e7ff82";ctx.beginPath();ctx.arc(x,y,12,0,7);ctx.stroke()}
 }
 const summary=(i,s)=>[human?"我方":data.event.players?.[i],s.units.length+" 个对象","$"+s.house.credits].join(" · ");
 $("a").textContent=summary(0,own);
 $("b").textContent=human?"视野内 "+own.contacts.filter(c=>c.owner==="enemy").length+" 个敌方对象":sides[1]?summary(1,sides[1]):"";
}
function row(parent,...items){const el=document.createElement("div");el.className="row";items.forEach((x,i)=>{const n=document.createElement(i===items.length-1?"strong":"span");n.textContent=x;el.append(n)});$(parent).append(el)}
function render(){
 const d=data,s=d.state||{},ev=d.event||{};
 $("link").textContent=d.busy?"比赛进行中":d.status==="error"?"比赛异常":"已连接";
 if(!$("left").options.length){options("map",d.maps.map(m=>[m,mapName(m)]));for(const k of ["left","right"])options(k,d.players.map(p=>[p,p]));$("right").selectedIndex=1}
 $("next").textContent="下次周赛 "+new Date(d.next).toLocaleString()+" · 需保持服务运行";
 document.querySelectorAll("#modes button,aside>label select,aside>.pair select").forEach(b=>b.disabled=d.busy);
 $("title").textContent=ev.kind&&(d.busy||s.sides?.length)?[mapName(ev.game?.map||ev.map),ev.players.join(" / "),ev.total?ev.index+" / "+ev.total:""].join("　"):"战术观战台";
 $("tick").textContent=s.tick!=null?"TICK "+s.tick:(d.busy?"等待开局":"就绪");
 $("tools").hidden=!d.owner||!s.sides;
 if(d.owner&&s.sides){
 $("auto").textContent=d.paused?"连续推进":"暂停";
 options("build",s.options.map(o=>[o.type_name,o.type_name+" · $"+o.cost]));
 $("factories").textContent=s.sides[0].factories.map(f=>f.type_name+" "+f.state+" "+f.progress).join(" / ")||"暂无生产队列";
 }
 draw(s);
 const seasons=Object.keys(d.seasons).sort().reverse();
 options("season",seasons.map(k=>[k,k.slice(0,4)+" / "+k.slice(4)]));
 const season=d.seasons[$("season").value],sig=JSON.stringify(season)||"empty";
 $("events").textContent=season?.events?.filter(e=>e.category==="weekly").map(e=>e.week+" 周赛 · "+e.games+" 局 · "+(e.winner||"未决出冠军")).join(" / ")||"";
 if(sig!==lastSeason){lastSeason=sig;$("ratings").replaceChildren();if(season)season.overall.forEach((r,i)=>row("ratings",i+1,r.bot+" · "+(r.track==="open"?"开源":"闭源"),r.wins+" 胜 "+r.losses+" 负",r.elo));else row("ratings","暂无计分比赛")}
 const recent=JSON.stringify(d.recent);
 if(lastResult!==recent){lastResult=recent;$("results").replaceChildren();for(const g of d.recent?.games||[]){const winner=g.reason==="victory"?g.players[0]:g.reason==="defeat"?g.players[1]:null;row("results",mapName(g.map),g.players.join(" / "),winner?winner+" 胜":"未计分");if(g.analysis?.flags?.length)$("results").append(document.createTextNode("复盘线索 · "+g.analysis.flags.map(k=>flags[k]||k).join("、")))}}
 if(!d.busy&&lastBattle==="live")say(d.status==="error"?"比赛异常，请检查裁判日志":d.status==="cancelled"?"已退出挑战":"比赛结束，结果见下方");
 lastBattle=d.busy?"live":"idle";
}
async function poll(){try{data=await api("state");render()}catch(e){$("link").textContent="连接中断";say(e.message)}finally{setTimeout(poll,data?.busy?270:1600)}}
for(const kind of ["spectate","human","weekly","ladder"])$(kind).onclick=async()=>{
 if(kind==="spectate"&&$("left").value===$("right").value){say("请选择两个不同的 AI 再开赛。");return}
 const players=kind==="human"?[$("right").value]:kind==="spectate"?[$("left").value,$("right").value]:[];
 try{const res=await api("begin",{kind,players,map:$("map").value});key=res.key||"";sessionStorage.setItem("seat",key);selected=[];say(kind==="human"?"先展开基地车，再点单步或连续推进。":"已安排 "+res.players.join(" / "))}
 catch(e){say(e.message)}
};
async function act(args){try{const r=await api("action",{tick:data.state.tick,...args});say("待执行指令 "+r.queued+" 条")}catch(e){say(e.message)}}
const own=()=>data.state.sides[0];
$("army").onclick=()=>{selected=own().units.filter(u=>["HTNK","E2"].includes(u.type_name)).map(u=>u.id);$("action").value="attack_move";say("已选 "+selected.length+" 个战斗单位")};
$("deploy").onclick=()=>act({orders:own().units.filter(u=>u.type_name==="SMCV").map(u=>({action:"deploy",unit:u.id}))});
$("buy").onclick=()=>{if($("build").value)act({orders:[{action:"build",type_name:$("build").value}]})};
$("release").onclick=()=>act({orders:own().factories.filter(f=>f.state.toLowerCase()==="done"&&["vehicle","infantry","ship","aircraft"].includes(f.category.toLowerCase())).map(f=>({action:"place_mobile",category:f.category}))});
$("step").onclick=()=>act({step:true});$("auto").onclick=()=>act({pause:!data.paused});$("cancel").onclick=()=>act({cancel:true});
$("season").onchange=render;
canvas.onclick=e=>{
 if(!data?.state.sides)return;
 const rect=canvas.getBoundingClientRect(),X=(e.clientX-rect.left)*900/rect.width,Y=(e.clientY-rect.top)*660/rect.height;
 const near=objects.map(p=>({...p,d:Math.hypot(p.x-X,p.y-Y)})).sort((a,b)=>a.d-b.d).find(p=>p.d<23);
 if(near)$("tip").textContent=near.u.type_name+" · HP "+near.u.health+" · ("+near.u.x+", "+near.u.y+")";
 if(!data.owner)return;
 const action=$("action").value, u=near?.u;
 if(action==="select"){if(near?.team===0){selected=e.shiftKey?[...new Set([...selected,u.id])]:[u.id];say("已选 "+selected.length+" 个单位")}return}
 const origin=transform(0,0),step=transform(1,0),sub=(X-origin[0])/(step[0]-origin[0]),sum=(Y-origin[1])/(step[1]-origin[1]);
 const x=Math.round((sum+sub)/2),y=Math.round((sum-sub)/2);
 if(x<0||y<0)return;
 if(action==="repair"&&near?.team===0)return act({orders:[{action,building:u.id}]});
 if(action==="place"){
 const f=own().factories.find(f=>f.state.toLowerCase()==="done"&&["building","defense"].includes(f.category.toLowerCase()));
 if(f)return act({orders:[{action,type_name:f.type_name,x,y}]});return say("请先完成建筑生产")}
 if(!selected.length)return say("请先选兵");
 if(["attack","capture"].includes(action)&&(!near||near.team===0))return say("请选择可见目标");
 if(action==="repair")return;
 act({orders:selected.filter(id=>own().units.some(v=>v.id===id)).map(unit=>({action,unit,...(action==="attack"?{target:u.id}:action==="capture"?{building:u.id}:{x,y})}))});
};
poll();
