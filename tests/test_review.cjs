const fs = require('node:fs'), assert = require('node:assert/strict');
const html = fs.readFileSync(process.argv[2], 'utf8');
const data = JSON.parse(html.split('const DATA = ')[1].split(/;\r?\n/)[0]);
const js = html.slice(html.indexOf('const LANE_ORDER'),html.indexOf('function writeStory()')).replace(/\/\/ Theme:[\s\S]*?const MAXPER/,'const MAXPER');
class Element {
  children = []; selectedIndex = 0;
  append(...items){this.children.push(...items)}
  add(o){this.append(o)}
  replaceChildren(){this.children=[]}
  setAttribute(){}
  scrollIntoView(){}
}
const panel = new Element();
const document = {getElementById:()=>panel,createElement:()=>new Element()};
const run = new Function('DATA','document','Option','assert','panel',js + `
let selected;
const traceTrain=t=>selected=t, insp=panel;
A=aggregate(0, Infinity);
const priced = dataRuns => dataRuns.filter(t => t.cost != null);
assert.equal(A.totals.priced, priced(A.T).length);
assert.equal(A.totals.cost, priced(A.T).length ? priced(A.T).reduce((n,t)=>n+t.cost,0) : null);
assert.equal(A.areas.reduce((n,a)=>n+a.priced,0),A.T.flatMap(allStops).filter(s=>s[2]!=null).length);
renderReview();
const groups=reviewGroups(A.T);
assert.equal(groups.reduce((n,g)=>n+g.count,0),A.totals.blocked+A.totals.risky+A.totals.unchecked);
assert.equal(panel.children.length,groups.length ? groups.length+1 : 0);
for (const [i,g] of groups.entries()){
 const [select,button]=panel.children[i+1].children;
 assert.equal(select.children.length,g.runs.size);
 select.selectedIndex=g.runs.size-1;
 button.onclick();
 assert.equal(selected,[...g.runs][0]);
}
A=aggregate(0,1);renderReview();assert(panel.hidden);assert.equal(panel.children.length,0);
return groups.map(g=>[g.kind,g.count]);`);
console.log(run(data, document, Element, assert, panel));
