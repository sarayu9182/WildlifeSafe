const paths={
 shield:'<path d="m12 2 9 4v6c0 5-4 8-9 10-5-2-9-5-9-10V6z"/><path d="M7 15c1-5 5-8 10-10-1 6-4 10-10 10m0 3 7-9"/>',
 grid:'<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/>',
 camera:'<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3z"/>',
 alert:'<path d="M10.3 3.8 2.5 18a2 2 0 0 0 1.8 3h15.4a2 2 0 0 0 1.8-3L13.7 3.8a2 2 0 0 0-3.4 0zM12 9v5m0 3h.01"/>',
 eye:'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
 pin:'<path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 0 1 16 0z"/><circle cx="12" cy="10" r="2.5"/>',
 users:'<circle cx="9" cy="8" r="3"/><path d="M2 21v-2a7 7 0 0 1 14 0v2M16 5a3 3 0 0 1 0 6m2 3c3 1 4 3 4 7"/>',
 bell:'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M9 20c1 2 5 2 6 0"/>',
 settings:'<circle cx="12" cy="12" r="4"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4M5 5l3 3m8 8 3 3M5 19l3-3m8-8 3-3"/>',
 plus:'<path d="M12 4v16M4 12h16"/>',x:'<path d="m6 6 12 12M18 6 6 18"/>',
 chevron:'<path d="m9 18 6-6-6-6"/>',down:'<path d="m6 9 6 6 6-6"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/>',
 file:'<path d="M5 2h9l5 5v15H5zM14 2v6h5M8 13h8m-8 4h8"/>',
 target:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
 map:'<path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15m6-12v15"/>',
 menu:'<path d="M3 6h18M3 12h18M3 18h18"/>',
 logout:'<path d="M10 3H4v18h6m4-15 6 6-6 6m-7-6h13"/>',
 check:'<path d="m4 12 5 5L20 6"/>',
 radio:'<circle cx="12" cy="12" r="2"/><path d="M8 8a6 6 0 0 0 0 8m8-8a6 6 0 0 1 0 8M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14"/>'
};
const ic=n=>'<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">'+(paths[n]||paths.file)+'</svg>';
const e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const logo='<div class="brand"><span class="mark">'+ic('shield')+'</span><span><b>WildlifeSafe</b><small>LIVE OPERATIONS</small></span></div>';
let state=null,page='Overview',sig='',dialog=false,authMode='login',mapTiles=false,toastTimer,registrationAvailable=false,verifyToken='',emailVerification=false;
const browserStreams=new Map();
const isLive=c=>!!c.has_frame;
const ops=()=>['administrator','zoo staff','forest authority'].includes(state?.user.role);
const network=()=>ops()||state?.user.role==='citizen';
let savedRecordings=[],recordingCamera='',recordingBefore=null;
const canManageCamera=c=>admin()||(state?.user.role==='citizen'&&c.owner_id===state.user.id);
const canStreamCamera=c=>c.owner_id===state?.user.id||(admin()&&c.owner_id==null);
const admin=()=>state?.user.role==='administrator';
const auth=()=>['administrator','forest authority'].includes(state?.user.role);
const levelClass=l=>l==='Emergency zone'||l==='Red alert'?'red':l==='Zone 3'||l==='High alert'?'high':'low';
const displayLevel=l=>({'Red alert':'Legacy crossing','High alert':'Legacy proximity','Low alert':'Legacy observation','Zone 1':'Home observation','Emergency zone':'Outside camera emergency'}[l]||l);
const tag=(s,c='')=>'<span class="tag '+c+'">'+e(displayLevel(s))+'</span>';
const btn=(s,a,i='plus',cl='primary',id='')=>'<button type="button" class="'+cl+'" data-act="'+a+'" data-id="'+e(id)+'">'+ic(i)+e(s)+'</button>';
const fmt=t=>t?new Date(t).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'—';
let buzzerOn=false,audioContext=null,lastSiren=0,emergencyStream=null;
async function unlockBuzzer(){
  let Audio=window.AudioContext||window.webkitAudioContext;
  if(!Audio)throw Error('Audio alerts are unavailable in this browser');
  if(!audioContext)audioContext=new Audio();
  await audioContext.resume();
}
function playBuzzer(){
  if(!audioContext||audioContext.state!=='running')return;
  let t=audioContext.currentTime,osc=audioContext.createOscillator(),gain=audioContext.createGain();
  osc.type='triangle';osc.frequency.setValueAtTime(650,t);
  for(let i=0;i<4;i++){
    osc.frequency.linearRampToValueAtTime(1050,t+i*.4+.2);
    osc.frequency.linearRampToValueAtTime(650,t+i*.4+.4);
  }
  gain.gain.setValueAtTime(0,t);gain.gain.linearRampToValueAtTime(.28,t+.04);
  gain.gain.setValueAtTime(.28,t+1.5);gain.gain.linearRampToValueAtTime(0,t+1.6);
  osc.connect(gain);gain.connect(audioContext.destination);osc.start(t);osc.stop(t+1.6);
}
function pendingEmergencies(){
  return (state?.emergency_events||[]).filter(d=>d.level==='Emergency zone'&&!d.acknowledged_at);
}
function checkSiren(){
  if(buzzerOn&&pendingEmergencies().length&&Date.now()-lastSiren>=6000){playBuzzer();lastSiren=Date.now()}
}
setInterval(checkSiren,1000);
let bannerSignature='';
function updateEmergencyOverlay(){
  let el=document.getElementById('emergency-overlay');if(!el)return;
  let html=network()?emergencyBanner():'';
  if(html!==bannerSignature){el.innerHTML=html;bannerSignature=html}
}
function syncEmergencyStream(){
  if(!network()){if(emergencyStream){emergencyStream.close();emergencyStream=null}return}
  if(!emergencyStream&&'EventSource' in window){
    emergencyStream=new EventSource('/api/emergency-stream');
    emergencyStream.addEventListener('emergency',()=>{refresh().catch(()=>{});});
  }
}
function cameraRole(c){return c.camera_type||((c.zone||1)===1?'Home camera':'Outside camera')}
function emergencyBanner(){
  let d=pendingEmergencies()[0];if(!d)return '';
  return '<div class="emergency-banner" role="alert"><div><b>Tiger detected outside home area</b><p>'+
    e(d.camera_name||'Camera')+' · '+e(d.corridor||'Route')+' · '+fmt(d.at)+'</p></div><div class="actions">'+
    btn('View capture','evidence','eye','btn',d.id)+(ops()?btn('Acknowledge','ack-emergency','check','primary',d.id):'')+'</div></div>';
}
function toast(s,err=false){let t=document.getElementById('toast');t.textContent=s;t.className='show'+(err?' error':'');clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.className='',3500)}
async function api(path,b){
  let r=await fetch('/api/'+path,{method:b===undefined?'GET':'POST',headers:b===undefined?{}:{'Content-Type':'application/json'},body:b===undefined?undefined:JSON.stringify(b)});
  let j=await r.json();if(!r.ok){let err=Error(typeof j.detail==='string'?j.detail:'Request failed');err.status=r.status;throw err}return j;
}
function field(label,name,type='text',value='',extra=''){return '<div class="field"><label for="f-'+name+'">'+e(label)+'</label><input id="f-'+name+'" name="'+name+'" type="'+type+'" value="'+e(value)+'" required '+extra+'></div>'}
function select(label,name,opts){return '<div class="field"><label for="f-'+name+'">'+e(label)+'</label><select id="f-'+name+'" name="'+name+'">'+opts.map(([v,l])=>'<option value="'+e(v)+'">'+e(l)+'</option>').join('')+'</select></div>'}
function submit(s){return '<div class="actions"><button class="primary" type="submit">'+ic('check')+e(s)+'</button></div>'}
function modal(title,body,wide=false){
  dialog=true;document.getElementById('dialogs').innerHTML='<div class="back"><section class="dialog '+(wide?'wide':'')+'" role="dialog" aria-modal="true" aria-label="'+e(title)+'"><div class="dialog-head"><h2>'+e(title)+'</h2><button class="icon-btn" data-act="close" aria-label="Close">'+ic('x')+'</button></div><div class="dialog-body">'+body+'</div></section></div>';
}
function close(){dialog=false;document.getElementById('dialogs').innerHTML=''}
function nav(){
  let items=ops()?[['Overview','grid'],['Camera network','camera'],['Geographic map','map'],['Detection log','eye'],['Notifications','bell'],['Incidents','alert'],['Sightings','pin'],['Warnings','bell'],['Response teams','users']]:
    state.user.role==='field responder'?[['Overview','grid'],['My tasks','users'],['Report sighting','pin']]:[['Overview','grid'],['Camera network','camera'],['Geographic map','map'],['Detection log','eye'],['Notifications','bell'],['Report sighting','pin'],['My sightings','pin'],['Warnings','bell']];
  if(network())items.splice(2,0,['Recordings','file']);
  return '<div class="nav-label">Operations</div><div class="nav">'+items.map(([n,i])=>'<button data-nav="'+n+'" class="'+(page===n?'active':'')+'">'+ic(i)+e(n)+'</button>').join('')+'</div>'+
  (admin()?'<div class="nav-label">Management</div><div class="nav"><button data-nav="Settings" class="'+(page==='Settings'?'active':'')+'">'+ic('settings')+'Settings</button><button data-nav="Users" class="'+(page==='Users'?'active':'')+'">'+ic('users')+'Users</button><button data-nav="Audit log" class="'+(page==='Audit log'?'active':'')+'">'+ic('file')+'Audit log</button></div>':'');
}
function render(){
  if(!state)return;
  let u=state.user,live=(state.cameras||[]).filter(isLive).length;
  document.getElementById('app').innerHTML='<div class="shell"><aside class="side" id="side">'+logo+nav()+
    '<div class="side-foot"><div class="health"><b><span class="dot '+(live?'':'off')+'"></span>'+(live?'Monitoring active':'Monitoring idle')+'</b><small>'+live+' live camera'+(live===1?'':'s')+'</small></div>'+
    '<button class="profile" data-act="profile"><span class="avatar">'+e(u.name.split(' ').map(x=>x[0]).slice(0,2).join(''))+'</span><span><b>'+e(u.name)+'</b><small>'+e(u.role)+'</small></span>'+ic('down')+'</button></div></aside>'+
    '<div class="work"><header class="top"><div class="row"><button class="icon-btn mobile" data-act="menu" aria-label="Menu">'+ic('menu')+'</button><div class="crumb">Workspace '+ic('chevron')+' <b>'+e(page)+'</b></div></div>'+
    '<div class="row">'+(network()?'<button class="icon-btn" data-nav="Notifications" aria-label="Notifications">'+ic('bell')+unreadCount()+'</button>':'')+(network()?btn(buzzerOn?'Sound armed':'Arm emergency sound','toggle-buzzer','bell',buzzerOn?'soft':'btn'):'')+'<span class="clock" id="clock"></span><span class="pill"><span class="dot"></span>LIVE SYSTEM</span></div></header><main>'+content()+'</main></div></div>';
  updateClock();refreshFrames();updateEmergencyOverlay();if(page==='Geographic map')geoMount();
}
function head(title,sub,action=''){return '<div class="page-head"><div><h1>'+e(title)+'</h1><p>'+e(sub)+'</p></div>'+action+'</div>'}
function metric(name,val,note,icon,cl=''){return '<div class="metric"><div class="metric-top">'+e(name)+'<span class="metric-icon '+cl+'">'+ic(icon)+'</span></div><strong>'+e(val)+'</strong><small>'+e(note)+'</small></div>'}
function panelHead(t,sub,action=''){return '<div class="panel-head"><div><h2>'+e(t)+'</h2><p>'+e(sub)+'</p></div>'+action+'</div>'}
function content(){
  if(page==='Overview')return network()?overview():personal();
  if(page==='Camera network')return camerasPage();
  if(page==='Recordings')return recordingsPage();
  if(page==='Geographic map')return geoPage();
  if(page==='Detection log')return detectionsPage();
  if(page==='Notifications')return notificationsPage();
  if(page==='Incidents')return incidentsPage();
  if(page==='Sightings'||page==='My sightings')return sightingsPage();
  if(page==='Warnings')return warningsPage();
  if(page==='Response teams'||page==='My tasks')return tasksPage();
  if(page==='Report sighting')return sightingForm();
  if(page==='Settings')return settingsPage();
  if(page==='Users')return usersPage();
  if(page==='Audit log')return auditPage();
  return '';
}
function overview(){
  const cams=state.cameras||[],ds=state.detections||[],live=cams.filter(isLive).length;
  const count=l=>ds.filter(d=>d.level===l&&d.status==='Pending').length;
  return '<section class="hero"><div class="hero-copy"><div class="eyebrow">Wildlife intelligence</div><h1>Operations center</h1><p>Live tiger monitoring, evidence and field response.</p><div class="model-chip"><span class="dot '+(state.model_status==='Ready'?'':'off')+'"></span>Tiger model · '+e(state.model_status)+'</div></div><img class="tiger-art" src="/static/tiger-mark.svg" alt=""></section>'+
    (state.model_status!=='Ready'&&admin()&&(!cams.length||cams.some(c=>(c.zone||1)!==1))?'<div class="notice warn"><div class="row" style="justify-content:space-between"><span>Validate a trained tiger model to enable outside camera detection.</span>'+btn('Model settings','go-settings','settings','btn')+'</div></div>':'')+
    (state.reference_error&&admin()?'<div class="notice warn">Reference comparison is unavailable. Check Settings and the local CLIP model files.</div>':'')+
    '<div class="metrics">'+metric('Registered accounts',state.network_summary?.registered_accounts||0,'Network membership','users')+metric('Live cameras',live+' / '+cams.length,'Connected sources','camera')+
    metric('Outside emergencies',count('Emergency zone'),'Pending review','alert','red')+
    metric('Home cameras',cams.filter(c=>(c.zone||1)===1).length,'Live view only','eye','high')+
    metric('Open incidents',(state.incidents||[]).filter(i=>i.status==='Open').length,'Confirmed cases','shield')+'</div>'+
    '<div class="split"><section class="panel">'+panelHead('Camera monitor','Live source frames and tiger bounding boxes',(admin()||state.user.role==='citizen')?btn('Add camera','add-camera','plus','btn'):'')+
    (cams.length?feedGrid(cams):'<div class="empty-feed"><div class="empty-inner"><div class="viewfinder">'+ic('camera')+'</div><h3>No cameras connected</h3><p>Add a camera source and configure a tiger model to start live monitoring.</p>'+
      (admin()?btn('Configure model','go-settings','settings','soft'):'')+'</div></div>')+
    '<div class="panel-foot"><button class="link" data-nav="Camera network">Open camera network '+ic('chevron')+'</button></div></section>'+
    '<section class="panel">'+panelHead('Recent detections','Captured by live tiger monitors')+
    (ds.length?ds.slice(0,4).map(activity).join(''):'<div class="empty-note">'+ic('target')+'<p>No tiger detections yet.</p><p>Captured events will appear here.</p></div>')+
    '<div class="panel-foot"><button class="link" data-nav="Detection log">View detection log '+ic('chevron')+'</button></div></section></div>'+
    '<section class="panel section">'+panelHead('Geographic overview','Explore camera and sighting positions',
      '<button class="btn" data-nav="Geographic map">'+ic('map')+'Open map</button>')+
      '<div class="body"><p class="muted">'+cams.length+' camera locations · '+(state.sightings||[]).length+' reported sightings</p></div></section>'+
    '<section class="panel section">'+panelHead('Camera roles','Assign a location type in Camera network.')+
    '<div class="level-grid"><div class="level-card">'+tag('Forest entrance','low')+'<p>Tracks tigers and sends a location notification with the recorded gate status.</p></div>'+
    '<div class="level-card">'+tag('Border, checkpost, residential and highway','red')+'<p>Tracks tigers and triggers emergency alerts.</p></div></div></section>';
}
function feedGrid(cams){
  return '<div class="feeds">'+cams.map(c=>'<div class="feed"><div class="frame">'+
    (c.has_frame?'<img class="live-frame" data-cid="'+c.id+'" src="/api/cameras/'+c.id+'/frame?t='+Date.now()+'" alt="Live frame from '+e(c.name)+'">':ic('camera'))+
    tag(c.has_frame?'● LIVE':c.status)+'</div><div class="feed-info"><div class="row"><h3>'+e(c.name)+'</h3></div><p>'+e(c.location)+' · '+e(cameraRole(c))+' · '+e(c.status)+'</p><p>Owner: '+e(c.owner_name||'Operations')+'</p>'+
    (c.has_frame?'<p class="muted">'+e(c.recording_status||'Idle')+'</p>':'')+
    (c.has_frame?'<p class="muted">'+(c.health?.fps!=null?e(c.health.fps)+' fps · ':'')+
      ((c.zone||1)!==1&&c.health?.inference_ms!=null?e(c.health.inference_ms)+' ms inference · ':'')+
      e(c.active_tracks?.length||0)+' active tracks</p>':'')+
    '<button class="link" data-act="camera" data-id="'+c.id+'">Camera details '+ic('chevron')+'</button>'+
    (admin()&&c.source_type==='webcam'?' <button class="link" data-act="convert-browser" data-id="'+c.id+'">Use browser webcam</button>':'')+'</div></div>').join('')+'</div>';
}
function activity(d){
  let cam=(state.cameras||[]).find(c=>c.id===d.camera_id);
  return '<button class="activity" style="width:100%;text-align:left" data-act="evidence" data-id="'+d.id+'"><span class="activity-icon '+levelClass(d.level)+'">'+ic('eye')+'</span><span>'+
    tag(d.level,levelClass(d.level))+'<p>'+e(cam?.name||d.camera_name||'Camera')+' · '+Math.round(d.confidence*100)+'%</p><p>'+fmt(d.at)+'</p></span></button>';
}
function camerasPage(){
  return head('Camera network','Manage connected sources and inspect live frames.',(admin()||state.user.role==='citizen')?btn('Add camera','add-camera'):'')+
    '<section class="panel">'+panelHead('Camera sources','Server sources run continuously. Browser webcams require an open connected tab.')+
    ((state.cameras||[]).length?feedGrid(state.cameras):'<div class="empty-note">No camera sources configured.</div>')+'</section>';
}
async function loadRecordings(older=false){
  let params=new URLSearchParams();
  if(recordingCamera)params.set('camera_id',recordingCamera);
  if(older&&savedRecordings.length)params.set('before',String(savedRecordings.at(-1).started));
  let r=await api('recordings?'+params.toString());
  savedRecordings=older?[...savedRecordings,...r.recordings]:r.recordings;
}
function recordingsPage(){
  return head('Recordings','Play saved video from connected cameras.',btn('Refresh','refresh-recordings','radio','btn'))+
    '<section class="panel"><div class="body">'+select('Camera','recording-camera',[['','All cameras'],...(state.cameras||[]).map(c=>[c.id,c.name])]).replace('value="'+e(recordingCamera)+'"','value="'+e(recordingCamera)+'" selected')+
    '<p class="muted">Videos appear after each recording segment closes, usually within one minute.</p>'+
    (savedRecordings.length?savedRecordings.map(r=>'<div class="list-row"><div><h3>'+e(r.camera_name)+'</h3><p>'+e(r.location)+' · '+fmt(r.started*1000)+' · '+Math.round(r.duration)+' seconds</p></div>'+
      btn('Play video','play-recording','eye','btn',r.id)+'</div>').join(''):'<div class="empty-note">No saved recordings yet.</div>')+
    (savedRecordings.length>=200?'<div class="actions">'+btn('Load older','older-recordings','file','btn')+'</div>':'')+'</div></section>';
}
function detectionsPage(){
  return head('Detection log','Review and manage saved tiger captures.')+
    '<section class="panel">'+panelHead('Captured events','Original evidence and model scores are retained.')+
    ((state.detections||[]).map(d=>'<div class="list-row"><div>'+tag(d.level,levelClass(d.level))+
      '<h3>'+e(d.camera_name||'Camera')+'</h3><p>'+fmt(d.at)+' · '+e(d.status)+'</p>'+
      (d.notes?'<p>'+e(d.notes)+'</p>':'')+'</div><div class="actions">'+
      btn('View','evidence','eye','btn',d.id)+(ops()?btn('Edit','edit-detection','settings','btn',d.id)+
      btn('Delete','delete-detection','x','danger',d.id):'')+'</div></div>').join('')||'<div class="empty-note">No captured detections.</div>')+'</section>';
}
function visibleNotifications(){
  return (state.detections||[]).filter(d=>['Emergency zone','Entrance observation'].includes(d.level)&&!state.notification_meta?.[String(d.id)]?.hidden);
}
function responseGuidance(d){
  if(d.level==='Entrance observation')return 'Review the entrance feed and confirm the gate status before taking action.';
  return ({
    'Village Border Camera':'Notify the responsible forest team and review nearby border cameras.',
    'Forest Checkpost Camera':'Review the checkpost feed and notify the duty officer.',
    'Residential Area Camera':'Notify local authorities and follow the community warning procedure.',
    'Highway Crossing Camera':'Notify the responsible road authority and review the crossing from a safe location.'
  })[d.camera_type]||'Review the live camera and contact the responsible response team.';
}
function unreadCount(){
  let n=visibleNotifications().filter(d=>!(state.read_notifications||[]).includes(d.id)).length;
  return n?'<span class="unread-badge">'+n+'</span>':'';
}
function notificationsPage(){
  let ds=visibleNotifications(),read=state.read_notifications||[];
  return head('Notifications','Camera alerts are saved here for each operator.',
    btn(buzzerOn?'Mute sound':'Arm emergency sound','toggle-buzzer','bell','btn'))+
    '<div class="actions">'+btn('Test sound','test-buzzer','radio','btn')+btn('Mark all read','read-all','check','btn')+'</div>'+
    '<section class="panel section">'+(ds.map(d=>'<div class="list-row"><div>'+tag(d.level,levelClass(d.level))+
      (!read.includes(d.id)?' '+tag('Unread','high'):'')+'<h3>Tiger detected · '+e(d.camera_location||d.camera_name||'Camera')+'</h3><p>'+e(d.camera_type||d.camera_name||'Camera')+' · '+fmt(d.at)+'</p>'+
      (d.level==='Entrance observation'?'<p>Gate status at detection: '+e(d.gate_state||'Unknown')+'</p>':'')+
      '<p>'+e(responseGuidance(d))+'</p>'+
      (state.notification_meta?.[String(d.id)]?.note?'<p>'+e(state.notification_meta[String(d.id)].note)+'</p>':'')+'</div>'+
      '<div class="actions">'+btn('View','evidence','eye','btn',d.id)+btn('Edit note','edit-notification','settings','btn',d.id)+
      btn('Delete','delete-notification','x','danger',d.id)+
      (ops()&&d.level==='Emergency zone'&&!d.acknowledged_at?btn('Acknowledge','ack-emergency','check','primary',d.id):'')+
      (!read.includes(d.id)?btn('Mark read','read-one','check','btn',d.id):'')+'</div></div>').join('')||'<div class="empty-note">No notifications.</div>')+'</section>';
}
function incidentsPage(){
  return head('Incidents','Confirmed cases and response coordination.')+
    '<section class="panel">'+((state.incidents||[]).map(i=>'<div class="list-row"><div>'+tag(i.status,i.status==='Open'?'red':'')+'<h3>'+e(i.title)+'</h3><p>'+fmt(i.opened)+'</p></div>'+
      btn('View case','incident','chevron','btn',i.id)+'</div>').join('')||'<div class="empty-note">No confirmed incidents.</div>')+'</section>';
}
function sightingsPage(){
  return head(page,'Reported observations and their review status.',btn('Report sighting','report','plus','primary'))+
    '<section class="panel">'+((state.sightings||[]).map(s=>
      '<div class="list-row"><div>'+tag(s.status,s.status==='Pending'?'high':'low')+'<h3>'+e(s.description)+'</h3><p>'+e(s.lat)+', '+e(s.lon)+' · '+fmt(s.at)+'</p></div>'+
      '<div class="actions">'+(ops()&&s.status==='Pending'?btn('Review','sighting','eye','btn',s.id):'')+
      ((ops()||s.status==='Pending')?btn('Edit','edit-sighting','settings','btn',s.id)+btn('Delete','archive-sighting','x','danger',s.id):'')+'</div></div>'
    ).join('')||'<div class="empty-note">No sightings reported.</div>')+'</section>';
}
function warningsPage(){
  return head('Public warnings','Approved messages and all-clear notices.')+
    '<section class="panel">'+((state.alerts||[]).map(a=>'<div class="list-row"><div>'+tag(a.level,a.level==='Red alert'?'red':'low')+'<h3>'+e(a.area)+'</h3><p>'+e(a.message)+'</p><p>'+fmt(a.at)+'</p></div></div>').join('')||'<div class="empty-note">No public warnings published.</div>')+'</section>';
}
function tasksPage(){
  return head(page,'Field assignments and progress.')+'<section class="panel">'+
    ((state.tasks||[]).map(t=>'<div class="list-row"><div><h3>Incident #'+t.incident_id+'</h3><p>'+e(t.name||'Assigned responder')+' · '+fmt(t.at)+'</p>'+tag(t.status)+'</div>'+btn('Update','task','check','btn',t.id)+'</div>').join('')||'<div class="empty-note">No assigned tasks.</div>')+'</section>';
}
function personal(){return head('Safety workspace','View your assignments and community updates.')+(state.user.role==='field responder'?tasksPage():warningsPage())}
function settingsPage(){
  return head('Monitoring settings','Configure the local tiger detection model.')+
    '<section class="panel"><div class="body"><div class="notice">The bundled detector runs locally. Reference similarity compares captured crops and does not establish individual identity.</div>'+
    '<div class="reference-panel"><img src="/api/tiger-reference?t='+Date.now()+'" alt="Tiger reference image"><div><b>Tiger reference image</b><p class="muted">Visual similarity is recorded with new captures.</p><form data-form="reference"><input type="file" name="image" accept="image/png,image/jpeg" required>'+submit('Replace reference')+'</form></div></div></div></section>'+
    '<section class="panel section"><div class="body">'+
    '<form data-form="settings">'+field('Local model file path','model_path','text',state.settings?.model_path||'','placeholder="C:\\Models\\tiger.pt"')+
    field('Route association window (minutes)','zone_window_minutes','number',state.settings?.zone_window_minutes||'30','min="1" max="1440" step="1"')+
    field('Minimum detector confidence','confidence','number',state.settings?.confidence||'.55','min=".1" max=".99" step=".01"')+
    field('Consecutive outside detections before alert','confirmation_frames','number',state.settings?.confirmation_frames||'1','min="1" max="5" step="1"')+
    '<p class="muted">Higher values may reduce brief false detections and can delay or miss an alert.</p>'+
    field('Minimum reference similarity (0 disables filtering)','reference_min','number',state.settings?.reference_min||'0','min="0" max="1" step=".01"')+
    '<p class="muted">A higher reference threshold can reject real tigers. Validate it on your own footage before enabling.</p>'+
    (state.reference_error?'<div class="notice warn">Reference comparison unavailable. Check the local CLIP model files.</div>':'')+submit('Save settings')+'</form>'+
    '<div class="actions">'+btn('Validate model','test-model','target','btn')+'</div></div></section>';
}
function usersPage(){
  return head('Users','Manage access to the live workspace.',btn('Create user','add-user'))+
    '<section class="panel table-wrap"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Actions</th></tr></thead><tbody>'+
    (state.users||[]).map(u=>'<tr><td>'+e(u.name)+'</td><td>'+e(u.email)+'</td><td>'+tag(u.role)+'</td><td>'+btn('Reset password','reset-user-password','key','btn',u.id)+(u.id!==state.user.id?btn('Remove user','remove-user','x','danger',u.id):'')+'</td></tr>').join('')+'</tbody></table></section>';
}
function auditPage(){
  return head('Audit log','Recorded system and operator actions.')+'<section class="panel table-wrap"><table><thead><tr><th>Time</th><th>Actor</th><th>Action</th></tr></thead><tbody>'+
    (state.audit||[]).map(a=>'<tr><td>'+fmt(a.at)+'</td><td>'+e(a.actor)+'</td><td>'+e(a.action)+'</td></tr>').join('')+'</tbody></table></section>';
}
function sightingForm(){
  return head('Report a sighting','Share an approximate location from a safe distance.')+
    '<section class="panel"><div class="body"><div class="notice warn">Stay away from wildlife. Never approach or follow an animal to take a photo.</div><form data-form="sighting">'+
    field('Latitude','lat','number','','step="any" min="-85" max="85"')+field('Longitude','lon','number','','step="any" min="-180" max="180"')+
    '<div class="actions">'+btn('Use device GPS','gps','pin','btn')+'</div><div class="field"><label>Observation</label><textarea name="description" required maxlength="1500"></textarea></div>'+submit('Submit sighting')+'</form></div></section>';
}
function merc(lat,lon,z){
  let n=256*2**z,rad=Math.max(-85,Math.min(85,lat))*Math.PI/180;
  return [(lon+180)/360*n,(1-Math.asinh(Math.tan(rad))/Math.PI)/2*n];
}
function mapView(){
  let pts=[...(state.cameras||[]).map(c=>({lat:c.lat,lon:c.lon,label:c.name})),
    ...(state.sightings||[]).filter(s=>s.status==='Verified').map(s=>({lat:s.lat,lon:s.lon,label:'Verified sighting',sighting:true}))];
  let W=900,H=300,z=15,cx=0,cy=0,xy=[];
  if(pts.length){
    for(z=16;z>=2;z--){
      xy=pts.map(p=>merc(p.lat,p.lon,z));
      let xs=xy.map(p=>p[0]),ys=xy.map(p=>p[1]);
      let minx=Math.min(...xs),maxx=Math.max(...xs),miny=Math.min(...ys),maxy=Math.max(...ys);
      cx=(minx+maxx)/2;cy=(miny+maxy)/2;
      if(maxx-minx<W-140&&maxy-miny<H-85)break;
    }
  }
  let left=cx-W/2,top=cy-H/2,s='';
  if(mapTiles&&pts.length){
    for(let tx=Math.floor(left/256);tx<=Math.floor((left+W)/256);tx++)
      for(let ty=Math.floor(top/256);ty<=Math.floor((top+H)/256);ty++){
        if(ty<0||ty>=2**z)continue;
        let wrap=((tx%2**z)+2**z)%2**z;
        s+='<image href="https://tile.openstreetmap.org/'+z+'/'+wrap+'/'+ty+'.png" x="'+(tx*256-left)+'" y="'+(ty*256-top)+'" width="256" height="256"/>';
      }
  }
  xy.forEach(([x,y],i)=>{
    x-=left;y-=top;let p=pts[i],label=e(p.label);
    s+='<g transform="translate('+x+' '+y+')"><circle r="15" fill="white"/><circle r="10" fill="'+(p.sighting?'#467d99':'#376a48')+'"/><circle r="3" fill="white"/>'+
      '<rect x="18" y="-12" width="'+Math.min(180,p.label.length*7+14)+'" height="23" rx="5" fill="white" stroke="#aec1a8"/><text x="25" y="4" font-family="Arial" font-size="12" fill="#294331">'+label+'</text></g>';
  });
  return '<div class="map"><svg viewBox="0 0 900 300" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Geographic camera positions">'+s+
    (!pts.length?'<text x="450" y="145" text-anchor="middle" fill="#526c55" font-family="Arial" font-size="15">Camera coordinates will appear here</text>':'')+'</svg>'+
    '<span class="map-label">'+(mapTiles&&pts.length?'© OpenStreetMap contributors':'Coordinate view · geographic positions')+'</span></div>';
}
function zoneFields(c={}){
  let types=['Forest Entrance Camera','Village Border Camera','Forest Checkpost Camera','Residential Area Camera','Highway Crossing Camera'];
  let selected=c.camera_type||((c.zone||1)===1?'home':'outside');
  return select('Camera location type','camera_type',[['home','Home camera - live view only'],['outside','Outside camera'],...types.map(t=>[t,t])])
    .replace('value="'+selected+'"','value="'+selected+'" selected')+
    select('Entrance gate status (set by operator)','gate_state',[['Unknown','Unknown'],['Open','Open'],['Closed','Closed']])
      .replace('value="'+(c.gate_state||'Unknown')+'"','value="'+(c.gate_state||'Unknown')+'" selected')+
    '<div class="field"><label>Route name</label><input name="corridor" maxlength="100" required value="'+e(c.corridor||'')+'"></div>'+
    '<p class="muted">Forest entrances send location notifications. Border, checkpost, residential and highway cameras trigger emergency alerts.</p>';
}
function cameraTypes(){
  return state.user.role==='citizen'?[['browser','This browser webcam'],['rtsp','RTSP network camera']]:
    [['browser','This browser webcam'],['webcam','Server webcam'],['rtsp','RTSP network camera'],['file','Video file on server']];
}
function cameraForm(){
  modal('Add camera source','<div class="notice">Browser webcam connects to this device after you allow camera access. RTSP and file sources run on the server.</div><form data-form="camera">'+
    field('Camera name','name')+field('Location name','location')+
    select('Source type','source_type',cameraTypes())+
    field('Source (webcam index, RTSP URL or file path)','source','text','0')+
    '<div class="columns">'+field('Latitude','lat','number','','step="any" min="-85" max="85"')+
    field('Longitude','lon','number','','step="any" min="-180" max="180"')+'</div>'+
    '<div class="actions">'+btn('Use device GPS','gps','pin','btn')+'</div>' +
    zoneFields()+'<label class="check"><input type="checkbox" name="member_share_consent">Share live view, camera location and captures with all signed-in members</label>'+(state.user.role==='citizen'?'<label class="check"><input type="checkbox" name="share_consent" required>I agree to share this live feed, location and captures with authorized operators.</label>':'')+submit('Add source')+'</form>');
}
function cameraDetail(id){
  let c=(state.cameras||[]).find(x=>x.id===id);if(!c)return;
  modal(c.name,'<div class="frame" style="border-radius:10px">'+
    (c.has_frame?'<img class="live-frame" data-cid="'+id+'" src="/api/cameras/'+id+'/frame?t='+Date.now()+'" alt="Live camera frame">':ic('camera'))+
    tag(c.status,isLive(c)?'low':'high')+'</div><p class="muted" style="margin:10px 0">'+e(c.location)+' · '+e(c.source_type)+' · '+e(c.lat)+', '+e(c.lon)+'</p>'+
    '<p class="muted">'+e(cameraRole(c))+' · '+e(c.corridor||'No route assigned')+' · Owner: '+e(c.owner_name||'Operations')+'</p>' +
    '<div data-track-cid="'+id+'" style="margin-top:10px">'+liveTrackTags(c)+'</div>'+
    (c.has_frame&&(c.zone||1)!==1&&c.status!=='Live'?'<div class="notice warn" style="margin-top:10px">Preview is live. Tiger detection is unavailable. Configure and validate a tiger model in Settings.</div>':'')+
    '<p class="muted">Member sharing: '+(c.member_shared?'Enabled':'Off')+'</p>'+
    '<div class="actions">'+btn('Track history','tracks','route','btn',id)+
    (c.owner_id===state.user.id?btn(c.member_shared?'Stop member sharing':'Share with all members','toggle-member-sharing','users','btn',id):'')+'</div>'+
    (canManageCamera(c)?'<div class="actions">'+
      (c.source_type==='webcam'?btn('Use this browser camera','convert-browser','camera','primary',id):'')+
      (c.source_type==='browser'&&canStreamCamera(c)&&!browserStreams.has(id)?btn('Connect browser camera','connect-browser','camera','primary',id):'')+
      (c.source_type==='browser'&&canStreamCamera(c)&&browserStreams.has(id)?btn('Choose device','choose-device','camera','btn',id):'')+
      (admin()&&!c.approved?btn('Review and approve','approve-camera','check','primary',id):'')+
      btn('Edit source','edit-camera','settings','btn',id)+btn('Delete camera','archive-camera','x','danger',id)+
      (c.approved&&(canStreamCamera(c)||c.source_type!=='browser'||admin()&&c.enabled)?btn(c.enabled?'Stop monitor':'Start monitor','control',c.enabled?'x':'radio',c.enabled?'btn':'primary',id):'')+'</div>':''),true);
}
function liveTrackTags(c){
  return (c.active_tracks||[]).length?'<div class="row">'+c.active_tracks.map(t=>
    '<button class="'+(t.level==='Emergency zone'?'danger':'soft')+'" data-act="track-detail" data-id="'+c.id+'" data-track="'+e(t.id)+'">Tiger '+e(t.id.slice(0,6))+
      (Number.isFinite(t.confidence)?' · '+Math.round(t.confidence*100)+'%':'')+(t.direction?' · '+e(t.direction):'')+'</button>').join('')+'</div>':
    '<p class="muted">No active tiger tracks.</p>';
}
async function trackList(cid){
  let r=await api('cameras/'+cid+'/tracks');
  modal('Tiger track history',r.tracks.length?r.tracks.map(t=>
    '<div class="list-row"><div><b>Tiger '+e(t.track.slice(0,6))+'</b><p>'+fmt(t.first_seen)+' · '+t.samples+' samples</p></div>'+
    '<button class="btn" data-act="track-detail" data-id="'+cid+'" data-track="'+e(t.track)+'">View path</button></div>').join(''):
    '<p class="muted">No tracked tigers have been recorded for this camera.</p>');
}
async function trackDetail(cid,track){
  let r=await api('cameras/'+cid+'/tracks/'+track),points=r.samples.map(p=>[p.x*1000,p.y*600]);
  let trail=points.map(p=>p.join(',')).join(' ');
  modal('Tiger '+track.slice(0,6)+' · recorded path',
    '<p class="muted">Image-space positions from this camera. The path is an estimate.</p>'+
    '<div style="position:relative;margin:12px 0;aspect-ratio:5/3;background:#233b30;border-radius:10px;overflow:hidden">'+
    (r.image?'<img src="/api/evidence/'+e(r.image)+'" alt="Latest captured frame" style="width:100%;height:100%;object-fit:fill;opacity:.65">':'')+
    '<svg viewBox="0 0 1000 600" preserveAspectRatio="none" style="position:absolute;inset:0;width:100%;height:100%">'+
    '<polyline points="'+trail+'" fill="none" stroke="#d2f28c" stroke-width="5" vector-effect="non-scaling-stroke"/>'+
    (points.length?'<circle cx="'+points.at(-1)[0]+'" cy="'+points.at(-1)[1]+'" r="9" fill="#ff795f"/>':'')+'</svg></div>'+
    '<p><b>'+r.samples.length+' recorded positions</b></p><p class="muted">'+
    (r.samples.length?fmt(r.samples[0].at)+' – '+fmt(r.samples.at(-1).at):'No samples yet')+'</p>',true);
}
function evidenceDetail(id){
  let d=[...(state.detections||[]),...(state.emergency_events||[])].find(x=>x.id===id);if(!d)return;
  let box=[];try{box=JSON.parse(d.box)}catch(_){}
  let cam=(state.cameras||[]).find(c=>c.id===d.camera_id);
  let overlay=box.length===4?'<svg style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none" viewBox="0 0 '+d.frame_w+' '+d.frame_h+'" preserveAspectRatio="none"><rect x="'+box[0]+'" y="'+box[1]+'" width="'+(box[2]-box[0])+'" height="'+(box[3]-box[1])+'" fill="none" stroke="#cce69d" stroke-width="4"/></svg>':'';
  modal('Captured tiger evidence','<div class="row">'+tag(d.level,levelClass(d.level))+tag(d.status)+'</div>'+
    '<div style="position:relative;margin:12px 0"><img class="evidence" src="/api/evidence/'+e(d.image)+'" alt="Saved camera evidence">'+overlay+'</div>'+
    '<p><b>'+e(cam?.name||d.camera_name||'Camera')+'</b> · '+Math.round(d.confidence*100)+'% confidence</p><p class="muted">'+fmt(d.at)+'</p>'+
    (d.corridor?'<p class="muted">Route: '+e(d.corridor)+(d.previous_id?' · Estimated previous observation #'+d.previous_id:'')+'</p>':'')+
    (Number.isFinite(d.reference_similarity)?'<p class="muted">Reference similarity: '+d.reference_similarity.toFixed(3)+' cosine score</p>':'')+
    (cam?'<p class="muted">Camera GPS: '+e(cam.lat)+', '+e(cam.lon)+'</p>':'')+
    '<div class="actions"><a class="btn" style="text-decoration:none" href="/api/detections/'+d.id+'/capture" download>'+ic('file')+'Download capture</a></div>'+
    (ops()&&d.status==='Pending'?'<div class="actions">'+btn('Reject','review','x','btn',id)+'<button class="primary" data-act="confirm" data-id="'+id+'">'+ic('check')+'Confirm observation</button></div>':'')+
    (d.incident_id?'<div class="actions">'+btn('View incident','incident','chevron','btn',d.incident_id)+'</div>':''),true);
}
function incidentDetail(id){
  let i=(state.incidents||[]).find(x=>x.id===id);if(!i)return;
  modal('Incident #'+id,tag(i.status,i.status==='Open'?'red':'low')+'<h3 style="margin:12px 0 4px">'+e(i.title)+'</h3><p class="muted">Opened '+fmt(i.opened)+'</p>'+
    (auth()&&i.status==='Open'?'<div class="actions">'+btn('Assign responder','assign','users','btn',id)+btn('Publish warning','warn','bell','primary',id)+btn('Close case','close-case','check','danger',id)+'</div>':''));
}
function actionForm(kind,id){
  if(kind==='edit-detection'){
    let d=state.detections.find(x=>x.id===id);
    modal('Edit detection record','<p class="muted">The original capture and model score remain unchanged.</p><form data-form="edit-detection" data-id="'+id+'">'+
      '<p>Camera classification: '+e(displayLevel(d.level))+'</p><input type="hidden" name="level" value="'+e(d.level)+'">'+
      '<div class="field"><label>Operator notes</label><textarea name="notes" maxlength="2000">'+e(d.notes||'')+'</textarea></div>'+submit('Save record')+'</form>');return;
  }
  if(kind==='edit-notification'){
    let note=state.notification_meta?.[String(id)]?.note||'';
    modal('Edit notification note','<form data-form="edit-notification" data-id="'+id+'"><div class="field"><label>Personal note</label>'+
      '<textarea name="note" maxlength="1000">'+e(note)+'</textarea></div>'+submit('Save note')+'</form>');return;
  }
  if(kind==='edit-sighting'){
    let s=state.sightings.find(x=>x.id===id);
    modal('Edit sighting','<form data-form="edit-sighting" data-id="'+id+'">'+field('Latitude','lat','number',s.lat,'step="any" min="-85" max="85"')+
      field('Longitude','lon','number',s.lon,'step="any" min="-180" max="180"')+
      '<div class="field"><label>Observation</label><textarea name="description" required maxlength="1500">'+e(s.description)+'</textarea></div>'+submit('Save sighting')+'</form>');return;
  }
  if(kind==='edit-camera'){
    let c=state.cameras.find(x=>x.id===id);
    let types=select('Source type','source_type',cameraTypes()).replace('value="'+c.source_type+'"','value="'+c.source_type+'" selected');
    modal('Edit camera source','<form data-form="edit-camera" data-id="'+id+'">'+field('Camera name','name','text',c.name)+field('Location name','location','text',c.location)+types+
      '<div class="field"><label>New source (leave blank to keep current source)</label><input name="source" autocomplete="off"></div>'+
      '<div class="columns">'+field('Latitude','lat','number',c.lat,'step="any" min="-85" max="85"')+field('Longitude','lon','number',c.lon,'step="any" min="-180" max="180"')+'</div>'+zoneFields(c)+submit('Save source')+'</form>');return;
  }
  if(kind==='edit-boundary'){
    let c=state.cameras.find(x=>x.id===id);
    modal('Edit virtual boundary','<form data-form="boundary" data-id="'+id+'">'+field('Vertical line position (0.05–0.95)','line','number',c.line,'step=".01" min=".05" max=".95"')+submit('Save boundary')+'</form>');return;
  }
  if(kind==='add-user'){
    modal('Create workspace user','<form data-form="user">'+field('Full name','name')+field('Email','email','email')+
      field('Initial password (at least 12 characters)','password','password','','minlength="12"')+
      select('Role','role',['administrator','zoo staff','forest authority','field responder','citizen'].map(x=>[x,x]))+submit('Create user')+'</form>');return;
  }
  if(kind==='assign'){
    modal('Assign responder','<form data-form="assign" data-id="'+id+'">'+select('Responder','uid',(state.responders||[]).map(r=>[r.id,r.name]))+submit('Assign')+'</form>');return;
  }
  if(kind==='warn'){
    modal('Publish public warning','<div class="notice warn">Use a broad area and safety guidance. Do not share exact tiger locations.</div><form data-form="warn" data-id="'+id+'">'+
      field('Broad area (All areas for all citizens)','area','text','All areas')+
      '<fieldset id="warning-radius" hidden disabled><legend>Broad area center</legend><div class="columns">'+
      field('Latitude','lat','number','','step="any" min="-85" max="85"')+field('Longitude','lon','number','','step="any" min="-180" max="180"')+'</div>'+
      field('Radius in km','radius_km','number','5','step=".1" min=".1" max="100"')+'</fieldset>'+
      select('Language','language',['English','Tamil','Telugu'].map(x=>[x,x]))+
      '<div class="field"><label>Message</label><textarea name="message" maxlength="1200" required></textarea></div>'+
      '<label class="check"><input type="checkbox" name="approved" required>I approve this public warning.</label>'+submit('Publish warning')+'</form>');return;
  }
  if(kind==='close-case'){
    modal('Close incident','<form data-form="close" data-id="'+id+'"><p>Closing publishes an all-clear to citizens.</p>'+
      '<label class="check"><input type="checkbox" name="approved" required>I confirm safe return and approve the all-clear.</label>'+submit('Close incident')+'</form>');return;
  }
  if(kind==='task'){
    modal('Update response task','<form data-form="task" data-id="'+id+'">'+select('Status','status',['On the way','On site','Animal seen','Area checked','Capture confirmed'].map(x=>[x,x]))+submit('Update status')+'</form>');return;
  }
  if(kind==='sighting'){
    let s=(state.sightings||[]).find(x=>x.id===id);if(!s)return;
    modal('Review sighting','<p>'+e(s.description)+'</p><p class="muted">'+e(s.lat)+', '+e(s.lon)+' · '+fmt(s.at)+'</p>'+
      '<div class="actions">'+btn('Reject','reject-sighting','x','btn',id)+btn('Verify','verify-sighting','check','primary',id)+'</div>');
  }
}
function updateClock(){let el=document.getElementById('clock');if(el)el.textContent=new Date().toLocaleString([], {weekday:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'})}
function refreshFrames(){
  document.querySelectorAll('[data-track-cid]').forEach(el=>{
    let cam=(state?.cameras||[]).find(c=>c.id===+el.dataset.trackCid);
    if(cam)el.innerHTML=liveTrackTags(cam);
  });
  document.querySelectorAll('.live-frame').forEach(img=>{
    let next=new Image(),url='/api/cameras/'+img.dataset.cid+'/frame?t='+Date.now();
    next.onload=()=>{if(img.isConnected)img.src=url};next.src=url;
  });
}
async function refresh(force=false){
  let s=await api('state'),newSig=JSON.stringify({...s,time:null});
  let hadState=!!state;
  let stateBeforeDetections=(state?.detections||[]).map(d=>d.id);
  let oldDetections=(state?.emergency_events||[]).map(d=>d.id);
  let oldAlerts=(state?.alerts||[]).map(a=>a.id);
  let changed=newSig!==sig;state=s;sig=newSig;syncEmergencyStream();updateEmergencyOverlay();
  if(force||(changed&&!dialog&&!geo.editing&&!document.activeElement?.closest('form')))render();
  else refreshFrames();
  if(hadState&&s.emergency_events?.some(d=>!oldDetections.includes(d.id))){
    toast('Outside camera: tiger detected');checkSiren();
    if('Notification' in window&&Notification.permission==='granted'){try{new Notification('WildlifeSafe emergency',{body:'Tiger detected outside the home camera. Review the live camera.'})}catch(_){}}
  }
  if(hadState){
    let previous=new Set((stateBeforeDetections||[]));
    let entrance=(s.detections||[]).find(d=>d.level==='Entrance observation'&&!previous.has(d.id));
    if(entrance)toast('Tiger observed at '+(entrance.camera_location||entrance.camera_name)+' · Gate: '+(entrance.gate_state||'Unknown'));
  }
  checkSiren();
  if(hadState&&s.user.role==='citizen'&&s.alerts?.some(a=>!oldAlerts.includes(a.id))){
    toast('New community safety message');
    if('Notification' in window&&Notification.permission==='granted'){try{new Notification('WildlifeSafe',{body:'A new community safety message is available.'})}catch(_){}}
  }
}
function authPage(setup){
  state=null;updateEmergencyOverlay();if(emergencyStream){emergencyStream.close();emergencyStream=null}buzzerOn=false;
  document.getElementById('app').innerHTML='<div class="auth"><section class="auth-art">'+logo+
    '<div class="auth-copy"><div class="eyebrow">Wildlife intelligence</div><h1>Live tiger monitoring.</h1><p>Monitor camera sources, review captured evidence and coordinate field response.</p><img src="/static/tiger-mark.svg" alt=""></div>'+
    '<footer class="muted">WildlifeSafe Live</footer></section><section class="auth-form"><div class="auth-inner"><div class="eyebrow" style="color:#58775a">'+(setup?'First-time setup':'Secure access')+'</div>'+
    '<h1>'+(setup?'Create administrator':'Sign in')+'</h1><p class="muted">'+(setup?'Create the first local administrator account.':'Access your live operations workspace.')+'</p>'+
    '<form data-form="'+(setup?'setup':'login')+'">'+(setup?field('Full name','name'):'')+field('Email','email','email')+
    field(setup?'Password (12 characters minimum)':'Password','password','password','',setup?'minlength="12"':'')+submit(setup?'Create account':'Sign in')+'</form>'+
    (!setup?'<p class="muted">Use the same WildlifeSafe server address as your administrator. Accounts on another computer or server do not carry over.</p>':'')+
    (!setup&&registrationAvailable?'<div class="actions">'+btn('Citizen registration','register','plus','btn')+'</div>':'')+'</div></section></div>';
}
function registrationPage(){
  document.getElementById('app').innerHTML='<div class="auth"><section class="auth-art">'+logo+
    '<div class="auth-copy"><h1>Community safety.</h1><p>Receive location-based wildlife warnings.</p><img src="/static/tiger-mark.svg" alt=""></div><footer>WildlifeSafe Live</footer></section>'+
    '<section class="auth-form"><div class="auth-inner"><h1>'+(verifyToken?'Verify account':'Citizen registration')+'</h1>'+
    (verifyToken?'<form data-form="verify">'+submit('Verify email')+'</form>':
      '<form data-form="register">'+field('Full name','name')+field('Email','email','email')+
      field('Password (12 characters minimum)','password','password','','minlength="12"')+
      field('Home latitude','lat','number','','step="any" min="-85" max="85"')+field('Home longitude','lon','number','','step="any" min="-180" max="180"')+
      '<label class="check"><input type="checkbox" name="consent" required>I consent to storing my approximate home location for safety warnings.</label>'+
      (!emailVerification?'<p class="muted">Local account registration. Email ownership is not verified.</p>':'')+
      submit(emailVerification?'Send verification email':'Create citizen account')+'</form>')+
    '<div class="actions">'+btn('Back to sign in','back-login','chevron','btn')+'</div></div></section></div>';
}
async function boot(){
  verifyToken=new URLSearchParams(location.search).get('verify')||'';
  if(verifyToken){registrationPage();return}
  try{await refresh(true);resumeBrowsers()}catch(err){
    if(err.status===401){let b=await api('bootstrap');registrationAvailable=b.registration_available;emailVerification=b.email_verification;authPage(b.setup_required)}
    else toast('Unable to connect to the server',true);
  }
}
function savedBrowsers(){
  try{return JSON.parse(sessionStorage.getItem('ws_browser_sources')||'{}')}catch(_){return {}}
}
function saveBrowser(id,device){
  let saved=savedBrowsers();saved[id]=device||'';sessionStorage.setItem('ws_browser_sources',JSON.stringify(saved));
}
function stopBrowser(id,forget=false){
  let m=browserStreams.get(id);
  if(m){m.stopped=true;clearTimeout(m.timer);m.stream.getTracks().forEach(t=>t.stop());m.video.srcObject=null;browserStreams.delete(id)}
  if(forget){let saved=savedBrowsers();delete saved[id];sessionStorage.setItem('ws_browser_sources',JSON.stringify(saved))}
}
async function connectBrowser(id,convert=false,device=''){
  if(!navigator.mediaDevices?.getUserMedia)throw Error('Webcam access requires localhost or HTTPS in a supported browser.');
  stopBrowser(id);
  let stream;
  try{
    stream=await navigator.mediaDevices.getUserMedia({audio:false,video:device?{deviceId:{exact:device}}:{width:{ideal:1280},height:{ideal:720}}});
  }catch(err){throw Error('Camera access failed. Allow camera permission and check that the webcam is connected and not in use.')}
  try{
    let c=state.cameras.find(x=>x.id===id);
    if(convert)await api('cameras/'+id+'/use-browser',{});
    else if(!c?.enabled)await api('cameras/'+id+'/control',{enabled:true});
    let video=document.createElement('video');video.muted=true;video.playsInline=true;video.srcObject=stream;await video.play();
    let canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
    let clients={};try{clients=JSON.parse(sessionStorage.getItem('ws_camera_clients')||'{}')}catch(_){}
    let client=clients[id]||Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
    clients[id]=client;sessionStorage.setItem('ws_camera_clients',JSON.stringify(clients));
    let m={stream,video,client,stopped:false,timer:null};
    browserStreams.set(id,m);
    let actual=stream.getVideoTracks()[0]?.getSettings().deviceId||device;
    saveBrowser(id,actual);
    stream.getVideoTracks()[0].addEventListener('ended',()=>{stopBrowser(id,true);toast('Webcam disconnected',true)});
    async function tick(){
      if(m.stopped)return;
      try{
        if(video.readyState>=2&&video.videoWidth){
          let scale=Math.min(1,1280/video.videoWidth,720/video.videoHeight);
          canvas.width=Math.round(video.videoWidth*scale);canvas.height=Math.round(video.videoHeight*scale);
          ctx.drawImage(video,0,0,canvas.width,canvas.height);
          let r=await api('cameras/'+id+'/browser-frame',{client,frame:canvas.toDataURL('image/jpeg',.78)});
          if(!m.first){
            m.first=true;
            if(r.view_only)toast('Home camera connected for live viewing');
            else if(!r.detection_active)toast('Camera preview is live. Configure a tiger model for detection.',true);
          }
        }
      }catch(err){
        if(err.status===401||err.status===409){stopBrowser(id,true);toast(err.message,true);return}
      }
      if(!m.stopped)m.timer=setTimeout(tick,300);
    }
    close();await refresh(true);toast('Browser camera connected');tick();
  }catch(err){stream.getTracks().forEach(t=>t.stop());throw err}
}
async function chooseDevice(id){
  if(!navigator.mediaDevices?.enumerateDevices)throw Error('Camera selection is unavailable');
  let devices=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput');
  if(!devices.length)throw Error('No webcams found');
  modal('Choose webcam','<form data-form="choose-device" data-id="'+id+'">'+
    select('Video device','device',devices.map((d,i)=>[d.deviceId,d.label||'Camera '+(i+1)]))+submit('Connect device')+'</form>');
}
function resumeBrowsers(){
  if(!network())return;
  for(let [key,device] of Object.entries(savedBrowsers())){
    let id=+key,c=(state.cameras||[]).find(x=>x.id===id);
    if(c?.source_type==='browser'&&c.enabled&&canStreamCamera(c)&&!browserStreams.has(id)){
      connectBrowser(id,false,device).catch(err=>{stopBrowser(id,true);toast(err.message,true)});
    }
  }
}
window.addEventListener('pagehide',()=>{for(let id of [...browserStreams.keys()])stopBrowser(id)});
window.addEventListener('pageshow',ev=>{if(ev.persisted)resumeBrowsers()});
document.addEventListener('click',async ev=>{
  let el=ev.target.closest('button');if(!el){if(ev.target.classList.contains('back'))close();return}
  try{
    if(el.dataset.nav){if(el.dataset.nav!=='Geographic map'){geo.editing=false;geo.draft=null}page=el.dataset.nav;close();if(page==='Recordings'){recordingCamera='';await loadRecordings()}render();window.scrollTo(0,0);return}
    let a=el.dataset.act,id=+el.dataset.id;if(!a)return;
    if(a==='refresh-recordings'||a==='older-recordings'){
      await loadRecordings(a==='older-recordings');render();return;
    }
    if(a==='play-recording'){
      let r=savedRecordings.find(x=>x.id===el.dataset.id);if(!r)return;
      modal('Recorded video','<p>'+e(r.camera_name)+' · '+fmt(r.started*1000)+'</p>'+
        '<video controls autoplay playsinline preload="metadata" style="width:100%;max-height:65vh;background:#111" src="/api/recordings/'+e(r.id)+'"></video>',true);return;
    }
    if(a==='close'){close();return}
    if(a==='menu'){document.getElementById('side').classList.toggle('open');return}
    if(a==='profile'){
      modal('Account','<p><b>'+e(state.user.name)+'</b></p><p class="muted">'+e(state.user.email)+' · '+e(state.user.role)+'</p>'+
        '<div class="actions">'+btn('Set home area','home-area','pin','btn')+btn('Enable notifications','notifications','bell','btn')+btn('Sign out','logout','logout','btn')+'</div>');return;
    }
    if(a==='remove-user'){
      let u=(state.users||[]).find(x=>x.id===id);if(!u)return;
      modal('Remove user','<p>Remove '+e(u.email)+'? Their sessions will end and their cameras will be archived. Historical records will remain.</p>'+
        '<div class="actions">'+btn('Cancel','close','x','btn')+btn('Confirm removal','confirm-remove-user','x','danger',id)+'</div>');return;
    }
    if(a==='confirm-remove-user'){
      await api('users/'+id+'/remove',{confirmed:true});close();await refresh(true);toast('User removed');return;
    }
    if(a==='toggle-member-sharing'){
      let c=(state.cameras||[]).find(x=>x.id===id);if(!c)return;
      if(c.member_shared){await api('cameras/'+id+'/member-sharing',{enabled:false});close();await refresh(true);toast('Member sharing stopped');return}
      modal('Share camera with members','<p>All signed-in members will be able to view this camera, its location and captures.</p>'+
        '<div class="actions">'+btn('Cancel','close','x','btn')+btn('Confirm sharing','confirm-member-sharing','check','primary',id)+'</div>');return;
    }
    if(a==='confirm-member-sharing'){
      await api('cameras/'+id+'/member-sharing',{enabled:true});close();await refresh(true);toast('Camera shared with members');return;
    }
    if(a==='reset-user-password'){
      let u=(state.users||[]).find(x=>x.id===id);if(!u)return;
      modal('Reset password','<p>Set a new password for '+e(u.email)+'. Other sessions for this account will be signed out.</p>'+
        '<form data-form="reset-user-password" data-id="'+id+'">'+
        field('New password (12 characters minimum)','password','password','','minlength="12" maxlength="256" autocomplete="new-password"')+
        field('Confirm new password','confirm_password','password','','minlength="12" maxlength="256" autocomplete="new-password"')+
        submit('Reset password')+'</form>');return;
    }
    if(a==='register'){registrationPage();return}
    if(a==='back-login'){verifyToken='';history.replaceState({},'',location.pathname);await boot();return}
    if(a==='home-area'){
      modal('Home area','<form data-form="home-area">'+field('Latitude','lat','number',state.user.lat??'','step="any" min="-85" max="85"')+
      field('Longitude','lon','number',state.user.lon??'','step="any" min="-180" max="180"')+
      '<label class="check"><input type="checkbox" name="consent" required>I consent to storing this location for safety warnings.</label>'+submit('Save home area')+'</form>');return;
    }
    if(a==='logout'){for(let cid of [...browserStreams.keys()])stopBrowser(cid,true);await api('logout',{});close();sig='';page='Overview';await boot();return}
    if(a==='notifications'){
      if(!('Notification' in window))throw Error('Browser notifications are unavailable');
      let p=await Notification.requestPermission();toast('Notifications: '+p);return;
    }
    if(a==='go-settings'){page='Settings';render();return}
    if(a==='tiles'){
      if(mapTiles){mapTiles=false;render();return}
      if(!((state.cameras||[]).length)){toast('Add a camera to display map tiles');return}
      modal('Enable geographic map tiles','<p>Map tiles are requested from OpenStreetMap. The requests reveal the approximate viewed area to its tile service.</p><div class="actions">'+btn('Enable tiles','enable-tiles','map','primary')+'</div>');return;
    }
    if(a==='enable-tiles'){mapTiles=true;close();render();return}
    if(a==='toggle-buzzer'){
      if(buzzerOn){buzzerOn=false;render();toast('Buzzer muted');return}
      await unlockBuzzer();buzzerOn=true;lastSiren=0;checkSiren();render();toast('Emergency sound armed for this tab');return;
    }
    if(a==='test-buzzer'){await unlockBuzzer();playBuzzer();return}
    if(a==='delete-detection'||a==='delete-notification'){
      let kind=a==='delete-detection'?'detection':'notification';
      modal('Delete '+kind,'<p>'+(kind==='detection'?'Remove this record from the active log. Evidence is retained for audit.':'Remove this notification from your own list. The detection remains in the log.')+'</p>'+
        '<div class="actions">'+btn('Cancel','close','x','btn')+btn('Confirm deletion','confirm-delete-'+kind,'x','danger',id)+'</div>');return;
    }
    if(a==='confirm-delete-detection'||a==='confirm-delete-notification'){
      await api((a==='confirm-delete-detection'?'detections/':'notifications/')+id+'/archive',{});
      close();await refresh(true);toast('Record removed');return;
    }
    if(a==='ack-emergency'){
      await api('emergencies/'+id+'/acknowledge',{});await refresh(true);toast('Emergency acknowledged');return;
    }
    if(a==='read-all'||a==='read-one'){
      await api('notifications/read',a==='read-all'?{all:true}:{detection_id:id});
      await refresh(true);toast('Notifications updated');return;
    }
    if(a==='gps'){
      if(!navigator.geolocation)throw Error('Device location is unavailable');
      let form=el.closest('form');
      navigator.geolocation.getCurrentPosition(p=>{
        form.elements.lat.value=p.coords.latitude;form.elements.lon.value=p.coords.longitude;
        toast('Device coordinates filled in');
      },()=>toast('Location access was denied or unavailable',true),{enableHighAccuracy:true,timeout:15000});return;
    }
    if(a==='archive-camera'||a==='archive-sighting'){
      let camera=a==='archive-camera';
      modal(camera?'Delete camera':'Delete sighting','<p>This removes the record from the active workspace. Historical evidence and audit entries are retained.</p>'+
        '<div class="actions">'+btn('Cancel','close','x','btn')+btn('Confirm deletion',camera?'confirm-archive-camera':'confirm-archive-sighting','x','danger',id)+'</div>');return;
    }
    if(a==='confirm-archive-camera'||a==='confirm-archive-sighting'){
      if(a==='confirm-archive-camera'&&browserStreams.has(id))stopBrowser(id,true);
      await api((a==='confirm-archive-camera'?'cameras/':'sightings/')+id+'/archive',{});
      close();await refresh(true);toast('Record removed');return;
    }
    if(a==='approve-camera'){
      let r=await api('cameras/'+id+'/source-review');
      modal('Review network camera','<p>Verify the stream address and that this server should connect to it.</p><p><b>'+e(r.name)+'</b></p><p class="muted">'+e(r.source)+'</p>'+
        '<div class="actions">'+btn('Cancel','close','x','btn')+btn('Approve connection','confirm-approve-camera','check','primary',id)+'</div>');return;
    }
    if(a==='confirm-approve-camera'){
      await api('cameras/'+id+'/approve',{});close();await refresh(true);toast('Camera approved');return;
    }
    if(a==='add-camera'){cameraForm();return}
    if(a==='camera'){cameraDetail(id);return}
    if(a==='tracks'){await trackList(id);return}
    if(a==='track-detail'){await trackDetail(id,el.dataset.track);return}
    if(a==='connect-browser'){await connectBrowser(id);return}
    if(a==='convert-browser'){await connectBrowser(id,true);return}
    if(a==='choose-device'){await chooseDevice(id);return}
    if(a==='evidence'){evidenceDetail(id);return}
    if(a==='incident'){incidentDetail(id);return}
    if(a==='report'){page='Report sighting';render();return}
    if(a==='test-model'){await api('model-test',{});toast('Tiger model validated');await refresh(true);return}
    if(a==='control'){
      let c=state.cameras.find(x=>x.id===id);
      if(c.enabled&&c.source_type==='browser')stopBrowser(id,true);
      await api('cameras/'+id+'/control',{enabled:!c.enabled});close();await refresh(true);
      if(!c.enabled&&c.source_type==='browser')await connectBrowser(id);
      else toast('Camera control updated');return;
    }
    if(a==='review'||a==='confirm'){
      await api('detections/'+id+'/review',{decision:a==='confirm'?'Confirmed':'Rejected'});close();await refresh(true);toast('Review saved');return;
    }
    if(a==='verify-sighting'||a==='reject-sighting'){
      await api('sightings/'+id+'/review',{decision:a==='verify-sighting'?'Verified':'Rejected'});close();await refresh(true);toast('Sighting reviewed');return;
    }
    actionForm(a,id);
  }catch(err){toast(err.message,true)}
});
document.addEventListener('submit',async ev=>{
  let f=ev.target.closest('form[data-form]');if(!f)return;ev.preventDefault();
  let b=Object.fromEntries(new FormData(f)),kind=f.dataset.form,id=+f.dataset.id;
  if(kind==='camera'||kind==='edit-camera'){
    b.zone=b.camera_type==='home'?1:2;
    if(b.camera_type==='home'||b.camera_type==='outside')b.camera_type='';
  }
  let button=f.querySelector('[type=submit]');if(button)button.disabled=true;
  try{
    if(kind==='setup'||kind==='login'){await api(kind,b);page='Overview';sig='';await refresh(true);resumeBrowsers();return}
    if(kind==='register'){let r=await api('register',{...b,consent:!!b.consent});toast(r.verification_required?'Check your email for the verification link':'Account created. Sign in to continue.');authPage(false);return}
    if(kind==='verify'){await api('verify',{token:verifyToken});verifyToken='';history.replaceState({},'',location.pathname);await boot();toast('Email verified. Sign in to continue.');return}
    if(kind==='reference'){
      let file=f.elements.image.files[0];
      if(!file||file.size>6000000)throw Error('Choose a PNG or JPEG under 6 MB');
      let image=await new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(file)});
      await api('tiger-reference',{image});toast('Reference image updated');render();return;
    }
    if(kind==='edit-detection')await api('detections/'+id+'/edit',b);
    else if(kind==='edit-notification')await api('notifications/'+id+'/edit',b);
    else if(kind==='edit-sighting')await api('sightings/'+id+'/edit',b);
    else if(kind==='settings')await api('settings',b);
    else if(kind==='home-area')await api('home-area',{...b,consent:!!b.consent});
    else if(kind==='camera'){
      let r=await api('cameras',{...b,share_consent:!!b.share_consent,member_share_consent:!!b.member_share_consent});close();await refresh(true);
      if(b.source_type==='browser'){
        if(browserStreams.size)await chooseDevice(r.id);
        else await connectBrowser(r.id);
      }
      else toast(r.approved?'Camera added and monitor started':'Camera submitted for administrator approval');
      return;
    }
    else if(kind==='edit-camera')await api('cameras/'+id+'/edit',b);
    else if(kind==='choose-device'){stopBrowser(id);await connectBrowser(id,false,b.device);return}
    else if(kind==='boundary')await api('cameras/'+id+'/boundary',b);
    else if(kind==='user')await api('users',b);
    else if(kind==='reset-user-password')await api('users/'+id+'/reset-password',b);
    else if(kind==='sighting'){await api('sightings',b);page=ops()?'Sightings':'My sightings'}
    else if(kind==='assign')await api('incidents/'+id+'/assign',{uid:+b.uid});
    else if(kind==='warn')await api('incidents/'+id+'/warning',{...b,approved:!!b.approved});
    else if(kind==='close')await api('incidents/'+id+'/close',{approved:!!b.approved});
    else if(kind==='task')await api('tasks/'+id,b);
    else return;
    close();await refresh(true);toast('Saved successfully');
  }catch(err){toast(err.message,true)}finally{if(button)button.disabled=false}
});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape')close()});
document.addEventListener('change',async ev=>{
  if(ev.target.id==='f-recording-camera'){
    recordingCamera=ev.target.value;
    try{await loadRecordings();render()}catch(err){toast(err.message,true)}
  }
});
document.addEventListener('input',ev=>{
  if(ev.target.name==='area'){
    let box=document.getElementById('warning-radius');
    if(box){box.hidden=ev.target.value.trim()==='All areas';box.disabled=box.hidden}
  }
});
boot();
setInterval(updateClock,1000);
setInterval(async()=>{if(state){try{await refresh()}catch(err){if(err.status===401){close();await boot()}}}},2000);
