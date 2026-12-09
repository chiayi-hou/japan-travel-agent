'use strict';
const $=id=>document.getElementById(id);
const el=(tag,cls='',text)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=String(text);return x;};
const button=(text,fn,cls='quiet')=>{const x=el('button',cls,text);x.type='button';x.addEventListener('click',fn);return x;};
const clone=x=>JSON.parse(JSON.stringify(x));
const key='japan-travel-workspace-v1';
function defaults(){
    return {
        trip_name: 'My Japan trip',
        origin: '',
        destination: '',
        travel_window: '',
        travelers: '',
        priority_mode: 'rank',
        priorities: [],
        must_follow: '',
        nice_to_have: '',
        confirmed_bookings: '',
        existing_plans: ''
    };
}
function fresh(){return {trip:defaults(),sessionId:null,ready:false,messages:[],blocks:[],analysisContext:null,activity:[],calendar:newCal(),coverage:[],options:[],optionHistory:[],records:{flights:[],hotels:[]},reqNo:0, hiddenBlocks: [],};}
let state=fresh();try{const saved=JSON.parse(localStorage.getItem(key));if(saved?.trip&&Array.isArray(saved.messages)&&Array.isArray(saved.blocks)&&Array.isArray(saved.activity)){state=saved;}}catch{}
let busy=false;
function migrateState(){
    if(!Array.isArray(state.hiddenBlocks))state.hiddenBlocks=[];
    if(!Array.isArray(state.coverage))state.coverage=[];
    if(!Array.isArray(state.options))state.options=[];
    if(!Array.isArray(state.optionHistory))state.optionHistory=[];
    if(!state.records||!Array.isArray(state.records.flights))state.records={flights:[],hotels:[]};
    if(!Number.isFinite(state.reqNo))state.reqNo=0;
    if(!state.calendar||!Array.isArray(state.calendar.items)){state.calendar=newCal();}
    if(!state.calendar.weather)state.calendar.weather={};  const old=state.dayLayer;delete state.dayLayer;if(old&&typeof old==='object')for(const d of Object.values(old)){if(hasWeather(d))setWeather(d);if(d.status==='holiday')upsertDay(d,'Public holidays');}
  const rest=absorbBlocks(state.blocks);state.blocks=rest;}
// Do not persist raw Google search responses or tool logs containing grounded results in localStorage.
function persist(){try{const clean=clone(state);clean.messages=clean.messages.map(({grounding,...m})=>grounding?.length?{...m,groundingUnavailable:true}:m);clean.activity=[];localStorage.setItem(key,JSON.stringify(clean));}catch{toast('Browser storage unavailable; changes remain in this tab.');}}
let toastTimer;function toast(text){$('toast').textContent=text;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>{$('toast').hidden=true;},3000);}
const meta = [
    [
        'must_follow',
        'Must Follow',
        '◇',
        'Non-negotiable dates, events, budget limits, or other requirements.'
    ],
    [
        'nice_to_have',
        'Nice to Have',
        '♡',
        'Flexible preferences and trade-offs you are willing to make.'
    ],
    [
        'confirmed_bookings',
        'Confirmed Bookings',
        '▣',
        'Flights, hotels or activities already booked. Avoid private confirmation numbers.'
    ],
    [
        'existing_plans',
        'Existing Plans',
        '▤',
        'Places to visit and tentative plans you already have.'
    ]
];
const labels={trip_name:'Trip name',origin:'Departure city / airport',destination:'Destination(s)',travel_window:'Travel dates / flexible window',travelers:'Travelers',...Object.fromEntries(meta.map(x=>[x[0],x[1]]))};
function countLines(s){return String(s||'').split('\n').filter(x=>x.trim()).length;}
function renderTrip(){
    updateWorkspaceStatus();

    const t = state.trip;

    $('tripName').textContent =
        t.trip_name || 'My Japan trip';

    $('tripSubtitle').textContent =
        [t.destination, t.travel_window]
            .filter(Boolean)
            .join(' · ') || 'Add dates and destinations';

    $('contextMenu').replaceChildren();

    meta.forEach(([k, name, icon]) => {
        const b = el('button', 'menu-item');

        b.append(el('span', 'menu-icon', icon));

        const txt = el('span');
        const count = countLines(t[k]);

        txt.append(
            el('strong', '', name),
            el('small', '',
                `${count} ${count === 1 ? 'item' : 'items'}`
            )
        );

        b.append(txt, el('span', 'muted', '›'));
        b.onclick = () => openEditor(k);

        $('contextMenu').append(b);
    });
}function setPage(which){$('workspacePage').hidden=which!=='workspace';$('activityPage').hidden=which!=='activity';$('workspaceTab').classList.toggle('active',which==='workspace');$('activityTab').classList.toggle('active',which==='activity');if(which==='activity')renderActivity();}
$('workspaceTab').onclick=()=>setPage('workspace');$('activityTab').onclick=()=>setPage('activity');
function field(label,value,change,{multiline=false,placeholder='',max=6000}={}){const l=el('label','field');l.append(el('span','',label));const input=el(multiline?'textarea':'input');input.value=value||'';input.placeholder=placeholder;input.maxLength=max;input.oninput=()=>change(input.value);l.append(input);return l;}
function tripFields(draft){const box=el('div');[['trip_name','My Japan trip',120],['origin','e.g. New York (JFK)',200],['destination','e.g. Tokyo and Kyoto',200],['travel_window','e.g. April or May 2027, 7–10 days',300],['travelers','e.g. 2 adults',200]].forEach(([k,p,max])=>box.append(field(labels[k],draft[k],v=>draft[k]=v,{placeholder:p,max})));return box;}
function preferenceEditor(draft){
    const wrap = el('div');

    const editor = field(
        'Nice to Have',
        draft.nice_to_have,
        v => draft.nice_to_have = v,
        {
            multiline: true,
            placeholder:
                'Describe your preferences and what you are willing to compromise on...'
        }
    );

    wrap.append(editor);

    const examples = [
        'I prefer lower prices, but I am willing to spend an extra NT$1,000 to avoid public holidays.',

        'I am willing to pay slightly more for better weather and a lower chance of rain.',

        'I prefer early arrivals and late departures, even if the flights are slightly more expensive.',

        'I prefer hotels with direct airport bus services over cheaper hotels that require multiple transfers.',

        'I prefer staying at the same hotel unless switching hotels saves more than NT$3,000.',

        'I can extend my trip by one day if the overall travel cost is lower.',

        'I would like to visit Tokyo DisneySea if my remaining budget allows.',

        'I would prioritize travel dates with events related to my favorite anime or artists.'
    ];

    const hints = el('details');
    hints.open = true;

    hints.append(
        el('summary', '', 'Need some inspiration?'),
        el(
            'p',
            'muted',
            'Click an example to add it, then adjust it to match your own preferences.'
        )
    );

    const input = editor.querySelector('textarea');

    examples.forEach(example => {
        const item = button(
            '+ ' + example,
            () => {
                const current =
                    draft.nice_to_have.trim();

                if (current.includes(example)) {
                    return;
                }

                const next = current
                    ? current + '\n' + example
                    : example;

                if (next.length > 6000) {
                    toast('Maximum preference length reached.');
                    return;
                }

                draft.nice_to_have = next;
                input.value = next;
            },
            'quiet'
        );

        item.style.display = 'block';
        item.style.width = '100%';
        item.style.textAlign = 'left';
        item.style.whiteSpace = 'normal';
        item.style.marginBottom = '8px';

        hints.append(item);
    });

    wrap.append(hints);

    return wrap;
}
const modal=$('modal');function modalFrame(title,desc,content,actions,step){const box=el('div','modal-inner');if(step)box.append(el('div','step-label',step));const top=el('div','modal-top');top.append(el('h2','',title),button('×',()=>modal.close(),'icon-btn'));box.append(top,el('p','',desc),content);const bottom=el('div','modal-actions');actions.forEach(x=>bottom.append(x));box.append(bottom);$('modalBody').replaceChildren(box);if(!modal.open)modal.showModal();}
function saveTrip(draft){state.trip=draft;state.ready=true;persist();renderTrip();modal.close();toast('Trip context saved. No searches were started.');syncTripCalendar();}
function openEditor(k){
    if(busy){
        toast(
            'Finish the current request before editing your trip.'
        );
        return;
    }

    const draft = clone(state.trip);
    const m = meta.find(x => x[0] === k);

    if(k !== 'trip' && !m) return;

    let content;

    if(k === 'trip'){
        content = tripFields(draft);
    }else if(k === 'nice_to_have'){
        content = preferenceEditor(draft);
    }else{
        content = field(
            m[1],
            draft[k],
            v => draft[k] = v,
            {
                multiline: true,
                placeholder: 'Enter one item per line…'
            }
        );
    }

    modalFrame(
        k === 'trip' ? 'Trip details' : m[1],
        k === 'trip'
            ? 'You can leave any details undecided.'
            : m[3],
        content,
        [
            button('Cancel', () => modal.close()),
            button(
                'Save changes',
                () => saveTrip(draft),
                'primary'
            )
        ]
    );
}
$('editTrip').onclick=()=>openEditor('trip');
function onboarding(){
    const draft = clone(state.trip);

    function step1(){
        modalFrame(
            'Tell us about your trip',
            'Share what you know so far. Everything is optional and editable.',
            tripFields(draft),
            [
                button('Skip setup', () => {
                    state.ready = true;
                    persist();
                    modal.close();
                }),
                button(
                    'Continue →',
                    step2,
                    'primary'
                )
            ],
            'STEP 1 OF 2'
        );
    }

    function step2(){
        const content = el('div');

        meta.forEach(([k, n, _, d]) => {
            if(k === 'nice_to_have'){
                content.append(
                    preferenceEditor(draft)
                );
            }else{
                content.append(
                    field(
                        n,
                        draft[k],
                        v => draft[k] = v,
                        {
                            multiline: true,
                            placeholder: d
                        }
                    )
                );
            }
        });

        modalFrame(
            'What matters for your trip?',
            'Tell us what is essential and where you are willing to compromise.',
            content,
            [
                button('← Back', step1),
                button(
                    'Start planning',
                    () => saveTrip(draft),
                    'primary'
                )
            ],
            'STEP 2 OF 2'
        );
    }

    step1();
}
function safeLink(src){try{const u=new URL(src.url);if(!['https:','http:'].includes(u.protocol))return null;const a=el('a','',src.title||u.hostname);a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a;}catch{return null;}}
function safeUrl(u){try{const x=new URL(String(u));return ['https:','http:'].includes(x.protocol)?x.href:null;}catch{return null;}}
function linkEl(url,label,cls=''){const href=safeUrl(url);if(!href)return null;const a=el('a',cls,label||new URL(href).hostname);a.href=href;a.target='_blank';a.rel='noopener noreferrer';return a;}
// Limited, safe Markdown: **bold** and [text](http(s) URL). Everything else is literal text; no innerHTML.
function richText(parent,text){const re=/\*\*(.+?)\*\*|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;const src=String(text??'');let last=0,m;while((m=re.exec(src))){if(m.index>last)parent.append(document.createTextNode(src.slice(last,m.index)));if(m[1]!==undefined)parent.append(el('strong','',m[1]));else{const a=linkEl(m[3],m[2]);parent.append(a||document.createTextNode(m[2]));}last=re.lastIndex;}if(last<src.length)parent.append(document.createTextNode(src.slice(last)));return parent;}
const rich=(tag,cls,text)=>richText(el(tag,cls?cls+' rich':'rich'),text);
function sources(list){const div=el('div','sources');(list||[]).forEach(s=>{const a=safeLink(s);if(a)div.append(a);});return div;}
function addGrounding(parent,entries){(entries||[]).forEach(g=>{const box=el('details','grounding');box.open=false;box.append(el('summary','','Google Search evidence'),el('div','body-copy',g.answer||''),sources(g.sources));if(g.retrieved_at)box.append(el('small','',`Retrieved: ${g.retrieved_at}`));if(g.search_suggestions_html){const iframe=el('iframe');iframe.title='Google Search suggestions';iframe.setAttribute('sandbox','allow-popups allow-popups-to-escape-sandbox');iframe.referrerPolicy='no-referrer';iframe.srcdoc=g.search_suggestions_html;box.append(iframe);}parent.append(box);});}
function addProposal(parent,m){if(!m.context_changes?.length||m.proposalStatus)return;const box=el('div','proposal');box.append(el('strong','','Suggested trip context update'));m.context_changes.forEach(c=>box.append(el('pre','',`${labels[c.field]||c.field}:\n${c.value}`)));const actions=el('div','actions');actions.append(button('Apply changes',()=>{if(busy){toast('Wait for the current request.');return;}if(m.contextVersion!==JSON.stringify(state.trip)){toast('Trip context has changed. Please use the editor to apply this update.');return;}for(const c of m.context_changes){if(!Object.hasOwn(labels,c.field)||c.field==='priorities')continue;state.trip[c.field]=String(c.value).slice(0,['trip_name'].includes(c.field)?120:['origin','destination','travelers'].includes(c.field)?200:c.field==='travel_window'?300:6000);}m.proposalStatus='applied';persist();renderTrip();renderMessages();syncTripCalendar();toast('Trip context updated.');},'primary'),button('Dismiss',()=>{m.proposalStatus='dismissed';persist();renderMessages();}));box.append(actions);parent.append(box);}
function renderMessages(){const log=$('messages');log.replaceChildren();const all=state.messages.length?state.messages:[{role:'assistant',text:'Hi! I can help you compare travel dates, flights, hotels, weather, crowds, and transportation in Japan. Tell me what you are deciding.'}];all.forEach(m=>{const box=el('div',`message ${m.role}${m.loading?' loading':''}`);box.append(el('div','role',m.role==='user'?'YOU':'ASSISTANT'),rich('div','bubble',m.text));addGrounding(box,m.grounding);if(m.groundingUnavailable&&!m.grounding?.length)box.append(el('small','','Previous search evidence is not retained in browser storage. Ask for a fresh verification if needed.'));addProposal(box,m);log.append(box);});log.scrollTop=log.scrollHeight;}
function tableBlock(b){const wrap=el('div','table-wrap'),t=el('table'),head=el('thead'),r=el('tr');(b.columns||[]).forEach(c=>r.append(el('th','',c)));head.append(r);t.append(head);const body=el('tbody');(b.rows||[]).forEach(row=>{if(row.length!==b.columns.length)return;const tr=el('tr');row.forEach(v=>tr.append(rich('td','',v)));body.append(tr);});t.append(body);wrap.append(t);return wrap;}
function chartBlock(b){const div=el('div','chart'),v=b.chart_values||[],l=b.chart_labels||[];if(v.length!==l.length||!v.length||!v.every(Number.isFinite))return el('div','empty','No comparable chart data.');const lo=Math.min(0,...v),hi=Math.max(0,...v),span=hi-lo||1,zero=(0-lo)/span*100;v.forEach((x,i)=>{const row=el('div','bar-row');row.append(el('span','',l[i]));const track=el('div','bar-track'),bar=el('div','bar-fill');bar.style.left=`${Math.min(zero,(x-lo)/span*100)}%`;bar.style.width=`${Math.abs(x)/span*100}%`;track.append(bar);row.append(track,el('span','bar-number',`${Number(x.toFixed(2))}${b.chart_unit?' '+b.chart_unit:''}`));div.append(row);});return div;}
// ---- Calendar: one accumulating store. New results add to it; only an explicit user request removes items. ----
const CAL_TAG={booking:'Confirmed booking',plan:'Your plan',user:'Added by you',option:'Current proposal',stay:'Proposed stay',option_old:'Outdated proposal',stay_old:'Outdated stay'};
const DAY_PRI={holiday:4,required:3,recommended:2,normal:1,unknown:0};
const isDateStr=d=>/^\d{4}-\d{2}-\d{2}$/.test(d||'')&&!isNaN(new Date(d+'T00:00:00Z'))&&new Date(d+'T00:00:00Z').toISOString().slice(0,10)===d;
const hasWeather=d=>Number.isFinite(d?.weather_code)||Number.isFinite(d?.temp_max)||Number.isFinite(d?.temp_min);
function hash(str){let h=5381;for(const c of String(str))h=((h<<5)+h+c.codePointAt(0))>>>0;return h.toString(36);}
function newCal(){return {items:[],weather:{},focus:'',undo:null,synced:''};}
const calView={month:null};
function cal(){return state.calendar;}
function upsertEvent(e,origin='research'){const title=String(e.title||e.title_ja||'').trim();if(!title)return null;const dated=isDateStr(e.start_date)&&isDateStr(e.end_date)&&e.start_date<=e.end_date;
  const item={kind:'event',origin,title,title_ja:e.title_ja||'',venue:e.venue||'',start_date:dated?e.start_date:'',end_date:dated?e.end_date:'',admission:e.admission||'',detail:e.detail||'',article_url:e.article_url||'',twitter_urls:e.twitter_urls||[],reservation_url:e.reservation_url||'',official_url:e.official_url||'',sources:e.sources||[],excluded_dates:e.excluded_dates||[]};
  item.id='e'+hash(e.key||[item.article_url||title,item.start_date,item.end_date,item.venue].join('|'));
  const old=cal().items.find(x=>x.id===item.id||(item.article_url&&x.article_url===item.article_url&&(!x.venue||!item.venue||x.venue===item.venue)&&x.start_date===item.start_date&&x.end_date===item.end_date));
  if(old){for(const k of Object.keys(item))if(k!=='id'&&k!=='origin'&&item[k]&&!(Array.isArray(item[k])&&!item[k].length))old[k]=item[k];return old;}   // update, never duplicate
  cal().items.push(item);return item;}
