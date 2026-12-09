// Frontend tests with jsdom (dev-only dependency). Run: cd tests_frontend && npm install && npm test
import {JSDOM} from 'jsdom';
import fs from 'node:fs';
import assert from 'node:assert/strict';
const root=new URL('..',import.meta.url).pathname;
const html=fs.readFileSync(root+'index.html','utf8').replace(/<script[^>]*><\/script>/,'');
const appJs=fs.readFileSync(root+'static/app.js','utf8');
const ctxJs=fs.readFileSync(root+'static/context-timeline.js','utf8');
const tick=(ms=5)=>new Promise(r=>setTimeout(r,ms));

function boot(seed={},extract=null){
  const dom=new JSDOM(html,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true});
  const w=dom.window;
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};w.HTMLDialogElement.prototype.close=function(){this.open=false;};
  w.TextDecoder=TextDecoder;
  const enc=new TextEncoder();let ctrl;
  w.__push=ev=>ctrl.enqueue(enc.encode('data: '+JSON.stringify(ev)+'\n\n'));
  w.__end=()=>ctrl.close();
  let fetchCount=0;
  w.__ctx=[];w.__ctxUrls=[];w.__bodies=[];w.__extractCalls=[];w.__extract=extract||(()=>({items:[]}));
  w.fetch=async(url,opts)=>{if(String(url)==='/calendar/extract'){const b=JSON.parse(opts.body);w.__extractCalls.push(b);const r=w.__extract(b);if(r instanceof Error)return {ok:false,status:500,json:async()=>({})};return {ok:true,status:200,json:async()=>r};}if(String(url)==='/chat/stream')w.__bodies.push(JSON.parse(opts.body));if(String(url).startsWith('/context')){w.__ctxUrls.push(String(url));const after=Number(new URL(url,'http://x').searchParams.get('after')||0);return {ok:true,status:200,json:async()=>({events:w.__ctx.slice(after)})};}fetchCount++;const body=new ReadableStream({start(c){ctrl=c;}});return {ok:true,status:200,body};};
  w.__fetchCount=()=>fetchCount;
  w.localStorage.setItem('japan-travel-workspace-v1',JSON.stringify({trip:{trip_name:'T',origin:'',destination:'',travel_window:'',travelers:'',priority_mode:'rank',priorities:[{name:'Cost',rank:1,score:50}],must_follow:'',nice_to_have:'',confirmed_bookings:'',existing_plans:''},sessionId:null,ready:true,messages:[],blocks:[],analysisContext:null,activity:[],...seed}));
  w.eval(ctxJs);w.eval(appJs);
  return w;
}
const q=(w,s)=>w.document.querySelector(s), qa=(w,s)=>[...w.document.querySelectorAll(s)];
async function ask(w,text){q(w,'#chatInput').value=text;q(w,'#chatForm').dispatchEvent(new w.Event('submit',{cancelable:true}));await tick();}
let passed=0;const test=async(name,fn)=>{await fn();passed++;console.log('PASS',name);};

await test('no Research team component anywhere',async()=>{
  const w=boot();assert.equal(q(w,'#researchPanel'),null);assert.ok(!w.document.body.textContent.includes('Research team'));
  assert.ok(!/research-panel|researchPanel|researchTasks|renderResearch/.test(appJs+fs.readFileSync(root+'static/styles.css','utf8')+html));
});

await test('activity events appear live, before the final response; tab switch does not interrupt',async()=>{
  const w=boot();await ask(w,'hi');
  assert.equal(q(w,'#workspaceLoading').hidden,false);
  w.__push({type:'run_started',ts:new Date().toISOString()});
  w.__push({type:'task_assigned',agent:'Activity Agent · 1',task_id:'1',specialty:'activity',keyword:'スパリク',task:'Find announced events'});
  w.__push({type:'tool_started',id:'c1',agent:'Activity Agent · 1',tool:'search_collabo_cafe',args:{keyword:'スパリク'}});
  await tick();
  q(w,'#activityTab').click();
  assert.equal(q(w,'#activityPage').hidden,false);
  let text=q(w,'#activityList').textContent;
  assert.ok(text.includes('search_collabo_cafe')&&text.includes('スパリク')&&text.includes('Waiting for result'));
  assert.equal(w.__fetchCount(),1);                       // same single request still open
  q(w,'#workspaceTab').click();q(w,'#activityTab').click();
  w.__push({type:'tool_completed',id:'c1',agent:'Activity Agent · 1',tool:'search_collabo_cafe',status:'ok',result:'{"status":"ok","articles":[]}'});
  await tick();
  text=q(w,'#activityList').textContent;assert.ok(!text.includes('Waiting for result')&&text.includes('"articles"'));
  assert.equal(qa(w,'.log-tool').length,1);               // result attached to its start, not a new row
  assert.equal(q(w,'#messages').textContent.includes('Thinking'),true); // final not yet arrived
});

await test('concurrent agents: ids associate results; nothing overwritten; order preserved',async()=>{
  const w=boot();await ask(w,'x');
  const A='Activity Agent · 1',B='Conditions Agent · 2';
  w.__push({type:'tool_started',id:'a',agent:A,tool:'search_collabo_cafe',args:{keyword:'k1'}});
  w.__push({type:'tool_started',id:'b',agent:B,tool:'search_web',args:{query:'bus'}});
  w.__push({type:'tool_completed',id:'b',agent:B,tool:'search_web',status:'ok',result:'{"answer":"B-result"}'});
  w.__push({type:'tool_completed',id:'a',agent:A,tool:'search_collabo_cafe',status:'no_matches_in_scanned_pages',result:'{"articles":[]}'});
  await tick();q(w,'#activityTab').click();
  const rows=qa(w,'.log-tool');assert.equal(rows.length,2);
  assert.ok(rows[0].textContent.includes('search_collabo_cafe')&&rows[0].textContent.includes('"k1"')&&rows[0].textContent.includes('no_matches'));
  assert.ok(rows[1].textContent.includes('search_web')&&rows[1].textContent.includes('B-result'));
  assert.ok(!rows[0].textContent.includes('B-result'));
});

