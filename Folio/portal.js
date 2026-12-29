'use strict';
const by=id=>document.getElementById(id);
const token=location.hash.slice(1);
history.replaceState(null,'','/');
let space,index=0,page=1,sequence=0,poll;
async function call(action,body={}){
 const result=await fetch('/api',{method:'POST',headers:{'Authorization':'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify({action,doc:index,page,...body}),cache:'no-store',redirect:'error'});
 const data=await result.json();
 if(!result.ok)throw Error(data.error||'Could not connect.');
 return data;
}
function put(tag,text,parent=by('panel')){
 const node=document.createElement(tag);if(text!==undefined)node.textContent=text;parent.append(node);return node;
}
function note(s){by('note').textContent=s}
function safe(fn){return async e=>{
 const button=e?.currentTarget;
 if(button)button.disabled=true;
 try{await fn()}catch(err){note(err.message)}finally{if(button)button.disabled=false}
}}
function button(text,fn,primary=false){
 const node=put('button',text);
 if(primary)node.className='primary';
 node.onclick=safe(fn);return node;
}
function field(title,type='text'){
 const label=put('label',title);
 const node=put(type==='textarea'?'textarea':'input',undefined,label);
 if(type!=='textarea')node.type=type;
 if(type==='checkbox')label.prepend(node);
 return node;
}
async function show(){
 const number=++sequence;
 by('paper').removeAttribute('src');
 by('counter').textContent=page+' / '+space.docs[index].n;
 by('prev').disabled=page===1;
 by('next').disabled=page===space.docs[index].n;
 const response=await call('page');
 if(number===sequence)by('paper').src='data:image/jpeg;base64,'+response.image;
}
async function log(){
 const container=by('history');container.replaceChildren();
 if(space.role==='Process'){
  clearTimeout(poll);
  const {jobs}=await call('jobs');
  if(jobs.some(j=>['Queued','Running'].includes(j.status)))poll=setTimeout(()=>log().catch(e=>note(e.message)),1400);
  for(const job of jobs){
   put('p',space.docs[job.document].name+' · '+job.tool+' · '+job.status,container);
   const active=['Queued','Running'].includes(job.status);
   const b=put('button',active?'Cancel':job.status==='Done'?'Download':'Retry',container);
   b.onclick=safe(async()=>{
    if(active){await call('cancel',{id:job.id});return log()}
    if(job.status!=='Done'){await call('retry',{id:job.id});return log()}
    const {file,name}=await call('download',{id:job.id});
    const a=document.createElement('a');a.download=name;
    a.href=URL.createObjectURL(new Blob([Uint8Array.from(atob(file),c=>c.charCodeAt(0))]));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
   });
  }
  return;
 }
 const chosen=index;
 const snapshot=await call('list');
 if(index!==chosen)return;
 const entries=snapshot.events.filter(e=>e.doc===index||space.role==='Phone');
 space.progress=snapshot.progress;space.payments=snapshot.payments;
 Array.from(by('docs').options).forEach((node,i)=>{node.textContent=space.docs[i].name+'  ·  '+space.progress[i]});
 if(entries.length)put('h2','Activity',container);
 if(space.role==='Review'){
  const groups=new Map();
  for(const e of entries){
   if(e.status==='Comment')groups.set(e.id,{root:e,replies:[],closed:false});
   if(e.thread && groups.has(e.thread)){
    const x=groups.get(e.thread);
    if(e.status==='Reply')x.replies.push(e);
    if(e.status==='Resolved'||e.status==='Reopened')x.closed=e.status==='Resolved';
   }
  }
  for(const {root,replies,closed} of Array.from(groups.values()).reverse()){
   const thread=put('div',undefined,container);thread.className='thread';
   const target=put('button','Page '+root.page,thread);
   target.onclick=safe(async()=>{page=root.page;await show()});
   put('small',closed?'Resolved':'Open',thread);
   for(const e of [root,...replies]){
    const text=put('p',undefined,thread);
    put('strong',e.actor,text);
    text.append(document.createTextNode('\n'+e.text));
   }
   if(!closed){
    const entry=put('textarea',undefined,thread);
    entry.placeholder='Write a reply';entry.maxLength=2000;
    entry.setAttribute('aria-label','Reply to '+root.actor);
    const send=put('button','Reply',thread);
    send.onclick=safe(async()=>{note((await call('reply',{thread:root.id,text:entry.value})).note);await log()});
   }
   const handle=put('button',closed?'Reopen':'Resolve',thread);
   handle.onclick=safe(async()=>{note((await call(closed?'reopen':'resolve',{thread:root.id})).note);await log()});
  }
  for(const e of entries.filter(x=>x.status==='Reviewed'))put('p',e.actor+' marked this document reviewed',container);
  return;
 }
 for(const entry of entries.reverse()){
  const meta=[entry.actor,entry.status,entry.page?'p. '+entry.page:'',new Date(entry.when).toLocaleString()].filter(Boolean);
  put('p',meta.join(' · ')+(entry.text?'\n'+entry.text:''),container);
 }
}
function paymentLink(payment){
 if(!payment)return;
 put('p','Payment reference · '+payment.reference);
 const a=put('a','Continue to payment provider');
 a.href=payment.url;a.rel='noreferrer noopener';a.target='_blank';
}
async function submitted(body){
 const chosen=index;const res=await call('submit',body);if(index!==chosen)return;note(res.note);by('panel').replaceChildren();
 space.payments[index]=res.payment;paymentLink(res.payment);
 await log();
}
async function panel(){
 by('panel').replaceChildren();by('history').replaceChildren();note('This invitation belongs to '+space.user+'.');
 if(['Submitted','Signed','Declined'].includes(space.progress[index])){
  put('p','Your decision for this document has been recorded. Select another file above to continue.');
  if(space.progress[index]!=='Declined')paymentLink(space.payments[index]);
  await log();return;
 }
 if(space.role==='Phone'){
  put('p','Take a clear picture of one page at a time. Check the corners before sending.');
  const photo=field('Document photo','file');photo.accept='image/jpeg,image/png,image/webp';photo.capture='environment';
  button('Send page',async()=>{
   const file=photo.files[0];if(!file||file.size>12000000)throw Error('Choose a photo under 12 MB.');
   const image=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(file)});
   note('Sending…');note((await call('upload',{image})).note);photo.value='';await log();
  },true);
 }else if(space.role==='Review'){
  if(space.resources.length){
   const list=put('details');put('summary','Reference links',list);
   for(const url of space.resources){
    const anchor=put('a',url,list);anchor.href=url;anchor.target='_blank';anchor.rel='noopener noreferrer';
   }
  }
  const txt=field('Page comment','textarea');txt.maxLength=2000;
  button('Post comment',async()=>{note((await call('comment',{text:txt.value})).note);txt.value='';await log()},true);
  button('Mark reviewed',async()=>{note((await call('reviewed')).note);await log()});
  const query=field('Question about these files');
  put('p','Relevant passages and your question will be visible to the group.');
  button('Find source passages',async()=>{note((await call('ask',{question:query.value})).note);await log()});
 }else if(space.role==='Form'){
  const fields=space.docs[index].fields.map(f=>{
   const caption=f.label+(f.required?' *':'');
   let input;
   if(f.options.length){
    const label=put('label',caption);input=put('select',undefined,label);
    put('option','Select an option',input).value='';
    for(const opt of f.options)put('option',opt,input).value=opt;
   }else{
    input=field(caption,f.check?'checkbox':f.multiline?'textarea':'text');
    if(!f.check)input.maxLength=f.limit;
   }
   input.required=f.required;
   return [f,input];
  });
  button('Submit responses',()=>submitted({values:Object.fromEntries(fields.map(([f,n])=>[f.name,f.check?(n.checked?'yes':''):n.value]))}),true);
 }else if(space.role==='Sign'){
  const typed=field('Type your full name');
  const agree=field('I have reviewed this document and agree to sign it.','checkbox');
  put('p','Your typed name, time and invitation name will appear in a receipt page. There is no certificate signature.');
  button('Sign this document',()=>submitted({typed:typed.value,agree:agree.checked}),true);
  const area=put('details');put('summary','Decline this agreement',area);
  const label=put('label','Reason (optional)',area);
  const why=put('textarea',undefined,label);why.maxLength=500;
  const check=put('label','I choose not to sign this document.',area);
  const box=put('input',undefined,check);box.type='checkbox';check.prepend(box);
  const decline=put('button','Confirm decline',area);
  decline.onclick=safe(async()=>{
   const chosen=index;const answer=await call('decline',{confirm:box.checked,reason:why.value});
   if(chosen!==index)return;
   note(answer.note);by('panel').replaceChildren();await log();
  });
 }else if(space.role==='Process'){
  const tools=put('select');tools.setAttribute('aria-label','Operation');
  for(const tool of space.tools)put('option',tool,tools);
  button('Start job',async()=>{await call('queue',{tool:tools.value});await log()},true);
 }
 button('Refresh activity',log);await log();
}
async function start(){
 space=await call('list');by('brand').textContent=space.brand;by('mark').toggleAttribute('hidden',Boolean(space.logo)||space.brand!=='Filer');if(space.logo){by('logo').src=space.logo;by('logo').hidden=false;}by('role').textContent=space.user;
 by('title').textContent={Review:'Review documents',Sign:'Sign an agreement',Form:'Complete the form',Phone:'Scan with your phone',Process:'Process documents'}[space.role];
 if(space.docs.length){
  by('viewer').hidden=false;
  for(const doc of space.docs)put('option',doc.name,by('docs'));
  by('docs').onchange=safe(async()=>{index=by('docs').selectedIndex;page=1;await show();await panel()});
  by('prev').onclick=()=>{if(page>1){page--;safe(show)()}};
  by('next').onclick=()=>{if(page<space.docs[index].n){page++;safe(show)()}};
  await show();
 }
 await panel();
}
start().catch(e=>{by('title').textContent='Invitation unavailable';note(e.message+' Reopen the original link or ask the host for a current invitation.')});
