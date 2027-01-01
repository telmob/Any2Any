'use strict';
const $ = id => document.getElementById(id);
const S = {
  config: {}, sourceSpaces: [], targetSpaces: [], inventory: null,
  sourceSpaceId: '', selection: {kind:null, collectionId:null, typeKeys:[], ids:[]}, expandedTypes: new Set(), settingsOpen:false, mappingPrefs:{},
  importRunning:false, lastReport:null, targetCollections: [], targetTypes: [], typePrefs:{}, loadingInventory:false, simulation:null,
  challengeId:'', connecting:false, apiReady:false, checks:{anytwo:null, anytype:null}, inventoryTicket:0, refreshing:false,
};
const hidden = (el, yes) => { (typeof el==='string'?$(el):el).classList.toggle('hidden',!!yes); };
const label = (id, value) => $(id).textContent = value;
const selectOption = (value, text) => { const op = document.createElement('option'); op.value=value; op.textContent=text; return op; };
const toast = msg => { let d=document.createElement('div');d.className='toast';d.textContent=msg;$('toast-container').append(d);setTimeout(()=>d.remove(),4600); };
async function request(path, options={}) {
  let resp = await fetch(path, {cache:'no-store',...options});
  let data = await resp.json();
  if (!resp.ok || data.error) throw Error(data.error || 'HTTP error '+resp.status);
  return data;
}
function post(path, data){return request(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});}
function logCheck(message){let e=$('check-logs');let div=document.createElement('div');div.textContent=message;e.append(div);e.scrollTop=e.scrollHeight;}
function checkDisplay(id, result){
  const ok=result.state==='ok'; const icon=$(id+'-check-icon');
  icon.className='check-state '+(ok?'ok':'error');icon.textContent=ok?'✓':'!';
  label(id+'-check-text', result.detail);
}
function apiReady(){return S.apiReady === true;}
function setApiAvailability(ready, checking=false){
  S.apiReady=Boolean(ready);
  const chip=$('connection-button');
  chip.classList.toggle('api-failed',!ready && !checking);
  chip.setAttribute('aria-label',checking?'Checking APIs':ready?'APIs connected':'Warning: API access unavailable. Open settings');
  chip.title=checking?'Checking APIs':ready?'APIs connected':'Warning: APIs unavailable — open settings';
  $('mini-dot').className='dot '+(checking?'':ready?'ok':'error');
  hidden('mini-warning',ready||checking);
  label('connection-text',checking?'Checking APIs':ready?'APIs connected':'⚠ APIs unavailable');
  hidden('offline-notice',ready||checking);
  const workspace=document.querySelector('#anytype-content .workspace');
  workspace.inert=!ready;
  workspace.classList.toggle('connection-unavailable',!ready);
  $('source-space').disabled=!ready;
  $('refresh-data').disabled=!ready||S.refreshing;
  updateImportButton();
  $('test-btn').disabled=!ready || !S.selection.kind || S.importRunning;
}
async function runChecks(){
  hidden('anytype-content',false);
  if(S.connecting) return;
  S.connecting=true;
  setApiAvailability(false,true);
  hidden('connection-overlay',false);
  hidden('close-settings',true);
  hidden('connect-help',true);
  hidden('continue-btn',true);
  $('check-logs').replaceChildren();
  for(const name of ['anytwo','anytype']){
    label(name+'-check-text','Checking…');
    $(name+'-check-icon').className='check-state';$(name+'-check-icon').replaceChildren();
    let spinner=document.createElement('span');spinner.className='loader';$(name+'-check-icon').append(spinner);
  }
  logCheck('Checking Anytwo access…');
  const checks={};
  const one=async name=>{
    try{checks[name]=await request('/api/check/'+name);}
    catch(err){checks[name]={state:'error',detail:err.message};}
    checkDisplay(name,checks[name]);
    logCheck(name+' : '+(checks[name].state==='ok'?'OK ✓':'action required — '+checks[name].detail));
  };
  try{
    await one('anytwo');
    logCheck('Checking Anytype access…');
    await one('anytype');
    S.checks=checks;
    const ok=checks.anytwo.state==='ok' && checks.anytype.state==='ok';
    setApiAvailability(ok);
    if(ok){
      hidden('connect-help',!S.settingsOpen);
      hidden('continue-btn',S.settingsOpen);
      if(S.settingsOpen){
        hidden('anytwo-settings',false);hidden('anytype-settings',false);
      }
      try{
        await loadSpaces();
        if(!S.settingsOpen)hidden('connection-overlay',true);
      }catch(err){
        setApiAvailability(false);
        logCheck('Loading spaces: '+err.message);
        toast('Loading spaces: '+err.message);
        hidden('connection-overlay',false);
        hidden('connect-help',false);
        label('settings-hint','Cannot load spaces. Check connections and permissions.');
      }
    }else{
      hidden('connect-help',false);
      hidden('anytwo-settings',!S.settingsOpen && checks.anytwo.state==='ok');
      hidden('anytype-settings',!S.settingsOpen && checks.anytype.state==='ok');
    }
  }finally{
    S.connecting=false;
    // Even on failure, the login window can be closed after the checks.
    hidden('close-settings',false);
  }
}
async function loadConfig(){
  let c=await request('/api/config'); S.config=c;
  label('app-version',c.version?'v'+c.version:'');
  label('demo-badge','Demo mode');hidden('demo-badge',!c.demo);
  $('anytype-port').value=c.anytype_port||31009;
  $('anytype-remember').checked=!!c.anytype_remember;
  label('anytype-remember-hint',c.secure_storage?'The saved key is protected by Windows for your user account.':'On this system, selecting this option saves the key as plain text in your profile. Otherwise, it stays in memory for this session only.');
  $('anytwo-port').value=c.anytwo_port||31310;updateImportButton();
}
async function saveAndCheck(){
  try{
    let body={anytype_remember:$('anytype-remember').checked,anytwo_port:$('anytwo-port').value.trim()||null,anytype_port:Number($('anytype-port').value)||31009};
    let key=$('anytype-key').value.trim();if(key)body.anytype_key=key;
    await post('/api/config',body);await runChecks();
  }catch(e){toast('Settings: '+e.message);}
}
async function pairStart(){
  const win=window.open('about:blank','anytype-auth','popup,width=450,height=610,resizable=yes,scrollbars=yes');
  try{
    await post('/api/config',{anytype_port:Number($('anytype-port').value)||31009,anytype_remember:$('anytype-remember').checked});
    if(win){win.location.href='/pair.html?port='+encodeURIComponent($('anytype-port').value||'31009');win.focus();return;}
    const data=await post('/api/pair/start',{});
    S.challengeId=data.challenge_id;
    if(!S.challengeId)throw Error('Challenge missing from the Anytype response.');
    hidden('pair-code-area',false);
    toast('The separate window was blocked: enter the code here after leaving Anytype (Alt+Tab).');
  }catch(e){if(win)win.close();toast('Pairing: '+e.message);}
}
async function pairFinish(){try{
  const code=$('pair-code').value.trim();
  if(!/^\d{4}$/.test(code))throw Error('Enter the four-digit code.');
  await post('/api/config',{anytype_remember:$('anytype-remember').checked});
  const result=await post('/api/pair/finish',{challenge_id:S.challengeId,code});
  hidden('pair-code-area',true);toast(result.remembered?'Anytype authorization saved.':'Anytype authorization is valid for this session only.');await runChecks();
}catch(e){toast('Anytype code: '+e.message);}}
async function loadSpaces(){
  const data=await request('/api/spaces');
  const sorted = arr => [...arr].sort((a,b)=>a.name.localeCompare(b.name,'fr',{sensitivity:'base'}));
  S.sourceSpaces=sorted(data.source); S.targetSpaces=sorted(data.target);
  const source=$('source-space');source.replaceChildren();
  S.sourceSpaces.forEach(x=>source.append(selectOption(x.id,x.name)));
  if(!S.sourceSpaceId || !S.sourceSpaces.some(x=>x.id===S.sourceSpaceId))S.sourceSpaceId=S.sourceSpaces[0]?.id||'';
  source.value=S.sourceSpaceId;
  await loadInventory();
}