await test('final response does not duplicate streamed entries; workspace gets calendar with event links',async()=>{
  const w=boot();await ask(w,'events');
  w.__push({type:'tool_started',id:'a',agent:'Activity Agent · 1',tool:'search_collabo_cafe',args:{keyword:'k'}});
  w.__push({type:'tool_completed',id:'a',agent:'Activity Agent · 1',tool:'search_collabo_cafe',status:'ok',result:'{}'});
  const block={kind:'calendar',title:'Events',event_ranges:[
    {title:'Blue **Cafe**',title_ja:'ブルーロック',venue:'Ikebukuro',start_date:'2027-01-10',end_date:'2027-01-31',admission:'Lottery. **Apply** by Jan 5 JST',article_url:'https://collabo-cafe.com/events/collabo/x/',twitter_urls:['https://x.com/a/status/1'],reservation_url:'https://example.com/r',official_url:'https://example.com/o',excluded_dates:['2027-01-15']},
    {title:'Undated',start_date:'',end_date:'',article_url:'javascript:alert(1)',twitter_urls:['data:text/html,<script>1</script>']}]};
  w.__push({type:'final_response',data:{response:'Done **bold**',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'replace',blocks:[block],context_changes:[],grounding:[],error:false,metrics:{total_tokens:5},
    tool_calls:[{id:'a',name:'search_collabo_cafe',agent:'Activity Agent · 1',args:{keyword:'k'},result:'{}',status:'ok'},{id:'z',name:'run_sql',agent:'Conditions Agent · 2',args:{},result:'{}',status:'ok'}]}});
  w.__push({type:'run_completed'});w.__end();await tick(30);
  q(w,'#activityTab').click();
  assert.equal(qa(w,'.log-tool').length,2);                // streamed 'a' not duplicated; 'z' added once
  assert.ok(q(w,'#activityList').textContent.includes('Final synthesis')&&q(w,'#activityMetrics').textContent.includes('total_tokens'));
  q(w,'#workspaceTab').click();
  assert.equal(q(w,'#workspaceLoading').hidden,true);
  const cards=qa(w,'#workspaceContent .event-card');
  assert.equal(cards.length,2);                            // one per event, listed once in details
  const t=cards[0].querySelector('h4 a');                  // title itself links to the Collabo Cafe article
  assert.equal(t.href,'https://collabo-cafe.com/events/collabo/x/');assert.equal(t.rel,'noopener noreferrer');assert.equal(t.target,'_blank');
  assert.equal(t.textContent,'Blue **Cafe**');             // titles are plain text; not parsed as Markdown
  assert.ok(cards[0].querySelector('.event-admission a[href="https://example.com/r"]'));      // reservation link inside admission info
  assert.ok(cards[0].querySelector('.event-admission strong'));                               // **Apply** rendered bold
  assert.ok(cards[0].querySelector('.event-links a[href="https://x.com/a/status/1"]'));
  assert.ok(cards[0].querySelector('.event-links a[href="https://example.com/o"]'));
  assert.ok(cards[0].textContent.includes('2027-01-15'));
  // unsafe URLs never become anchors; undated event is listed but not on the calendar
  assert.equal(cards[1].querySelectorAll('a').length,0);
  assert.ok(cards[1].textContent.includes('Dates not confirmed'));
  assert.equal(qa(w,'#workspaceContent button.event-day').length,21);   // Jan 10-31 = 22 days, minus excluded Jan 15
  // chat markdown: bold rendered as element, no raw ** left
  const bubble=[...qa(w,'.message.assistant .bubble')].pop();assert.ok(bubble.querySelector('strong')&&!bubble.textContent.includes('**'));
  // selecting a date shows event-level links in the day details
  q(w,'#workspaceContent .event-day').click();
  assert.ok(q(w,'#workspaceContent .day-detail a[href="https://collabo-cafe.com/events/collabo/x/"]'));
});

await test('multi-month, cross-year and overlapping event calendar',async()=>{
  const w=boot();await ask(w,'e');
  w.__push({type:'final_response',data:{response:'ok',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'replace',error:false,metrics:{},tool_calls:[],grounding:[],context_changes:[],
    blocks:[{kind:'calendar',title:'E',event_ranges:[{title:'A',start_date:'2026-12-20',end_date:'2027-01-10',excluded_dates:['2026-12-31']},{title:'B',start_date:'2027-01-05',end_date:'2027-02-02'}]}]}});
  w.__push({type:'run_completed'});w.__end();await tick(30);
  const hdr=()=>q(w,'.calendar-header strong').textContent;
  assert.ok(hdr().includes('December 2026'));
  q(w,'.calendar-header button:last-child').click();assert.ok(hdr().includes('January 2027'));
  const pills=qa(w,'.event-day');assert.ok(pills.some(c=>c.textContent.includes('A')&&c.textContent.includes('B')));   // overlap day
});

await test('untrusted text cannot inject HTML/JS; unsafe markdown links stay text',async()=>{
  const w=boot();await ask(w,'<img src=x onerror=window.__pwn=1>');
  w.__push({type:'final_response',data:{response:'[click](javascript:window.__pwn=2) <img src=x onerror=window.__pwn=3> [ok](https://example.com)',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'replace',error:false,metrics:{},tool_calls:[],grounding:[],context_changes:[],
    blocks:[{kind:'table',title:'<script>window.__pwn=4</script>',columns:['A'],rows:[['<b onmouseover=1>x</b> **y**']]}]}});
  w.__push({type:'tool_started',id:'q',agent:'A',tool:'<img src=x onerror=window.__pwn=5>',args:{a:'<script>1</script>'}});
  w.__push({type:'run_completed'});w.__end();await tick(30);
  assert.equal(w.__pwn,undefined);
  assert.equal(qa(w,'#messages img, #workspaceContent img, #workspaceContent script, #activityList img').length,0);
  const links=qa(w,'#messages a');assert.deepEqual(links.map(a=>a.href),['https://example.com/']);
  assert.ok(qa(w,'#workspaceContent td')[0].querySelector('strong'));
});