function upsertDay(d,group=''){if(!isDateStr(d.date)||!(d.label||d.value||d.detail||(d.status&&d.status!=='normal')))return null;
  const item={kind:'day',origin:'research',date:d.date,label:d.label||'',value:d.value||'',detail:d.detail||'',status:d.status||'normal',group};
  item.id='d'+hash([item.date,item.label,item.value,item.status,group].join('|'));
  if(!cal().items.some(x=>x.id===item.id))cal().items.push(item);return item;}
function setWeather(d){if(isDateStr(d?.date)&&hasWeather(d))cal().weather[d.date]={weather_code:d.weather_code??null,temp_max:d.temp_max??null,temp_min:d.temp_min??null,precip_probability:d.precip_probability??null};}
// Calendar blocks are absorbed into the store; other blocks are returned for the normal workspace.
function absorbBlocks(blocks){const rest=[];let earliest='';const note=d=>{if(d&&(!earliest||d<earliest))earliest=d;};
  for(const b of blocks||[]){if(b.kind!=='calendar'){rest.push(b);continue;}
    (b.event_ranges||[]).forEach(e=>{const it=upsertEvent(e);if(it?.start_date)note(it.start_date);});
    (b.calendar_days||[]).forEach(d=>{if(hasWeather(d))setWeather(d);const it=upsertDay(d,b.title||'');if(it)note(it.date);});
    if(/^\d{4}-(0[1-9]|1[0-2])$/.test(b.calendar_month||''))note(b.calendar_month+'-01');}
  if(earliest){cal().focus=earliest.slice(0,7);calView.month=null;}
  return rest;}
function applyCalendarChanges(changes){if(!changes?.length)return false;const before=clone({items:cal().items,weather:cal().weather});let changed=false;
  for(const ch of changes){if(ch.action==='add'){const it=upsertEvent({title:ch.title,title_ja:ch.title_ja,venue:ch.venue,detail:ch.detail,start_date:ch.start_date,end_date:ch.end_date||ch.start_date},'user');if(it){changed=true;if(it.start_date){cal().focus=it.start_date.slice(0,7);calView.month=null;}}}
    else if(ch.action==='remove')for(const id of ch.ids||[]){if(id==='weather'){if(Object.keys(cal().weather).length){cal().weather={};changed=true;}}else{const n=cal().items.length;cal().items=cal().items.filter(x=>x.id!==id);if(cal().items.length!==n)changed=true;}}}
  if(changed)cal().undo=before;return changed;}
