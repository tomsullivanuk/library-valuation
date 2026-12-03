'use strict';
(()=>{
let rows=[],busy=false;
const query=document.querySelector('#query'),recipient=document.querySelector('#recipient'),view=document.querySelector('#view'),results=document.querySelector('#results'),notice=document.querySelector('#notice'),progress=document.querySelector('#progress'),reload=document.querySelector('#reload');
const normalize=value=>String(value||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();
const el=(tag,text,parent)=>{const element=document.createElement(tag);element.textContent=text;if(parent)parent.append(element);return element;};
async function api(body){const response=await fetch('/owner/api/sort-pulled',{method:body?'POST':'GET',cache:'no-store',headers:body?{'Content-Type':'application/json','X-Library-Sort':'1'}:{},body:body?JSON.stringify(body):undefined});const data=await response.json();if(!response.ok)throw Error(data.error||'Unable to save. Reload and try again.');return data;}
function draw(){
 const scoped=rows.filter(r=>!recipient.value||r.recipient===recipient.value),words=normalize(query.value).split(/\s+/).filter(Boolean);
 progress.textContent=scoped.filter(r=>r.sorted).length+' of '+scoped.length+' pulled books sorted'+(recipient.value?' for this recipient':'');results.replaceChildren();
 const shown=scoped.filter(r=>(view.value==='all'||(view.value==='sorted'?r.sorted:!r.sorted))&&words.every(word=>{const hay=normalize([r.title,r.author,r.isbn].join(' '));return hay.includes(word)||hay.replace(/\s/g,'').includes(word.replace(/\s/g,''));}));
 if(!shown.length)el('p',rows.length?'No books match this view. Change the search or filters, or choose All pulled books.':'No pulled books are awaiting handover. Record pulled copies in Storage visit first.',results);
 for(const row of shown){
  const card=el('article','',results);card.className=row.sorted?'sorted':'';el('h2',row.title,card);if(row.author)el('p',row.author,card);if(row.publication||row.isbn)el('p',[row.publication,row.isbn?'ISBN '+row.isbn:''].filter(Boolean).join(' · '),card).className='muted';
  el('p','For '+row.name,card).className='recipient';if(row.name!==row.recipient)el('p',row.recipient,card).className='muted';el('p','Assigned copy: '+row.copy,card);
  if(row.multiple_copies)el('p','More than one pulled copy has this title. Match the assigned copy and original box before choosing a recipient.',card).className='warning';
  if(row.sorted)el('p','Sorted for '+row.name+(row.updated?' · '+new Date(row.updated).toLocaleString():''),card);
  const button=el('button',row.sorted?'Undo sorted':'Mark sorted for '+row.name,card);button.type='button';button.disabled=busy;
  button.onclick=async()=>{if(busy)return;busy=true;reload.disabled=true;draw();notice.textContent='Saving…';let saved=false;try{await api({...Object.fromEntries(['submission','reference','slot','reservation','version','decision_version'].map(k=>[k,row[k]])),sorted:!row.sorted});saved=true;await load(false);notice.textContent=(row.sorted?'Sorting undone for ':'Sorted for ')+row.name+'.';}catch(error){notice.textContent=(saved?'Saved, but the list could not reload: ':'Not saved: ')+error.message;}finally{busy=false;reload.disabled=false;draw();}};
 }
}
async function load(announce=true){if(announce)notice.textContent='Loading pulled books…';const data=await api();rows=data.rows;const selected=recipient.value;recipient.replaceChildren();const everyone=el('option','Everyone',recipient);everyone.value='';for(const [email,name] of [...new Map(rows.map(r=>[r.recipient,r.name])).entries()].sort((a,b)=>a[1].localeCompare(b[1]))){const option=el('option',name===email?email:name+' — '+email,recipient);option.value=email;}recipient.value=[...recipient.options].some(o=>o.value===selected)?selected:'';draw();if(announce)notice.textContent='Latest sorting status loaded.';}
query.oninput=draw;recipient.onchange=draw;view.onchange=draw;document.querySelector('#filters').onsubmit=event=>event.preventDefault();reload.onclick=()=>{if(!busy)load().catch(error=>notice.textContent=error.message);};load().catch(error=>notice.textContent=error.message);
})();