await test('clarification-only response keeps existing workspace; failure marks running tools interrupted',async()=>{
  const w=boot();await ask(w,'a');
  w.__push({type:'final_response',data:{response:'r',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'replace',error:false,metrics:{},tool_calls:[],grounding:[],context_changes:[],blocks:[{kind:'summary',title:'KEEP-ME'}]}});
  w.__push({type:'run_completed'});w.__end();await tick(30);
  await ask(w,'b');
  w.__push({type:'final_response',data:{response:'Please give the full Japanese title or a Collabo Cafe URL.',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'keep',error:false,metrics:{},tool_calls:[],grounding:[],context_changes:[],blocks:[]}});
  w.__push({type:'run_completed'});w.__end();await tick(30);
  assert.ok(q(w,'#workspaceContent').textContent.includes('KEEP-ME'));
  assert.ok(q(w,'#messages').textContent.includes('full Japanese title'));
  // stream broken mid-run
  await ask(w,'c');
  w.__push({type:'tool_started',id:'t',agent:'X',tool:'run_sql',args:{}});await tick();
  w.__end();await tick(30);                                   // ends without final_response
  q(w,'#activityTab').click();
  assert.ok(q(w,'#activityList').textContent.includes('interrupted'));
  assert.ok(q(w,'#messages').textContent.includes('Request failed'));
  assert.equal(q(w,'#send').disabled,false);
});

await test('existing non-event visualizations still render (table, chart, calendar_days, plans)',async()=>{
  const w=boot();await ask(w,'f');
  w.__push({type:'final_response',data:{response:'ok',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'replace',error:false,metrics:{},tool_calls:[],grounding:[],context_changes:[],blocks:[
    {kind:'table',title:'Prices',columns:['Hotel','Quote'],rows:[['H1','¥10,000']]},
    {kind:'chart',title:'Rain',chart_labels:['Apr','May'],chart_values:[3,5],chart_unit:'days'},
    {kind:'calendar',title:'Weather',calendar_month:'2027-05',calendar_days:[{date:'2027-05-17',status:'required',label:'Concert'}]},
    {kind:'plans',title:'Plans',plans:[{title:'Plan one',summary:'s'}]}]}});
  w.__push({type:'run_completed'});w.__end();await tick(30);
  assert.equal(qa(w,'#workspaceContent > .panel').length,2);assert.equal(qa(w,'#workspaceContent .live-panel .panel').length,3);   // calendar + Live Research (table, chart, plans inside)
  assert.ok(q(w,'#workspaceContent table td').textContent==='H1'&&q(w,'.bar-row')&&q(w,'.day.required')&&q(w,'.plan'));
});

await test('Lead dispatch_research shows immediately with args, then result/duration/status in order',async()=>{
  const w=boot();await ask(w,'events');
  const T=n=>new Date(Date.UTC(2027,0,1,0,0,n)).toISOString();
  w.__push({type:'run_started',ts:T(0)});w.__push({type:'agent_started',agent:'Lead Agent',ts:T(1)});
  w.__push({type:'tool_started',id:'L1',agent:'Lead Agent',tool:'dispatch_research',args:{tasks:[{specialty:'activity',keyword:'スパリク',task:'Find events'}]},ts:T(2)});
  await tick();q(w,'#activityTab').click();
  let row=qa(w,'.log-tool')[0];                                  // visible while Lead's call is still running
  assert.ok(row.textContent.includes('dispatch_research')&&row.textContent.includes('スパリク')&&row.textContent.includes('Waiting for result'));
  w.__push({type:'task_assigned',agent:'Activity Agent · 1',task_id:'1',specialty:'activity',keyword:'スパリク',task:'Find events',ts:T(3)});
  w.__push({type:'tool_started',id:'R1',agent:'Activity Agent · 1',tool:'search_collabo_cafe',args:{keyword:'スパリク'},ts:T(4)});
  w.__push({type:'tool_completed',id:'R1',agent:'Activity Agent · 1',tool:'search_collabo_cafe',status:'ok',result:'{"articles":[]}',duration_ms:900,ts:T(5)});
  w.__push({type:'tool_completed',id:'L1',agent:'Lead Agent',tool:'dispatch_research',status:'returned',result:'[{"agent":"Activity Agent · 1","findings":"FINDINGS-TEXT"}]',duration_ms:3000,ts:T(6)});
  w.__push({type:'agent_completed',agent:'Lead Agent',ts:T(7)});
  await tick();
  const rows=qa(w,'.log-item');
  assert.deepEqual(rows.map(r=>r.textContent.includes('dispatch_research')?'dispatch':r.textContent.includes('search_collabo_cafe')?'specialist-tool':r.textContent.includes('Assigned')?'task':r.textContent.includes('Request started')?'run':r.textContent.includes('Lead Agent')?'lead':'?'),
    ['run','lead','dispatch','task','specialist-tool','lead']);   // 6 rows: chronological, nothing overwritten
  const dispatch=qa(w,'.log-tool')[0];assert.equal(qa(w,'.log-tool').length,2);
  assert.ok(dispatch.textContent.includes('FINDINGS-TEXT')&&dispatch.textContent.includes('3.00s')&&dispatch.textContent.includes('returned'));
  assert.ok(qa(w,'.log-tool')[1].textContent.includes('0.90s'));
  // chronological: dispatch row precedes the specialist tool row even though it finished later
  const all=qa(w,'.log-item');assert.ok(all.indexOf(dispatch.closest('.log-item'))<all.indexOf(qa(w,'.log-tool')[1].closest('.log-item')));
  // research_not_started is reported, not hidden
  w.__push({type:'research_not_started',agent:'Lead Agent',text:'withheld'});await tick();
  assert.ok(q(w,'.activity-log').textContent.includes('No research was started'));
});

