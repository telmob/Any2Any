"use strict";
const $=id=>document.getElementById(id);
let challengeId='';
async function api(url,options={}){
  const res=await fetch(url,{cache:'no-store',...options});const data=await res.json();
  if(!res.ok || data.error)throw Error(data.error||'HTTP error '+res.status);
  return data;
}
const post=(url,body)=>api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
function show(text,type=''){ $('status').textContent=text;$('status').className='pair-status '+type; }
async function start(){
  $('code').disabled=true;$('submit').disabled=true;$('retry').hidden=true;
  show('Sending request to Anytype…');
  try{
    const port=Number(new URLSearchParams(location.search).get('port'))||31009;
    await post('/api/config',{anytype_port:port});
    const out=await post('/api/pair/start',{});
    if(!out.challenge_id)throw Error('Anytype did not return a challenge_id.');
    challengeId=out.challenge_id;
    $('code').disabled=false;$('submit').disabled=false;
    show('Request sent. Choose the permissions in Anytype, then enter the code here.');
    $('code').focus();
  }catch(err){show('Cannot start: '+err.message,'error');$('retry').hidden=false;}
}
async function finish(){
  const code=$('code').value.trim();
  if(!/^\d{4}$/.test(code)){show('The code must contain exactly four digits.','error');return;}
  $('submit').disabled=true;show('Checking code…');
  try{
    const result=await post('/api/pair/finish',{challenge_id:challengeId,code});
    show(result.remembered?'Access authorized and saved. You can close this window.':'Access authorized for this session only. You can close this window.','ok');
    $('code').disabled=true;
    if(window.opener && !window.opener.closed)window.opener.postMessage({type:'anytype-paired'},window.location.origin);
    $('submit').textContent='Close';$('submit').disabled=false;$('submit').onclick=()=>window.close();
  }catch(err){show('Cannot validate: '+err.message,'error');$('submit').disabled=false;}
}
$('submit').addEventListener('click',finish);$('retry').addEventListener('click',start);
$('code').addEventListener('keydown',e=>{if(e.key==='Enter'&&!$('submit').disabled)finish();});
start();