function snapshotCalendar(){const out=cal().items.slice(0,290).map(x=>x.kind==='event'?{id:x.id,kind:'event',title:x.title,start:x.start_date,end:x.end_date,origin:x.origin}:{id:x.id,kind:'day',title:[x.label,x.value,x.group&&`(${x.group})`].filter(Boolean).join(' '),start:x.date,end:x.date,origin:x.origin});
  const w=Object.keys(cal().weather).sort();if(w.length)out.push({id:'weather',kind:'weather',title:'Weather forecasts',start:w[0],end:w.at(-1),origin:'forecast'});return out;}
const calHasContent=()=>cal().items.length>0||Object.keys(cal().weather).length>0||state.coverage.some(e=>e.kind!=='hotel');
// Saved Confirmed Bookings / Existing Plans appear on the calendar before any research.
let syncing=false;
async function syncTripCalendar(){const t=state.trip,key=JSON.stringify([t.confirmed_bookings||'',t.existing_plans||'',t.travel_window||'']);if(key===cal().synced||syncing)return;
  const drop=()=>{cal().items=cal().items.filter(x=>x.origin!=='booking'&&x.origin!=='plan');};
  if(!(t.confirmed_bookings||'').trim()&&!(t.existing_plans||'').trim()){drop();cal().synced=key;persist();renderWorkspace();return;}
  syncing=true;try{const res=await fetch('/calendar/extract',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirmed_bookings:t.confirmed_bookings||'',existing_plans:t.existing_plans||'',travel_window:t.travel_window||''})});
    const data=res.ok?await res.json():null;if(!data||data.error)throw Error('extract failed');
    drop();let earliest='';for(const it of data.items||[]){const added=upsertEvent({title:it.title,venue:it.venue,detail:it.detail,start_date:it.start_date,end_date:it.end_date||it.start_date},it.source_field==='confirmed_bookings'?'booking':'plan');if(added?.start_date&&(!earliest||added.start_date<earliest))earliest=added.start_date;}
    if(earliest){cal().focus=earliest.slice(0,7);calView.month=null;}cal().synced=key;persist();renderWorkspace();}
  catch{toast('Could not read dates from your bookings and plans.');}finally{syncing=false;}
  if(JSON.stringify([state.trip.confirmed_bookings||'',state.trip.existing_plans||'',state.trip.travel_window||''])!==key)syncTripCalendar();}
// WMO weather codes from the forecast tool -> icon and label (frontend lookup; the model never picks icons)
function wmo(code){if(!Number.isFinite(code))return null;const t=[[0,'☀️','Clear'],[1,'🌤️','Mostly clear'],[2,'⛅','Partly cloudy'],[3,'☁️','Overcast'],[45,'🌫️','Fog'],[48,'🌫️','Fog'],[51,'🌦️','Drizzle'],[53,'🌦️','Drizzle'],[55,'🌦️','Drizzle'],[56,'🌧️','Freezing drizzle'],[57,'🌧️','Freezing drizzle'],[61,'🌧️','Rain'],[63,'🌧️','Rain'],[65,'🌧️','Heavy rain'],[66,'🌧️','Freezing rain'],[67,'🌧️','Freezing rain'],[71,'🌨️','Snow'],[73,'🌨️','Snow'],[75,'❄️','Heavy snow'],[77,'🌨️','Snow grains'],[80,'🌦️','Showers'],[81,'🌦️','Showers'],[82,'⛈️','Heavy showers'],[85,'🌨️','Snow showers'],[86,'❄️','Heavy snow showers'],[95,'⛈️','Thunderstorm'],[96,'⛈️','Thunderstorm, hail'],[99,'⛈️','Thunderstorm, hail']].find(x=>x[0]===code);return t?{icon:t[1],text:t[2]}:null;}
const fmtTemp=v=>Number.isFinite(v)?`${Math.round(v)}°`:'';
function wxCell(d){const w=wmo(d.weather_code),t=[fmtTemp(d.temp_max),fmtTemp(d.temp_min)].filter(Boolean).join('/');if(!w&&!t)return null;return el('small','wx',[w?.icon,t].filter(Boolean).join(' '));}
function wxText(d){const w=wmo(d.weather_code),parts=[];if(w)parts.push(w.text);if(Number.isFinite(d.temp_max))parts.push(`high ${Math.round(d.temp_max)}°C`);if(Number.isFinite(d.temp_min))parts.push(`low ${Math.round(d.temp_min)}°C`);if(Number.isFinite(d.precip_probability))parts.push(`max precipitation chance ${Math.round(d.precip_probability)}%`);return parts.length?'Forecast: '+parts.join(', '):'';}

// ---- Search coverage (built by the backend from real tool calls) and travel options ----
const COV_STATUS={ok:'Priced',no_results:'No usable price',error:'Error',budget_exceeded:'Search blocked',no_match:'No matching property',ambiguous:'Ambiguous property'};
const fmtPrice=(v,c)=>Number.isFinite(v)?`${Math.round(v).toLocaleString('en')} ${c||''}`.trim():'—';
function ingestCoverage(list){for(const e of list||[]){if(!e||!e.kind)continue;const key=hash(JSON.stringify([e.kind,e.route,e.keyword,e.range_start,e.range_end,e.outbound,e.return,e.check_in,e.check_out,e.search_type,e.status,e.retrieved_at]));
  if(state.coverage.some(x=>x.key===key))continue;state.coverage.push({...e,key,id:undefined,req:state.reqNo});}
  if(state.coverage.length>80)state.coverage=state.coverage.slice(-80);}
function dateRange(a,b){const out=[];if(!isDateStr(a)||!isDateStr(b)||a>b)return out;const d=new Date(a+'T00:00:00Z');for(let n=0;n<70&&d.toISOString().slice(0,10)<=b;n++){out.push(d.toISOString().slice(0,10));d.setUTCDate(d.getUTCDate()+1);}return out;}
// date -> {marks:{priced,noquote,failed}, combos:[...]}; a round-trip price stays attached to its (outbound, return) pair.
function coverageIndex(){const idx={},span={min:'',max:''};const at=d=>idx[d]||(idx[d]={dep:[],ret:[],noquote:[],failed:[],budget:[]});const note=d=>{if(!d)return;if(!span.min||d<span.min)span.min=d;if(!span.max||d>span.max)span.max=d;};
  for(const e of state.coverage){if(e.kind==='hotel')continue;
    if(e.kind==='flight_calendar'){dateRange(e.range_start,e.range_end).forEach(d=>{note(d);});
      if(e.status==='ok'){const outs=new Set();for(const c of e.combos||[]){outs.add(c.outbound);at(c.outbound).dep.push({...c,mode:e.mode,route:e.route,t:e.retrieved_at});if(c.return)at(c.return).ret.push({...c,mode:e.mode,route:e.route,t:e.retrieved_at});}
        dateRange(e.range_start,e.range_end).forEach(d=>{if(!outs.has(d))at(d).noquote.push({kind:'calendar',route:e.route,mode:e.mode});});}
      else dateRange(e.range_start,e.range_end).forEach(d=>(e.status==='no_results'?at(d).noquote:e.status==='budget_exceeded'?at(d).budget:at(d).failed).push({kind:'calendar',route:e.route,mode:e.mode,status:e.status,why:e.limitations}));}
    else if(e.kind==='flight_detail'){const c={outbound:e.outbound,return:e.return,price:e.lowest_price,currency:e.currency,mode:e.mode,route:e.route,detail:true,basis:e.price_basis};
      [e.outbound,e.return].filter(Boolean).forEach(note);
      if(e.status==='ok'){at(e.outbound).dep.push(c);if(e.return)at(e.return).ret.push(c);}else{const k=e.status==='no_results'?'noquote':e.status==='budget_exceeded'?'budget':'failed';at(e.outbound)[k].push({kind:'detail',route:e.route,status:e.status,why:e.limitations});if(e.return)at(e.return)[k].push({kind:'detail',route:e.route,status:e.status,why:e.limitations});}}}
  return {idx,span};}