await test('no tool entries are invented when Lead calls no tools',async()=>{
  const w=boot();await ask(w,'Summarize my preferences');
  w.__push({type:'run_started'});w.__push({type:'agent_started',agent:'Lead Agent'});w.__push({type:'agent_completed',agent:'Lead Agent'});
  w.__push({type:'final_response',data:{response:'ok',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'keep',blocks:[],context_changes:[],grounding:[],error:false,metrics:{},tool_calls:[]}});
  w.__push({type:'run_completed'});w.__end();await tick(30);q(w,'#activityTab').click();
  assert.equal(qa(w,'.log-tool').length,0);
});

await test('context timeline: column per agent, incremental fetch, safe rendering, request history',async()=>{
  const w=boot();await ask(w,'x');
  const msg=(seq,agent,role,content,extra={})=>({seq,agent,type:'message',message:{role,content,...extra}});
  w.__ctx=[{seq:0,agent:'Lead Agent',type:'context',total:2},msg(1,'Lead Agent','system','You are Lead'),msg(2,'Lead Agent','user','Current request: <img src=x onerror=window.__pwn=9>'),
           msg(3,'Lead Agent','assistant',null,{tool_calls:[{name:'dispatch_research',arguments:{tasks:[{keyword:'スパリク'}]}}]})];
  w.__push({type:'run_started',run_id:'RUN1'});w.__push({type:'context',agent:'Lead Agent'});await tick(30);
  q(w,'#activityTab').click();
  assert.equal(qa(w,'.ctx-head').length,1);assert.ok(w.__ctxUrls[0].includes('run_id=RUN1')&&w.__ctxUrls[0].includes('after=0'));
  assert.ok(q(w,'#contextTimeline').textContent.includes('dispatch_research')&&q(w,'#contextTimeline').textContent.includes('スパリク'));
  assert.equal(w.__pwn,undefined);assert.equal(qa(w,'#contextTimeline img').length,0);          // model/tool text is never HTML
  // a second agent appears as a new column; only new events are fetched
  w.__ctx.push({seq:4,agent:'Activity Agent · 1',type:'context',total:2},msg(5,'Activity Agent · 1','user','Assigned task: find events'),msg(6,'Lead Agent','tool','[{"findings":"F"}]'));
  w.__push({type:'context',agent:'Activity Agent · 1'});await tick(30);
  assert.equal(qa(w,'.ctx-head').length,2);assert.ok(w.__ctxUrls.at(-1).includes('after=4'));
  assert.equal(qa(w,'.ctx-head').map(h=>h.textContent).join('|'),'Lead Agent|Activity Agent · 1');
  assert.equal(qa(w,'.log-item').filter(r=>r.textContent.includes('context')).length,0);       // 'context' events are not log rows
  // next run starts with an empty timeline
  w.__end();await tick(20);
  await ask(w,'second');w.__ctx=[];w.__push({type:'run_started',run_id:'RUN2'});await tick(10);
  assert.equal(qa(w,'.ctx-head').length,0);
  assert.equal(qa(w,'#activityRun option').length,2);
  const picker=q(w,'#activityRun');picker.value=picker.options[1].value;
  picker.dispatchEvent(new w.Event('change'));await tick();
  assert.equal(qa(w,'.ctx-head').length,2);
  assert.ok(q(w,'#contextTimeline').textContent.includes('dispatch_research'));
});

async function reply(w,text,data){await ask(w,text);w.__push({type:'final_response',data:{response:'ok',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'keep',blocks:[],context_changes:[],grounding:[],error:false,metrics:{},tool_calls:[],calendar_updates:[],...data}});w.__push({type:'run_completed'});w.__end();await tick(60);}
const NULLW={weather_code:null,temp_max:null,temp_min:null,precip_probability:null};
const day=(w,iso)=>qa(w,'#workspaceContent .calendar-grid button.day').find(b=>b.getAttribute('aria-label')===iso);

