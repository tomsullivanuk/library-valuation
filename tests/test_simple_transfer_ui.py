"""Run the real UI handlers against synthetic requests without touching live books."""
from pathlib import Path
import subprocess


def test_gift_or_sale_and_one_click_records_transfer_without_confirmation():
    source=(Path(__file__).parents[1]/'valuation/owner_requests.js').read_text()
    update='function updateBulk(){'+source.split('function updateBulk(){',1)[1].split("button('Select All'",1)[0]
    save=source.split("const saveBulk=button(",1)[1].split('},bulk);',1)[0]+'},bulk);'
    script='''const assert=require('node:assert/strict');
const element=()=>({hidden:false,disabled:false,value:'',dataset:{},textContent:'',replaceChildren(){},querySelectorAll(){return []}});
let bulkAction='transferred',saving=false,prepared=true,editing=false,lastRows='';
const row={id:'s',items:[]},item={title:'Synthetic book',reference:'r',decision:{state:'approved',version:2,slot:'h:1'},copies:[]};row.items=[item];
const rows=[row],selected=new Map([['s:r',{row,item,slot:'h:1'}]]);
const readyEntry=e=>e.item.decision.state==='approved'&&!!e.item.decision.slot;
const bulkStatus=element(),assignmentAlert=element(),messageLabel=element(),bulkMessage=element(),transferLabel=element(),transferKind=element(),approveBulk=element(),declineBulk=element(),transferBulk=element(),tools=element(),bulkTools=element(),bulk=element(),results=element(),progress=element(),progressText=element();
const key=(row,item)=>row.id+':'+item.reference;
const calls=[];
async function request(path,body){if(body){calls.push(body);return {state:'transferred',version:3}}return rows}
function draw(){updateBulk()}
function text(){return element()}
const button=(label,handler)=>({ ...element(),handler});
let includeArchived=false;
const location={reload(){throw Error('Unexpected reload')}};
const confirm=()=>{throw Error('Extra confirmation must not appear')};
const saveBulk=button('''+save+update+'''
(async()=>{
updateBulk();assert.equal(saveBulk.disabled,true);
await assert.rejects(saveBulk.handler(),/Choose Gift or Sale/);assert.equal(calls.length,0);
for(const kind of ['gift','sale']){
 item.decision={state:'approved',version:2,slot:'h:1'};selected.set('s:r',{row,item,slot:'h:1'});prepared=true;transferKind.value=kind;
 updateBulk();assert.equal(saveBulk.disabled,false);assert.match(saveBulk.textContent,/Record 1 (gift|sale)/);
 await saveBulk.handler();assert.equal(calls.at(-1).state,'transferred');assert.equal(calls.at(-1).transfer_kind,kind);assert.equal(calls.at(-1).version,2);assert.equal(selected.size,0);
}
assert.equal(calls.length,2);
})().catch(e=>{console.error(e);process.exit(1)});
'''
    subprocess.run(['node','-e',script],check=True,capture_output=True,text=True)
    # Both the bulk checkbox and the extra individual popup have been removed.
    assert 'handoverCheck' not in source
    change=source.split('const change=async',1)[1].split("if(['collected'",1)[0]
    assert 'confirm(' not in change
