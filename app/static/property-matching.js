(function(global){
  'use strict';
  const t=text=>global.Any2AnyI18n?.t(text)||text;
  function element(tag,text,parent){const node=document.createElement(tag);if(text)node.textContent=t(text);if(parent)parent.append(node);return node;}
  function type(row){
    const labels={text:'Text',longtext:'Long text',number:'Number',date:'Date',datetime:'Date and time',checkbox:'Checkbox',choice:'Select',relation:'Relation',url:'URL',email:'Email',phone:'Phone'};
    return t(row.type==='choice'&&row.multiple?'Multi-select':labels[row.type]||row.type||'Text');
  }
  function show(group,requestId){return new Promise(resolve=>{
    const previous=document.activeElement,overlay=element('div');overlay.className='overlay property-matching-overlay';
    overlay.setAttribute('role','dialog');overlay.setAttribute('aria-modal','true');overlay.setAttribute('aria-labelledby','property-matching-title');
    const dialog=element('div','',overlay);dialog.className='dialog property-matching-dialog';
    const head=element('div','',dialog);head.className='log-head';
    const title=element('h2','Property matching',head);title.id='property-matching-title';
    const content=element('div','',dialog);content.className='property-matching-content';
    const collection=element('h3','',content);collection.textContent=group.collection_name;collection.className='source-text';
    element('p','Checked properties will be reused. Uncheck a property to create a new one with the suffix (Anytype).',content);
    element('p','Properties without a match will be created. Mappings already saved for resuming are retained.',content);
    const actions=element('div','',content);actions.className='property-matching-actions';
    const all=element('button','Reuse all',actions),none=element('button','Create all separately',actions);
    for(const button of [all,none]){button.type='button';button.className='btn ghost small';}
    const table=element('table','',content),heading=element('tr','',element('thead','',table));
    for(const text of ['Anytype property','Anytwo property','Reuse'])element('th',text,heading).setAttribute('scope','col');
    const body=element('tbody','',table),rows=[],counts=new Map();
    for(const row of group.properties)for(const candidate of row.candidates)counts.set(candidate.id,(counts.get(candidate.id)||0)+1);
    for(const spec of group.properties){
      const tr=element('tr','',body),source=element('td','',tr),target=element('td','',tr),reuse=element('td','',tr);
      // Source labels are data; never pass them through the translation catalog.
      element('span','',source).textContent=spec.name;element('small',type(spec),source);
      if(spec.locked){element('span','',target).textContent=spec.target.name;element('small',type(spec.target),target);element('span','Already mapped',reuse);continue;}
      if(!spec.candidates.length){element('span','None',target);element('span','Create new',reuse);rows.push({spec});continue;}
      const checkbox=element('input','',reuse);checkbox.type='checkbox';checkbox.setAttribute('aria-label',t('Reuse')+' : '+spec.name);
      let select=null;
      if(spec.candidates.length===1){element('span','',target).textContent=spec.candidates[0].name;element('small',type(spec.candidates[0]),target);}
      else{
        select=element('select','',target);select.setAttribute('aria-label',t('Anytwo property')+' : '+spec.name);
        const placeholder=element('option','Choose a property',select);placeholder.value='';
        for(const candidate of spec.candidates){const option=element('option','',select);option.value=candidate.id;option.textContent=candidate.name+' · '+type(candidate)+' · '+candidate.id;}
      }
      checkbox.checked=spec.candidates.length===1&&counts.get(spec.candidates[0].id)===1;
      rows.push({spec,checkbox,select});
    }
    if([...counts.values()].some(count=>count>1)||rows.some(row=>row.spec.candidates.length>1))
      element('p','Several matches are possible: explicitly choose which properties to reuse. Each Anytwo property can be mapped to only one Anytype property.',content);
    all.addEventListener('click',()=>{for(const row of rows)if(row.checkbox)row.checkbox.checked=row.spec.candidates.length===1&&counts.get(row.spec.candidates[0].id)===1;});
    none.addEventListener('click',()=>{for(const row of rows)if(row.checkbox)row.checkbox.checked=false;});
    const status=element('p','',content);status.setAttribute('role','status');status.className='report-error';
    const footer=element('div','',dialog);footer.className='dialog-footer';
    const cancel=element('button','Stop import',footer),submit=element('button','Confirm mappings',footer);
    cancel.type=submit.type='button';cancel.className='btn ghost';submit.className='btn primary';
    const finish=value=>{document.removeEventListener('keydown',keydown);overlay.remove();previous?.focus?.();resolve(value);};
    async function send(path,payload){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}),data=await response.json();if(!response.ok||data.error)throw Error(data.error||'HTTP '+response.status);}
    async function stop(){
      cancel.disabled=submit.disabled=true;
      try{await send('/api/import/cancel',{request_id:requestId});finish(false);}
      catch(error){status.textContent=error.message;cancel.disabled=submit.disabled=false;}
    }
    submit.addEventListener('click',async()=>{
      const choices=Object.create(null),used=new Set();status.textContent='';
      for(const row of rows){
        const selected=row.checkbox?.checked?(row.select?row.select.value:row.spec.candidates[0].id):null;
        if(selected===''){status.textContent=t('Choose an Anytwo property for each checked row.');return;}
        if(selected&&used.has(selected)){status.textContent=t('An Anytwo property cannot receive two distinct Anytype properties.');return;}
        if(selected)used.add(selected);choices[row.spec.key]=selected;
      }
      cancel.disabled=submit.disabled=true;
      try{await send('/api/import/properties',{request_id:requestId,review_id:group.review_id,choices});finish(true);}
      catch(error){status.textContent=error.message;cancel.disabled=submit.disabled=false;}
    });
    cancel.addEventListener('click',stop);
    function keydown(event){
      if(event.key==='Escape'){event.preventDefault();if(!cancel.disabled)stop();}
      if(event.key==='Tab'){
        const controls=[...overlay.querySelectorAll('button,input,select')].filter(node=>!node.disabled);
        const first=controls[0],last=controls[controls.length-1];
        if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
        else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
      }
    }
    document.addEventListener('keydown',keydown);document.body.append(overlay);submit.focus();
  });}
  global.Any2AnyPropertyMatching={show};
})(window);
