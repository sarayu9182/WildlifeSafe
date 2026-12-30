const opFilters={search:'',date:'',animal:'',camera:'',status:''};
const opData=()=>state?.operations||{sightings:[],incidents:[],updates:[],notifications:[],read_notifications:[]};
const opManage=()=>['administrator','forest authority'].includes(state?.user.role);
const opReview=()=>opManage();
const opBtn=(label,action,id='',cls='btn')=>'<button type="button" class="'+cls+'" data-op="'+action+'" data-id="'+e(id)+'">'+e(label)+'</button>';
const opActions=body=>'<div class="actions">'+body+'</div>';
const opSelect=(label,name,items,value='')=>select(label,name,items).replace('value="'+e(value)+'"','value="'+e(value)+'" selected');
const opText=(label,name,value='',required=true)=>'<div class="field"><label>'+e(label)+'</label><textarea name="'+e(name)+'" maxlength="1500" '+(required?'required':'')+'>'+e(value)+'</textarea></div>';
const opDate=()=>{let d=new Date();return new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,16)};
const opDateField=(v=opDate())=>field('Date and time','at','datetime-local',v);
const opCameras=()=>[['','No camera'],...(state.cameras||[]).map(c=>[c.id,c.name+' (#'+c.id+')'])];
const opPhoto=()=>'<div class="field"><label>Photograph (JPEG or PNG, optional)</label><input type="file" name="photo" accept="image/jpeg,image/png"></div>';
const opLocationFields=()=>field('Animal type','animal_type','text','Tiger')+opSelect('Camera','camera_id',opCameras())+
  field('Location','location')+'<div class="columns">'+field('Latitude','lat','number','','step="any" min="-85" max="85"')+
  field('Longitude','lon','number','','step="any" min="-180" max="180"')+'</div>'+opDateField();
