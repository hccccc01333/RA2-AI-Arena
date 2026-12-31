// Exercise the static data and UI handlers without a browser dependency.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const crypto=require('node:crypto');
class Element {
  constructor(){this.children=[]}
  append(...values){this.children.push(...values)}
  replaceChildren(){this.children=[]}
  add(v){this.append(v)}
  setAttribute(k,v){this[k]=v}
  getAttribute(k){return this[k]}
}
const elements={};
global.document={createElement:()=>new Element(),getElementById:id=>elements[id]??=new Element()};
global.window={};
global.Option=class extends Element {
  constructor(title,value){super();this.title=title;this.value=value}
};
require('../docs/data.js');
require('../docs/arena.js');
const d=window.ARENA;
assert.equal(elements.games.children.length,d.games.length);
assert.equal(elements.board.children.length,d.overall.length);
elements.open.onclick();
assert.equal(elements.board.children.length,d.open.length);
assert.deepEqual(d.overall.filter(p=>p.track==='open'),d.open);
elements.overall.onclick();
assert.equal(elements.board.children.length,d.overall.length);
for(const m of new Set(d.games.map(g=>g.map))){
 elements.maps.value=m;elements.maps.onchange();
 assert.equal(elements.games.children.length,d.games.filter(g=>g.map===m).length);
}
elements.maps.value='';
if(d.months){
 const m=d.months[elements.month.value];
 assert.equal(elements.seasonRows.children.length,m.rows.length);
 elements.open.onclick();
 assert.equal(elements.seasonRows.children.length,m.rows.filter(p=>p.track==='open').length);
 elements.eventTab.onclick();
 assert.equal(elements.seasonPanel.hidden,true);
 elements.seasonTab.onclick();
 assert.equal(elements.seasonPanel.hidden,false);
}
if(d.overall.length>=2){
 const a=d.overall[1].id, b=d.overall[0].id;
 elements.first.value=a;elements.first.onchange();
 assert.ok(!elements.second.children.some(opt=>opt.value===a));
 elements.second.value=b;elements.second.onchange();
 const pair=d.games.filter(g=>g.players.includes(a)&&g.players.includes(b));
 elements.compare.onclick();
 assert.equal(elements.games.children.length,pair.length);
 for(const [id,score] of [[a,'scoreA'],[b,'scoreB']]){
   const wins=pair.filter(g=>g.reason==='victory'?g.players[0]===id:g.reason==='defeat'&&g.players[1]===id);
   assert.equal(elements[score].textContent,wins.length);
 }
 elements.reset.onclick();
 assert.equal(elements.games.children.length,d.games.length);
}
if(d.remote){
 const months=Object.keys(d.remote.months).sort().reverse();
 assert.equal(elements.netTable.hidden,!months.length);
 assert.equal(elements.netRows.children.length,d.remote.months[months[0]]?.rows.length||0);
}
if(d.pool?.length>=2){
 const a=d.pool.at(-1).id, b=d.pool[0].id;
 elements.challenger.value=a;elements.challenger.onchange();
 assert.ok(!elements.opponent.children.some(opt=>opt.value===a));
 elements.opponent.value=b;elements.opponent.onchange();
 const url=new URL(elements.challengeLink.href);
 assert.equal(url.origin,'https://github.com');
 assert.equal(url.searchParams.get('title'),'[challenge] '+a+' vs '+b);
 assert.equal(elements.rounds.children.length,d.rounds.length);
}
for(const g of d.games){
 if(g.file)assert.equal(crypto.createHash('sha256').update(fs.readFileSync('docs/'+g.file)).digest('hex'),g.sha256);
}
console.log('Dashboard OK:',d.games.length,'games');