await test('holidays stay on the calendar after a weather answer; forecast days get icons and temperatures',async()=>{
  const w=boot();
  await reply(w,'holidays in January 2027',{workspace_action:'replace',blocks:[
    {kind:'calendar',title:'Public holidays',calendar_month:'2027-01',calendar_days:[{date:'2027-01-01',status:'holiday',label:"New Year's Day",...NULLW},{date:'2027-01-11',status:'holiday',label:'Coming of Age Day',...NULLW}]}]});
  assert.ok(day(w,'2027-01-01').className.includes('holiday')&&day(w,'2027-01-01').textContent.includes("New Year"));
  // weather turn: Writer returns NO calendar block, replacing the workspace with a table; forecast arrives as calendar_updates
  await reply(w,'weather forecast',{workspace_action:'replace',blocks:[{kind:'table',title:'Forecast summary',columns:['Day','Note'],rows:[['Fri','Rain']]}],
    calendar_updates:[{date:'2027-01-01',label:'',status:'normal',weather_code:61,temp_max:12.4,temp_min:3.1,precip_probability:30},
                      {date:'2027-01-02',label:'',status:'normal',weather_code:0,temp_max:9,temp_min:1,precip_probability:0},
                      {date:'2027-01-03',label:'',status:'normal',weather_code:1234,temp_max:8,temp_min:null,precip_probability:null}]});
  assert.ok(q(w,'#workspaceContent').textContent.includes('Forecast summary'));       // new table replaced the old workspace
  const jan1=day(w,'2027-01-01');                                                      // holiday still there, now with weather
  assert.ok(jan1.className.includes('holiday')&&jan1.textContent.includes("New Year")&&jan1.textContent.includes('🌧️')&&jan1.textContent.includes('12°/3°'));
  assert.ok(day(w,'2027-01-11').textContent.includes('Coming of Age'));                // later holiday untouched
  assert.ok(day(w,'2027-01-02').textContent.includes('☀️')&&day(w,'2027-01-02').textContent.includes('9°/1°'));
  assert.ok(day(w,'2027-01-03').textContent.includes('8°')&&!day(w,'2027-01-03').textContent.includes('🌧')); // unknown code: temps only, no wrong icon
  assert.ok(!day(w,'2027-01-05').textContent.match(/°|☀|🌧/));                          // dates without a forecast get no weather
  assert.ok(!q(w,'#workspaceContent').textContent.match(/null|NaN|undefined/));
  day(w,'2027-01-01').click();                                                         // selected-day details: holiday + forecast text
  const detail=q(w,'#workspaceContent .day-detail').textContent;
  assert.ok(detail.includes("New Year's Day")&&detail.includes('Forecast: Rain, high 12°C, low 3°C, max precipitation chance 30%'));
  // a calendar-less 'keep' answer with only forecast updates adds to the calendar without wiping the workspace
  await reply(w,'update forecast',{workspace_action:'keep',calendar_updates:[{date:'2027-01-04',label:'',status:'normal',weather_code:3,temp_max:7,temp_min:0,precip_probability:10}]});
  assert.ok(day(w,'2027-01-04').textContent.includes('☁️')&&q(w,'#workspaceContent').textContent.includes('Forecast summary'));
  // persisted for reload; cleared by "New trip"
  const saved=JSON.parse(w.localStorage.getItem('japan-travel-workspace-v1'));
  assert.ok(saved.calendar.items.some(x=>x.date==='2027-01-01'&&x.status==='holiday')&&saved.calendar.weather['2027-01-01'].weather_code===61);
  q(w,'#reset').click();[...qa(w,'#modalBody button')].find(b=>b.textContent==='Start new trip').click();await tick(30);
  assert.equal(qa(w,'#workspaceContent .day.holiday').length,0);assert.equal(qa(w,'#workspaceContent .wx').length,0);   // the Calendar stays (always first) but is empty
});

await test('a later holiday answer merges into the existing calendar (union, no duplicates)',async()=>{
  const w=boot();
  await reply(w,'h1',{workspace_action:'replace',blocks:[{kind:'calendar',title:'Holidays',calendar_month:'2027-01',calendar_days:[{date:'2027-01-01',status:'holiday',label:"New Year's Day",...NULLW}]}]});
  await reply(w,'h2',{workspace_action:'replace',blocks:[{kind:'calendar',title:'Holidays',calendar_month:'2027-02',calendar_days:[{date:'2027-02-11',status:'holiday',label:'National Foundation Day',...NULLW},{date:'2027-01-01',status:'holiday',label:"New Year's Day",...NULLW}]}]});
  assert.equal(qa(w,'#workspaceContent .panel').length,1);
  assert.equal(qa(w,'#workspaceContent .panel').length,1);
  assert.ok(day(w,'2027-01-01').textContent.includes("New Year's Day")&&(day(w,'2027-01-01').textContent.match(/New Year/g)||[]).length===1);
});

const ev=(title,a,b,extra={})=>({title,start_date:a,end_date:b,...extra});
const calText=w=>q(w,'#workspaceContent .calendar-panel')?.textContent||'';

await test('calendar accumulates: new results are added, older events, holidays and prices stay',async()=>{
  const w=boot();
  await reply(w,'holidays',{workspace_action:'replace',blocks:[{kind:'calendar',title:'Public holidays',calendar_month:'2027-01',calendar_days:[{date:'2027-01-01',status:'holiday',label:"New Year's Day",...NULLW}]}]});
  await reply(w,'events',{workspace_action:'replace',blocks:[{kind:'calendar',title:'Events',event_ranges:[ev('Blue Lock Cafe','2027-01-10','2027-01-31',{article_url:'https://collabo-cafe.com/events/collabo/x/'})]}]});
  await reply(w,'flights',{workspace_action:'replace',blocks:[{kind:'calendar',title:'Flight prices JFK-HND',calendar_month:'2027-05',calendar_days:[{date:'2027-05-14',label:'Cheapest outbound',value:'$812',status:'recommended',...NULLW}]},{kind:'table',title:'Flights',columns:['A'],rows:[['x']]}]});
  assert.equal(qa(w,'#workspaceContent .calendar-panel').length,1);                       // one calendar, not one per answer
  assert.ok(q(w,'#workspaceContent').textContent.includes('Flights'));                      // other blocks behave as before
  const jan=()=>{while(!q(w,'.calendar-header strong').textContent.includes('January 2027'))q(w,'.calendar-header button').click();};
  jan();assert.ok(day(w,'2027-01-01').textContent.includes("New Year"));assert.ok(day(w,'2027-01-12').textContent.includes('Blue Lock Cafe'));   // holiday AND event both survived
  const next=()=>qa(w,'.calendar-header button')[1];while(!q(w,'.calendar-header strong').textContent.includes('May 2027'))next().click();
  assert.ok(day(w,'2027-05-14').textContent.includes('$812'));
  // a later answer with only a table does not remove calendar items
  await reply(w,'table only',{workspace_action:'replace',blocks:[{kind:'table',title:'Only table',columns:['A'],rows:[['y']]}]});
  assert.ok(calText(w).includes('Calendar')&&calText(w).includes('Blue Lock Cafe'));
  // same event found again: updated, not duplicated
  await reply(w,'events again',{workspace_action:'replace',blocks:[{kind:'calendar',title:'Events',event_ranges:[ev('Blue Lock Cafe','2027-01-10','2027-01-31',{article_url:'https://collabo-cafe.com/events/collabo/x/',venue:'Ikebukuro'})]}]});
  assert.equal(qa(w,'#workspaceContent .event-card').length,1);assert.ok(q(w,'#workspaceContent .event-card').textContent.includes('Ikebukuro'));
});