// Reloads both APIs without losing the current selection and settings.
// After an import, a destination that was just created becomes an existing entry.
function inventoryObjectIds(inv){return new Set((inv.objects||(inv.types||[]).flatMap(type=>type.items||[])).map(x=>x.id));}
async function refreshData({afterImport=false}={}){
  if(!apiReady() || S.refreshing || S.importRunning) return;
  S.refreshing=true;
  const refresh=$('refresh-data');refresh.disabled=true;
  const previousSelection={...S.selection,typeKeys:[...S.selection.typeKeys],ids:[...S.selection.ids]};
  const previousSource=S.sourceSpaceId;
  const destination=$('destination-space').value;
  const chosenSpace=S.targetSpaces.find(x=>'existing:'+x.id===destination);
  const desiredName=chosenSpace?.name || (destination==='__create_same__'?activeSource().name:$('custom-space').value.trim());
  const oldCollection=$('destination-collection').value;
  const oldCollectionName=oldCollection==='__create__'?$('custom-collection').value.trim():S.targetCollections.find(x=>'existing:'+x.id===oldCollection)?.name;
  const withCollection=$('import-into-collection').checked;
  const storedMappings={...S.mappingPrefs};saveTypeMappings();Object.assign(storedMappings,S.mappingPrefs);
  try {
    const data=await request('/api/spaces');
    const sorted=a=>[...a].sort((x,y)=>x.name.localeCompare(y.name,'fr',{sensitivity:'base'}));
    S.sourceSpaces=sorted(data.source);S.targetSpaces=sorted(data.target);
    const source=$('source-space');source.replaceChildren();
    S.sourceSpaces.forEach(x=>source.append(selectOption(x.id,x.name)));
    S.sourceSpaceId=S.sourceSpaces.some(x=>x.id===previousSource)?previousSource:(S.sourceSpaces[0]?.id||'');
    source.value=S.sourceSpaceId;
    await loadInventory();
    if(S.sourceSpaceId===previousSource && S.inventory){
      const inv=S.inventory;
      const ids=inventoryObjectIds(inv);
      const collections=new Set(inv.collections.map(x=>x.id));
      const types=new Set(inv.types.map(x=>x.key));
      const valid=previousSelection.kind==='space'||
        previousSelection.kind==='collection'&&collections.has(previousSelection.collectionId)||
        previousSelection.kind==='types'&&previousSelection.typeKeys.every(k=>types.has(k))||
        previousSelection.kind==='objects'&&previousSelection.ids.every(k=>ids.has(k));
      if(valid){S.selection=previousSelection;S.mappingPrefs=storedMappings;renderSelection();renderTarget({skipCollectionRefresh:true});}
    }
    if(S.selection.kind){
      const newlyCreatedSpace=(afterImport&&S.lastReport?.created?.space?.name===desiredName)?S.lastReport.created.space:null;
      const newChoice=newlyCreatedSpace && S.targetSpaces.some(x=>x.id===newlyCreatedSpace.id)?'existing:'+newlyCreatedSpace.id:
        chosenSpace && S.targetSpaces.some(x=>x.id===chosenSpace.id)?'existing:'+chosenSpace.id:
        (afterImport && S.targetSpaces.find(x=>x.name.toLocaleLowerCase()===desiredName.toLocaleLowerCase())
          ?'existing:'+S.targetSpaces.find(x=>x.name.toLocaleLowerCase()===desiredName.toLocaleLowerCase()).id
          :destination);
      const select=$('destination-space');
      if([...select.options].some(x=>x.value===newChoice))select.value=newChoice;
      if(destination==='__create_custom__')$('custom-space').value=desiredName;
      await refreshCollections();
      hidden('custom-space-wrapper',select.value!=='__create_custom__');
      const coll=$('destination-collection');
      const createdCol=(afterImport?S.lastReport?.created?.collection_details||[]:[]).find(x=>x.name===oldCollectionName);
      const foundCol=S.targetCollections.find(x=>x.id===createdCol?.id) || S.targetCollections.find(x=>x.name===oldCollectionName);
      const nextCol=(afterImport&&foundCol)?'existing:'+foundCol.id:oldCollection;
      if([...coll.options].some(x=>x.value===nextCol))coll.value=nextCol;
      $('custom-collection').value=oldCollectionName||$('custom-collection').value;
      $('import-into-collection').checked=withCollection;
      if(afterImport){
        for(const [key,pref] of Object.entries(S.mappingPrefs)){
          if(pref.choice==='__create__'){
            const details=(S.lastReport?.created?.collection_details||[]).find(x=>x.name===pref.name);
            const existing=S.targetCollections.find(x=>x.id===details?.id) || S.targetCollections.find(x=>x.name===pref.name);
            if(existing)S.mappingPrefs[key]={choice:'existing:'+existing.id,name:pref.name};
          }
        }
      }
      renderTypeMappings();updateCollectionDestination();
    }
    if(!afterImport)toast('Spaces, collections and items refreshed.');
  }catch(e){toast('Actualisation : '+e.message);}
  finally{S.refreshing=false;refresh.disabled=false;updateImportButton();window.Any2AnyPrivacy?.refresh();}
}

