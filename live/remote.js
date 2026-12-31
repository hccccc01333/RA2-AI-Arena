"use strict";
const $=id=>document.getElementById(id), ctx=$("radar").getContext("2d");
function draw(d){
  $("link").textContent=d.ready?"中转已连接":"中转未连接";
  $("online").replaceChildren();
  for(const player of d.players){
    const row=document.createElement("div");row.className="row";row.textContent=player;$("online").append(row);
  }
  if(!d.players.length)$("online").textContent="暂无在线选手";
  const m=d.match;
  $("splash").hidden=!!m.players;
  $("title").textContent=m.players?m.players.join("  vs  "):"远程联赛";
  $("tick").textContent=m.players?m.map+" · "+m.tick:"";
  $("a").textContent=$("b").textContent="";
  ctx.fillStyle="#0a2132";ctx.fillRect(0,0,900,660);
  ctx.strokeStyle="#193c53";
  for(let i=-900;i<1000;i+=44)for(const k of [-1,1]){
    ctx.beginPath();ctx.moveTo(i+450,0);ctx.lineTo(i+450+k*990,660);ctx.stroke();
  }
  if(!m.players)return;
  const span=({"XNewHghts.MAP":126,"XHailMary.MAP":180,"XMP29U2.MAP":143,"BldFeud.MAP":130})[m.map]||180;
  m.sides.forEach((side,i)=>{
    $(i?"b":"a").textContent=m.players[i]+"　"+side.units.length+" 个对象　$"+side.house.credits;
    ctx.fillStyle=i?"#ff9e61":"#6de8d2";
    for(const u of side.units){
      const x=450+(u.x-u.y)*390/span,y=330+(u.x+u.y-span)*300/span;
      ctx.beginPath();
      const type=u.category.toLowerCase();
      if(type==="infantry")ctx.arc(x,y,4,0,Math.PI*2);
      else if(["building","defense"].includes(type))ctx.rect(x-8,y-8,16,16);
      else{ctx.moveTo(x,y-8);ctx.lineTo(x+7,y);ctx.lineTo(x,y+8);ctx.lineTo(x-7,y);ctx.closePath()}
      ctx.fill();ctx.stroke();
    }
  });
}
async function poll(){
  try{draw(await (await fetch("/state",{cache:"no-store"})).json())}
  catch{$("link").textContent="连接中断"}
  setTimeout(poll,800);
}
poll();