await test('agent can add and delete calendar items; ids come from the snapshot sent with each request; undo works',async()=>{
  const w=boot();
  await reply(w,'events',{workspace_action:'replace',blocks:[{kind:'calendar',title:'E',event_ranges:[ev('Cafe A','2027-01-10','2027-01-12'),ev('Cafe B','2027-01-20','2027-01-22')]}]});
  await ask(w,'snapshot please');
  const snap=w.__bodies.at(-1).calendar;assert.deepEqual(snap.map(x=>[x.kind,x.title,x.start,x.end]),[['event','Cafe A','2027-01-10','2027-01-12'],['event','Cafe B','2027-01-20','2027-01-22']]);
  assert.ok(snap.every(x=>/^e[0-9a-z]+$/.test(x.id)));
  w.__push({type:'final_response',data:{response:'done',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'keep',blocks:[],context_changes:[],grounding:[],error:false,metrics:{},tool_calls:[],calendar_updates:[],
    calendar_changes:[{action:'add',title:'Dinner with Ken',start_date:'2027-01-15',end_date:'2027-01-15'},{action:'remove',ids:[snap[0].id,'enonexistent']}]}});
  w.__push({type:'run_completed'});w.__end();await tick(30);
  assert.ok(!calText(w).includes('Cafe A')&&calText(w).includes('Cafe B')&&calText(w).includes('Dinner with Ken'));
  assert.ok(qa(w,'.event-card').some(c=>c.textContent.includes('Added by you')));
  q(w,'.undo-btn').click();                                                                // undo restores both
  assert.ok(calText(w).includes('Cafe A')&&!calText(w).includes('Dinner with Ken')&&!q(w,'.undo-btn'));
  // removing by the weather pseudo-id clears forecasts only
  await reply(w,'forecast',{calendar_updates:[{date:'2027-01-10',status:'normal',weather_code:0,temp_max:5,temp_min:1,precip_probability:0}]});
  await ask(w,'x');assert.ok(w.__bodies.at(-1).calendar.some(c=>c.id==='weather'&&c.kind==='weather'));
  w.__push({type:'final_response',data:{response:'cleared',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'keep',blocks:[],context_changes:[],grounding:[],error:false,metrics:{},tool_calls:[],calendar_updates:[],calendar_changes:[{action:'remove',ids:['weather']}]}});
  w.__push({type:'run_completed'});w.__end();await tick(30);
  assert.ok(!day(w,'2027-01-10').textContent.includes('☀️')&&calText(w).includes('Cafe A'));
});

await test('confirmed bookings and existing plans appear on the calendar before any research',async()=>{
  const trip={trip_name:'T',origin:'',destination:'',travel_window:'May 2027',travelers:'',priority_mode:'rank',priorities:[{name:'Cost',rank:1,score:50}],must_follow:'',nice_to_have:'',confirmed_bookings:'JFK to HND May 14, hotel Sunshine City May 15-22',existing_plans:'Ghibli Museum May 18',analysisContext:null};
  const item=(title,field,a,b,venue='')=>({title,kind:'event',source_field:field,start_date:a,end_date:b,venue,detail:''});
  const w=boot({trip},()=>({items:[item('Flight JFK to HND','confirmed_bookings','2027-05-14','2027-05-14'),item('Sunshine City Prince Hotel','confirmed_bookings','2027-05-15','2027-05-22','Ikebukuro'),item('Ghibli Museum','existing_plans','2027-05-18','2027-05-18')]}));
  await tick(60);                                                                           // app load -> extraction, with no chat request
  assert.equal(w.__bodies.length,0);
  assert.ok(w.__extractCalls.length===1&&w.__extractCalls[0].confirmed_bookings.includes('JFK')&&w.__extractCalls[0].travel_window==='May 2027');
  assert.ok(calText(w).includes('Flight JFK to HND')&&calText(w).includes('Sunshine City Prince Hotel')&&calText(w).includes('Ghibli Museum'));
  assert.ok(qa(w,'.event-card').some(c=>c.textContent.includes('Confirmed booking'))&&qa(w,'.event-card').some(c=>c.textContent.includes('Your plan')));
  assert.ok(day(w,'2027-05-20').textContent.includes('Sunshine City'));                      // multi-day hotel stay spans its dates
  assert.ok(!q(w,'#workspaceContent').textContent.includes('Make the journey yours.'));       // no empty-state hero: the calendar is already there
  // research results stack on top; editing the bookings replaces ONLY trip-derived items
  await reply(w,'events',{workspace_action:'replace',blocks:[{kind:'calendar',title:'E',event_ranges:[ev('Cafe A','2027-05-16','2027-05-17')]}]});
  assert.ok(calText(w).includes('Cafe A')&&calText(w).includes('Ghibli Museum'));
  const edit=async(label,value)=>{[...qa(w,'#contextMenu .menu-item')].find(b=>b.textContent.includes(label)).click();const ta=q(w,'#modalBody textarea');ta.value=value;ta.dispatchEvent(new w.Event('input'));[...qa(w,'#modalBody button')].find(b=>b.textContent==='Save changes').click();await tick(60);};
  w.__extract=()=>({items:[item('Hotel Y','confirmed_bookings','2027-05-01','2027-05-03')]});
  await edit('Confirmed Bookings','Hotel Y May 1-3');await edit('Existing Plans','');
  assert.ok(calText(w).includes('Hotel Y')&&calText(w).includes('Cafe A')&&!calText(w).includes('Sunshine City')&&!calText(w).includes('Ghibli'));
  // extraction failure: nothing is invented and the existing calendar stays
  w.__extract=()=>new Error('boom');
  await edit('Confirmed Bookings','Something new');
  assert.ok(calText(w).includes('Hotel Y')&&calText(w).includes('Cafe A')&&q(w,'#toast').textContent.includes('Could not read dates'));
  // clearing both fields removes trip-derived items but keeps research items (and makes no extraction call)
  const calls=w.__extractCalls.length;await edit('Confirmed Bookings','');
  assert.equal(w.__extractCalls.length,calls);assert.ok(!calText(w).includes('Hotel Y')&&calText(w).includes('Cafe A'));
});