function blankSelection(){return {kind:null,collectionId:null,typeKeys:[],ids:[]};}
async function loadInventory(){
  const ticket=++S.inventoryTicket;
  S.selection=blankSelection(); S.expandedTypes.clear(); S.mappingPrefs={}; S.typePrefs={}; S.inventory=null;
  renderSelection();renderTarget();
  if(!S.sourceSpaceId){label('inventory-notes','No authorized or available spaces.');return;}
  S.loadingInventory=true;hidden('inventory-progress',false);
  label('inventory-notes','Reading objects, types and collections in this space…');
  try{
    const inv=await request('/api/inventory?space_id='+encodeURIComponent(S.sourceSpaceId));
    if(ticket!==S.inventoryTicket)return;
    S.inventory=inv;
    renderSelection();
    label('inventory-notes',`${inv.stats.total} objects · ${inv.stats.collections} collections · ${inv.stats.types} types. Types also include objects that are in collections.`);
  }catch(e){
    if(ticket!==S.inventoryTicket)return;
    label('inventory-notes','Impossible de charger cet espace : '+e.message);
    toast('Inventaire : '+e.message);
  }finally{if(ticket===S.inventoryTicket){S.loadingInventory=false;hidden('inventory-progress',true);}}
}
function emptyItem(message){const el=document.createElement('div');el.className='inventory-notes';el.textContent=message;return el;}
function rowElement(item, disabled=false){
  const checked=S.selection.kind==='collection'&&S.selection.collectionId===item.id;
  const el=document.createElement('label');el.className='item-row'+(disabled?' disabled':'')+(checked?' selected':'');
  const inp=document.createElement('input');inp.type='checkbox';inp.checked=checked;inp.disabled=disabled;
  inp.addEventListener('change',()=>toggleCollection(item.id));
  const icon=document.createElement('span');icon.className='item-icon';icon.textContent='▤';
  const name=document.createElement('span');name.className='item-name';name.textContent=item.name;
  const count=document.createElement('span');count.className='item-count';count.textContent=item.count;
  el.append(inp,icon,name,count);return el;
}
function renderTypes(){
  const panel=$('type-list');panel.replaceChildren();
  const inv=S.inventory, s=S.selection;
  if(!inv){panel.append(emptyItem('Choose a space'));return;}
  const search=$('search-types').value.toLocaleLowerCase().trim();
  let any=false;
  for(const type of inv.types){
    const filtered=type.items.filter(obj=>obj.name.toLocaleLowerCase().includes(search));
    if(search&&!type.name.toLocaleLowerCase().includes(search)&&!filtered.length)continue;
    any=true;
    const active=s.kind==='types'&&s.typeKeys.includes(type.key);
    const typeDisabled=s.kind==='space'||s.kind==='collection'||s.kind==='objects';
    const box=document.createElement('div');box.className='type-unit';
    const row=document.createElement('div');row.className='item-row type-row'+(active?' selected':'')+(typeDisabled?' disabled':'');
    const cb=document.createElement('input');cb.type='checkbox';cb.checked=active;cb.disabled=typeDisabled;
    cb.setAttribute('aria-label','Import all objects of '+type.name);
    cb.addEventListener('change',()=>toggleType(type.key));
    const icon=document.createElement('span');icon.className='item-icon';icon.textContent=type.generic?'▧':'▦';
    const title=document.createElement('span');title.className='item-name';title.textContent=type.name;
    const count=document.createElement('span');count.className='item-count';count.textContent=type.count;
    const detail=document.createElement('button');detail.type='button';detail.className='eye-btn'+(S.expandedTypes.has(type.key)?' active':'');
    detail.title='View objects of '+type.name;detail.setAttribute('aria-label',detail.title);
    detail.setAttribute('aria-expanded',String(S.expandedTypes.has(type.key)));detail.innerHTML='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>'; 
    detail.addEventListener('click',()=>{if(S.expandedTypes.has(type.key))S.expandedTypes.delete(type.key);else S.expandedTypes.add(type.key);renderSelection();});
    row.append(cb,icon,title,count,detail);box.append(row);
    if(S.expandedTypes.has(type.key)){
      const items=document.createElement('div');items.className='type-object-list'+(s.kind==='types'?' unavailable':'');
      const objectDisabled=s.kind==='space'||s.kind==='collection'||s.kind==='types';
      const displayed=search&&!type.name.toLocaleLowerCase().includes(search)?filtered:type.items;
      for(const obj of displayed){
        const checked=s.kind==='objects'&&s.ids.includes(obj.id);
        const ob=document.createElement('label');ob.className='item-row object-row'+(objectDisabled?' disabled':'')+(checked?' selected':'');
        const input=document.createElement('input');input.type='checkbox';input.checked=checked;input.disabled=objectDisabled;
        input.addEventListener('change',()=>toggleObject(obj.id));
        const n=document.createElement('span');n.className='item-name';n.textContent=obj.name;
        ob.append(input,n);items.append(ob);
      }
      if(!displayed.length)items.append(emptyItem('No objects'));
      box.append(items);
    }
    panel.append(box);
  }
  if(!any)panel.append(emptyItem('No matching types'));
}
function renderSelection(){
  const inv=S.inventory,s=S.selection;
  $('all-space').checked=s.kind==='space';
  label('collection-count',inv?.collections.length||0);
  label('type-count',inv?.types.length||0);
  const cbox=$('collection-list');cbox.replaceChildren();
  if(inv){
    const disabled=s.kind==='space'||s.kind==='types'||s.kind==='objects';
    inv.collections.forEach(x=>cbox.append(rowElement(x, disabled||(s.kind==='collection'&&s.collectionId!==x.id))));
    if(!inv.collections.length)cbox.append(emptyItem('No collections'));
  }else cbox.append(emptyItem('Choose a space'));
  renderTypes();
  $('test-btn').disabled=!apiReady() || !Boolean(s.kind);
}
function selectAllSpace(){S.selection=$('all-space').checked?{...blankSelection(),kind:'space'}:blankSelection();renderSelection();renderTarget();}
function toggleCollection(id){S.selection=S.selection.kind==='collection'&&S.selection.collectionId===id?blankSelection():{...blankSelection(),kind:'collection',collectionId:id};renderSelection();renderTarget();}
function toggleType(key){
  saveTypeMappings();
  const keys=S.selection.kind==='types'?[...S.selection.typeKeys]:[];
  const next=keys.includes(key)?keys.filter(x=>x!==key):[...keys,key];
  S.selection=next.length?{...blankSelection(),kind:'types',typeKeys:next}:blankSelection();
  renderSelection();renderTarget();
}
function toggleObject(id){
  saveTypeMappings();
  const ids=S.selection.kind==='objects'?[...S.selection.ids]:[];
  const next=ids.includes(id)?ids.filter(x=>x!==id):[...ids,id];
  S.selection=next.length?{...blankSelection(),kind:'objects',ids:next}:blankSelection();
  renderSelection();renderTarget();
}
function activeSource(){return S.sourceSpaces.find(x=>x.id===S.sourceSpaceId)||{id:'',name:''};}
function chosenCollection(){return S.inventory?.collections.find(x=>x.id===S.selection.collectionId)||null;}
function chosenTypes(){return S.inventory?.types.filter(t=>S.selection.typeKeys.includes(t.key))||[];}
function mappedTypes(){
  if(S.selection.kind==='types')return chosenTypes();
  if(S.selection.kind!=='objects')return [];
  const ids=new Set(S.selection.ids);
  return S.inventory?.types.filter(t=>t.requires_collection && t.items.some(o=>ids.has(o.id)))||[];
}
function renderTarget({skipCollectionRefresh=false}={}){
  const selected=!!S.selection.kind;
  const wholeSpace=S.selection.kind==='space';
  $('links-option').disabled=wholeSpace;
  hidden($('links-option').closest('label'),wholeSpace);
  hidden('empty-target',selected);hidden('configured-target',!selected);
  const requiredForObjects=S.selection.kind==='objects' && mappedTypes().length>0;
  hidden('collection-settings',!selected||!['collection','objects'].includes(S.selection.kind)||requiredForObjects);
  hidden('type-settings',!selected||!['types','objects'].includes(S.selection.kind)||!mappedTypes().length);
  renderTypeDecisions();
  const hint=$('type-settings').querySelector('.field-hint');
  hint.textContent= S.selection.kind==='objects'
    ?'Selected objects with properties (or an unknown status) must be placed in a collection for their type. Other objects remain outside collections.'
    :'A collection is required when properties exist or cannot be ruled out. Types without identified properties may stay outside collections.';
  if(!selected){$('test-btn').disabled=true;$('import-btn').disabled=true;updateImportButton();return;}
  const src=activeSource(),coll=chosenCollection(), types=chosenTypes();
  let name=S.selection.kind==='space'?src.name:S.selection.kind==='collection'?coll?.name:
    S.selection.kind==='types'?types.map(t=>t.name).join(', '):`${S.selection.ids.length} object(s)`;
  label('selected-name',name||'—');
  label('selected-detail',S.selection.kind==='space'?'Entire space':S.selection.kind==='collection'?`${coll?.count||0} objets`:
    S.selection.kind==='types'?`${types.length} type(s) selected`:'Individual object selection');
  const select=$('destination-space');select.replaceChildren();
  const match=S.targetSpaces.find(x=>x.name.toLocaleLowerCase()===src.name.toLocaleLowerCase());
  select.append(selectOption('__create_same__',`Create the space “${src.name}”`));
  select.append(selectOption('__create_custom__','Create a new space…'));
  S.targetSpaces.forEach(x=>select.append(selectOption('existing:'+x.id,'Existing space · '+x.name)));
  select.value=match?'existing:'+match.id:'__create_same__';
  $('custom-space').value=src.name;
  hidden('import-into-collection-wrapper',S.selection.kind!=='objects'||requiredForObjects);
  $('import-into-collection').checked=false;
  $('custom-collection').value=S.selection.kind==='collection'?coll?.name||'':'';
  updateSpaceDestination(skipCollectionRefresh);
  updateImportButton();
}
function updateSpaceDestination(skipRefresh=false){
  const value=$('destination-space').value;
  hidden('custom-space-wrapper',value!=='__create_custom__');
  label('space-hint',value.startsWith('existing:')?'An existing Anytwo space will be reused.':'The new space will not be created during the test.');
  if(!skipRefresh)return refreshCollections().catch(err=>toast('Collections Anytwo : '+err.message));
}
async function refreshCollections(){
  const value=$('destination-space').value,isNew=!value.startsWith('existing:');
  const col=$('destination-collection');col.replaceChildren(selectOption('__create__','Create a new collection'));
  S.targetCollections=[];
  if(!isNew&&S.selection.kind!=='space'){
    const id=value.slice('existing:'.length);
    try{
      const resp=await request('/api/collections?space_id='+encodeURIComponent(id));
      if($('destination-space').value!==value)return;
      S.targetCollections=resp.collections;
      resp.collections.forEach(c=>col.append(selectOption('existing:'+c.id,'Existing collection · '+c.name)));
    }catch(e){toast('Unable to read Anytwo collections: '+e.message);}
  }
  col.value='__create__';updateCollectionDestination();renderTypeMappings();
  await refreshTypes();
}
async function refreshTypes(){
  // A destination space that is yet to be created has no list to read, yet it
  // will be born with the core types: the server provides them without a space.
  const value=$('destination-space').value,isNew=!value.startsWith('existing:');
  const id=isNew?'':value.slice('existing:'.length);
  S.targetTypes=[];S.targetTypeNotes=[];
  try{
    const resp=await request('/api/types?space_id='+encodeURIComponent(id));
    if($('destination-space').value!==value)return;
    S.targetTypes=resp.types||[];
    S.targetTypeNotes=resp.notes||[];
  }catch(e){S.targetTypeNotes=['Unable to read Anytwo types: '+e.message];toast(S.targetTypeNotes[0]);}
  renderTypeDecisions();
}
function saveTypeDecisions(){
  for(const el of document.querySelectorAll('.type-decision')){
    S.typePrefs[el.dataset.key]={choice:el.querySelector('select').value,
      name:el.querySelector('.type-map-name').value,
      collection:!!el.querySelector('.type-map-collection input').checked};
  }
}
function isSourcePage(key){
  return ['page','otpage'].includes(String(key||'').toLowerCase().replace(/[^a-z0-9]+/g,''));
}
function decidedTypes(){
  const inv=S.inventory,s=S.selection;
  if(!inv||!s.kind)return [];
  if(s.kind==='space')return inv.types;
  if(s.kind==='types')return chosenTypes();
  const ids=new Set(s.kind==='objects'?s.ids:
    (inv.collections.find(x=>x.id===s.collectionId)?.item_ids)||[]);
  return inv.types.filter(t=>t.items.some(o=>ids.has(o.id)));
}
function renderTypeDecisions(){
  const panel=$('type-decisions');if(!panel)return;
  saveTypeDecisions();panel.replaceChildren();
  const types=decidedTypes();
  hidden('type-decision-settings',!types.length);
  if(types.length&&!$('destination-space').value.startsWith('existing:')){
    const note=document.createElement('p');note.className='field-hint';
    note.textContent='Destination space to be created: the core types and the mini apps (Tasks, Bookmarks, Contacts) are offered, since the import sets them up first. A type created under a name the space already has is reused instead of duplicated.';
    panel.append(note);
  }
  // Why an expected destination is missing (the Contacts app, typically):
  // said on the screen rather than dropped in silence.
  if(types.length)for(const text of (S.targetTypeNotes||[])){
    const note=document.createElement('p');note.className='field-hint';note.textContent=text;panel.append(note);
  }
  for(const t of types){
    const row=document.createElement('div');row.className='type-decision';row.dataset.key=t.key;
    const header=document.createElement('div');header.className='type-map-head';
    const title=document.createElement('strong');title.textContent=t.name;
    const count=document.createElement('small');count.textContent=t.count+' object(s)';
    header.append(title,count);
    const select=document.createElement('select');select.className='type-map-select';
    // Anytype's own Page type ("Page", "Página"…) lands on Anytwo's Page,
    // the default type of new pages: recreating it would add a second page
    // type to the space, so that option is not offered.
    const sourcePage=isSourcePage(t.key);
    if(!sourcePage)select.append(selectOption('same','Create the type “'+t.name+'”'));
    select.append(selectOption('rename','Create a type under another name…'));
    // Core types carry the label: they are offered even when
    // the destination space does not exist yet to list them.
    // A Contacts app row shares the Profile id with the Profile row itself:
    // its own value keeps the two apart in the menu.
    // Mini app rows (Tasks, Bookmarks, Contacts) and their collections
    // (Projects, People, Organisations): the import sets the apps up in the
    // destination, so they are offered for a space still to be created too.
    S.targetTypes.forEach(x=>select.append(selectOption('existing:'+(x.value||x.id),
      x.app&&x.collection_xkey?'Collection · '+x.name+' ('+x.type_name+')'
      :x.app?'Mini app · '+x.name+' ('+x.type_name+')'
      :x.builtin?'Anytwo core type · '+x.name:'Existing Anytwo type · '+x.name)));
    select.append(selectOption('page','Anytwo Page type (the default for new pages)'));
    const saved=S.typePrefs[t.key];
    select.value=saved&&[...select.options].some(x=>x.value===saved.choice)?saved.choice:(sourcePage?'page':'same');
    const input=document.createElement('input');input.className='text-input type-map-name';input.maxLength=120;
    input.placeholder='Name of the new type';input.value=saved?.name||t.name;
    const twin=document.createElement('label');twin.className='check-row inline-option type-map-collection';
    const box=document.createElement('input');box.type='checkbox';box.checked=!!saved?.collection;
    const caption=document.createElement('span');twin.append(box,caption);
    const chosenName=()=>{
      if(select.value==='rename')return input.value.trim()||t.name;
      const found=S.targetTypes.find(x=>'existing:'+(x.value||x.id)===select.value);
      return found?(found.type_name||found.name):t.name;
    };
    const hint=document.createElement('p');hint.className='type-map-hint';
    const describe=()=>{
      hidden(input,select.value!=='rename');
      const directory=S.targetTypes.find(x=>'existing:'+(x.value||x.id)===select.value&&(x.collection_id||x.collection_xkey));
      // An app collection is the destination itself: no second one to offer.
      hidden(twin,select.value==='page'||!!directory);
      caption.textContent='Also create the collection “'+chosenName()+'”';
      hint.textContent=directory
        ?'The objects become '+(directory.type_name||'Profile')+' objects filed under the collection “'+directory.collection_name+'”. The type keeps its columns; imported properties go on that collection.'
        :select.value==='page'
        ?'The objects become Anytwo Page objects, the type new pages are born with. No new type and no template are created.'
        :select.value.startsWith('existing:')
        ?'The chosen Anytwo type is reused as it is: its columns do not change, and the imported properties go to the collection of the type.'
        :'The type is created in Anytwo with its glyph and its template; a source template is reproduced, otherwise a blank template carrying the name of the type is created.';
    };
    select.addEventListener('change',describe);input.addEventListener('input',describe);describe();
    row.append(header,select,input,twin,hint);panel.append(row);
  }
}
function saveTypeMappings(){
  if(!['types','objects'].includes(S.selection.kind))return;
  for(const el of document.querySelectorAll('.type-map')){
    S.mappingPrefs[el.dataset.key]={choice:el.querySelector('select').value,
      name:el.querySelector('input').value};
  }
}
function renderTypeMappings(){
  const panel=$('type-mappings');panel.replaceChildren();
  if(!['types','objects'].includes(S.selection.kind))return;
  for(const t of mappedTypes()){
    const row=document.createElement('div');row.className='type-map';row.dataset.key=t.key;
    const header=document.createElement('div');header.className='type-map-head';
    const title=document.createElement('strong');title.textContent=t.name;
    const count=document.createElement('small');count.textContent=t.count+' object(s)';header.append(title,count);
    const select=document.createElement('select');select.className='type-map-select';
    if(!t.requires_collection)select.append(selectOption('none','No collection (no properties identified)'));
    select.append(selectOption('__create__','Create a new collection'));
    S.targetCollections.forEach(c=>select.append(selectOption('existing:'+c.id,'Existing collection · '+c.name)));
    const saved=S.mappingPrefs[t.key];
    select.value=saved&&[...select.options].some(x=>x.value===saved.choice)?saved.choice:(t.generic&&!t.requires_collection?'none':'__create__');
    if(t.requires_collection){
      const hint=document.createElement('p');hint.className='type-map-hint required';
      hint.textContent=t.property_state==='yes'?'Properties detected: collection required.':'Properties cannot be checked yet: collection recommended to prevent data loss.';
      row.append(header,select);
      const input=document.createElement('input');input.className='text-input type-map-name';input.maxLength=120;
      input.placeholder='New collection name';input.value=saved?.name||t.name;
      const update=()=>hidden(input,select.value!=='__create__');
      select.addEventListener('change',update);update();row.append(input,hint);panel.append(row);
      continue;
    }
    const input=document.createElement('input');input.className='text-input type-map-name';input.maxLength=120;
    input.placeholder='New collection name';input.value=saved?.name||t.name;
    const update=()=>hidden(input,select.value!=='__create__');
    select.addEventListener('change',update);update();row.append(header,select,input);panel.append(row);
  }
}
function updateCollectionDestination(){
  hidden('custom-collection-wrapper',$('destination-collection').value!=='__create__');
  hidden('collection-chooser',S.selection.kind==='objects'&&!$('import-into-collection').checked);
  hidden('collection-settings',!['collection','objects'].includes(S.selection.kind) ||
    (S.selection.kind==='objects' && mappedTypes().length>0));
}
function plan(){
  const src=activeSource(),spaceValue=$('destination-space').value;
  const spaceRow=S.targetSpaces.find(x=>'existing:'+x.id===spaceValue);
  const spaceName=spaceRow?.name||(spaceValue==='__create_same__'?src.name:$('custom-space').value.trim());
  const shouldHaveCollection=S.selection.kind==='collection'||
    (S.selection.kind==='objects'&&mappedTypes().length===0&&$('import-into-collection').checked);
  const target={space_mode:spaceRow?'existing':'create',space_id:spaceRow?.id||null,space_name:spaceName,collection_mode:'none',collection_name:'',type_mappings:[]};
  if(shouldHaveCollection){
    const choice=$('destination-collection').value;
    const row=S.targetCollections.find(x=>'existing:'+x.id===choice);
    target.collection_mode=row?'existing':'create';target.collection_id=row?.id||null;
    target.collection_name=row?.name||$('custom-collection').value.trim();
  }
  const mappings=new Map();
  if(['types','objects'].includes(S.selection.kind)){
    for(const el of document.querySelectorAll('.type-map')){
      const choice=el.querySelector('select').value;
      const found=S.targetCollections.find(x=>'existing:'+x.id===choice);
      mappings.set(el.dataset.key,{key:el.dataset.key,collection_mode:choice==='none'?'none':found?'existing':'create',
        collection_id:found?.id||null,collection_name:found?.name||el.querySelector('input').value.trim()});
    }
  }
  // What each source type becomes: the same type, a type with a
  // chosen name, a type the space already had, or no type at all.
  for(const el of document.querySelectorAll('.type-decision')){
    const choice=el.querySelector('select').value;
    const found=S.targetTypes.find(x=>'existing:'+(x.value||x.id)===choice);
    const decision={key:el.dataset.key,
      type_mode:['same','rename','page'].includes(choice)?choice:'existing',
      type_name:el.querySelector('.type-map-name').value.trim(),
      type_id:found?.id||'',type_target_name:found?.type_name||found?.name||'',
      // The row's checkbox: a collection named after the type, alongside
      // the type itself. The name comes from the type, never from input. Without
      // a type, there is no name: the checkbox no longer counts.
      type_collection:choice!=='page'&&!!el.querySelector('.type-map-collection input').checked};
    // App collection (Contacts, People, Organisations, Projects): file the
    // members into it, always. Its id may be known only at import time, once
    // the app is set up: the xKey travels with the decision.
    if(found?.collection_id||found?.collection_xkey)Object.assign(decision,{type_collection:true,
      collection_mode:'existing',collection_id:found.collection_id||null,
      collection_xkey:found.collection_xkey||'',collection_name:found.collection_name});
    mappings.set(el.dataset.key,{...(mappings.get(el.dataset.key)||{}),...decision});
  }
  target.type_mappings=[...mappings.values()];
  return {mode:'simple',source_space:src,selection:{kind:S.selection.kind,collection_id:S.selection.collectionId,
    type_keys:S.selection.typeKeys,ids:S.selection.ids},target,
    language:'en',
    files:$('files-option').checked,follow_links:S.selection.kind!=='space'&&$('links-option').checked,import_chats:$('chats-option').checked,
    clean_template_hints:$('hints-option')?!!$('hints-option').checked:true,
    blank_templates:$('blank-templates-option')?!!$('blank-templates-option').checked:true,
    mirror_types:$('types-option')?!!$('types-option').checked:true,
    import_archived:$('archive-option')?!!$('archive-option').checked:true,
    import_favorites:$('favorites-option')?!!$('favorites-option').checked:true,
    orphan_files:$('orphan-files-option')?!!$('orphan-files-option').checked:true,
    native_bookmarks:$('native-bookmarks-option')?!!$('native-bookmarks-option').checked:true};
}

