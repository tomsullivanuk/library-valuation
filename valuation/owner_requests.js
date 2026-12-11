'use strict';
(()=>{
const base=location.pathname.startsWith('/owner')?'/owner':'';
const main=document.querySelector('#main-content');
let includeArchived=false;
let status='pending',person='',query='',generation=0,sortKey='submitted',sortDirection=-1,editing=false,lastRows='',polling=false;
function text(tag,value,parent){const x=document.createElement(tag);x.textContent=value;parent.append(x);return x}
async function request(path,data){const headers={'Content-Type':'application/json'};if(data){const state=await (await fetch(base+'/api/state',{cache:'no-store'})).json();headers['X-Workspace-Token']=state.token}const r=await fetch(base+path,{method:data?'POST':'GET',headers,body:data?JSON.stringify(data):undefined,cache:'no-store'});const body=await r.json();if(!r.ok)throw Error(body.error||'Unable to save decision');return body}
function button(label,handler,parent){const b=text('button',label,parent);b.type='button';b.onclick=async()=>{b.disabled=true;try{await handler()}catch(e){const p=text('p',e.message,parent);p.setAttribute('role','alert')}finally{b.disabled=b.dataset.unavailable==='true'}};return b}
function itemStatus(item){return displayState(item.decision.status||item.decision.state)}
function displayState(value){return value==='collected'?'transferred':value}
function date(value){const d=new Date(value);return Number.isNaN(d.valueOf())?value:d.toLocaleString()}
async function render(){
if(location.hash!=='#requests'||editing)return;
const current=++generation;
main.replaceChildren();
const style=text('style',`#main-content .request-heading{font-size:1.8rem;margin-bottom:.5rem} .request-tools{display:flex;gap:.75rem;align-items:end;flex-wrap:wrap;margin:1rem 0}.request-tools [hidden]{display:none}.request-tools label{display:flex;flex-direction:column;gap:.25rem}.request-tools input{width:18rem}.request-tools button{height:2rem;min-height:2rem;padding:0 .6rem}.request-tools select,.request-tools input{box-sizing:border-box;height:2rem;min-height:2rem;padding:0 .4rem;font:inherit;line-height:normal}.request-bulk{padding:.8rem;background:#f5f8f6;margin:1rem 0}.request-bulk [hidden]{display:none}.request-stage{font-weight:700;border-left:4px solid #245d49;padding:.6rem}.request-assignment-alert{background:#fff2d9;color:#704b14;border:1px solid #d2b77c;border-radius:6px;padding:.7rem;margin:.7rem 0}.request-bulk progress{width:min(100%,32rem);height:1.3rem;accent-color:#245d49}.request-bulk textarea{display:block;width:100%;box-sizing:border-box;margin:.5rem 0}.request-table input[type=checkbox]{width:1.15rem;height:1.15rem}.request-picking{background:white;border:1px solid #dce4df;padding:1rem;margin:1rem 0}.picking-controls{display:flex;gap:.75rem}.picking-book{padding:.6rem 0;border-bottom:1px solid #ddd;break-inside:avoid}.picking-book label{display:flex!important;flex-direction:row!important;align-items:baseline;gap:.5rem;margin:0}.picking-book label input{margin:0;flex:none}.picking-book p{margin:.25rem 0 .25rem 1.5rem}.request-picking h3{break-after:avoid}.request-picking input{width:1rem;height:1rem}@media print{#main-content>:not(.request-picking){display:none!important}header,nav,footer{display:none!important}body *{visibility:hidden!important}.request-picking,.request-picking *{visibility:visible!important}.request-picking{position:absolute;left:0;top:0;width:100%;box-sizing:border-box;border:0;margin:0;padding:0}.request-picking .picking-controls,.request-picking .picking-controls *{display:none!important}}.request-scroll{overflow-x:auto}.request-table{width:100%;border-collapse:collapse;font-size:.95rem}.request-table th,.request-table td{text-align:left;padding:.8rem .6rem;vertical-align:top;border-bottom:1px solid #dce4df}.request-table th{white-space:nowrap}.request-table td:first-child{overflow-wrap:anywhere;max-width:13rem}.request-table .request-book{min-width:13rem}.request-table small{display:block;color:#64716b;margin-top:.25rem}.request-table button{padding:.35rem .55rem;font-size:.88rem;min-height:2rem;margin:0 .25rem .3rem 0}.request-table th button{border:0;background:transparent;padding:0;text-align:left;font:inherit;font-weight:700;white-space:nowrap}.request-table select{box-sizing:border-box;width:12rem;max-width:100%;height:2rem;min-height:2rem;margin:0;padding:0 .4rem;font:inherit;vertical-align:top}.request-status{text-transform:capitalize;font-weight:600}.request-overlap{color:#895c13!important}.request-detail td{background:#f7f9f7}.request-detail[hidden]{display:none}.request-detail textarea{display:block;box-sizing:border-box;margin:.4rem 0 .85rem}.request-detail form>button{margin-right:.6rem;margin-bottom:.25rem}.request-table .request-history{display:inline-block;margin-top:0;line-height:2rem;color:#245e4c;text-decoration:underline;white-space:nowrap}.request-actions{min-width:10rem}.request-actions select{width:10rem}.request-tools select,.request-table select{appearance:none;-webkit-appearance:none;padding-right:2rem;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='8' viewBox='0 0 12 8'%3E%3Cpath d='M1 1l5 5 5-5' fill='none' stroke='%2344554c' stroke-width='1.5'/%3E%3C/svg%3E");background-repeat:no-repeat;background-position:right .65rem center;background-size:.75rem .5rem}@media(forced-colors:active){.request-tools select,.request-table select{appearance:auto;-webkit-appearance:auto;background-image:none}}`,main);
text('h1','Book requests',main).className='request-heading';
text('p','Select pending requests, then Review approvals to prepare copy assignments. Nothing is approved until you choose Approve & save ready books. Books without an available assigned copy stay Pending. Approved/Pulled requests can be transferred after handover. Select All applies to the current filters.',main);
try{
const rows=await request('/api/family-requests'+(includeArchived?'?archived=1':''));lastRows=JSON.stringify(rows);if(location.hash!=='#requests'||current!==generation)return;
const tools=text('div','',main);tools.className='request-tools';
const stateLabel=text('label','Status',tools),states=text('select','',stateLabel);
for(const s of ['pending','approved','pulled','transferred','declined','all']){const o=text('option',s[0].toUpperCase()+s.slice(1),states);o.value=s}states.value=status;
const whoLabel=text('label','Requested by',tools),who=text('select','',whoLabel);text('option','Everyone',who).value='';for(const email of [...new Set(rows.map(r=>r.email))].sort())text('option',email,who).value=email;who.value=person;
const searchLabel=text('label','Search books or messages',tools),search=text('input','',searchLabel);search.type='search';search.value=query;search.placeholder='Title, author or message';
button(includeArchived?'Hide archived':'Show archived',()=>{includeArchived=!includeArchived;return render()},tools);
button('Refresh',render,tools);
if(base){const reports=text('a','User request report',tools);reports.className='button-link';reports.href='/owner/request-reports';reports.onclick=()=>{reports.href='/owner/request-reports'+(who.value?'?recipient='+encodeURIComponent(who.value):'')}}
button('Picking list / Storage visit',()=>{location.hash='#storage-visit'},tools);
if(base) {const sorting=text('a','Sort pulled books',tools);sorting.href='/owner/sort-pulled';sorting.className='button-link';}

const selected=new Map();let prepared=false,saving=false,bulkAction='approved';const bulk=text('section','',main);bulk.className='request-bulk';bulk.setAttribute('aria-label','Bulk decisions');const bulkTools=text('div','',bulk);bulkTools.className='request-tools';const bulkStatus=text('p','',bulk);bulkStatus.setAttribute('role','status');bulkStatus.className='request-stage';const messageLabel=text('label','Message to selected requesters (optional)',bulk),bulkMessage=text('textarea','',messageLabel);bulkMessage.maxLength=2000;bulkMessage.rows=3;const assignmentAlert=text('div','',bulk);assignmentAlert.setAttribute('role','alert');assignmentAlert.className='request-assignment-alert';const progress=text('progress','',bulk);progress.setAttribute('aria-label','Saving selected decisions');progress.hidden=true;const progressText=text('p','',bulk);progressText.setAttribute('role','status');progressText.setAttribute('aria-live','polite');const results=text('div','',bulk);let visible=[];
const key=(row,item)=>row.id+':'+item.reference;
const eligible=item=>['pending','approved'].includes(item.decision.state);
function approvalIssue(entry){
 if(!entry.slot)return 'Choose an available physical copy';
 if(!entry.item.copies.some(c=>c.id===entry.slot&&!c.assignment))return 'The selected copy is no longer available';
 if([...selected.values()].find(other=>other.slot===entry.slot)!==entry)return 'This copy is already selected for another request';
 return '';
}
const readyEntry=e=>bulkAction==='transferred'?e.item.decision.state==='approved'&&!!e.item.decision.slot:bulkAction==='declined'?e.item.decision.state==='pending':e.item.decision.state==='pending'&&!approvalIssue(e);
function prepareEntry(entry){const {row,item}=entry;if(item.decision.state==='approved'){entry.slot=item.decision.slot;return}if(item.copies.length===1&&!item.copies[0].assignment)entry.slot=item.copies[0].id;else entry.slot=entry.slot||''}
function updateBulk(){
 const ready=[...selected.values()].filter(readyEntry).length;
 bulkStatus.textContent=saving?'Saving decisions — keep this page open.':prepared?'Selected books are prepared only — not saved. '+ready+' ready; '+(selected.size-ready)+' blocked.':selected.size+' selected. Choose Review approvals to prepare copy assignments.';
 assignmentAlert.replaceChildren();assignmentAlert.hidden=!prepared||bulkAction!=='approved'||ready===selected.size;
 if(!assignmentAlert.hidden){text('p',(selected.size-ready)+(selected.size-ready===1?' book cannot':' books cannot')+' be approved until an available copy is assigned. Saving will approve the '+ready+(ready===1?' ready book':' ready books')+' and leave blocked books Pending:',assignmentAlert);const list=text('ul','',assignmentAlert);for(const entry of selected.values()){const issue=approvalIssue(entry);if(issue)text('li',entry.item.title+' — '+issue+'.',list);}}
 messageLabel.hidden=!prepared;bulkMessage.disabled=saving;transferLabel.hidden=!prepared||bulkAction!=='transferred';handoverLabel.hidden=transferLabel.hidden;transferKind.disabled=saving;handoverCheck.disabled=saving;saveBulk.hidden=!prepared;
 saveBulk.textContent=saving?'Saving…':(bulkAction==='approved'?'Approve & save ':bulkAction==='transferred'?'Save transfers: ':'Save declines: ')+ready+(bulkAction==='approved'?(ready===1?' ready book':' ready books'):(ready===1?' book':' books'));saveBulk.disabled=!ready||saving;saveBulk.dataset.unavailable=String(saveBulk.disabled);
 approveBulk.disabled=!selected.size||saving||[...selected.values()].some(e=>e.item.decision.state!=='pending');approveBulk.dataset.unavailable=String(approveBulk.disabled);approveBulk.textContent='1. Review approvals ('+selected.size+')';
 declineBulk.disabled=!selected.size||saving||[...selected.values()].some(e=>e.item.decision.state!=='pending');declineBulk.dataset.unavailable=String(declineBulk.disabled);declineBulk.textContent='Review declines ('+selected.size+')';
 transferBulk.disabled=!selected.size||saving||[...selected.values()].some(e=>e.item.decision.state!=='approved');transferBulk.dataset.unavailable=String(transferBulk.disabled);transferBulk.textContent='Review transfers ('+selected.size+')';
 for(const control of tools.querySelectorAll('input,select,button'))control.disabled=saving;
 for(const control of bulkTools.querySelectorAll('button'))if(![approveBulk,declineBulk,transferBulk].includes(control))control.disabled=saving;
 editing=selected.size>0||saving;
}
button('Select All',()=>{if(saving)return;for(const entry of visible)if(eligible(entry.item))selected.set(key(entry.row,entry.item),selected.get(key(entry.row,entry.item))||{...entry,slot:''});if(prepared)for(const entry of selected.values())prepareEntry(entry);draw()},bulkTools);
button('Clear All',()=>{if(saving)return;selected.clear();prepared=false;editing=false;draw()},bulkTools);
const approveBulk=button('Approve selected',()=>{if(saving)return;prepared=true;bulkAction='approved';for(const entry of selected.values())prepareEntry(entry);draw()},bulkTools);
const declineBulk=button('Decline selected',()=>{if(saving)return;prepared=true;bulkAction='declined';draw()},bulkTools);
const transferBulk=button('Transfer selected',()=>{if(saving)return;prepared=true;bulkAction='transferred';handoverCheck.checked=false;for(const entry of selected.values())prepareEntry(entry);draw()},bulkTools);
const transferLabel=text('label','Transfer type (applies to every selected book)',bulk),transferKind=text('select','',transferLabel);transferKind.setAttribute('aria-label','Bulk transfer type');text('option','Choose Gift or Sale',transferKind).value='';text('option','Gift',transferKind).value='gift';text('option','Sale (no proceeds recorded)',transferKind).value='sale';
const handoverLabel=text('label','',bulk),handoverCheck=text('input','',handoverLabel);handoverCheck.type='checkbox';handoverLabel.append(document.createTextNode(' I confirm these assigned copies have permanently left my library.'));handoverCheck.setAttribute('aria-label','Confirm permanent handover');
const saveBulk=button('Approve & save ready books',async()=>{
 const ready=[...selected.values()].filter(readyEntry);if(saving||!ready.length)return;
 const sharedMessage=bulkMessage.value,savedAction=bulkAction,kind=transferKind.value,verb=savedAction==='approved'?'approvals':savedAction==='declined'?'declines':'transfers';
 if(savedAction==='transferred'){if(!kind)throw Error('Choose Gift or Sale before saving transfers.');if(!handoverCheck.checked)throw Error('Confirm permanent handover before saving transfers.');}
 saving=true;results.replaceChildren();progress.hidden=false;progress.max=ready.length;progress.value=0;
 let saved=0,failed=0,processed=0;
 const showProgress=title=>{progress.value=processed;progressText.textContent='Saving '+verb+': '+processed+' of '+ready.length+' processed · '+saved+' saved · '+failed+' failed'+(title?' · Now saving: '+title:'');};
 draw();showProgress('');
 try{
  for(const entry of ready){const {row,item}=entry;showProgress(item.title);
   try{const decision=await request('/api/family-requests',{submission:row.id,reference:item.reference,state:savedAction,version:item.decision.version,slot:savedAction==='approved'?entry.slot:'',message:sharedMessage,...(savedAction==='transferred'?{transfer_kind:kind,sale_amount:''}:{})});item.decision={...item.decision,...decision,state:savedAction,status:savedAction};if(savedAction==='approved')for(const r of rows)for(const i of r.items)for(const c of i.copies)if(c.id===entry.slot)c.assignment={submission:row.id,reference:item.reference,state:'approved'};selected.delete(key(row,item));saved++;}
   catch(error){failed++;text('p',item.title+': '+error.message,results).setAttribute('role','alert');}
   processed++;draw();showProgress('');
  }
  progressText.textContent='Finished: '+saved+' '+verb+' saved'+(failed?' · '+failed+' failed':'')+' · '+selected.size+' not saved / still selected.';
  text('p','Saved decisions are now reflected in Status. Books without an available assigned copy remain Pending.',results);
  try{const fresh=await request('/api/family-requests'+(includeArchived?'?archived=1':''));rows.splice(0,rows.length,...fresh);
   for(const entry of selected.values()){const row=rows.find(r=>r.id===entry.row.id),item=row?.items.find(i=>i.reference===entry.item.reference);if(!item||!eligible(item)){selected.delete(key(entry.row,entry.item));continue;}entry.row=row;entry.item=item;if(item.decision.state==='approved'){entry.slot=item.decision.slot;continue;}if(!item.copies.some(c=>c.id===entry.slot&&!c.assignment))entry.slot='';}
   lastRows=JSON.stringify(rows);
  }catch(error){text('p','Saved results above are retained, but the latest list could not reload. Refresh before further decisions.',results).setAttribute('role','alert');}
  if(savedAction==='transferred'&&saved)button('Refresh library after transfers',()=>location.reload(),results);
 }finally{saving=false;if(!selected.size)prepared=false;draw();}
},bulk);
const count=text('p','',main);count.setAttribute('aria-live','polite');const wrap=text('div','',main);wrap.className='request-scroll';
function draw(){
wrap.replaceChildren();const entries=rows.flatMap(row=>row.items.map(item=>({row,item}))).filter(({row,item})=>(status==='all'||itemStatus(item)===status)&&(!person||row.email===person)&&[item.title,item.author,row.payload.message||''].join(' ').toLowerCase().includes(query.toLowerCase()));
visible=entries;updateBulk();count.textContent=entries.length+' requested '+(entries.length===1?'book':'books');if(!entries.length){text('p',rows.length?'No requests match these filters.':'No requests submitted yet.',wrap);return}
const sortValue=e=>({submitted:e.row.created,person:e.row.email,book:e.item.title,estimate:e.item.value,location:e.item.location,status:itemStatus(e.item)})[sortKey];
entries.sort((a,b)=>{let av=sortValue(a),bv=sortValue(b);if(sortKey==='estimate'){const n=v=>{const m=String(v).match(/(?:\$|USD\s*)([\d,]+(?:\.\d+)?)/);return m?Number(m[1].replaceAll(',','')):null};av=n(av);bv=n(bv);if(av===null||bv===null)return av===bv?0:av===null?1:-1;return sortDirection*(av-bv)}return sortDirection*String(av||'').localeCompare(String(bv||''),undefined,{numeric:true,sensitivity:'base'})||a.row.id.localeCompare(b.row.id)||a.item.reference.localeCompare(b.item.reference)});
const table=text('table','',wrap);table.className='request-table';const head=text('tr','',text('thead','',table));for(const [label,key] of [['Select',''],['Submitted','submitted'],['Requested by','person'],['Book','book'],['Estimate','estimate'],['Location','location'],['Status','status'],['Action',''],['Assigned copy',''],['','']]){const th=text('th','',head);th.scope='col';if(key){th.setAttribute('aria-sort',key===sortKey?(sortDirection===1?'ascending':'descending'):'none');button(label+(sortKey===key?(sortDirection===1?' ↑':' ↓'):''),()=>{if(editing)return;sortDirection=sortKey===key?-sortDirection:key==='submitted'?-1:1;sortKey=key;draw()},th)}else th.textContent=label}const body=text('tbody','',table);
const archiveShown=new Set();
for(const {row,item} of entries){
const tr=text('tr','',body);const selectCell=text('td','',tr),check=text('input','',selectCell);check.type='checkbox';check.setAttribute('aria-label','Select '+item.title+' requested by '+row.email);check.disabled=!eligible(item)||saving;check.checked=selected.has(key(row,item));check.onchange=()=>{if(check.checked){const entry={row,item,slot:''};if(prepared)prepareEntry(entry);selected.set(key(row,item),entry)}else selected.delete(key(row,item));draw()};text('td',date(row.created),tr);text('td',row.email,tr);
const book=text('td','',tr);book.className='request-book';const a=text('a',item.title,book);a.href='#book/'+encodeURIComponent(item.catalog_item_id||'');text('small',item.author,book);if(row.payload.owner_pick)text('small',row.payload.owner_pick==='review'?'Owner review pick — not reserved':row.payload.owner_pick==='self'?'Owner pick — for myself':'Owner pick — for this user',book);if(item.other_requesters.length)text('small','Also requested by '+item.other_requesters.join(', '),book).className='request-overlap';
text('td',item.value,tr);text('td',item.location||'Not recorded',tr);text('td',itemStatus(item),tr).className='request-status';
const actions=text('td','',tr);actions.className='request-actions';
const copy=text('td','',tr),select=text('select','',copy);select.setAttribute('aria-label','Assigned copy for '+item.title);text('option','Choose copy',select).value='';
for(const c of item.copies){const opt=text('option',c.label+(c.assignment?' · '+displayState(c.assignment.status||c.assignment.state):''),select);opt.value=c.id;opt.disabled=!!c.assignment&&!(c.assignment.submission===row.id&&c.assignment.reference===item.reference);if(item.decision.slot===c.id)opt.selected=true}
const historyCell=text('td','',tr);
if(!archiveShown.has(row.id)&&row.items.every(x=>['declined','transferred','collected'].includes(x.decision.state))){archiveShown.add(row.id);button(row.archived?'Restore submission':'Archive submission',async()=>{await request('/api/request-archive',{submission:row.id,archived:!row.archived});await render()},historyCell)}
const change=async(state,extra={})=>{if(state==='transferred'&&!confirm('Confirm that this assigned copy has permanently left your library as a '+extra.transfer_kind+'?'))return;await request('/api/family-requests',{submission:row.id,reference:item.reference,state,version:item.decision.version,slot:select.value,...extra});editing=false;if(state==='transferred'||extra.correct_transfer){location.reload();return}await render()};
if(['collected','transferred'].includes(item.decision.state)){select.disabled=true;text('small','Transferred'+(item.decision.transfer?' · '+item.decision.transfer.kind:''),actions);button('Correct transfer',showCorrection,actions)}else{
const menu=text('select','',actions);menu.setAttribute('aria-label','Action for '+item.title);text('option','Choose action',menu).value='';
select.disabled=true;
if(item.decision.state!=='approved')text('option','Approve',menu).value='approved';
const hint=text('small','',copy);hint.setAttribute('aria-live','polite');
select.onchange=()=>{const entry=selected.get(key(row,item));if(entry){entry.slot=select.value;draw();return;}const save=transferRow.querySelector('button[type=submit]');if(save)save.disabled=!select.value;hint.textContent=select.value?'Copy selected — not saved. Use Save decision to approve.':'Cannot approve until an available copy is assigned.';};
if(item.decision.state!=='pending')text('option','Return to pending',menu).value='pending';
if(item.decision.state!=='declined')text('option','Decline',menu).value='declined';
if(item.decision.state==='approved'){select.disabled=true;text('option','Mark transferred',menu).value='transferred'}
text('option','Add message',menu).value='message';
menu.onchange=()=>{const state=menu.value;if(state==='approved'&&item.copies.length===1&&!item.copies[0].assignment)select.value=item.copies[0].id;select.disabled=state!=='approved';hint.textContent=state==='approved'?'Choose a copy, then Save decision.':'';if(!state){editing=false;transferRow.hidden=true;return}editing=true;if(state==='transferred'){showTransfer();return}showDecision(state==='message'?item.decision.state:state)};
}
const staged=selected.get(key(row,item));if(staged&&prepared){select.disabled=saving||bulkAction!=='approved';select.value=bulkAction==='declined'?'':staged.slot;const menu=actions.querySelector('select');if(menu){menu.value=bulkAction;menu.disabled=true}text('small',bulkAction==='transferred'?'Ready to transfer the assigned copy.':bulkAction==='declined'?'Ready to decline.':!approvalIssue(staged)?'Prepared — not saved.':'Cannot approve: '+approvalIssue(staged)+'.',copy)}else if(selected.size){const menu=actions.querySelector('select');if(menu)menu.disabled=true}
const transferRow=text('tr','',body);transferRow.className='request-detail';transferRow.hidden=true;
function showDecision(state){
transferRow.hidden=false;transferRow.replaceChildren();const td=text('td','',transferRow);td.colSpan=10;const form=text('form','',td);
text('p',state==='approved'?'Approve and reserve the selected copy.':'Save as '+displayState(state)+'.',form);
const notes=text('textarea','',text('label','Message to requester (optional)',form));notes.maxLength=2000;notes.setAttribute('aria-label','Message to requester');notes.placeholder='For example: I can bring this book next weekend.';
const save=text('button','Save decision',form);save.type='submit';save.disabled=state==='approved'&&!select.value;button('Cancel',()=>{editing=false;draw()},form);
form.onsubmit=async(e)=>{e.preventDefault();if(state==='approved'&&!select.value){text('p','Choose a physical copy before saving.',td).setAttribute('role','alert');return}save.disabled=true;try{await change(state,{message:notes.value})}catch(err){text('p',err.message,td).setAttribute('role','alert')}finally{save.disabled=false}};
}
function showCorrection(){
editing=true;
transferRow.hidden=false;transferRow.replaceChildren();const td=text('td','',transferRow);td.colSpan=10;
text('p','Correct a transfer recorded by mistake. This restores the copy to the library and returns the request to Pending. The original transfer remains in history. If Libib was already changed, restore that copy there separately.',td);
const form=text('form','',td),label=text('label','Correction reason',form),reason=text('input','',label);reason.required=true;reason.maxLength=1000;reason.placeholder='For example: Test transfer; book is still here';
const save=text('button','Restore copy and return to Pending',form);save.type='submit';button('Cancel',()=>{editing=false;transferRow.hidden=true;draw()},form);
form.onsubmit=async(e)=>{e.preventDefault();if(!form.reportValidity())return;save.disabled=true;try{await change('pending',{correct_transfer:true,correction_reason:reason.value})}catch(err){text('p',err.message,td).setAttribute('role','alert')}finally{save.disabled=false}};reason.focus();
}
function showTransfer(){
transferRow.hidden=false;transferRow.replaceChildren();const td=text('td','',transferRow);td.colSpan=10;
text('p','Record permanent handover of the assigned copy. This removes it from the active collection and preserves its history.',td);
const form=text('form','',td);form.className='request-tools';
const label=text('label','Transfer type',form),kind=text('select','',label);kind.required=true;kind.setAttribute('aria-label','Transfer type');text('option','Choose Gift or Sale',kind).value='';text('option','Gift',kind).value='gift';text('option','Sale',kind).value='sale';
const amountLabel=text('label','Amount received ($, optional)',form),amount=text('input','',amountLabel);amount.type='number';amount.min='0';amount.max='999999999.99';amount.step='.01';amountLabel.hidden=true;amount.disabled=true;
kind.onchange=()=>{amountLabel.hidden=kind.value!=='sale';amount.disabled=kind.value!=='sale';if(kind.value!=='sale')amount.value=''};
const notes=text('textarea','',text('label','Message to requester (optional)',form));notes.maxLength=2000;notes.setAttribute('aria-label','Message to requester');
const save=text('button','Save transfer',form);save.type='submit';
button('Cancel',()=>{editing=false;transferRow.hidden=true;draw()},form);
form.onsubmit=async(e)=>{e.preventDefault();if(!form.reportValidity())return;save.disabled=true;try{await change('transferred',{transfer_kind:kind.value,sale_amount:amount.value,message:notes.value})}catch(err){text('p',err.message,td).setAttribute('role','alert')}finally{save.disabled=false}};
kind.focus();
}
const detailRow=text('tr','',body);detailRow.className='request-detail';detailRow.hidden=true;detailRow.id='request-history-'+row.id+'-'+item.reference;
const history=text('a','Message history',historyCell);history.className='request-history';history.href='#'+detailRow.id;history.setAttribute('aria-expanded','false');history.setAttribute('aria-controls',detailRow.id);history.onclick=(e)=>{e.preventDefault();detailRow.hidden=!detailRow.hidden;history.setAttribute('aria-expanded',String(!detailRow.hidden))};
const cell=text('td','',detailRow);cell.colSpan=10;text('p','Submitted '+date(row.created),cell);text('p',row.payload.message||'No message included.',cell);
if(['collected','transferred'].includes(item.decision.state))text('p','Libib update required: remove only this transferred copy from its original collection. Libib has not been updated automatically.',cell);
if(item.history&&item.history.length){for(const event of item.history)text('p',date(event.created)+' · '+displayState(event.state)+' · '+event.actor+(event.message?' · Message: '+event.message:'')+(event.correction_reason?' · Transfer corrected: '+event.correction_reason:'')+(event.transfer?' · '+event.transfer.kind+(event.transfer.amount!==null?' · $'+event.transfer.amount:''):''),cell)}else text('p','No decisions recorded yet.',cell);
}
}
states.onchange=()=>{if(editing){states.value=status;return}status=states.value;draw()};who.onchange=()=>{if(editing){who.value=person;return}person=who.value;draw()};search.oninput=()=>{if(editing){search.value=query;return}query=search.value;draw()};draw();
}catch(e){text('p','Unable to load requests: '+e.message,main).setAttribute('role','alert')}
}
async function refreshRequests(){if(location.hash!=='#requests'||editing||polling||document.hidden||(main.contains(document.activeElement)&&document.activeElement.matches('input,textarea,select')))return;polling=true;try{const rows=await request('/api/family-requests'+(includeArchived?'?archived=1':''));if(!editing&&JSON.stringify(rows)!==lastRows)await render()}catch(e){}finally{polling=false}}
setInterval(refreshRequests,15000);window.addEventListener('focus',refreshRequests);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshRequests()});
window.addEventListener('hashchange',()=>{if(location.hash!=='#requests')editing=false});
window.addEventListener('owner-requests',render);if(location.hash==='#requests')render();
})();
