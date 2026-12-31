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
global.Option=Element;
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
for(const g of d.games){
 if(g.file)assert.equal(crypto.createHash('sha256').update(fs.readFileSync('docs/'+g.file)).digest('hex'),g.sha256);
}
console.log('Dashboard OK:',d.games.length,'games');
