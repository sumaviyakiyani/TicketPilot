const $=id=>document.getElementById(id), input=$('input');
let orders=[], session=0;
const icons=()=>window.lucide&&lucide.createIcons();
function el(tag,text,cls,parent){const e=document.createElement(tag);e.textContent=text??'';if(cls)e.className=cls;parent?.append(e);return e}
async function api(url,opts){let r;try{r=await fetch(url,opts)}catch{throw Error('Cannot reach the backend. Is the server running?')}
 const d=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Check your message and try again.');return d}
function cards(){const q=$('search').value.trim().toUpperCase();$('cards').replaceChildren();
 orders.filter(o=>o.order_id.includes(q)).forEach(o=>{const c=el('article','','card',$('cards'));el('b',o.order_id,'',c);
 [o.customer_name,o.product,'Status: '+o.status,'Expected: '+o.expected_delivery,'Tracking: '+(o.tracking_number||'not assigned')].forEach(t=>el('div',t,'',c))})}
function trace(d){const box=$('log');if(box.querySelector(':scope>p'))box.replaceChildren();
 const x=el('details','','card');x.open=true;el('summary',d.tool_calls.length?d.tool_calls.map(c=>c.name+' ('+c.status+')').join(', '):'No tool called','',x);
 d.tool_calls.forEach(c=>el('pre','Arguments: '+JSON.stringify(c.arguments)+'\nResult: '+JSON.stringify(c.result,null,2),'',x));el('pre','Final response: '+d.final_answer,'',x);box.prepend(x)}
async function send(text){const btn=$('form').querySelector('.btn');if(!text.trim()||btn.disabled)return;const mine=session;
 el('div',text,'msg user',$('chat'));input.value='';btn.disabled=true;const wait=el('div','TicketPilot is typing…','msg typing',$('chat'));
 try{const d=await api('/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:text})});
  if(mine===session){el('div',d.final_answer,'msg',$('chat'));trace(d)}}
 catch(e){if(mine===session)el('div',e.message,'msg error',$('chat'))}
 wait.remove();btn.disabled=false;$('chat').scrollTop=1e9}
$('form').onsubmit=e=>{e.preventDefault();send(input.value)};
$('clear').onclick=()=>{session++;$('chat').replaceChildren()};$('search').oninput=cards;
$('triageRun').onclick=async()=>{const box=$('triageOutput'),btn=$('triageRun');btn.disabled=true;box.textContent='Running 12 tickets…';
 try{const rows=await api('/triage/all',{method:'POST'});box.replaceChildren();
  rows.forEach(r=>{const d=el('details','','card',box);d.open=false;el('summary',r.ticket_id+' — '+r.subject+' ['+(r.suggested_category||'no category')+']','',d);
   el('pre','Tools: '+r.tool_calls.map(c=>c.name+' '+JSON.stringify(c.arguments)).join('\n'),'',d);
   el('pre','Results: '+JSON.stringify(r.tool_results,null,2),'',d);
   el('pre','Policy evidence: '+JSON.stringify(r.policy_evidence,null,2),'',d);
   el('pre','Draft: '+r.final_drafted_reply,'',d)})}
 catch(e){box.textContent=e.message}finally{btn.disabled=false}};
['Where is my order A123?','Has order B456 been delivered?',"What's the status of order C789?",'Can you check order D101?'].forEach(q=>el('button',q,'',$('suggest')).onclick=()=>send(q));
(async()=>{icons();try{const h=await api('/health');$('backend').textContent='Backend online';$('ai').textContent=h.provider_configured?'AI key configured':'AI key missing';$('model').textContent=h.model;
 orders=await api('/orders');cards();Object.entries(await api('/stats')).forEach(([k,v])=>{const c=el('div',k==='total'?'Total orders':k,'card',$('stats'));el('b',v,'',c)})}
 catch{$('backend').textContent='Backend offline';$('ai').textContent='AI unavailable'}})();