function opDistance(a,b){
  if(!a||!b||[a.lat,a.lon,b.lat,b.lon].some(v=>v==null||v===''))return null;
  let r=Math.PI/180,d=(b.lat-a.lat)*r,l=(b.lon-a.lon)*r;
  let h=Math.sin(d/2)**2+Math.cos(a.lat*r)*Math.cos(b.lat*r)*Math.sin(l/2)**2;
  return 12742*Math.asin(Math.min(1,Math.sqrt(h)));
}
function opSightingRows(){
  let f=opFilters;
  let rows=opData().sightings.filter(s=>
    (!f.search||[s.id,s.camera_id,s.location,s.description].join(' ').toLowerCase().includes(f.search.toLowerCase()))&&
    (!f.date||(s.at||'').slice(0,10)===f.date)&&(!f.animal||(s.animal_type||'Tiger')===f.animal)&&
    (!f.camera||String(s.camera_id)===f.camera)&&(!f.status||s.status===f.status));
  return rows.map(s=>{
    let cam=(state.cameras||[]).find(c=>c.id===s.camera_id);
    return '<div class="list-row"><div>'+(s.has_image?'<img src="/api/operations/sightings/'+s.id+'/image" alt="Sighting photograph" style="width:110px;height:70px;object-fit:cover;border-radius:8px;float:left;margin:0 14px 8px 0">':'')+
      tag(s.status,s.status==='Verified'?'low':'high')+'<h3>'+e(s.animal_type||'Tiger')+' · '+e(s.location||'Location not recorded')+'</h3>'+
      '<p>#'+s.id+' · '+fmt(s.at)+(s.camera_id?' · Camera #'+s.camera_id:'')+
      (s.confidence!=null?' · '+Math.round(s.confidence*100)+'% confidence':'')+'</p></div>'+
      opActions(opBtn('View sighting','sighting',s.id))+'</div>';
  }).join('')||'<div class="empty-note">No matching sightings.</div>';
}
function operationSightings(){
  let animals=[...new Set(opData().sightings.map(s=>s.animal_type||'Tiger'))];
  return head('Sightings','Camera observations and field reports · '+opData().sightings.length+' records',opBtn('Add sighting','add-sighting','','primary'))+
    '<section class="panel"><div class="body"><form id="sighting-filters" class="columns">'+
    '<div class="field"><label>Search camera ID or location</label><input name="search" value="'+e(opFilters.search)+'"></div>'+
    '<div class="field"><label>Date</label><input type="date" name="date" value="'+e(opFilters.date)+'"></div>'+
    opSelect('Animal type','animal',[['','All animals'],...animals.map(a=>[a,a])],opFilters.animal)+
    opSelect('Camera','camera',[['','All cameras'],...(state.cameras||[]).map(c=>[c.id,c.name])],opFilters.camera)+
    opSelect('Verification','status',[['','All statuses'],...['New','Under Review','Verified','False Detection','Escalated to Incident'].map(x=>[x,x])],opFilters.status)+
    '</form></div><div id="operation-sighting-list">'+opSightingRows()+'</div></section>';
}
function operationIncidents(){
  let rows=opData().incidents;
  return head('Incidents','Investigations and incident records.',opManage()?opBtn('Create incident','add-incident','','primary'):'')+
    '<div class="metrics">'+metric('Open cases',rows.filter(i=>!['Resolved','Closed'].includes(i.status)).length,'Active cases','alert')+
    metric('Critical',rows.filter(i=>i.severity==='Critical'&&i.status!=='Closed').length,'Priority cases','alert','red')+
    metric('Resolved',rows.filter(i=>['Resolved','Closed'].includes(i.status)).length,'Completed cases','check')+'</div>'+
    '<section class="panel">'+(rows.map(i=>'<div class="list-row"><div>'+tag(i.status)+' '+tag(i.severity||'Medium',i.severity==='Critical'?'red':'')+
      '<h3>#'+i.id+' · '+e(i.title)+'</h3><p>'+e(i.location||'')+' · '+fmt(i.at||i.opened)+'</p></div>'+
      opActions(opBtn('View case','incident',i.id))+'</div>').join('')||'<div class="empty-note">No incidents.</div>')+'</section>';
}
function opForm(title,kind,body,id=''){
  modal(title,'<form data-op-form="'+kind+'" data-id="'+e(id)+'">'+body+submit('Save')+'</form>',true);
}
function opShowSighting(id){
  let s=opData().sightings.find(x=>x.id===id);if(!s)return;
  let nearby=opData().sightings.filter(x=>x.id!==id).map(x=>[x,opDistance(s,x)]).filter(x=>x[1]!=null).sort((a,b)=>a[1]-b[1]).slice(0,3);
  modal('Sighting #'+id,tag(s.status)+'<h3>'+e(s.animal_type||'Tiger')+' · '+e(s.location||'')+'</h3>'+
    '<p>'+e(s.description)+'</p><p>'+fmt(s.at)+' · '+e(s.lat)+', '+e(s.lon)+'</p>'+
    '<p>Camera '+e(s.camera_id||'Not linked')+' · Reporter '+e(s.reporter_name||'Camera')+
    (s.confidence!=null?' · '+Math.round(s.confidence*100)+'% confidence':'')+'</p>'+
    (s.has_image?'<img class="evidence" src="/api/operations/sightings/'+id+'/image" alt="Sighting evidence">':'')+
    (nearby.length?'<p>Nearby sightings '+nearby.map(([n,d])=>'#'+n.id+' ('+d.toFixed(2)+' km)').join(', ')+'</p>':'')+
    opActions(opBtn('Show on map','map-sighting',id)+(opReview()&&s.status!=='Escalated to Incident'?opBtn('Update review','review',id):'')+
      (opManage()&&s.status==='Verified'?opBtn('Create incident','escalate',id,'primary'):'')),true);
}
function opIncidentDetail(id){
  let i=opData().incidents.find(x=>x.id===id);if(!i)return;
  let events=opData().updates.filter(x=>x.incident_id===id);
  modal('Incident #'+id,tag(i.status)+' '+tag(i.severity||'Medium')+'<h3>'+e(i.title)+'</h3>'+
    '<p>'+e(i.description||'')+'</p><p>'+e(i.location||'')+' · '+fmt(i.at||i.opened)+'</p>'+
    '<p>Animal '+e(i.animal_type||'Tiger')+' · Camera '+e(i.camera_id||'None')+' · Sighting '+e(i.sighting_id||'None')+'</p>'+
    '<p>Reported by '+e(i.reporter_name||'Not recorded')+'</p>'+
    (i.has_image?'<img class="evidence" src="/api/operations/incidents/'+id+'/image" alt="Incident evidence">':'')+
    opActions((i.sighting_id?opBtn('View sighting','sighting',i.sighting_id):'')+(i.lat!=null?opBtn('Show on map','map-incident',id):'')+
      (opManage()&&i.status!=='Closed'?opBtn('Update case','update-incident',id):'') )+
    '<h3>Incident timeline</h3>'+events.map(x=>'<p><b>'+e(x.kind)+'</b> · '+fmt(x.at)+'<br>'+e(x.message)+'</p>').join(''),true);
}
function opIncidentForm(sid=''){
  opForm('Create incident','add-incident',
    field('Incident title','title')+opSelect('Related verified sighting','sighting_id',[['','Independent report'],
      ...opData().sightings.filter(s=>s.status==='Verified').map(s=>[s.id,'#'+s.id+' · '+(s.location||'Sighting')])],sid)+
    '<p class="muted">A linked incident uses the sighting location, time, camera and photograph.</p>'+
    opSelect('Severity','severity',['Low','Medium','High','Critical'].map(x=>[x,x]),'Medium')+
    '<div id="op-independent" '+(sid?'hidden':'')+'><fieldset '+(sid?'disabled':'')+'>'+opLocationFields()+opPhoto()+'</fieldset></div>'+
    opText('Situation description','description'));
}
function opOpenAction(action,id){
  let d=opData();
  if(action==='add-sighting')return opForm('Add sighting','add-sighting',opLocationFields()+opPhoto()+opText('Description','description')+
    '<p class="muted">Reporter: '+e(state.user.name)+'</p>');
  if(action==='sighting')return opShowSighting(id);
  if(action==='review')return opForm('Review sighting','review',opSelect('Verification status','status',['Under Review','Verified','False Detection'].map(x=>[x,x])),id);
  if(action==='escalate')return opIncidentForm(id);
  if(action==='add-incident')return opIncidentForm();
  if(action==='incident')return opIncidentDetail(id);
  if(action==='update-incident'){
    let i=d.incidents.find(x=>x.id===id);return opForm('Update incident','update-incident',
      opSelect('Status','status',['Open','Under Investigation','In Progress','Resolved','Closed'].map(x=>[x,x]),i.status)+
      opSelect('Severity','severity',['Low','Medium','High','Critical'].map(x=>[x,x]),i.severity||'Medium')+
      opText('Investigation note','note','',false)+opText('Resolution','resolution',i.resolution||'',false),id);
  }
  if(action.startsWith('map-')){
    geo.selected=action==='map-sighting'?'sighting:'+id:'incident:'+id;
    geo.center=null;page='Geographic map';close();render();return;
  }
}
async function opSave(path,b){
  await api('operations/'+path,b);close();await refresh(true);toast('Saved successfully');
}
document.addEventListener('click',async ev=>{
  let el=ev.target.closest('[data-op]');if(!el)return;
  try{await opOpenAction(el.dataset.op,+el.dataset.id)}catch(err){toast(err.message,true)}
});
document.addEventListener('input',ev=>{
  let f=ev.target.closest('#sighting-filters');if(!f)return;
  opFilters[ev.target.name]=ev.target.value;
  let list=document.getElementById('operation-sighting-list');if(list)list.innerHTML=opSightingRows();
});
document.addEventListener('change',ev=>{
  if(ev.target.closest('#sighting-filters'))ev.target.dispatchEvent(new Event('input',{bubbles:true}));
  if(ev.target.name==='sighting_id'){
    let box=document.getElementById('op-independent');if(box){box.hidden=!!ev.target.value;box.querySelector('fieldset').disabled=!!ev.target.value}
  }
});
document.addEventListener('submit',async ev=>{
  let f=ev.target.closest('form[data-op-form]');if(!f)return;
  ev.preventDefault();let kind=f.dataset.opForm,id=f.dataset.id,b=Object.fromEntries(new FormData(f));
  let button=f.querySelector('[type=submit]');if(button)button.disabled=true;
  try{
    if(b.at)b.at=new Date(b.at).toISOString();
    if(f.elements.photo?.files?.length){
      let file=f.elements.photo.files[0];if(file.size>5000000)throw Error('Photograph must be under 5 MB');
      b.photo=await new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(file)});
    }
    if(kind==='add-sighting')await opSave('sightings',b);
    else if(kind==='review')await opSave('sightings/'+id+'/status',b);
    else if(kind==='add-incident')await opSave('incidents',b);
    else if(kind==='update-incident')await opSave('incidents/'+id+'/update',b);
  }catch(err){toast(err.message,true)}finally{if(button)button.disabled=false}
});
