// Minimal DOM fixture for the real context timeline script; no browser SDK needed.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
class Element {
  constructor(){this.children=[];this.style={setProperty(){}};this.classList={toggle(){},add(){}};this._text='';}
  append(...v){this.children.push(...v);}
  replaceChildren(...v){this.children=v;this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(x=>typeof x==='string'?x:x.textContent).join('');}
}
const root=new Element();
const runEvents={RUN1:[{seq:0,agent:'Lead Agent',type:'message',message:{role:'system',content:'First run system'}},{seq:1,agent:'Writer',type:'message',message:{role:'assistant',content:'First run analysis'}}],RUN2:[]};
const requests=[];const win={};
const context={window:win,document:{getElementById:()=>root,createElement:()=>new Element()},fetch:async url=>{const q=new URL(url,'http://localhost').searchParams;const id=q.get('run_id'),after=Number(q.get('after'));requests.push([id,after]);return {ok:true,json:async()=>({events:runEvents[id].slice(after)})};},URL};
vm.runInNewContext(fs.readFileSync(new URL('../static/context-timeline.js',import.meta.url),'utf8'),context);
win.selectContext('RUN1');await win.showContext('RUN1');assert.match(root.textContent,/First run analysis/);
win.selectContext('RUN2');await win.showContext('RUN2');assert.doesNotMatch(root.textContent,/First run analysis/);assert.match(root.textContent,/No model messages recorded/);
win.selectContext('RUN1');assert.match(root.textContent,/First run analysis/);
runEvents.RUN1.push({seq:2,agent:'Writer',type:'message',message:{role:'assistant',content:'Updated analysis'}});
await win.showContext('RUN1');assert.deepEqual(requests.at(-1),['RUN1',2]);assert.match(root.textContent,/Updated analysis/);
win.resetContext();win.selectContext('RUN1');assert.doesNotMatch(root.textContent,/First run analysis/);
console.log('PASS context history, switching, incremental fetch, and reset (minimal DOM fixture)');