await test('coverage table, date-pair calendar overlay and option costs',async()=>{
  const w=boot();await ask(w,'compare flights');
  const fut=n=>{const d=new Date();d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10);};
  const out=fut(60),ret=fut(67);
  const cov=[{kind:'flight_calendar',route:'JFK→HND',search_type:'round_trip_calendar',range_start:out,range_end:fut(62),round_trip_days:7,status:'ok',mode:'mock',retrieved_at:new Date().toISOString(),priced:true,currency:'USD',limitations:'',combos:[{outbound:out,return:ret,price:900,currency:'USD'}]},
    {kind:'flight_detail',route:'JFK→HND',search_type:'detail_outbound_options',outbound:out,return:ret,status:'budget_exceeded',mode:'',limitations:'budget reached',priced:false,currency:''},
    {kind:'hotel',keyword:'横浜',check_in:fut(61),check_out:fut(63),nights:2,status:'no_results',mode:'mock',priced:false,currency:'JPY',limitations:'no fixture'}];
  const opt={title:'Dec option',departure_date:out,return_date:ret,arrival_date_japan:'',trip_nights:7,stays:[{city:'Yokohama',hotel:'',check_in:fut(61),check_out:fut(63),transfer_note:''}],airport_access:'not_researched',airport_access_detail:'',tradeoffs:[],must_follow:'Return by date: not verified',
    cost_summary:{components:[{label:'Round trip',amount:900,currency:'USD',status:'verified',basis:'round_trip'},{label:'Bus',amount:null,currency:'JPY',status:'missing',basis:'fixed'}],known_subtotals:{USD:900},estimated_total:null,missing:['Bus'],notes:[]}};
  w.__push({type:'final_response',data:{response:'See Workspace.',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'keep',blocks:[],context_changes:[],grounding:[],error:false,metrics:{},tool_calls:[],coverage:cov,options:[opt]}});
  w.__push({type:'run_completed'});w.__end();await tick(60);
  const ws=q(w,'#workspaceContent').textContent;
  assert.ok(ws.includes('Search coverage (3 searches run)')&&ws.includes('Budget reached')&&ws.includes('No usable price'));        // statuses are distinct
  assert.ok(ws.includes('Total trip cost: Incomplete')&&ws.includes('confirmed so far 900 USD')&&ws.includes('Missing or unverified: Bus'));                      // incomplete estimate, never invented
  assert.ok(!ws.includes('Estimated total'));
  const cells=qa(w,'.event-grid .day');const cell=iso=>cells.find(c=>c.getAttribute('aria-label')===iso);
  const month=out.slice(0,7);if(!cell(out)){q(w,'.calendar-header button:last-child')?.click();}
  const c1=cell(out);assert.ok(c1&&c1.className.includes('cov-priced')&&c1.textContent.includes('✈ dep'));
  assert.ok(!/900/.test(c1.textContent));                                                                                         // round-trip price is never printed as a one-day price
  c1.click();await tick();assert.ok(q(w,'.cov-detail').textContent.includes(`${out} → ${ret}`)&&q(w,'.cov-detail').textContent.includes('round trip for this date pair'));
  const c2=qa(w,'.event-grid .day').find(c=>c.getAttribute('aria-label')===fut(62));if(c2)assert.ok(c2.className.includes('cov-noquote'));  // searched, no quote
  assert.ok(qa(w,'.event-pill.origin-option').length>=1||qa(w,'.event-pill.origin-stay').length>=1);                             // proposed option ranges drawn
  assert.equal(JSON.parse(w.localStorage.getItem('japan-travel-workspace-v1')).coverage.length,3);
});

const FLIGHTS=[['Scoot','TR874','14:25','18:30',280],['Peach','MM628','17:15','21:30',298],['Jetstar','GK14','12:50','16:55',304],['Scoot','TR866','06:50','10:55',322],['Tigerair','IT200','06:10','10:35',345]];
const flightRec=(a,fn,d,r,price,extra={})=>({kind:'flight',stage:'outbound_options',outbound_date:'2026-12-16',return_date:'2026-12-22',airline:a,flight_numbers:[fn],from:'TPE',to:'HND',departs:`2026-12-16 ${d}`,arrives:`2026-12-16 ${r}`,arrival_date_offset_days:0,duration_min:245,nonstop:true,stops:0,price,currency:'USD',travelers:{adults:1,children:0},price_basis:'round_trip_quote_for_outbound_selection_not_final',mode:'live',cache_hit:false,retrieved_at:'2026-12-06T10:00:00Z',key:'k'+fn,...extra});
const respond=async(w,data)=>{w.__push({type:'final_response',data:{response:'ok',session_id:'11111111-1111-1111-1111-111111111111',workspace_action:'keep',blocks:[],context_changes:[],grounding:[],error:false,metrics:{},tool_calls:[],...data}});w.__push({type:'run_completed'});w.__end();await tick(60);};

