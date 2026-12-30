/* Interactive Web Mercator map. Tiles are loaded only after operator consent. */
const geo={center:null,zoom:13,selected:null,editing:false,tiles:localStorage.getItem('ws_map_tiles')==='yes',drag:null};
function geoPoints(){
  return [...(state.cameras||[]).filter(c=>c.lat!=null&&c.lon!=null).map(c=>({key:'camera:'+c.id,kind:'camera',id:c.id,lat:+c.lat,lon:+c.lon,label:c.name,
      detail:((c.zone||1)===1?'Home camera':'Outside camera')+' - '+c.location,zone:c.zone||1,level:(state.detections||[]).find(d=>d.camera_id===c.id)?.level})),
    ...(state.sightings||[]).filter(s=>['Verified','Escalated to Incident'].includes(s.status)&&s.lat!=null&&s.lon!=null)
      .map(s=>({key:'sighting:'+s.id,kind:'sighting',id:s.id,lat:+s.lat,lon:+s.lon,label:'Sighting '+s.id,detail:s.status+' · '+(s.location||'')})),
    ...(state.incidents||[]).filter(i=>i.lat!=null&&i.lon!=null).map(i=>({key:'incident:'+i.id,kind:i.status==='Closed'||i.status==='Resolved'?'resolved':'incident',
      id:i.id,lat:+i.lat,lon:+i.lon,label:'Incident '+i.id,detail:i.title+' · '+i.status})),
].filter(p=>Number.isFinite(p.lat)&&Number.isFinite(p.lon));
}
function geoProject(lat,lon,z){
  let n=256*Math.pow(2,z),r=Math.max(-85,Math.min(85,lat))*Math.PI/180;
  return [(lon+180)/360*n,(1-Math.asinh(Math.tan(r))/Math.PI)/2*n];
}
function geoUnproject(x,y,z){
  let n=256*Math.pow(2,z);
  return {lon:((x/n*360)%360+360)%360-180,lat:Math.max(-85,Math.min(85,Math.atan(Math.sinh(Math.PI*(1-2*Math.max(0,Math.min(n,y))/n)))*180/Math.PI))};
}
function geoFit(){
  let pts=geoPoints();
  if(!pts.length){geo.center={lat:20,lon:0};geo.zoom=2;return}
  for(let z=16;z>=2;z--){
    let xy=pts.map(p=>geoProject(p.lat,p.lon,z)),xs=xy.map(p=>p[0]),ys=xy.map(p=>p[1]);
    let x1=Math.min(...xs),x2=Math.max(...xs),y1=Math.min(...ys),y2=Math.max(...ys);
    let el=document.getElementById('geo-viewport'),w=el?.clientWidth||700,h=el?.clientHeight||430;
    if(x2-x1<w-100&&y2-y1<h-100||z===2){
      geo.center=geoUnproject((x1+x2)/2,(y1+y2)/2,z);geo.zoom=pts.length===1?15:z;return;
    }
  }
}
function geoPage(){
  return head('Geographic map','Explore camera locations and reported sightings.')+
    '<section class="panel geo-panel">'+
    '<div class="geo-toolbar"><div><b>Location monitor</b><p class="muted">Green lines show estimated camera-to-camera transitions from the last 24 hours.</p></div>'+
    '<div class="actions"><button class="btn" data-geo="tiles">'+(geo.tiles?'Disable map tiles':'Enable real map tiles')+'</button>'+
    '<button class="btn" data-geo="fit">Fit markers</button><button class="btn" data-geo="locate">My location</button></div></div>'+
    '<div class="geo-layout"><div id="geo-viewport" class="geo-viewport" tabindex="0" aria-label="Interactive geographic map. Use arrow keys to pan and plus or minus to zoom.">'+
    '<div id="geo-layer" class="geo-layer"></div><div class="geo-zoom"><button data-geo="in" aria-label="Zoom in">+</button><button data-geo="out" aria-label="Zoom out">-</button></div>'+
    '<div class="geo-credit">'+(geo.tiles?'<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a>':'Map tiles disabled')+'</div></div>'+
    '<aside id="geo-side" class="geo-side"></aside></div></section>';
}
function geoPanel(){
  let side=document.getElementById('geo-side');if(!side)return;
  let pts=geoPoints(),p=pts.find(x=>x.key===geo.selected);
  let sight=p?.kind==='sighting'?(state.sightings||[]).find(s=>s.id===p.id):null;
  let editable=p&&(sight&&opManage()&&!sight.detection_id&&sight.status!=='Escalated to Incident'||p.kind==='camera'&&canManageCamera((state.cameras||[]).find(c=>c.id===p.id)));
  side.innerHTML=(p?'<div class="geo-selection"><small>Selected location</small><h3>'+e(p.label)+'</h3><p>'+e(p.detail||p.kind)+'</p>'+
    (geo.editing?'<div class="field"><label>Latitude</label><input id="geo-lat" type="number" step="any" min="-85" max="85" value="'+(geo.draft?.lat??p.lat)+'"></div>'+
      '<div class="field"><label>Longitude</label><input id="geo-lon" type="number" step="any" min="-180" max="180" value="'+(geo.draft?.lon??p.lon)+'"></div>'+
      '<p>Click the map or enter coordinates, then save.</p><div class="actions"><button class="primary" data-geo="save">Save location</button><button class="btn" data-geo="cancel">Cancel</button></div>':
      '<p>'+p.lat.toFixed(6)+', '+p.lon.toFixed(6)+'</p>'+(p.level?tag(p.level,levelClass(p.level)):'')+
      (editable?'<div class="actions"><button class="btn" data-geo="edit">Edit location</button></div>':'')+
      (p.kind==='incident'||p.kind==='resolved'?opBtn('View case','incident',p.id):p.kind==='sighting'?opBtn('View sighting','sighting',p.id):''))+'</div>':'<p class="muted">Select a marker to inspect its location.</p>')+
    '<h3 class="geo-list-title">Locations</h3><div class="geo-list">'+pts.map(p=>
      '<button class="geo-list-item '+(p.key===geo.selected?'selected':'')+'" data-geo-key="'+e(p.key)+'"><b>'+e(p.label)+'</b><small>'+e(p.kind)+' · '+e(p.detail||'')+'</small></button>').join('')+
    (!pts.length?'<p class="muted">No locations yet. Add a camera or sighting first.</p>':'')+'</div>';
}
function geoDraw(){
  let el=document.getElementById('geo-viewport'),layer=document.getElementById('geo-layer');
  if(!el||!layer)return;
  if(!geo.center)geoFit();
  let w=el.clientWidth,h=el.clientHeight,z=geo.zoom,n=256*Math.pow(2,z);
  let [cx,cy]=geoProject(geo.center.lat,geo.center.lon,z),left=cx-w/2,top=cy-h/2,html='';
  let tileLayer=layer.querySelector('.geo-tiles'),markerLayer=layer.querySelector('.geo-markers'),routes=layer.querySelector('.geo-routes');
  if(!tileLayer){
    tileLayer=document.createElement('div');tileLayer.className='geo-tiles';
    markerLayer=document.createElement('div');markerLayer.className='geo-markers';
    routes=document.createElementNS('http://www.w3.org/2000/svg','svg');routes.setAttribute('class','geo-routes');
    layer.replaceChildren(tileLayer,routes,markerLayer);
  }
  let existing=new Map([...tileLayer.children].map(img=>[img.dataset.key,img])),needed=new Set();
  if(geo.tiles){
    for(let x=Math.floor(left/256);x<=Math.floor((left+w)/256);x++){
      for(let y=Math.floor(top/256);y<=Math.floor((top+h)/256);y++){
        if(y<0||y>=Math.pow(2,z))continue;
        let wrap=((x%Math.pow(2,z))+Math.pow(2,z))%Math.pow(2,z);
        let key=z+'/'+x+'/'+y,img=existing.get(key);
        needed.add(key);
        if(!img){
          img=document.createElement('img');img.className='geo-tile';img.alt='';img.draggable=false;img.dataset.key=key;
          img.src='https://tile.openstreetmap.org/'+z+'/'+wrap+'/'+y+'.png';tileLayer.appendChild(img);
        }
        img.style.left=(x*256-left)+'px';img.style.top=(y*256-top)+'px';
      }
    }
  }
  for(let [key,img] of existing)if(!needed.has(key))img.remove();
  routes.setAttribute('viewBox','0 0 '+w+' '+h);
  let lines='<defs><marker id="geo-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0 0 L7 3.5 L0 7 Z" fill="#168a46"/></marker></defs>';
  for(let r of state.zone_links||[]){
    if([r.from_lat,r.from_lon,r.to_lat,r.to_lon].some(v=>v==null))continue;
    let [ax,ay]=geoProject(r.from_lat,r.from_lon,z),[bx,by]=geoProject(r.to_lat,r.to_lon,z);
    ax-=Math.round((ax-cx)/n)*n;bx-=Math.round((bx-ax)/n)*n;
    lines+='<line x1="'+(ax-left)+'" y1="'+(ay-top)+'" x2="'+(bx-left)+'" y2="'+(by-top)+'" stroke="#168a46" stroke-width="4" stroke-linecap="round" stroke-dasharray="9 5" marker-end="url(#geo-arrow)"/>';
  }
  routes.innerHTML=lines;
  for(let p of geoPoints()){
    let lat=p.lat,lon=p.lon;
    if(geo.editing&&p.key===geo.selected&&geo.draft){lat=geo.draft.lat;lon=geo.draft.lon}
    let [x,y]=geoProject(lat,lon,z);let dx=x-cx;dx-=Math.round(dx/n)*n;
    let px=w/2+dx,py=y-top;
    if(px< -25||px>w+25||py< -25||py>h+25)continue;
    html+='<button class="geo-marker '+p.kind+' '+(p.key===geo.selected?'selected':'')+'" data-geo-key="'+e(p.key)+'" title="'+e(p.label)+'" aria-label="'+e(p.label)+'" style="left:'+px+'px;top:'+py+'px">'+
      (p.kind==='camera'?(p.zone===1?'H':'C'):p.kind==='sighting'?'S':p.kind==='incident'?'!':p.kind==='resolved'?'R':'T')+'</button>';
  }
  markerLayer.innerHTML=html;
}
function geoMount(){
  let el=document.getElementById('geo-viewport');if(!el)return;
  geoDraw();geoPanel();
  let start=null;
  el.addEventListener('pointerdown',ev=>{
    if(ev.target.closest('button,a'))return;
    start={x:ev.clientX,y:ev.clientY,center:geoProject(geo.center.lat,geo.center.lon,geo.zoom),moved:false};
    el.setPointerCapture(ev.pointerId);
  });
  el.addEventListener('pointermove',ev=>{
    if(!start)return;
    let dx=ev.clientX-start.x,dy=ev.clientY-start.y;
    if(Math.hypot(dx,dy)>4)start.moved=true;
    if(start.moved&&!geo.editing){geo.center=geoUnproject(start.center[0]-dx,start.center[1]-dy,geo.zoom);geoDraw()}
  });
  el.addEventListener('pointerup',ev=>{
    if(!start)return;
    if(!start.moved&&geo.editing){
      let rect=el.getBoundingClientRect(),[cx,cy]=geoProject(geo.center.lat,geo.center.lon,geo.zoom);
      geo.draft=geoUnproject(cx+ev.clientX-rect.left-rect.width/2,cy+ev.clientY-rect.top-rect.height/2,geo.zoom);
      document.getElementById('geo-lat').value=geo.draft.lat.toFixed(6);
      document.getElementById('geo-lon').value=geo.draft.lon.toFixed(6);geoDraw();
    }
    start=null;
  });
  el.addEventListener('pointercancel',()=>{start=null});
  el.addEventListener('wheel',ev=>{ev.preventDefault();geo.zoom=Math.max(2,Math.min(19,geo.zoom+(ev.deltaY<0?1:-1)));geoDraw()},{passive:false});
  el.addEventListener('keydown',ev=>{
    let dirs={ArrowLeft:[-80,0],ArrowRight:[80,0],ArrowUp:[0,-80],ArrowDown:[0,80]};
    if(dirs[ev.key]){ev.preventDefault();let [x,y]=geoProject(geo.center.lat,geo.center.lon,geo.zoom),d=dirs[ev.key];geo.center=geoUnproject(x+d[0],y+d[1],geo.zoom);geoDraw()}
    if(ev.key==='+'||ev.key==='-'){ev.preventDefault();geo.zoom=Math.max(2,Math.min(19,geo.zoom+(ev.key==='+'?1:-1)));geoDraw()}
  });
  let lat=document.getElementById('geo-lat'),lon=document.getElementById('geo-lon');
  if(lat&&lon)for(let input of [lat,lon])input.addEventListener('change',()=>{
    let a=Number(lat.value),b=Number(lon.value);
    if(lat.value!==''&&lon.value!==''&&Math.abs(a)<=85&&Math.abs(b)<=180){geo.draft={lat:a,lon:b};geoDraw()}
  });
}
document.addEventListener('click',async ev=>{
  let el=ev.target.closest('[data-geo],[data-geo-key]');if(!el)return;
  try{
    if(el.dataset.geoKey){
      geo.selected=el.dataset.geoKey;geo.editing=false;geo.draft=null;
      geoDraw();geoPanel();return;
    }
    let a=el.dataset.geo;
    if(a==='tiles'){
      if(!geo.tiles&&!window.confirm('OpenStreetMap will receive requests for the map area you view. Enable map tiles?'))return;
      geo.tiles=!geo.tiles;localStorage.setItem('ws_map_tiles',geo.tiles?'yes':'no');render();return;
    }
    if(a==='fit'){geoFit();geoDraw();return}
    if(a==='in'||a==='out'){geo.zoom=Math.max(2,Math.min(19,geo.zoom+(a==='in'?1:-1)));geoDraw();return}
    if(a==='locate'){
      if(!navigator.geolocation)throw Error('Location is unavailable');
      navigator.geolocation.getCurrentPosition(p=>{geo.center={lat:p.coords.latitude,lon:p.coords.longitude};geo.zoom=15;geoDraw()},()=>toast('Location permission denied or unavailable',true));return;
    }
    let p=geoPoints().find(x=>x.key===geo.selected);
    if(a==='edit'&&p){geo.editing=true;geo.draft={lat:p.lat,lon:p.lon};geo.center={...geo.draft};geoPanel();geoDraw();geoMountInputs();return}
    if(a==='cancel'){geo.editing=false;geo.draft=null;geoPanel();geoDraw();return}
    if(a==='save'&&p){
      let lat=document.getElementById('geo-lat'),lon=document.getElementById('geo-lon');
      if(!lat.value||!lon.value||!lat.checkValidity()||!lon.checkValidity())throw Error('Enter valid coordinates');
      await api('map/location',{kind:p.kind,id:p.id,lat:+lat.value,lon:+lon.value});
      geo.editing=false;geo.draft=null;await refresh(true);toast('Location saved');return;
    }
  }catch(err){toast(err.message,true)}
});
function geoMountInputs(){
  let lat=document.getElementById('geo-lat'),lon=document.getElementById('geo-lon');
  if(lat&&lon)for(let input of [lat,lon])input.addEventListener('change',()=>{
    let a=Number(lat.value),b=Number(lon.value);
    if(lat.value!==''&&lon.value!==''&&Math.abs(a)<=85&&Math.abs(b)<=180){geo.draft={lat:a,lon:b};geoDraw()}
  });
}
window.addEventListener('resize',()=>{if(page==='Geographic map')geoDraw()});