function coverageBatchTable(rows, title, open=false){
    const box=el('details','coverage coverage-batch');
    box.open=open;
    box.append(el('summary','',title));
  box.append(el('p','muted','Built from the actual tool calls. A searched date is not a verified price; a round-trip price belongs to its date pair. Dates not listed here were never searched.'));
  const wrap=el('div','table-wrap'),t=el('table'),head=el('thead'),hr=el('tr');['Type','What was searched','Dates','Result','Mode','Retrieved','Limits'].forEach(h=>hr.append(el('th','',h)));head.append(hr);t.append(head);const body=el('tbody');
  rows.forEach(e=>{const tr=el('tr');const what=e.kind==='hotel'?`${e.keyword||'hotel'}`:`${e.route||''}`;
    const dates=e.kind==='hotel'?`${e.check_in} → ${e.check_out}${e.nights?` (${e.nights}n)`:''}`:e.kind==='flight_calendar'?`${e.range_start} – ${e.range_end}${e.round_trip_days?`, ${e.round_trip_days}-day gap`:e.fixed_outbound?', fixed outbound':''}`:`${e.outbound}${e.return?' → '+e.return:' (one-way)'}`;
    let result=COV_STATUS[e.status]||e.status;if(e.status==='ok'){if(e.kind==='flight_calendar')result+=`: ${(e.combos||[]).length} date pairs`;else if(e.kind==='flight_detail')result+=`: ${e.option_count} options, from ${fmtPrice(e.lowest_price,e.currency)}`;else result+=`: ${e.hotel_count} hotels`;}
    const label={flight_calendar:'Flight calendar quote',flight_detail:'Detailed flight search',hotel:'Hotel stay search'}[e.kind]+(e.search_type&&e.search_type.startsWith('detail_')?` (${e.search_type.slice(7).replace('_',' ')})`:'');
    [label,what,dates,result,e.mode||'—',e.retrieved_at?(fmtTime(e.retrieved_at)||e.retrieved_at):'—',e.limitations||''].forEach(v=>tr.append(el('td','',v)));body.append(tr);});
  t.append(body);wrap.append(t);box.append(wrap);
  const cals=rows.filter(e=>e.kind==='flight_calendar'&&e.status==='ok'&&(e.combos||[]).length);if(cals.length){const d=el('details','coverage-pairs');d.append(el('summary','','Date pairs quoted (round trip, per pair)'));const pw=el('div','table-wrap'),pt=el('table'),ph=el('thead'),pr=el('tr');['Depart','Return','Price','Route','Mode'].forEach(h=>pr.append(el('th','',h)));ph.append(pr);pt.append(ph);const pb=el('tbody');
    cals.forEach(e=>(e.combos||[]).forEach(c=>{const tr=el('tr');[c.outbound,c.return||'one-way',fmtPrice(c.price,c.currency)+(c.return?' round trip':' one-way'),e.route,e.mode||'—'].forEach(v=>tr.append(el('td','',v)));pb.append(tr);}));pt.append(pb);pw.append(pt);d.append(pw);box.append(d);}
  return box;}
  function coverageTable(){
    const rows = state.coverage;
    const box = el('details', 'coverage');

    box.open = true;

    box.append(
        el('summary', '',
            `Search Coverage (${rows.length} searches)`
        )
    );

    const categories = [
        {
            title: 'Flight Search Coverage',
            rows: rows.filter(e =>
                e.kind === 'flight_calendar' ||
                e.kind === 'flight_detail'
            )
        },
        {
            title: 'Hotel Search Coverage',
            rows: rows.filter(e =>
                e.kind === 'hotel'
            )
        }
    ];

    categories.forEach(category => {
        if(!category.rows.length) return;

        const section = el(
            'details', 'coverage-category'
        );

        section.open = true;

        section.append(
            el('summary', '', category.title)
        );

        const groups = new Map();

        category.rows.forEach(e => {
            const req = e.req ?? -1;

            if(!groups.has(req)){
                groups.set(req, []);
            }

            groups.get(req).push(e);
        });

        const batches = [...groups.entries()]
            .sort((a,b) => b[0] - a[0]);

        batches.forEach(([req, records], i) => {
            const title = req === -1
                ? 'Earlier searches'
                : `Request #${req}`;

            section.append(
                coverageBatchTable(
                    records,
                    `${title} (${records.length} searches)`,
                    i === 0
                )
            );
        });

        box.append(section);
    });

    return box;
}
function applyOptionsToCalendar(opts,old=false,tag=''){let earliest='';const so=old?'option_old':'option',ss=old?'stay_old':'stay';(opts||[]).forEach((o,i)=>{const name=`${old?'Old ':''}Plan ${String.fromCharCode(65+i)}${tag}`;
  if(isDateStr(o.departure_date)&&isDateStr(o.return_date)&&o.departure_date<=o.return_date){upsertEvent({title:name,detail:`${o.title}: flight out ${o.departure_date}, back ${o.return_date}.`,start_date:o.departure_date,end_date:o.return_date},so);if(!earliest||o.departure_date<earliest)earliest=o.departure_date;}
  for(const st of o.stays||[]){if(isDateStr(st.check_in)&&isDateStr(st.check_out)&&st.check_in<=st.check_out){const last=new Date(st.check_out+'T00:00:00Z');last.setUTCDate(last.getUTCDate()-1);const end=last.toISOString().slice(0,10);
    upsertEvent({title:`${old?'Old ':''}Stay · ${st.city}`,detail:`${o.title}: check-in ${st.check_in}, check-out ${st.check_out}. ${st.transfer_note||''}`,start_date:st.check_in,end_date:end>=st.check_in?end:st.check_in},ss);
    if(!old)upsertDay({date:st.check_in,label:`Check in: ${st.city}`,detail:`${o.title}. Hotel transfer / check-in day.`,status:'recommended'},'Proposed option');}}});
  if(earliest&&!old){cal().focus=earliest.slice(0,7);calView.month=null;}}
function setNewOptions(opts){const stale=cal().items.filter(x=>['option','stay'].includes(x.origin));
  if(state.options.length){state.optionHistory.unshift({options:state.options,replacedAt:new Date().toISOString()});state.optionHistory=state.optionHistory.slice(0,3);}
  cal().items=cal().items.filter(x=>!['option','stay','option_old','stay_old'].includes(x.origin)&&!(x.kind==='day'&&x.group==='Proposed option'));
  state.options=opts;state.optionHistory.forEach(h=>applyOptionsToCalendar(h.options,true));applyOptionsToCalendar(opts);}

// ---- Retrieved records (validated tool results, rendered directly; the Writer never regenerates them) ----
function ingestRecords(rec){const add=(list,arr,cap)=>{for(const r of arr||[]){if(!r?.key||list.some(x=>x.key===r.key))continue;list.push({...r,req:state.reqNo});}while(list.length>cap)list.shift();};
  add(state.records.flights,rec.flights,80);add(state.records.hotels,rec.hotels,40);
  let first='';for(const e of rec.events||[]){const it=upsertEvent(e);if(it?.start_date&&(!first||it.start_date<first))first=it.start_date;}
  if(first){cal().focus=first.slice(0,7);calView.month=null;}}
// Validated factual data can arrive before (or without) final synthesis.
function applyResearchData(data){let changed=false;const before=JSON.stringify(state.calendar);
  if(data.records&&Object.values(data.records).some(a=>Array.isArray(a)&&a.length)){ingestRecords(data.records);changed=true;}
  if(data.coverage?.length){ingestCoverage(data.coverage);changed=true;}
  if(data.calendar_updates?.length){data.calendar_updates.forEach(setWeather);changed=true;}
  return changed||JSON.stringify(state.calendar)!==before;}

function buildEvidence(){const slim=o=>{const cs=o.cost_summary||{},ref=cs.reference||{},fl=ref.flights||{};return {title:o.title,departure_date:o.departure_date,return_date:o.return_date,cost_summary:{known_subtotals:cs.known_subtotals,estimated_total:cs.estimated_total,missing:cs.missing,components:(cs.components||[]).slice(0,8),reference:{flights:{reference_quotes:fl.reference_quotes,final_pair_quotes:fl.final_pair_quotes,return_selected:fl.return_selected},hotels:(ref.hotels||[]).map(h=>({city:h.city,priced:h.priced}))}}};};
  const f=r=>{const c={...r};delete c.choices;return c;};
  return {options:state.options.slice(0,4).map(slim),flights:state.records.flights.slice(-20).map(f),hotels:state.records.hotels.slice(-10).map(f)};}
const BASIS={round_trip_quote_for_outbound_selection_not_final:'Round-trip reference (outbound choice, not final)',round_trip_total_for_selected_outbound_and_return:'Round-trip total (selected pair)',one_way:'One way'};
function provLabel(r){const when=fmtTime(r.retrieved_at);const base=r.mode==='mock'?'Mock test data':r.cache_hit?'Cached live result':'Live';const earlier=(r.req!=null&&r.req<state.reqNo)?' · previously retrieved':'';return `${base}${when?' · '+when:''}${earlier}`;}
const fmtDur=m=>Number.isFinite(m)?`${Math.floor(m/60)}h ${m%60}m`:'';
const hhmm=t=>(t||'').slice(11,16),dd=t=>(t||'').slice(0,10);
const flightView={sort:'price',nonstop:false};
function flightResults(){const all=state.records.flights;if(!all.length)return null;const box=el('div','flight-results');
  const bar=el('div','result-controls');const sel=el('select');[['price','Sort: price'],['depart','Sort: departure time'],['duration','Sort: duration']].forEach(([v,t])=>{const o=el('option','',t);o.value=v;if(flightView.sort===v)o.selected=true;sel.append(o);});sel.onchange=()=>{flightView.sort=sel.value;renderWorkspace();};
  const lab=el('label','');const cb=el('input');cb.type='checkbox';cb.checked=flightView.nonstop;cb.onchange=()=>{flightView.nonstop=cb.checked;renderWorkspace();};lab.append(cb,document.createTextNode(' Nonstop only'));bar.append(sel,lab);box.append(bar);
  const groups={};all.filter(f=>!flightView.nonstop||f.nonstop).forEach(f=>{const k=[f.stage,f.outbound_date,f.return_date,f.from,f.to].join('|');(groups[k]=groups[k]||[]).push(f);});
  const cmp={price:(a,b)=>a.price-b.price,depart:(a,b)=>String(a.departs).localeCompare(String(b.departs)),duration:(a,b)=>(a.duration_min||1e9)-(b.duration_min||1e9)}[flightView.sort];
  Object.values(groups).forEach(rows=>{rows.sort(cmp);const f0=rows[0];const d=el('details','flight-group');d.open=true;
    d.append(el('summary','',`${f0.outbound_date||''}${f0.return_date?' → '+f0.return_date:' (one-way)'} · ${f0.from||''}→${f0.to||''} · ${rows.length} result${rows.length===1?'':'s'}${f0.stage==='return_options'?' · return leg':''}`));
    d.append(el('p','muted',`${BASIS[f0.price_basis]||f0.price_basis||''}${f0.travelers?` · ${f0.travelers.adults} adult(s)${f0.travelers.children?', '+f0.travelers.children+' child(ren)':''}`:''}. The source does not say whether prices are per person or for all travelers.`));
    const wrap=el('div','table-wrap'),t=el('table'),hd=el('thead'),hr=el('tr');['Flight','Departs','Arrives','Duration','Stops','Price','Retrieved'].forEach(h=>hr.append(el('th','',h)));hd.append(hr);t.append(hd);const tb=el('tbody');
    rows.forEach(f=>{const tr=el('tr');const next=f.arrival_date_offset_days>0?` (+${f.arrival_date_offset_days}d)`:'';
      [`${f.airline||''} ${(f.flight_numbers||[]).join(', ')}`.trim()+(f.baggage?.length?` · ${f.baggage.join(', ')}`:''),`${dd(f.departs)} ${hhmm(f.departs)} ${f.from||''}`,`${dd(f.arrives)} ${hhmm(f.arrives)} ${f.to||''}${next}`,fmtDur(f.duration_min),f.nonstop?'Nonstop':`${f.stops} stop${f.stops===1?'':'s'}`,fmtPrice(f.price,f.currency),provLabel(f)].forEach(v=>tr.append(el('td','',v)));tb.append(tr);});
    t.append(tb);wrap.append(t);d.append(wrap);box.append(d);});
  return box;}
