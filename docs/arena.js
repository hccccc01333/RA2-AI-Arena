"use strict";
const $=id=>document.getElementById(id);
const el=(tag,value)=>{const n=document.createElement(tag);n.textContent=value;return n};
const mapName=m=>m==="XNewHghts.MAP"?"新高度":m.replace(".MAP","");
const winner=g=>g.reason==="victory"?g.players[0]:g.reason==="defeat"?g.players[1]:null;
const pressed=(id,on)=>$(id).setAttribute("aria-pressed",String(on));
let data=window.ARENA, mode="overall", byMonth=true, filtered=false;

function row(parent,values){
  const tr=document.createElement("tr");
  for(const v of values){const td=document.createElement("td");td.append(v);tr.append(td)}
  $(parent).append(tr);
}
function label(text,detail){
  const d=el("strong",text);d.append(el("small",detail));return d;
}
function options(id,entries,fallback){
  const field=$(id), previous=field.value;
  field.replaceChildren();
  for(const [key,title] of entries)field.add(new Option(title,key));
  field.value=entries.some(([key])=>key===previous)?previous:fallback;
}
function standings(target,players){
  $(target).replaceChildren();
  players.forEach((p,i)=>{
    const n=p.wins+p.losses;
    const name=label(p.id||p.bot,(p.author?p.author+" · ":"")+"v"+p.version);
    if(p.source && /^https:\/\/github\.com\//.test(p.source)){
      const a=el("a","源码 ↗");a.href=p.source;name.append(a);
    }
    const track=el("span",p.track==="remote"?"远程":p.track==="open"?"开源":"闭源");
    track.className=p.track==="open"?"public":"private";
    row(target,[String(i+1).padStart(2,"0"),name,track,p.elo.toFixed(1),p.wins+" / "+p.losses,n?(100*p.wins/n).toFixed(1)+"%":"—",p.stalls]);
  });
}
function board(){
  const month=data.months?.[$("month").value], show=byMonth&&!!month;
  $("seasonTab").hidden=!month;
  $("seasonPanel").hidden=!show;
  $("eventPanel").hidden=show;
  pressed("seasonTab",show);pressed("eventTab",!show);
  for(const k of ["overall","open"])pressed(k,k===mode);
  standings("board",data[mode]);
  const rows=month?.rows.filter(r=>mode==="overall"||r.track==="open")||[];
  standings("seasonRows",rows);
  if(month)$("monthEvents").textContent=month.events+" 场赛事　"+month.games+" 局　按 UTC 自然月计分";
  $("note").textContent=(show?rows:data[mode]).length?
    "同图换边两局均结算才计分。开源榜保留对闭源选手的战绩。":"当前榜单尚无选手，试试切换榜单或月份。";
}
function isPair(g){
  return g.players.includes($("first").value)&&g.players.includes($("second").value);
}
function duel(){
  const a=$("first").value,b=$("second").value;
  const games=data.games.filter(isPair);
  const wins=id=>games.filter(g=>winner(g)===id).length;
  const x=wins(a), y=wins(b);
  $("scoreA").textContent=x;$("scoreB").textContent=y;
  $("strip").replaceChildren();
  for(let i=0;i<games.length;i++){
    const bar=el("span","");bar.className=i<x?"left":i<x+y?"right":"other";
    $("strip").append(bar);
  }
  $("summary").textContent=games.length?
    new Set(games.map(g=>g.map)).size+" 张地图　"+games.length+" 局　"+(games.length-x-y)+" 局未分胜负":"本场没有两人的交锋记录";
  $("compare").hidden=!games.length;
  if(filtered)matches();
}
function matches(){
  $("games").replaceChildren();
  let count=0;
  data.games.forEach((g,i)=>{
    if(filtered&&!isPair(g))return;
    if($("maps").value && $("maps").value!==g.map)return;
    const win=winner(g), result=el("span",win||(g.reason==="stalemate"?"僵局":"未计分"));
    if(win)result.className="win";
    let file="未公开";
    if(g.file && /^matches\/[0-9TZ]+\/[0-9]+\/match\.jsonl\.gz$/.test(g.file)){
      file=el("a","下载 ↓");file.href=g.file;file.download="arena-"+i+".jsonl.gz";file.title=g.sha256;
    }
    row("games",[i+1,label(mapName(g.map),g.seed),...g.players,result,g.tick,file]);
    count++;
  });
  $("reset").hidden=!filtered;
  $("count").textContent=(filtered?$("first").value+" vs "+$("second").value+"　":"")+(count?count+" 局":"所选条件下暂无对局");
}
function ladder(){
  const pool=data.pool||[];
  const month=data.poolMonth||"";
  $("poolCount").textContent=pool.length?month.slice(0,4)+" / "+month.slice(4)+"　"+pool.length+" 名选手":"等待同步选手名单";
  const choices=pool.map(p=>[p.id,p.id+" · "+(p.track==="open"?"开源":"闭源")+" · "+p.elo.toFixed(1)]);
  options("challenger",choices,pool[0]?.id||"");
  const proposal=()=>{
    const a=$("challenger").value,b=$("opponent").value;
    const link=$("challengeLink");
    link.hidden=!a||!b||a===b;
    if(link.hidden){
      $("challengePreview").textContent="至少需要两名已审核选手。";
      return;
    }
    const points=id=>pool.find(p=>p.id===id).elo;
    $("challengePreview").textContent=a+" vs "+b+"　Elo 相差 "+Math.abs(points(a)-points(b)).toFixed(1);
    const title="[challenge] "+a+" vs "+b;
    const body="申请一组换边计分赛。请保留标题，比赛机将核对报名账号并自动排赛。";
    link.href="https://github.com/hccccc01333/RA2-AI-Arena/issues/new?title="+encodeURIComponent(title)+"&body="+encodeURIComponent(body);
  };
  const opponents=()=>{
    const rest=choices.filter(([k])=>k!==$("challenger").value);
    options("opponent",rest,rest[0]?.[0]||"");
    proposal();
  };
  $("challenger").onchange=opponents;
  $("opponent").onchange=proposal;
  opponents();
  $("rounds").replaceChildren();
  for(const r of data.rounds||[]){
    const [a,b]=r.games[0].players;
    const wins=k=>r.games.filter(g=>winner(g)===k).length;
    const item=el("div","");
    const type=el(r.issue?"a":"span",r.issue?"挑战 #"+r.issue:"自动匹配");
    if(r.issue)type.href="https://github.com/hccccc01333/RA2-AI-Arena/issues/"+Number(r.issue);
    const detail=r.season.slice(4,6)+"/"+r.season.slice(6,8)+"　"+mapName(r.games[0].map);
    const result=wins(a)+wins(b)===2?wins(a)+" : "+wins(b):"未计分";
    item.append(label(a+" vs "+b,detail),type,el("b",result));
    $("rounds").append(item);
  }
  if(!data.rounds?.length)$("rounds").textContent="首组自动赛或指定赛结算后，赛果会在这里显示。";
}
function remoteBoard(){
  const net=data.remote||{months:{},players:[]};
  const months=Object.keys(net.months).sort().reverse();
  options("netMonth",months.map(k=>[k,k.slice(0,4)+" / "+k.slice(4)]),months[0]||"");
  $("netMonth").hidden=!months.length;
  $("netRoster").textContent="已审核远程选手　"+(net.players.map(p=>p.id).join("、")||"暂无");
  const render=()=>{
    const m=net.months[$("netMonth").value];
    $("remoteStats").textContent=net.players.length+" 名远程选手　"+(m?m.games+" 局":"暂无已结算的远程比赛");
    $("netTable").hidden=!m;
    standings("netRows",m?.rows||[]);
  };
  $("netMonth").onchange=render;render();
}
function display(){
  ladder();remoteBoard();
  const maps=[...new Set(data.games.map(g=>g.map))];
  const months=Object.keys(data.months||{}).sort().reverse();
  const players=data.overall.map(p=>[p.id,p.id]);
  const event=data.issue?"指定挑战 #"+data.issue:data.kind==="auto"?"自动配对":data.pr?"挑战赛 PR #"+data.pr:({weekly:"周锦标赛",ladder:"天梯赛"})[data.category]||"联赛";
  const s=data.season;
  $("date").textContent=event+"　"+s.slice(0,4)+"."+s.slice(4,6)+"."+s.slice(6,8)+" UTC";
  $("metrics").textContent=players.length+" 名选手　"+maps.length+" 张地图　"+data.games.length+" 局　种子 "+data.seed;
  options("maps",[["","全部地图"],...maps.map(m=>[m,mapName(m)])],"");
  options("month",months.map(m=>[m,m.slice(0,4)+" / "+m.slice(4)]),months[0]||"");
  options("first",players,players[0]?.[0]||"");
  const updateSecond=()=>{
    const rest=players.filter(([id])=>id!==$("first").value);
    options("second",rest,rest[0]?.[0]||"");
    duel();
  };
  $("duel").hidden=players.length<2;
  if(players.length<2)filtered=false;
  $("first").onchange=updateSecond;$("second").onchange=duel;
  $("compare").onclick=()=>{filtered=true;$("maps").value="";matches()};
  $("reset").onclick=()=>{filtered=false;matches()};
  $("maps").onchange=matches;$("month").onchange=board;
  for(const k of ["overall","open"])$(k).onclick=()=>{mode=k;board()};
  $("seasonTab").onclick=()=>{byMonth=true;board()};
  $("eventTab").onclick=()=>{byMonth=false;board()};
  board();updateSecond();matches();
}
const privacy=$("privacy").textContent, closed=$("template").href||"";
for(const id of ["closedGuide","openGuide"])$(id).onclick=()=>{
  const open=id==="openGuide";
  pressed("openGuide",open);pressed("closedGuide",!open);
  $("template").href=open?closed.replace("closed.json","open.json"):closed;
  $("template").textContent=open?"开源模板":"闭源模板";
  $("privacy").textContent=open?"开源选手同时进入总榜和开源榜。请提供固定提交的源码链接、构建步骤、所需权重和使用许可，供维护者复核。":privacy;
};
if(data)display();
else $("note").textContent="本赛季尚未发布成绩。";
async function showTrial(){
  try{
    const res=await fetch("remote-check.json?v="+Math.floor(Date.now()/60000),{cache:"no-store"});
    if(!res.ok)return;
    const test=await res.json();
    if(test.category!=="exhibition"||test.kind!=="auto"||test.games.length!==2||test.rows.length!==2)return;
    const method=test.connection==="tunnel"?"端到端加密隧道":test.connection==="wss"?"公网加密中转":"管理连接";
    const d=test.season;
    $("trialInfo").textContent=d.slice(0,4)+"."+d.slice(4,6)+"."+d.slice(6,8)+" UTC　"+method+"　"+mapName(test.games[0].map)+"　自动配对、两局换边。以下为独立测试积分，不计入正式榜。";
    standings("trialRows",test.rows);
    $("trial").hidden=false;
  }catch{ /* Keep the last verified exhibition visible when offline. */ }
}
async function refresh(){
  void showTrial();
  try{
    const res=await fetch("data.js?v="+Math.floor(Date.now()/60000),{cache:"no-store"});
    if(!res.ok)throw Error();
    const raw=(await res.text()).trim();
    if(!raw.startsWith("window.ARENA=")||!raw.endsWith(";"))throw Error();
    const next=JSON.parse(raw.slice(13,-1));
    if((!data||next.season>=data.season)&&JSON.stringify(next)!==JSON.stringify(data)){
      data=next;display();
    }
    $("refresh").textContent="最近检查 "+new Date().toLocaleTimeString()+"　每分钟更新";
  }catch{$("refresh").textContent="暂未获取最新赛果，稍后自动重试"}
}
if(typeof location!=="undefined"&&/^https?:$/.test(location.protocol)){
  refresh();setInterval(refresh,60000);
}