function updateImportButton(){
  window.Any2AnyImportData?.mount($('resume-main'),'anytype',S.sourceSpaceId||null);
  $('import-btn').disabled= !apiReady() || !S.selection.kind || S.config.demo || S.importRunning;
  label('actions-notice',!apiReady()?'APIs unavailable: you can preview the interface, but tests and imports are disabled.':
    S.config.demo?'Import disabled in demo mode.':
    'Import creates data in Anytwo after confirmation. Testing does not modify anything.');
}
function renderFinalReport(report){
  S.lastReport=report;
  const root=$('import-report');root.replaceChildren();hidden(root,false);
  if($('report-resume'))hidden('report-resume',false);
  if(window.Any2AnyReport){window.Any2AnyReport.render(root,report);hidden('export-report',false);return;}
  const totals=report.totals||{};
  const heading=document.createElement('h3');heading.textContent=`Summary: ${totals.total||0} object(s), ${totals.imported||0} complete, ${totals.partial||0} partial, ${totals.error||0} error(s)`;
  root.append(heading);
  if(report.status==='interrupted'){
    const fatal=document.createElement('strong');fatal.className='report-error';
    fatal.textContent='Import interrupted: the report below is partial. Items already created are not rolled back.';
    root.append(fatal);
  }
  for(const message of report.errors||[]){
    const e=document.createElement('p');e.className='report-error';e.textContent='General error: '+message;root.append(e);
  }
  if((report.resume?.uncertain||[]).length){
    const box=document.createElement('div');box.className='report-warning-box';
    const title=document.createElement('strong');title.textContent='Creations with an uncertain result';box.append(title);
    const hint=document.createElement('p');hint.textContent='Check these items in Anytwo before resuming. Ambiguous or unverifiable cases are not recreated automatically.';box.append(hint);
    for(const [kind,key] of report.resume.uncertain){
      const line=document.createElement('p');line.className='source-text';line.textContent=kind+' / '+key;box.append(line);
    }
    root.append(box);
  }
  for(const col of report.collections||[]){
    if(!(col.issues||[]).length)continue;
    const line=document.createElement('p');line.className='report-issue';
    // The prefix is one node so the quotes can follow each language's spacing.
    line.append(document.createTextNode('Collection « '+col.name+' » :'),document.createTextNode(' '));
    (col.issues||[]).forEach((issue,index)=>{
      if(index)line.append(document.createTextNode(' ; '));
      const part=document.createElement('span');part.textContent=issue;line.append(part);
    });
    root.append(line);
  }
  const warnings=Object.entries(report.warnings||{});
  if(warnings.length){
    const box=document.createElement('div');box.className='report-warning-box';
    const label=document.createElement('strong');label.textContent='Grouped incompatibilities';box.append(label);
    for(const [problem,count] of warnings){const p=document.createElement('p');const text=document.createElement('span');text.textContent=problem;p.append(text,document.createTextNode(` · ${count} occurrence(s)`));box.append(p);}
    root.append(box);
  }
  for(const item of report.objects||[]){
    const el=document.createElement('details');el.className='report-item';el.open=item.status!=='imported';
    const summary=document.createElement('summary');
    const name=document.createElement('span');name.className='source-text';name.textContent=item.name;
    const status=item.status==='imported'?'Imported':item.status==='partial'?'Partially imported':'Failed';
    summary.append(name,document.createTextNode(' — '),document.createTextNode(status),document.createTextNode(' ('));
    (item.reason||[]).forEach((reason,index)=>{if(index)summary.append(document.createTextNode('; '));const part=document.createElement('span');part.textContent=reason;summary.append(part);});
    summary.append(document.createTextNode(')'));
    el.append(summary);
    if(item.target_id){const i=document.createElement('small');const id=document.createElement('span');id.className='source-text';id.textContent=item.target_id;i.append(document.createTextNode('Anytwo ID: '),id);el.append(i);}
    for(const issue of item.issues||[]){const p=document.createElement('p');p.className='report-issue';const text=document.createElement('span');text.textContent=issue;p.append(document.createTextNode('Content not reproduced: '),text);el.append(p);}
    for(const error of item.errors||[]){const p=document.createElement('p');p.className='report-error';const text=document.createElement('span');text.textContent=error;p.append(document.createTextNode('Error: '),text);el.append(p);}
    root.append(el);
  }
  window.Any2AnyPrivacy?.append(root,report);
  hidden('export-report',false);
}
async function startImport(){
  if(!apiReady())return toast('APIs unavailable: import disabled.');
  const p=plan();
  if(!p.target.space_name)return toast('Define a destination space.');
  if(p.target.collection_mode==='create'&&!p.target.collection_name)return toast('Enter the collection name.');
  if(p.target.type_mappings.some(t=>t.collection_mode==='create'&&!t.collection_name))return toast('Enter each collection name.');
  if(p.target.type_mappings.some(t=>t.type_mode==='rename'&&!t.type_name))return toast('Give the name of each new type.');
  const confirmText='Import into Anytwo?\n\nBefore you go on, in Anytwo:\n• Settings ▸ Experimental: Dual navigation is ON.\n• Mini Apps: Tasks, Bookmarks and Contacts are shown.\n• Collections: Organisations, People and Projects are shown.\nThe import sets these apps up in the space itself; showing them is done in the app.\n\nSpaces, collections, properties and objects will be created or completed. There is no automatic rollback.\n\nStart with a test space.';
  if(!window.confirm(confirmText))return;
  if($('technical-log'))$('technical-log').open=true;
  hidden('log-overlay',false);hidden('import-report',true);if($('report-resume'))hidden('report-resume',true);hidden('export-report',true);
  $('log-lines').replaceChildren();S.lastReport=null;
  label('log-eyebrow','REAL IMPORT');label('log-title','Anytype → Anytwo import');
  label('log-status','Import running · stop and resume available.');
  label('stop-log','Stop and resume later');
  S.importJob=null;
  S.importRunning=true;updateImportButton();$('test-btn').disabled=true;
  const controller=new AbortController();S.simulation=controller;
  try {
    const res=await fetch('/api/import',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p),signal:controller.signal});
    if(!res.ok){const msg=await res.json();throw Error(msg.error||'HTTP error '+res.status);}
    const reader=res.body.getReader(),decoder=new TextDecoder();let buf='',hadEnd=false;
    while(true){const {value,done}=await reader.read();buf+=decoder.decode(value||new Uint8Array(),{stream:!done});
      const parts=buf.split('\n');buf=parts.pop();
      for(const line of parts){if(!line.trim())continue;const evt=JSON.parse(line);
        if(evt.event==='started')S.importJob=evt.request_id;
        else if(evt.event==='property-review'){
          label('log-status','Import paused: confirm property mappings.');
          await window.Any2AnyPropertyMatching.show(evt,S.importJob);
          label('log-status','Import running · stop and resume available.');
        }
        else if(evt.event==='message')appendLog(evt.message);
        else if(evt.event==='object')appendLog(`${evt.name} — ${evt.status==='imported'?'imported':evt.status==='partial'?'partial':'failed'} · ${evt.issues.length} adaptation(s), ${evt.errors.length} error(s)`);
        else if(evt.event==='summary'){renderFinalReport(evt);hadEnd=true;}
        else if(evt.event==='fatal'){appendLog('! '+evt.message);label('log-status','Import interrupted: partial changes may exist.');}
      }
      if(done)break;
    }
    if(hadEnd)label('log-status',S.lastReport?.status==='interrupted'?'Import interrupted · partial report below.':'Import complete · report below.');
    else label('log-status','Import interrupted · partial changes may exist.');
  }catch(e){if(e.name==='AbortError')appendLog('! Log connection interrupted: writes may have been performed.');
    else appendLog('! '+e.message);label('log-status','Import interrupted: check Anytwo before starting again.');
  }finally{await window.Any2AnyPrivacy?.refresh();await window.Any2AnyImportData?.refresh();S.importRunning=false;S.importJob=null;S.simulation=null;label('stop-log','Close');$('stop-log').disabled=false;updateImportButton();$('test-btn').disabled=false;await refreshData({afterImport:true});}
}
function appendLog(message){
  const el=document.createElement('div');el.className='log-line '+(message.includes('!')?'warning':message.startsWith('→')?'info':'');
  const arrow=document.createElement('span');arrow.className='log-arrow';arrow.textContent='› ';
  el.append(arrow,document.createTextNode(message));
  $('log-lines').append(el);
  $('log-lines').scrollTop=$('log-lines').scrollHeight;
  label('log-counter',`${$('log-lines').childElementCount} event(s)`);
}
async function simulate(){
  if(!apiReady())return toast('APIs unavailable: simulation disabled.');
  let p=plan();
  if(!p.target.space_name)return toast('Enter the destination space name.');
  if(p.target.collection_mode==='create'&&!p.target.collection_name)return toast('Enter the new collection name.');
  if(p.target.type_mappings.some(t=>t.collection_mode==='create'&&!t.collection_name))return toast('Enter a name for each new collection.');
  if(p.target.type_mappings.some(t=>t.type_mode==='rename'&&!t.type_name))return toast('Give a name for each new type.');
  hidden('log-overlay',false);hidden('import-report',true);if($('report-resume'))hidden('report-resume',true);hidden('export-report',true);$('log-lines').replaceChildren();label('log-eyebrow','SIMULATION');label('log-title','Import preview');label('log-status','Reading data, simulation in progress…');
  $('test-btn').disabled=true;
  let abort=new AbortController();S.simulation=abort;
  try{
    let response=await fetch('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p),signal:abort.signal});
    if(!response.ok){let error=await response.json();throw Error(error.error||'Error '+response.status);}
    const reader=response.body.getReader(), decoder=new TextDecoder();let buffer='';
    let done=false;
    while(!done){const r=await reader.read();done=r.done;buffer+=decoder.decode(r.value||new Uint8Array(),{stream:!done});
      const lines=buffer.split('\n');buffer=lines.pop();
      for(const line of lines){if(!line.trim())continue;const item=JSON.parse(line);
        if(item.message)appendLog(item.message);
        if(item.error){appendLog('! '+item.error);label('log-status','Simulation stopped due to an error.');}
        if(item.done)label('log-status','Simulation complete · no changes made.');
      }
    }
  }catch(e){if(e.name!=='AbortError'){appendLog('! '+e.message);label('log-status','Could not complete the simulation.');}}
  finally{S.simulation=null;$('test-btn').disabled=false;}
}
async function closeLog(){
  if(S.importRunning){
    if(!S.importJob)return toast('Preparing the import…');
    $('stop-log').disabled=true;
    try{
      await post('/api/import/cancel',{request_id:S.importJob});
      label('log-status','Stop requested · saving resume state…');
    }catch(e){$('stop-log').disabled=false;toast(e.message);}
    return;
  }
  if(S.simulation){S.simulation.abort();S.simulation=null;}hidden('log-overlay',true);
}
function openSettings(){
  const data=$('local-data-settings');data.replaceChildren();window.Any2AnyPrivacy?.append(data,{}, {always:true});
  S.settingsOpen=true;
  hidden('connection-overlay',false);hidden('connect-help',false);
  hidden('anytwo-settings',false);hidden('anytype-settings',false);
  hidden('close-settings',S.connecting);hidden('continue-btn',true);
  label('settings-title','Connection settings');
  label('settings-hint','Change the ports or authorization, then click “Save and check”.');
}
function closeSettings(){
  if(S.connecting)return;
  S.settingsOpen=false;
  hidden('connection-overlay',true);
}
function openCompatibility(){
  S.lastFocused=document.activeElement;
  hidden('compat-overlay',false);
  $('close-compat').focus();
}
function closeCompatibility(){
  hidden('compat-overlay',true);
  S.lastFocused?.focus();
}
function bindEvents(){
  $('compat-details').addEventListener('click',openCompatibility);
  $('close-compat').addEventListener('click',closeCompatibility);
  $('ack-compat').addEventListener('click',closeCompatibility);
  $('compat-overlay').addEventListener('click',e=>{if(e.target===e.currentTarget)closeCompatibility();});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('compat-overlay').classList.contains('hidden'))closeCompatibility();});
  window.addEventListener('message',async event=>{
    if(event.origin!==window.location.origin||event.data?.type!=='anytype-paired')return;
    await loadConfig();await runChecks();
  });
  $('connection-button').addEventListener('click',openSettings);
  $('close-settings').addEventListener('click',closeSettings);
  $('retry-btn').addEventListener('click',saveAndCheck);
  $('continue-btn').addEventListener('click',()=>hidden('connection-overlay',true));
  $('pair-btn').addEventListener('click',pairStart);
  $('finish-pair-btn').addEventListener('click',pairFinish);
  $('manual-key-toggle').addEventListener('click',()=>hidden('manual-key-section',!$('manual-key-section').classList.contains('hidden')));
  $('source-space').addEventListener('change',async e=>{S.sourceSpaceId=e.target.value;await loadInventory();});
  $('refresh-data').addEventListener('click',()=>refreshData());
  $('all-space').addEventListener('change',selectAllSpace);
  $('search-types').addEventListener('input',renderSelection);
  $('destination-space').addEventListener('change',()=>{S.mappingPrefs={};S.typePrefs={};updateSpaceDestination();});
  $('destination-collection').addEventListener('change',updateCollectionDestination);
  $('import-into-collection').addEventListener('change',updateCollectionDestination);
  $('test-btn').addEventListener('click',simulate);
  $('import-btn').addEventListener('click',startImport);
  $('export-report').addEventListener('click',()=>{if(!S.lastReport)return;const blob=new Blob([JSON.stringify(S.lastReport,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='bilan-import-anytype-anytwo.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
  $('close-log').addEventListener('click',()=>{if(S.importRunning)return toast('Use “Stop and resume later” to interrupt this import.');closeLog();});$('stop-log').addEventListener('click',closeLog);
}
(async function init(){bindEvents();try{await loadConfig();await runChecks();}catch(e){
  toast('Initialization: '+e.message);
  S.checks={anytwo:{state:'error',detail:e.message},anytype:{state:'error',detail:e.message}};
  setApiAvailability(false);
  hidden('connect-help',false);hidden('close-settings',false);
  label('settings-hint','Cannot check APIs. Review settings or close this window to browse the interface.');
  S.connecting=false;
}})();