await test('fixed Workspace order; every retrieved flight stays in Live Research; historical grouped apart',async()=>{
  const w=boot();await ask(w,'flights');
  const recs=FLIGHTS.map(([a,fn,d,r,p])=>flightRec(a,fn,d,r,p));
  const opt={title:'Dec 16-22',departure_date:'2026-12-16',return_date:'2026-12-22',stays:[{city:'Yokohama',check_in:'2026-12-17',check_out:'2026-12-19',transfer_note:''}],airport_access:'not_researched',tradeoffs:['Earlier arrival costs USD 42 more'],must_follow:'',
    cost_summary:{components:[],known_subtotals:{},estimated_total:null,missing:['Accommodation'],notes:[],reference:{flights:{reference_quotes:{min:280,max:345,currency:'USD',count:5,nonstop_count:5,mode:'live',retrieved_at:'2026-12-06T10:00:00Z'},return_selected:false,choices:recs},hotels:[{city:'Yokohama',check_in:'2026-12-17',check_out:'2026-12-19',priced:false,choices:[]}]}}};
  await respond(w,{workspace_action:'replace',records:{flights:recs,hotels:[]},options:[opt],coverage:[],
    blocks:[{kind:'table',title:'Past hotel prices',section:'historical',subsection:'price_index',columns:['M','Index'],rows:[['Dec','102']]},{kind:'table',title:'Airport buses',section:'live_research',subsection:'transport',columns:['Bus','Stop'],rows:[['Limousine','Hotel entrance']]},{kind:'table',title:'Untagged',columns:['a'],rows:[['b']]}]});
  const order=qa(w,'#workspaceContent > .panel').map(p=>p.dataset.section);
  assert.deepEqual(order,['calendar','options','live','historical']);                                                    // frontend decides the order
  const live=q(w,'.live-panel').textContent;
  for(const [,fn,,,p] of FLIGHTS)assert.ok(live.includes(fn)&&live.includes(String(p)),fn);                              // all five records visible
  assert.equal(qa(w,'.flight-results tbody tr').length,5);
  assert.ok(live.includes('Airport Transportation')&&live.includes('Limousine')&&live.includes('Other')&&live.includes('Untagged'));
  assert.ok(!live.includes('Past hotel prices')&&q(w,'.historical-panel').textContent.includes('Accommodation Price Indices')&&q(w,'.historical-panel').textContent.includes('not current quotes'));
  const o=q(w,'.options-panel').textContent;                                                                              // partial prices stay visible
  assert.ok(o.includes('Flight reference quotes')&&o.includes('280')&&o.includes('345')&&o.includes('Return flight selection: Not finalized')&&o.includes('Accommodation pricing: Incomplete')&&o.includes('Total trip cost: Incomplete')&&!o.includes('No verified costs yet'));
  assert.ok(o.includes('Flight choices (5)')&&o.includes('Earlier arrival costs USD 42 more'));                           // one plan, several flight choices
  // sort and nonstop filter work on the same records
  const sel=q(w,'.result-controls select');sel.value='depart';sel.onchange();await tick();
  assert.ok(q(w,'.flight-results tbody tr td').textContent.includes('IT200'));      // earliest departure (06:10) first
  const cb=q(w,'.result-controls input');cb.checked=true;cb.onchange();await tick();assert.equal(qa(w,'.flight-results tbody tr').length,5);
});

await test('calendar is first even when empty; hotel records link out; mock and earlier provenance are labelled',async()=>{
  const w=boot();assert.equal(q(w,'#workspaceContent > .panel').dataset.section,'calendar');
  await ask(w,'hotels');
  const hot={kind:'hotel',name:'Hotel A',area:'東京 > 池袋',address:'豊島区',url:'https://www.jalan.net/yad1/',rating:4.1,review_count:99,check_in:'2026-12-19',check_out:'2026-12-22',nights:3,adults:1,rooms:1,price:25430,currency:'JPY',match_status:'matched',price_note:'basis unknown',availability:'Continuous availability not confirmed.',mode:'mock',cache_hit:false,retrieved_at:'2026-12-06T10:00:00Z',key:'h1'};
  await respond(w,{records:{flights:[],hotels:[hot]}});
  const card=q(w,'.hotel-card');assert.ok(card.textContent.includes('Matched property')&&card.textContent.includes('Mock test data')&&card.textContent.includes('Continuous availability not confirmed'));
  assert.equal(card.querySelector('a').href,'https://www.jalan.net/yad1/');
  await ask(w,'another');await respond(w,{});assert.ok(q(w,'.hotel-card').textContent.includes('previously retrieved'));       // older record labelled as such
  const body=w.__bodies.at(-1);assert.ok(body.evidence&&body.evidence.hotels.length===1&&body.evidence.hotels[0].retrieved_at==='2026-12-06T10:00:00Z');   // stored evidence is sent back with its original time
});

await test('new proposals replace old ones; old ones are kept as outdated and drawn dimmed on the calendar',async()=>{
  const w=boot();await ask(w,'a');
  const mk=(t,d)=>({title:t,departure_date:d,return_date:d.replace(/-\d\d$/,'-22'),stays:[],airport_access:'not_researched',tradeoffs:[],cost_summary:{components:[],known_subtotals:{},estimated_total:null,missing:[],notes:[],reference:{flights:{},hotels:[]}}});
  await respond(w,{options:[mk('First','2026-12-16')]});await ask(w,'b');await respond(w,{options:[mk('Second','2026-12-18')]});
  assert.ok(q(w,'.options-panel').textContent.includes('Second')&&q(w,'.options-panel').textContent.includes('Earlier proposals (outdated, 1)')&&q(w,'.option-card.outdated'));
  assert.ok(calText(w).includes('Old Plan A')&&calText(w).includes('Plan A'));
});

await test('validated events arrive before Writer and survive timeout without duplicates',async()=>{
  const w=boot();await ask(w,'events');
  const event={key:'test-event',title:'Test Cafe',title_ja:'テストカフェ',venue:'Tokyo',start_date:'2026-12-19',end_date:'2027-03-01',article_url:'https://collabo-cafe.com/events/collabo/test-event/',twitter_urls:[],excluded_dates:[]};
  const records={events:[event],flights:[],hotels:[]};
  w.__push({type:'run_started',session_id:'11111111-1111-1111-1111-111111111111'});
  w.__push({type:'workspace_update',data:{records}});await tick(30);
  assert.equal(qa(w,'.event-card').length,1);assert.ok(q(w,'.event-card').textContent.includes('Test Cafe'));
  await respond(w,{error:true,response:'Writer timeout; completed records preserved.',records});
  assert.equal(qa(w,'.event-card').length,1);assert.ok(q(w,'.event-card').textContent.includes('Test Cafe'));
});

console.log(`\n${passed} frontend tests passed (jsdom; no network, no browser).`);