const MATCH={matched:'Matched property',area_match:'Area match',nearby_alternative:'Nearby alternative (verify location)'};
function hotelResults(){const all=state.records.hotels;if(!all.length)return null;const box=el('div','options hotel-results');
  all.forEach(h=>{const c=el('article','plan hotel-card');const t=el('h4');const a=linkEl(h.url,h.name||'Hotel','event-title-link');t.append(a||document.createTextNode(h.name||'Hotel'));c.append(t,el('p','muted',[h.area,h.address].filter(Boolean).join(' · ')),el('p','',`${h.check_in} → ${h.check_out} (${h.nights} night${h.nights===1?'':'s'}) · ${h.adults||1} adult(s), ${h.rooms||1} room(s)`),
    el('p','price',h.price!=null?fmtPrice(h.price,h.currency):'No price returned'),el('small','muted',h.price_note||''),el('small','muted',h.availability||''),
    el('p','',[MATCH[h.match_status]||'',Number.isFinite(h.rating)?`Rating ${h.rating}${h.review_count?` (${h.review_count} reviews)`:''}`:''].filter(Boolean).join(' · ')),el('small','muted',provLabel(h)));box.append(c);});
  return box;}
function forecastList(){const days=Object.keys(cal().weather).sort();if(!days.length)return null;const wrap=el('div','table-wrap'),t=el('table'),tb=el('tbody');days.forEach(d=>{const w=cal().weather[d],tr=el('tr');[d,wxText(w).replace('Forecast: ','')||'—'].forEach(v=>tr.append(el('td','',v)));tb.append(tr);});t.append(tb);wrap.append(t);return wrap;}
function eventList(){const evs=cal().items.filter(x=>x.kind==='event'&&x.origin==='research');if(!evs.length)return null;const box=el('div','event-links-list');
  [...evs].sort((a,b)=>(a.start_date||'9999').localeCompare(b.start_date||'9999')).forEach(e=>{const row=el('div','event-row');const h=el('strong');const a=linkEl(e.article_url,e.title||e.title_ja||'Event','event-title-link');h.append(a||document.createTextNode(e.title||e.title_ja));row.append(h,el('small','muted',[e.start_date?(e.start_date===e.end_date?e.start_date:`${e.start_date} — ${e.end_date}`):'Dates not confirmed',e.venue].filter(Boolean).join(' · ')));
    const links=el('span','event-links');const r=linkEl(e.reservation_url,'Reservation','event-link');if(r)links.append(r);(e.twitter_urls||[]).forEach((u,i)=>{const x=linkEl(u,'X / Twitter'+((e.twitter_urls.length>1)?' '+(i+1):''),'event-link');if(x)links.append(x);});const o=linkEl(e.official_url,'Official site','event-link');if(o)links.append(o);if(links.childNodes.length)row.append(links);box.append(row);});return box;}
function subsection(title,node){if(!node)return null;const d=el('details','subsection');d.open=true;d.append(el('summary','',title),node);return d;}
function isBlockHidden(id){
    return state.hiddenBlocks.includes(id);
}

// Append new analyses; exact duplicates retain their original visibility state.
function mergeWorkspaceBlocks(existing,incoming){
    const out=[...(existing||[])];
    const seen=new Set(out.map(workspaceBlockId));
    for(const b of incoming||[]){const id=workspaceBlockId(b);if(!seen.has(id)){out.push(b);seen.add(id);}}
    return out;
}

function workspaceBlockId(b){
    return 'block:' + hash(JSON.stringify(b));
}

function dismissible(node, id){
    if(!node || isBlockHidden(id)){
        return null;
    }

    node.classList.add('dismissible-block');

    const close = button(
        '×',
        event => {
            event.preventDefault();
            event.stopPropagation();

            if(!isBlockHidden(id)){
                state.hiddenBlocks.push(id);
            }

            persist();
            renderWorkspace();

            toast('Hidden from workspace. Research data is preserved.');
        },
        'dismiss-block'
    );

    close.title = 'Hide from workspace';
    close.setAttribute(
        'aria-label',
        'Hide this information from workspace'
    );

    node.append(close);

    return node;
}
function blockPanel(b){
    const id = workspaceBlockId(b);

    if(isBlockHidden(id)){
        return null;
    }

    const p = el('section', 'panel');

    p.append(el('h3', '', b.title));

    if(b.description)
        p.append(rich('p', '', b.description));

    if(b.kind === 'table')
        p.append(tableBlock(b));

    if(b.kind === 'chart')
        p.append(chartBlock(b));

    if(b.kind === 'plans')
        p.append(planBlock(b));

    if(b.sources?.length)
        p.append(sources(b.sources));

    if(b.caveat)
        p.append(rich('p', 'caveat', b.caveat));

    return dismissible(p, id);
}
const blockInfo=b=>({section:b.section==='historical'?'historical':'live_research',sub:b.subsection||'other'});
function optionSetNote(h){return el('p','muted',`Replaced ${fmtTime(h.replacedAt)||''}: outdated proposals kept for reference.`);}
const ACCESS={bus_stops_at_hotel:'Airport bus stops at the hotel entrance',bus_stops_at_nearby_terminal_or_station:'Airport bus stops at a nearby terminal or station',hotel_connected_to_bus_terminal_indoors:'Hotel connected to the bus terminal indoors',needs_additional_transport:'Needs additional transport',not_researched:'Airport access not researched'};
function optionCards(list=state.options,outdated=false){const box=el('div','options');list.forEach((o,i)=>{const c=el('article','plan option-card'+(outdated?' outdated':''));c.append(el('div','tag',`${outdated?'OUTDATED · ':''}PLAN ${String.fromCharCode(65+i)}`),el('h4','',o.title));
  const g=o.geometry||{},nights=Number.isFinite(o.trip_nights)?o.trip_nights:g.trip_nights;
  c.append(el('p','muted',[o.departure_date&&`Depart ${o.departure_date}`,o.return_date&&`return ${o.return_date}`,o.arrival_date_japan?`arrive in Japan ${o.arrival_date_japan}`:'arrival date in Japan not verified',Number.isFinite(nights)&&`${nights} nights`].filter(Boolean).join(' · ')));
  (o.stays||[]).forEach((st,k)=>{const n=g.stay_nights?.[k]??Math.round((new Date(st.check_out)-new Date(st.check_in))/864e5);c.append(el('p','',`${st.city}${st.hotel?' · '+st.hotel:''}: ${st.check_in} → ${st.check_out}${Number.isFinite(n)?` (${n} night${n===1?'':'s'})`:''}`));});
  if(g.uncovered_nights>0)c.append(el('p','caveat',`${g.uncovered_nights} night(s) have no accommodation assigned yet.`));(g.issues||[]).forEach(x=>c.append(el('small','muted',x)));
  c.append(el('p','',(ACCESS[o.airport_access]||ACCESS.not_researched)+(o.airport_access_detail?': '+o.airport_access_detail:'')));
  const cs=o.cost_summary||{},ref=cs.reference||{},fl=ref.flights||{};
  const lines=el('div','price-lines');const line=(k,v)=>{const r=el('p','price-line');r.append(el('span','muted',k+': '),document.createTextNode(v));lines.append(r);};
  if(fl.reference_quotes){const q=fl.reference_quotes;line('Flight reference quotes',`${fmtPrice(q.min,q.currency).replace(/ [A-Z]{3}$/,'')}–${fmtPrice(q.max,q.currency)} (${q.count} round-trip quote${q.count===1?'':'s'}${q.nonstop_count?`, ${q.nonstop_count} nonstop`:''}; ${provLabel(q)})`);}
  if(fl.final_pair_quotes){const q=fl.final_pair_quotes;line('Selected pair total',`${fmtPrice(q.min,q.currency)}${q.max!==q.min?'–'+q.max.toLocaleString('en'):''}`);}
  if(fl.reference_quotes||fl.final_pair_quotes)line('Return flight selection',fl.return_selected?'Selected':'Not finalized');else if(!(cs.components||[]).some(k=>k.category==='flight'))line('Flights','No price retrieved');
  const hs=ref.hotels||[];if(hs.length)line('Accommodation pricing',hs.every(h=>h.priced)?'Prices retrieved for every stay (basis not stated by source)':hs.some(h=>h.priced)?'Incomplete':'Incomplete: no hotel price retrieved');
  c.append(lines);
  if(cs.components?.length){const t=el('table','cost-table'),b=el('tbody');cs.components.forEach(k=>{const tr=el('tr');[k.label,k.amount!=null?fmtPrice(k.amount,k.currency):'—',`${k.status}${k.basis?' · '+k.basis.replace(/_/g,' '):''}`].forEach(v=>tr.append(el('td','',v)));b.append(tr);});t.append(b);c.append(t);}
  const sub=Object.entries(cs.known_subtotals||{});c.append(el('p','price',cs.estimated_total?`${cs.estimated_total.estimated?'Estimated total':'Total'}: ${fmtPrice(cs.estimated_total.amount,cs.estimated_total.currency)}`:'Total trip cost: Incomplete'+(sub.length?` · confirmed so far ${sub.map(([cur,v])=>fmtPrice(v,cur)).join(' + ')}`:'')));
  if(cs.missing?.length)c.append(el('p','caveat','Missing or unverified: '+cs.missing.join('; ')));(cs.notes||[]).forEach(n=>c.append(el('small','muted',n)));
  if(fl.choices?.length){const d=el('details','choices');d.append(el('summary','',`Flight choices (${fl.choices.length})`));const ul=el('ul');fl.choices.forEach(f=>ul.append(el('li','',`${f.airline||''} ${(f.flight_numbers||[]).join(', ')} · ${hhmm(f.departs)}–${hhmm(f.arrives)} · ${f.nonstop?'nonstop':'connecting'} · ${fmtPrice(f.price,f.currency)}`)));d.append(ul);c.append(d);}
  hs.forEach(h=>{if(h.choices?.length){const d=el('details','choices');d.append(el('summary','',`Hotel choices · ${h.city} (${h.choices.length})`));const ul=el('ul');h.choices.forEach(x=>{const li=el('li');const a=linkEl(x.url,x.name||'Hotel','event-link');li.append(a||document.createTextNode(x.name||'Hotel'),document.createTextNode(` · ${x.price!=null?fmtPrice(x.price,x.currency):'no price'}`));ul.append(li);});d.append(ul);c.append(d);}});
  if(o.must_follow)c.append(el('div','section-label','Must Follow'),el('p','',o.must_follow));
  if(o.tradeoffs?.length){c.append(el('div','section-label','Trade-offs'));const ul=el('ul');o.tradeoffs.forEach(x=>ul.append(el('li','',x)));c.append(ul);}
  box.append(c);});return box;}
function calendarPanel(){
  const wrap=el('div','event-calendar');
  const events=cal().items.filter(x=>x.kind==='event').map((e,i)=>({...e,color:i%6,dated:Boolean(e.start_date&&e.end_date),excluded:new Set((e.excluded_dates||[]).filter(isDateStr))}));
  const dated=events.filter(e=>e.dated),dayItems=cal().items.filter(x=>x.kind==='day'),wx=cal().weather;
  const monthSet=new Set();const addRange=(a,b)=>{const [y,m]=a.slice(0,7).split('-').map(Number);const cur=new Date(Date.UTC(y,m-1,1));let n=0;while(cur.toISOString().slice(0,7)<=b.slice(0,7)&&n<60){monthSet.add(cur.toISOString().slice(0,7));cur.setUTCMonth(cur.getUTCMonth()+1);n++;}monthSet.add(b.slice(0,7));};
  dated.forEach(e=>addRange(e.start_date,e.end_date));dayItems.forEach(d=>monthSet.add(d.date.slice(0,7)));Object.keys(wx).forEach(d=>monthSet.add(d.slice(0,7)));
  const cov=coverageIndex();Object.keys(cov.idx).forEach(d=>monthSet.add(d.slice(0,7)));
  if(!monthSet.size)monthSet.add(new Date().toISOString().slice(0,7));
  const months=[...monthSet].sort();
  let current=months.includes(calView.month)?calView.month:months.includes(cal().focus)?cal().focus:months[0];
  const header=el('div','calendar-toolbar');header.append(el('p','event-calendar-note','Everything found or added stays here. Select a date for details. Blank dates do not prove nothing is happening.'));
  if(cal().undo){header.append(button('Undo last calendar change',()=>{const u=cal().undo;cal().items=u.items;cal().weather=u.weather;cal().undo=null;persist();renderWorkspace();},'quiet undo-btn'));}
  wrap.append(header);
  {const lg=el('details','cov-legend');lg.append(el('summary','muted','Legend: ✈ priced date pair · no price · failed · blocked · unsearched · blank = never searched'),el('p','muted','✈ dep/ret: a priced round-trip date pair starts or ends here (price is in the date details, never shown as a one-way fare). no price: searched, nothing usable. failed: error. blocked: not searched due to a system search limit or allocation rule (not your travel budget). unsearched: inside the searched window but not searched. Dashed outline: unsearched.'));wrap.append(lg);}
  const grid=el('div'),details=el('div','event-list');let chosen=null;
  function coverageDetail(c){const box=el('div','cov-detail');box.append(el('strong','','Flight search coverage'));
    const line=(x,role)=>box.append(el('p','',`${role}: ${x.outbound} → ${x.return||'one-way'} · ${fmtPrice(x.price,x.currency)} ${x.return?'round trip for this date pair':'one-way'}${x.detail?' (lowest detailed option)':' (calendar quote)'}${x.mode?' · '+x.mode:''}${x.route?' · '+x.route:''}`));
    c.dep.forEach(x=>line(x,'Departure date of'));c.ret.forEach(x=>line(x,'Return date of'));
    [...c.noquote,...c.failed,...c.budget].forEach(x=>box.append(el('p','muted',`${x.status==='budget_exceeded'?'Search blocked, not searched':x.status==='error'?'Search failed':'Searched, no usable price'}${x.route?' · '+x.route:''}${x.why?' · '+x.why:''}`)));return box;}
  function eventCard(e){const card=el('article','event-card'),name=e.title||e.title_ja||'Event';const head=el('div','event-card-heading');if(e.dated)head.append(el('span',`event-dot event-color-${e.color}`));const h=el('h4');const titleLink=linkEl(e.article_url,name,'event-title-link');h.append(titleLink||document.createTextNode(name));head.append(h);card.append(head);if(CAL_TAG[e.origin])card.append(el('p','muted',CAL_TAG[e.origin]));if(e.title_ja&&e.title_ja!==name)card.append(el('p','muted',e.title_ja));card.append(el('p','event-period',e.dated?(e.start_date===e.end_date?e.start_date:`${e.start_date} — ${e.end_date}`):'Dates not confirmed'));if(e.venue)card.append(el('p','',e.venue));if(e.admission||e.origin==='research'){const adm=el('p','event-admission rich');richText(adm,e.admission||'Reservation/admission information not confirmed.');const res=linkEl(e.reservation_url,'Reservation page','event-link');if(res)adm.append(document.createTextNode(' '),res);card.append(el('strong','event-admission-label','Reservation & admission'),adm);}if(e.detail)card.append(rich('p','event-detail',e.detail));if(e.excluded.size)card.append(el('p','muted','Documented closed dates: '+[...e.excluded].sort().join(', ')));const links=el('div','event-links');(e.twitter_urls||[]).forEach((u,i,arr)=>{const a=linkEl(u,arr.length>1?`X / Twitter ${i+1}`:'X / Twitter','event-link');if(a)links.append(a);});const off=linkEl(e.official_url,'Official site','event-link');if(off)links.append(off);if(links.childNodes.length)card.append(links);if(e.sources?.length)card.append(sources(e.sources));return card;}
  const eventsOn=iso=>dated.filter(e=>e.start_date<=iso&&iso<=e.end_date&&!e.excluded.has(iso));
  const daysOn=iso=>dayItems.filter(d=>d.date===iso);
  function dayCard(d){const c=el('div','day-item-card');c.append(el('strong','',[d.label,d.value].filter(Boolean).join(' · ')||'Note'));if(d.group)c.append(el('small','muted',d.group));if(d.detail)c.append(rich('p','',d.detail));return c;}
  function draw(){grid.replaceChildren();if(!months.length)return;const [y,m]=current.split('-').map(Number),idx=months.indexOf(current);
    const hdr=el('div','calendar-header'),prev=button('‹',()=>{current=months[idx-1];calView.month=current;chosen=null;draw();},'icon-btn'),next=button('›',()=>{current=months[idx+1];calView.month=current;chosen=null;draw();},'icon-btn');prev.disabled=idx<=0;next.disabled=idx>=months.length-1;
    hdr.append(prev,el('strong','',new Intl.DateTimeFormat('en',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(Date.UTC(y,m-1,1)))),next);grid.append(hdr);
    const g=el('div','calendar-grid event-grid');['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].forEach(d=>g.append(el('div','dow',d)));const offset=(new Date(Date.UTC(y,m-1,1)).getUTCDay()+6)%7;for(let i=0;i<offset;i++)g.append(el('div'));
    const n=new Date(Date.UTC(y,m,0)).getUTCDate();
    for(let d=1;d<=n;d++){const iso=`${current}-${String(d).padStart(2,'0')}`,evs=eventsOn(iso),dys=daysOn(iso),w=wx[iso],cv=cov.idx[iso],cvState=cv?(cv.dep.length||cv.ret.length?'priced':cv.noquote.length?'noquote':cv.budget.length?'budget':'failed'):(cov.span.min&&iso>=cov.span.min&&iso<=cov.span.max?'unsearched':'');
      const top=dys.reduce((a,x)=>(DAY_PRI[x.status]??1)>(DAY_PRI[a]??1)?x.status:a,'normal');
      const cell=button('',()=>{chosen=iso;draw();},`day ${evs.length?'event-day':''} ${top!=='normal'?top:(evs.length||dys.length||w||cvState==='priced'||cvState==='noquote'||cvState==='failed'||cvState==='budget'?'':'unknown')}${cvState?' cov-'+cvState:''}${chosen===iso?' chosen':''}`);
      cell.append(el('strong','',d));const wc=w&&wxCell(w);if(wc)cell.append(wc);
      if(cv){const tags=[cv.dep.length&&'✈ dep',cv.ret.length&&'✈ ret'].filter(Boolean);if(tags.length)cell.append(el('small','cov-tag cov-tag-priced',tags.join(' · ')));else if(cv.noquote.length)cell.append(el('small','cov-tag cov-tag-noquote','no price'));else if(cv.budget.length)cell.append(el('small','cov-tag cov-tag-budget','blocked'));else cell.append(el('small','cov-tag cov-tag-failed','failed'));}else if(cvState==='unsearched')cell.append(el('small','cov-tag cov-tag-unsearched','unsearched'));
      dys.slice(0,2).forEach(x=>cell.append(el('small','',[x.label,x.value].filter(Boolean).join(' '))));
      evs.slice(0,2).forEach(e=>cell.append(el('small',`event-pill event-color-${e.color} origin-${e.origin}`,e.title||e.title_ja||'Event')));
      const more=evs.length+dys.length-Math.min(2,dys.length)-Math.min(2,evs.length);if(more>0)cell.append(el('small','muted',`+${more} more`));
      if(!evs.length&&!dys.length&&!w&&!cvState)cell.append(el('small','','—'));
      cell.setAttribute('aria-label',iso);const sum=[...dys.map(x=>x.label),...evs.map(e=>e.title||e.title_ja)].filter(Boolean).join(', ');if(sum)cell.title=sum;g.append(cell);}
    grid.append(g);
    const sel=el('div','day-detail');if(!chosen)sel.append(el('p','','Select a date to see everything on the calendar for that day.'));else{sel.append(el('strong','',chosen));const w=wx[chosen];if(w){const t=wxText(w);if(t)sel.append(el('p','',t));}const cvc=cov.idx[chosen];if(cvc)sel.append(coverageDetail(cvc));daysOn(chosen).forEach(d=>sel.append(dayCard(d)));const found=eventsOn(chosen);found.forEach(e=>sel.append(eventCard(e)));if(!found.length&&!daysOn(chosen).length&&!w&&!cvc)sel.append(el('p','','Nothing on the calendar for this date; this does not mean there are no events.'));}
    grid.append(sel);}
  wrap.append(grid);
  draw();return wrap;}
function planBlock(b){const box=el('div','plans');(b.plans||[]).forEach((p,i)=>{const c=el('article','plan');c.append(el('div','tag',`PLAN ${String.fromCharCode(65+i)}`),el('h4','',p.title));if(p.cost)c.append(el('p','price',p.cost));if(p.dates)c.append(el('p','muted',p.dates));if(p.summary)c.append(el('p','',p.summary));for(const [name,items] of [['Benefits',p.benefits],['Trade-offs',p.tradeoffs]]){if(items?.length){c.append(el('div','section-label',name));const ul=el('ul');items.forEach(x=>ul.append(el('li','',x)));c.append(ul);}}if(p.constraints)c.append(el('div','section-label','Requirements'),el('p','',p.constraints));box.append(c);});return box;}
function updateWorkspaceStatus(){const outdated=state.blocks.length&&state.analysisContext&&state.analysisContext!==JSON.stringify(state.trip);const status=$('workspaceStatus');status.textContent=busy?'Researching…':outdated?'Context changed':state.blocks.length?'Saved analyses':'Ready to plan';status.title=outdated?'This analysis was produced before the latest trip changes. Ask the assistant to update it when ready.':'';status.classList.toggle('outdated',Boolean(outdated&&!busy));$('workspaceLoading').hidden=!busy;}
function renderWorkspace(){const root=$('workspaceContent');root.replaceChildren();updateWorkspaceStatus();
  if(state.hiddenBlocks.length){
    const toolbar = el('div', 'workspace-view-toolbar');

    toolbar.append(
        button(
            `Restore hidden (${state.hiddenBlocks.length})`,
            () => {
                state.hiddenBlocks = [];

                persist();
                renderWorkspace();

                toast('Hidden workspace information restored.');
            },
            'quiet restore-blocks'
        )
    );

    root.append(toolbar);
}
  const blocks = state.blocks
    .filter(b => !isBlockHidden(workspaceBlockId(b)))
    .map(b => ({b, ...blockInfo(b)}));
  const hasAny=state.options.length||blocks.length||state.records.flights.length||state.records.hotels.length||state.coverage.length||calHasContent();
  $('workspaceTitle').textContent=hasAny?'Your travel options':'Explore your options';
  // Fixed order, decided here (not by the Writer): 1 Calendar, 2 Recommended Travel Options, 3 Live Research, 4 Historical Insights.
  const cp=el('section','panel calendar-panel');cp.dataset.section='calendar';cp.append(el('h3','','Calendar'),calendarPanel());root.append(cp);
  if(
    (state.options.length || state.optionHistory.length)
    && !isBlockHidden('recommended-options')
){const p=el('section','panel options-panel');p.dataset.section='options';p.append(el('h3','','Recommended Travel Options'),el('p','muted','Decisions and trade-offs. Prices come from retrieved records only; missing parts are listed, never filled in.'));
    if(state.options.length)p.append(optionCards(state.options));
    if(state.optionHistory.length){const d=el('details','subsection');d.append(el('summary','',`Earlier proposals (outdated, ${state.optionHistory.length})`));state.optionHistory.forEach(h=>{d.append(optionSetNote(h),optionCards(h.options,true));});p.append(d);}
    root.append(
    dismissible(p, 'recommended-options')
);}
  const live=el('section','panel live-panel');live.dataset.section='live';live.append(el('h3','','Live Research'));let n=0;
const add = (title, node) => {
    if(!node) return;

    const id = 'live:' + title;

    if(isBlockHidden(id)) return;

    const sec = subsection(title, node);

    if(sec){
        live.append(dismissible(sec, id));
        n++;
    }
};
  add('Flight Results',flightResults());add('Hotel Results',hotelResults());
  const bsub=k=>{const list=blocks.filter(x=>x.section==='live_research'&&x.sub===k);if(!list.length)return null;const w=el('div');list.forEach(x=>w.append(blockPanel(x.b)));return w;};
  add('Airport Transportation',bsub('transport'));add('Weather Forecast',(()=>{const f=forecastList(),b=bsub('weather');if(!f&&!b)return null;const w=el('div');if(f)w.append(f);if(b)w.append(b);return w;})());
  add('Announced Events',(()=>{const e=eventList(),b=bsub('events');if(!e&&!b)return null;const w=el('div');if(e)w.append(e);if(b)w.append(b);return w;})());
  add('Search Coverage',state.coverage.length?coverageTable():null);add('Other',bsub('other'));
  if(n)root.append(live);
  const hist=blocks.filter(x=>x.section==='historical');if(hist.length){const hp=el('section','panel historical-panel');hp.dataset.section='historical';hp.append(el('h3','','Historical Insights'),el('p','muted','Past statistics. These are not current quotes or forecasts.'));
    const names={weather_history:'Historical Weather',tourism:'Tourism Demand',occupancy:'Accommodation Occupancy and Guest Nights',price_index:'Accommodation Price Indices',other:'Other Historical Data'};
    Object.keys(names).forEach(k=>{const list=hist.filter(x=>x.sub===k||(k==='other'&&!names[x.sub]));if(!list.length)return;const w=el('div');list.forEach(x=>w.append(blockPanel(x.b)));const sec=subsection(names[k],w);if(sec)hp.append(sec);});root.append(hp);}
  if(!hasAny){const hero=el('section','panel hero');hero.append(el('div','eyebrow','A TRIP THAT FITS YOU'),el('h2','','Make the journey yours.'),el('p','','Compare possibilities before you commit. Your priorities and existing plans shape the research; you decide what is worth the trade-off.'));const grid=el('div','quick-grid');['Compare April and May for a trip to Tokyo.','When is Japan typically less expensive to visit?','Help me find a hotel near a direct airport bus stop.','Compare weather and crowd patterns for my trip.'].forEach(q=>grid.append(button(q,()=>{$('chatInput').value=q;$('chatInput').focus();},'quick')));hero.append(grid);root.append(hero,el('div','empty','Your comparisons, calendars, flights, hotels and travel plans will appear here when they are useful. Simple questions stay in the chat.'));}}
let lastMetrics=null,runId='',selectedReq=null;
const activityRuns=new Map(),MAX_ACTIVITY_RUNS=20;
function beginActivityRequest(text){
  const req=state.reqNo;selectedReq=req;lastMetrics=null;runId='';
  activityRuns.set(req,{prompt:text,runId:'',metrics:null});
  while(activityRuns.size>MAX_ACTIVITY_RUNS){const old=activityRuns.keys().next().value;activityRuns.delete(old);state.activity=state.activity.filter(x=>x.req!==old);}
  if(window.selectContext)selectContext(null);
  renderActivityIfOpen();
}
function setRunMetrics(metrics){lastMetrics=metrics||null;const r=activityRuns.get(state.reqNo);if(r)r.metrics=lastMetrics;}
$('activityRun').onchange=()=>{selectedReq=Number($('activityRun').value);if(window.selectContext)selectContext(activityRuns.get(selectedReq)?.runId);renderActivity();};
const fmtTime=iso=>{const d=new Date(iso);return isNaN(d)?'':d.toLocaleTimeString([], {hour12:false});};
const pretty=v=>{if(typeof v!=='string')return JSON.stringify(v,null,2);try{return JSON.stringify(JSON.parse(v),null,2);}catch{return v;}};
const toolKey=(agent,id)=>id?`${agent}|${id}`:'';
function pushActivity(entry){entry.req=state.reqNo;entry.seq=state.activity.length+1;entry.open=false;state.activity.push(entry);return entry;}
function findTool(e){const k=toolKey(e.agent,e.id);let f=k&&[...state.activity].reverse().find(x=>x.req===state.reqNo&&x.kind==='tool'&&x.key===k);if(!f)f=[...state.activity].reverse().find(x=>x.req===state.reqNo&&x.kind==='tool'&&x.status==='running'&&x.agent===e.agent&&x.tool===e.tool&&!x.key);return f;}
function activityEvent(e){const ts=e.ts||new Date().toISOString(),agent=e.agent||'';switch(e.type){
case 'run_started':lastMetrics=null;runId=e.run_id||'';if(!activityRuns.has(state.reqNo))beginActivityRequest('Request');activityRuns.get(state.reqNo).runId=runId;if(selectedReq===state.reqNo&&window.selectContext)selectContext(runId);if(e.session_id){state.sessionId=e.session_id;persist();}pushActivity({kind:'run',ts,agent:'System',title:'Request started'});break;
case 'context':if(window.showContext)showContext(runId);return;
case 'task_assigned':pushActivity({kind:'task',ts,agent:'Lead Agent',title:`Assigned ${e.specialty||'research'} task ${e.task_id||''}`.trim(),assignee:agent,keyword:e.keyword||'',task:e.task||''});break;
case 'task_rejected':pushActivity({kind:'task',ts,agent:'Lead Agent',title:`Delegation to ${e.specialty||'research'} rejected`,status:'rejected',task:e.task||'',detail:e.reason||''});break;
case 'agent_started':pushActivity({kind:'agent',ts,agent,title:'Started'});break;
case 'agent_completed':pushActivity({kind:'agent',ts,agent,title:'Completed',status:'completed'});break;
case 'agent_failed':pushActivity({kind:'agent',ts,agent,title:'Failed'+(e.error?` (${e.error})`:''),status:'failed'});break;
case 'decision_started':pushActivity({kind:'agent',ts,agent:agent||'Lead Agent',title:e.text||'Reviewing research findings'});break;
case 'tool_started':pushActivity({kind:'tool',ts,agent,id:e.id||'',key:toolKey(agent,e.id),tool:e.tool,args:e.args??{},status:'running',result:null});break;
case 'tool_completed':{let t=findTool(e);if(!t)t=pushActivity({kind:'tool',ts,agent,id:e.id||'',key:toolKey(agent,e.id),tool:e.tool,args:{}});t.status=e.status||'returned';t.result=e.result??'';t.endTs=ts;t.durationMs=e.duration_ms??(new Date(ts)-new Date(t.ts));break;}
case 'final_response_received':pushActivity({kind:'run',ts,agent:'System',title:e.error?'Partial results returned; final synthesis incomplete':'Response ready',status:e.error?'failed':'completed'});break;
case 'evidence_warning':pushActivity({kind:'run',ts,agent:'System',title:e.text||'Session persistence warning',status:'warning'});break;
case 'answered_from_evidence':pushActivity({kind:'run',ts,agent:'Lead Agent',title:'Answered from stored evidence: no new research',detail:e.text||''});break;
case 'local_action':pushActivity({kind:'run',ts,agent:'System',title:'Local code execution',detail:e.text||''});break;
case 'routed_to_writer':pushActivity({kind:'run',ts,agent:'Lead Agent',title:'No research needed: sent directly to the Writer',detail:e.text||''});break;
case 'research_retry':pushActivity({kind:'run',ts,agent:agent||'Lead Agent',title:'Retrying: research was skipped',status:'retry',detail:e.text||''});break;
case 'research_not_started':pushActivity({kind:'run',ts,agent:agent||'Lead Agent',title:'No research was started',status:'failed',detail:e.text||''});break;
case 'run_completed':if(runId&&window.showContext)showContext(runId);pushActivity({kind:'run',ts,agent:'System',title:'Request completed'});break;
default:return;}
renderActivityIfOpen();}
// The final response repeats the full tool history. Only add calls that were not already streamed.
function mergeFinalActivity(data){for(const c of data.tool_calls||[]){const k=toolKey(c.agent,c.id);const dup=state.activity.some(x=>x.req===state.reqNo&&x.kind==='tool'&&((k&&x.key===k)||(!k&&x.tool===c.name&&x.agent===c.agent&&JSON.stringify(x.args)===JSON.stringify(c.args)&&x.result!==null)));if(!dup)pushActivity({kind:'tool',ts:new Date().toISOString(),agent:c.agent||'Previous agent',id:c.id||'',key:k,tool:c.name,args:c.args,status:c.status||'returned',result:c.result});}}
function interruptActivity(){state.activity.forEach(x=>{if(x.kind==='tool'&&x.status==='running')x.status='interrupted';});pushActivity({kind:'run',ts:new Date().toISOString(),agent:'System',title:'Request interrupted',status:'failed'});renderActivityIfOpen();}
function renderActivityIfOpen(){$('activityCount').textContent=state.activity.length;if(!$('activityPage').hidden)renderActivity();}
function jsonBlock(label,v){const box=el('div','log-json');box.append(el('h4','',label),el('pre','',pretty(v)));return box;}
function activityRow(x){const row=el('div',`log-item kind-${x.kind}${x.status?' st-'+x.status.replace(/[^a-z_]/gi,''):''}`);const head=el('div','log-head');head.append(el('time','log-time',fmtTime(x.ts)),el('span','log-agent',x.agent||''));
if(x.kind==='tool'){const d=el('details','log-tool');d.open=x.open;d.addEventListener('toggle',()=>{x.open=d.open;});const s=el('summary');s.append(el('strong','',x.tool),el('span','log-status',[x.status||'returned',x.durationMs!=null&&!isNaN(x.durationMs)?(x.durationMs/1000).toFixed(2)+'s':''].filter(Boolean).join(' · ')));d.append(s,el('small','',`Started ${fmtTime(x.ts)}`+(x.endTs?` · Completed ${fmtTime(x.endTs)}`:'')),jsonBlock('Arguments',x.args??{}),x.result===null?el('p','muted','Waiting for result…'):jsonBlock('Result',x.result));row.append(head,d);return row;}
head.append(el('strong','log-title',x.title));if(x.status)head.append(el('span','log-status',x.status));row.append(head);if(x.kind==='run'&&x.detail)row.append(el('small','',x.detail));
if(x.kind==='task'){if(x.assignee)row.append(el('small','',`Agent: ${x.assignee}`));if(x.keyword)row.append(el('p','log-keyword',`Keyword: ${x.keyword}`));if(x.task)row.append(el('p','log-task',x.task));if(x.detail)row.append(el('small','',x.detail));}
return row;}
function renderActivity(){
  $('activityCount').textContent=state.activity.length;
  const picker=$('activityRun'),list=$('activityList'),m=$('activityMetrics');
  picker.replaceChildren();
  for(const [req,r] of [...activityRuns].reverse()){
    const opt=el('option','',`Request ${req}: ${r.prompt.slice(0,100)}`);opt.value=String(req);picker.append(opt);
  }
  picker.disabled=!activityRuns.size;
  if(selectedReq!=null)picker.value=String(selectedReq);
  const r=activityRuns.get(selectedReq), metrics=r?.metrics;
  list.replaceChildren();m.replaceChildren();
  if(metrics){const panel=el('details','panel');panel.open=true;panel.append(el('summary','','Selected request metrics'),el('pre','',JSON.stringify(metrics,null,2)));m.append(panel);}
  const entries=state.activity.filter(x=>selectedReq==null||x.req===selectedReq);
  if(!entries.length){list.append(el('div','empty','No activity for this request in this tab yet.'));return;}
  const log=el('div','activity-log');entries.forEach(x=>log.append(activityRow(x)));list.append(log);
}
async function streamChat(payload){const res=await fetch('/chat/stream',{method:'POST',headers:{'Content-Type':'application/json','Accept':'text/event-stream'},body:JSON.stringify(payload)});if(!res.ok)throw Error(`HTTP ${res.status}`);if(!res.body)throw Error('Streaming unavailable');const reader=res.body.getReader(),decoder=new TextDecoder();let buffer='',final=null,completed=false;function processFrame(frame){const line=frame.split(/\r?\n/).filter(x=>x.startsWith('data:')).map(x=>x.slice(5).trimStart()).join('\n');if(!line)return;const event=JSON.parse(line);if(event.type==='final_response'){final=event.data;setRunMetrics(final.metrics||lastMetrics);mergeFinalActivity(final);activityEvent({type:'final_response_received',error:final.error});}else if(event.type==='workspace_update'){if(applyResearchData(event.data||{})){persist();renderWorkspace();}}else if(event.type==='stream_error')throw Error(event.error||'Stream failed');else if(event.type==='run_completed'){completed=true;activityEvent(event);}else activityEvent(event);}try{while(true){const {done,value}=await reader.read();if(done){buffer+=decoder.decode();break;}buffer+=decoder.decode(value,{stream:true});let i;while((i=buffer.indexOf('\n\n'))>=0){const frame=buffer.slice(0,i);buffer=buffer.slice(i+2);processFrame(frame);}}if(buffer.trim())processFrame(buffer);if(!final||!completed)throw Error('Stream ended before the final response');return final;}finally{await reader.cancel().catch(()=>{});}}

function render(){renderTrip();renderWorkspace();renderMessages();renderActivity();}
async function send(){const input=$('chatInput'),text=input.value.trim();if(!text||busy)return;busy=true;input.value='';$('send').disabled=true;state.messages.push({role:'user',text});const pending={role:'assistant',text:'Thinking…',loading:true};state.messages.push(pending);renderMessages();updateWorkspaceStatus();let replaceWorkspace=false;try{state.reqNo+=1;beginActivityRequest(text);const data=await streamChat({message:text,session_id:state.sessionId,trip:state.trip,calendar:snapshotCalendar(),evidence:buildEvidence()});setRunMetrics(data.metrics);state.sessionId=data.session_id;Object.assign(pending,{text:data.response||'No response received.',loading:false,grounding:data.grounding||[],context_changes:data.context_changes||[],contextVersion:JSON.stringify(state.trip)});if(applyResearchData(data))replaceWorkspace=true;if(!data.error){const before=JSON.stringify(state.calendar);if(data.blocks?.length){const rest=absorbBlocks(data.blocks);if(rest.length)state.blocks=mergeWorkspaceBlocks(state.blocks,rest);state.analysisContext=JSON.stringify(state.trip);replaceWorkspace=true;}if(data.options?.length){setNewOptions(data.options);replaceWorkspace=true;}if(applyCalendarChanges(data.calendar_changes))toast('Calendar updated.');if(JSON.stringify(state.calendar)!==before)replaceWorkspace=true;}else{state.activity.forEach(x=>{if(x.kind==='tool'&&x.status==='running')x.status='interrupted';});}}catch(e){interruptActivity();Object.assign(pending,{text:`Request failed: ${e.message}. No automatic retry was made.`,loading:false});}finally{busy=false;$('send').disabled=false;persist();if(replaceWorkspace){renderWorkspace();document.querySelector('.workspace').scrollTop=0;}else{updateWorkspaceStatus();if(state.records.flights.length||state.records.hotels.length)renderWorkspace();}renderMessages();renderActivity();input.focus();}}
$('chatForm').onsubmit=e=>{e.preventDefault();send();};$('chatInput').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send();}};
$('reset').onclick=()=>{if(busy){toast('Finish the current request first.');return;}modalFrame('Start a new trip?','This clears this browser’s saved trip and conversation. A new session will be created.',el('div'),[button('Cancel',()=>modal.close()),button('Start new trip',async()=>{if(busy)return;busy=true;const old=state.sessionId;if(old){try{const res=await fetch('/clear?session_id='+encodeURIComponent(old),{method:'POST'});if(!res.ok)throw Error();}catch{toast('Server history could not be cleared; a new session will still be used.');}}state=fresh();calView.month=null;lastMetrics=null;runId='';selectedReq=null;activityRuns.clear();if(window.resetContext)resetContext();busy=false;persist();modal.close();setPage('workspace');render();onboarding();},'primary')]);};
migrateState();render();syncTripCalendar();if(!state.ready)onboarding();
