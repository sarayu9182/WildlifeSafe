/* React workspace with an imperative Leaflet map. All libraries are served locally. */
(function () {
  const h = React.createElement, {useState, useEffect, useRef} = React;
  const dirs = ['Unknown','N','NE','E','SE','S','SW','W','NW'];
  let root = null;
  async function request(path, body) {
    const r = await fetch('/api/' + path, {method:body===undefined?'GET':'POST',
      headers:body===undefined?{}:{'Content-Type':'application/json'}, body:body===undefined?undefined:JSON.stringify(body)});
    const data = await r.json();
    if (!r.ok) throw Error(typeof data.detail==='string'?data.detail:'Request failed');
    return data;
  }
  const localTime = () => {let d=new Date();return new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,16)};
  const timeText = t => t?new Date(t).toLocaleString():'No verified sighting';
  const fileData = file => new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(file)});
  function MapView({data, pin, setPin, picking, tiles, publicOnly, warnings, visible, heat=true}) {
    const el=useRef(null), map=useRef(null), layer=useRef(null), pick=useRef(false), last=useRef('');
    pick.current=picking;
    useEffect(()=>{
      let m=L.map(el.current,{preferCanvas:true}).setView([20,0],2);
      map.current=m;layer.current=L.layerGroup().addTo(m);
      m.on('click',e=>{if(pick.current&&setPin)setPin([e.latlng.lat,e.latlng.lng])});
      let observer=new ResizeObserver(()=>m.invalidateSize());observer.observe(el.current);
      return ()=>{observer.disconnect();m.remove();map.current=null};
    },[]);
    useEffect(()=>{
      let m=map.current;if(!m||!tiles)return;
      let tile=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
        {maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}).addTo(m);
      return ()=>tile.remove();
    },[tiles]);
    useEffect(()=>{
      let m=map.current,g=layer.current;if(!m||!g)return;g.clearLayers();
      if(publicOnly){
        let bounds=L.latLngBounds([]);
        (warnings||[]).forEach(w=>{
          let z=w.geometry;L.circle([z.lat,z.lon],{radius:z.radius_km*1000,color:'#c76b19',fillOpacity:.18}).addTo(g)
            .bindPopup(document.createTextNode(w.area+' · Broad danger zone'));
          bounds.extend(L.circle([z.lat,z.lon],{radius:z.radius_km*1000}).getBounds());
        });
        if(bounds.isValid()&&!last.current){m.fitBounds(bounds,{padding:[25,25]});last.current='public'}
        return;
      }
      const p=data?.prediction, size=p?.cell_km||.25;
      (data?.features||[]).filter(f=>!visible||visible[f.kind]!==false).forEach(f=>{
        try {L.geoJSON({type:'Feature',geometry:f.geometry,properties:{}},{interactive:false,
          pointToLayer:(feature,latlng)=>L.circleMarker(latlng,{radius:4,color:'#657b6a'}),
          style:{color:({forest:'#268455',water:'#287bb5',road:'#666',building:'#855e50',village:'#855e50',boundary:'#6d608c'})[f.kind],weight:2,fillOpacity:.08,dashArray:f.kind==='boundary'?'5 5':null}}).addTo(g)}catch(_){}
      });
      (heat?(p?.cells||[]):[]).forEach(c=>{
        let dy=size/222.64,dx=dy/Math.max(.1,Math.cos(c.lat*Math.PI/180));
        L.rectangle([[c.lat-dy,c.lon-dx],[c.lat+dy,c.lon+dx]],{stroke:false,fillOpacity:.60,
          fillColor:({High:'#d4322c',Medium:'#f18a24',Low:'#f0cb38'})[c.band],interactive:false}).addTo(g);
      });
      (data?.reports||[]).forEach(r=>{
        let color=r.status==='Verified'?'#226e43':r.status==='Rejected'?'#777':'#c27924';
        L.circleMarker([r.lat,r.lon],{radius:7,color:'#fff',weight:2,fillColor:color,fillOpacity:1}).addTo(g)
          .bindPopup(document.createTextNode(r.status+' report · '+timeText(r.at)));
      });
      (data?.verified||[]).filter(r=>String(r.id).startsWith('sighting:')).forEach(r=>
        L.circleMarker([r.lat,r.lon],{radius:7,color:'#fff',weight:2,fillColor:'#226e43',fillOpacity:1}).addTo(g)
          .bindPopup(document.createTextNode('Verified sighting · '+timeText(r.at))));
      (p?.areas||[]).forEach((a,i)=>{
        let icon=L.divIcon({className:'pred-rank',html:String(i+1),iconSize:[25,25]});
        L.marker([a.lat,a.lon],{icon}).addTo(g).bindPopup(document.createTextNode('Search area '+(i+1)+' · predicted location'));
      });
      let lastId=p?.last?.id||'';
      if(lastId&&last.current!==lastId){
        let bounds=L.latLngBounds((p.cells||[]).map(c=>[c.lat,c.lon]));
        if(bounds.isValid())m.fitBounds(bounds,{padding:[32,32],maxZoom:15});
        else m.setView([p.last.lat,p.last.lon],14);
        last.current=lastId
      }
    },[data,publicOnly,warnings,visible,heat]);
    useEffect(()=>{
      let m=map.current,g=layer.current;if(!m||!g||!pin)return;
      let marker=L.circleMarker(pin,{radius:9,color:'#fff',weight:3,fillColor:'#2156ac',fillOpacity:1}).addTo(g);
      return ()=>marker.remove();
    },[pin,data,warnings]);
    return h('div',{className:'pred-map',ref:el,'aria-label':'Interactive geographic map'});
  }
  function ReportForm({pin,setPin,onSaved}) {
    const [busy,setBusy]=useState(false),[msg,setMsg]=useState('');
    async function submit(ev){
      ev.preventDefault();let f=ev.currentTarget,fd=new FormData(f);setBusy(true);setMsg('');
      try{
        let photo=fd.get('photo'), body={lat:fd.get('lat'),lon:fd.get('lon'),at:new Date(fd.get('at')).toISOString(),
          direction:fd.get('direction'),description:fd.get('description')};
        if(photo?.size){if(photo.size>5000000)throw Error('Photo must be under 5 MB');body.photo=await fileData(photo)}
        let result=await request('prediction/reports',body);
        f.reset();setPin(null);setMsg('Submitted for staff review. Photo check · '+result.ai.status);
        if(onSaved)await onSaved();
      }catch(e){setMsg(e.message)}finally{setBusy(false)}
    }
    const [lat,setLat]=useState(''),[lon,setLon]=useState('');
    useEffect(()=>{if(pin){setLat(pin[0].toFixed(6));setLon(pin[1].toFixed(6))}},[pin]);
    return h('form',{className:'pred-form',onSubmit:submit},
      h('p',{className:'muted'},'Click the map to place a report pin, or enter coordinates. Every report requires staff verification.'),
      h('button',{type:'button',className:'btn',onClick:()=>{
        if(!navigator.geolocation){setMsg('Device location is unavailable');return}
        navigator.geolocation.getCurrentPosition(p=>{setPin([p.coords.latitude,p.coords.longitude]);setMsg('Location added')},
          ()=>setMsg('Location permission denied or unavailable'));
      }},'Use device location'),
      h('div',{className:'pred-fields'},
        h('label',null,'Latitude',h('input',{name:'lat',type:'number',step:'any',min:-80,max:80,required:true,value:lat,onChange:e=>setLat(e.target.value)})),
        h('label',null,'Longitude',h('input',{name:'lon',type:'number',step:'any',min:-180,max:180,required:true,value:lon,onChange:e=>setLon(e.target.value)})),
        h('label',null,'Time observed',h('input',{name:'at',type:'datetime-local',defaultValue:localTime(),required:true})),
        h('label',null,'Movement direction',h('select',{name:'direction'},dirs.map(d=>h('option',{key:d},d)))),
        h('label',null,'Photo (optional)',h('input',{name:'photo',type:'file',accept:'image/jpeg,image/png'}))),
      h('label',null,'Description',h('textarea',{name:'description',required:true,maxLength:1500,rows:3})),
      h('button',{className:'primary',disabled:busy},busy?'Checking photo…':'Submit report'),
      msg&&h('p',{role:'status'},msg));
  }
  function Workspace() {
    const [data,setData]=useState(null),[error,setError]=useState(''),[demo,setDemo]=useState(0),
      [tiles,setTiles]=useState(false),[report,setReport]=useState(false),[pin,setPin]=useState(null),
      [busy,setBusy]=useState(false),[message,setMessage]=useState('');
    const version=useRef(0);
    const [visible,setVisible]=useState({forest:true,water:true,road:true,building:true,village:true,boundary:true}),
      [heat,setHeat]=useState(true);
    async function load(step=demo){
      let v=++version.current;
      try {let d=await request(step?'prediction/demo/'+step:'prediction/workspace');if(v===version.current){setData(d);setError('')}}
      catch(e){if(v===version.current)setError(e.message)}
    }
    useEffect(()=>{setData(null);load(demo);let timer=demo?null:setInterval(()=>load(0),15000);
      return ()=>{clearInterval(timer);version.current++}},[demo]);
    async function action(path,body){
      setBusy(true);setMessage('');
      try{await request(path,body);setMessage('Saved successfully');await load()}
      catch(e){setMessage(e.message)}finally{setBusy(false)}
    }
    async function importFile(ev){
      let file=ev.target.files[0];if(!file)return;
      try{if(file.size>5000000)throw Error('GeoJSON must be under 5 MB');
        let json=JSON.parse(await file.text());await action('prediction/terrain',{features:json.features||json});}
      catch(e){setMessage(e.message)}ev.target.value='';
    }
    const p=data?.prediction, last=p?.last;
    const manage=!demo&&data?.permissions?.manage, review=!demo&&data?.permissions?.review;
    return h('div',{className:'pred-workspace'},
      h('div',{className:'page-head'},h('div',null,h('h1',null,'Predicted location'),
        h('p',null,'Review reports and coordinate searches using an explainable estimate.')),
        h('div',{className:'actions'},
          h('button',{className:'btn',onClick:()=>{setDemo(0);setReport(!report)}},report?'Hide report':'Add report'),
          h('button',{className:'btn',onClick:()=>{setDemo(demo?0:1);setReport(false)}},demo?'Return to live':'Open isolated demo'))),
      demo>0&&h('div',{className:'pred-demo'},'Illustrative demo · No live records or warnings are created. ',
        [1,2,3].map(n=>h('button',{key:n,className:n===demo?'primary':'btn',onClick:()=>setDemo(n)},'Report '+n))),
      error&&h('p',{role:'alert'},error),message&&h('p',{role:'status'},message),
      p?.stale&&h('p',{className:'pred-demo'},'The last verified sighting is over 24 hours old. The search radius is bounded and confidence is low.'),
      data?.restricted&&h('p',{className:'pred-demo'},'Precise search areas are available to authorized staff.'),
      !demo&&data?.case&&h('p',{className:'muted'},'Active search · '+data.case.name),
      manage&&h('section',{className:'panel pred-panel'},h('h2',null,'Search case'),
        h('p',{className:'muted'},'Keep reports from different escapes separate. New reports join the active case.'),
        h('form',{className:'pred-form',onSubmit:ev=>{ev.preventDefault();let f=new FormData(ev.currentTarget);
          if(window.confirm('Start a new active search case?'))action('prediction/cases',{name:f.get('name'),incident_id:f.get('incident_id')})}},
          h('label',null,'New case name',h('input',{name:'name',required:true,maxLength:100})),
          h('label',null,'Related incident (optional)',h('select',{name:'incident_id'},h('option',{value:''},'No incident'),
            ...(data.incidents||[]).map(i=>h('option',{key:i.id,value:i.id},'#'+i.id+' · '+i.title)))),
          h('button',{className:'btn',disabled:busy},'Start case')),
        !!data.cases?.length&&h('form',{className:'pred-form',onSubmit:ev=>{ev.preventDefault();
          let id=new FormData(ev.currentTarget).get('case');if(id&&window.confirm('Switch the active search case?'))action('prediction/cases/'+id+'/activate',{})}},
          h('label',null,'Existing case',h('select',{name:'case',defaultValue:data.case?.id||''},
            ...data.cases.map(c=>h('option',{key:c.id,value:c.id},c.name)))),
          h('button',{className:'btn',disabled:busy},'Activate case')),
        !!data.case&&!!data.candidates?.length&&h('form',{className:'pred-form',onSubmit:ev=>{ev.preventDefault();
          let id=new FormData(ev.currentTarget).get('sighting');action('prediction/cases/'+data.case.id+'/link',{sighting_id:+id})}},
          h('label',null,'Link a verified WildlifeSafe sighting',h('select',{name:'sighting',required:true,defaultValue:''},
            h('option',{value:''},'Choose sighting'),...data.candidates.filter(s=>!data.linked.includes(s.id)).map(s=>
              h('option',{key:s.id,value:s.id},'#'+s.id+' · '+timeText(s.at)+' · '+s.description)))),
          h('button',{className:'btn',disabled:busy},'Link sighting')),
        ...(data.linked||[]).map(id=>h('div',{className:'pred-report',key:id},'Linked sighting #'+id+' ',
          h('button',{className:'btn',disabled:busy,onClick:()=>action('prediction/cases/'+data.case.id+'/unlink',{sighting_id:id})},'Unlink')))),
      h('div',{className:'pred-stats'},
        h('div',null,h('small',null,'Confidence'),h('strong',null,p?.confidence||'Unavailable')),
        h('div',null,h('small',null,'Last verified sighting'),h('strong',null,timeText(last?.at))),
        h('div',null,h('small',null,'Terrain data'),h('strong',null,p?.terrain_available?'Available':'Not loaded')),
        h('div',null,h('small',null,'Storage'),h('strong',null,data?.database||'Loading'))),
      h('section',{className:'panel pred-panel'},
        h('div',{className:'pred-toolbar'},h('div',null,h('b',null,'Predicted location map'),
          h('p',{className:'muted'},'Relative likelihood · red high, orange medium, yellow low')),
          h('button',{className:'btn',onClick:()=>{if(tiles)setTiles(false);else if(window.confirm('OpenStreetMap will receive the map area you view. Enable map tiles?'))setTiles(true)}},tiles?'Hide map tiles':'Enable OpenStreetMap')),
        h('div',{className:'pred-layers'},
          ...Object.keys(visible).map(k=>h('label',{key:k},h('input',{type:'checkbox',checked:visible[k],
            onChange:e=>setVisible({...visible,[k]:e.target.checked})}),k)),
          h('label',null,h('input',{type:'checkbox',checked:heat,onChange:e=>setHeat(e.target.checked)}),'Heat map')),
        h(MapView,{data,pin,setPin,picking:report&&!demo,tiles,visible,heat})),
      report&&!demo&&h('section',{className:'panel pred-panel'},h('h2',null,'Report a sighting'),h(ReportForm,{pin,setPin,onSaved:()=>load(0)})),
      h('div',{className:'pred-columns'},
        h('section',{className:'panel pred-panel'},h('h2',null,'Suggested search areas'),
          h('p',{className:'muted'},'Planning suggestions only. Confirm conditions in the field.'),
          ...(p?.areas||[]).map((a,i)=>h('p',{key:i},(i+1)+'. '+a.lat.toFixed(4)+', '+a.lon.toFixed(4)+' · '+a.band+
            (a.radius_km?' · Approx. '+a.radius_km+' km radius':''))),
          !p?.areas?.length&&h('p',null,'Verify a report to calculate search areas.')),
        h('section',{className:'panel pred-panel'},h('h2',null,'Report review'),
          ...(data?.reports||[]).slice().reverse().map(r=>h('div',{className:'pred-report',key:r.id},
            h('b',null,r.status+' · '+timeText(r.at)),h('p',null,r.description),
            h('small',null,r.lat.toFixed(4)+', '+r.lon.toFixed(4)+' · '+r.direction+' · '+(r.ai?JSON.parse(r.ai).status:'Demo')),
            !!r.has_photo&&h('p',null,h('a',{href:'/api/prediction/reports/'+r.id+'/photo',target:'_blank',rel:'noreferrer'},'View photo')),
            review&&h('div',{className:'actions'},
              ...['Verified','Rejected'].filter(s=>s!==r.status).map(s=>h('button',{key:s,className:'btn',disabled:busy||(s==='Verified'&&!data.case),
                onClick:()=>action('prediction/reports/'+r.id+'/review',{status:s})},s==='Verified'?'Verify':'Reject'))))),
          !data?.reports?.length&&h('p',null,'No reports yet.'))),
      manage&&data?.weights&&h('section',{className:'panel pred-panel'},h('h2',null,'Prediction assumptions'),
        h('p',{className:'muted'},'Weights and speed are editable assumptions, not measured probabilities. Unknown terrain receives no adjustment.'),
        h('form',{className:'pred-form',onSubmit:ev=>{ev.preventDefault();let b=Object.fromEntries(new FormData(ev.currentTarget));
          action('prediction/weights',Object.fromEntries(Object.entries(b).map(([k,v])=>[k,+v]))) }},
          h('div',{className:'pred-fields'},Object.entries(data.weights).map(([k,v])=>h('label',{key:k},
            k==='speed_kmh'?'Assumed speed (km/h)':k,h('input',{name:k,type:'number',step:'any',defaultValue:v,required:true})))),
          h('button',{className:'btn',disabled:busy},'Save assumptions')),
        h('div',{className:'actions'},
          h('button',{className:'btn',disabled:busy||!last,onClick:()=>{
            if(window.confirm('Send a 6 km area around the last verified sighting to the public Overpass service? This replaces current terrain data.'))
              action('prediction/terrain/osm',{lat:last.lat,lon:last.lon,consent:true})}},'Load nearby OSM terrain'),
          h('label',{className:'pred-upload'},'Import terrain GeoJSON',h('input',{type:'file',accept:'.geojson,.json',onChange:importFile})))),
      manage&&last&&data?.weights&&h('section',{className:'panel pred-panel'},h('h2',null,'Approve broad public warning'),
        h('p',{className:'muted'},'Only a broad rounded danger zone and your area name are published for one hour. Use a general village or region name.'),
        h('p',null,'Mapped villages in the risk area · '+(data.villages?.join(', ')||'No named villages in loaded terrain')),
        h('form',{className:'pred-form',onSubmit:ev=>{ev.preventDefault();let area=new FormData(ev.currentTarget).get('area');
          if(window.confirm('Publish a broad public warning for '+area+'?'))action('prediction/warnings',{area,approved:true})}},
          h('label',null,'Broad area name',h('input',{name:'area',required:true,maxLength:100})),
          h('button',{className:'primary',disabled:busy},'Approve warning'))),
      h('p',{className:'muted'},'Scores rank cells relative to the strongest cell. Confidence is a heuristic, not a validated probability. Terrain coverage and time gaps can change the estimate.'));
  }
  function PublicView() {
    const [warnings,setWarnings]=useState([]),[tiles,setTiles]=useState(false),[error,setError]=useState(''),
      [pin,setPin]=useState(null),[report,setReport]=useState(false),[area,setArea]=useState(''),[areas,setAreas]=useState([]);
    async function load(){try{let d=await request('public/prediction-warnings?area='+encodeURIComponent(area));setWarnings(d.warnings);setAreas(d.areas||[])}catch(e){setError(e.message)}}
    useEffect(()=>{load();let t=setInterval(load,15000);return ()=>clearInterval(t)},[area]);
    return h('div',{className:'pred-workspace'},h('h1',null,'Public wildlife safety'),
      h('p',null,'Only officially approved broad danger zones are displayed.'),
      h('label',null,'Select your area ',h('select',{value:area,onChange:e=>setArea(e.target.value)},
        h('option',{value:''},'Choose a location'),...areas.map(a=>h('option',{key:a,value:a},a)))),
      h('button',{className:'btn',onClick:()=>setReport(!report)},report?'Hide report':'Report a sighting'),
      h('button',{className:'btn',onClick:()=>{if(tiles)setTiles(false);else if(window.confirm('OpenStreetMap will receive the viewed map area. Enable tiles?'))setTiles(true)}},tiles?'Hide map tiles':'Enable OpenStreetMap'),
      error&&h('p',{role:'alert'},error),
      h(MapView,{publicOnly:true,warnings,tiles,pin,setPin,picking:report}),
      ...warnings.map((w,i)=>h('section',{className:'panel pred-panel',key:i},h('h2',null,w.area),h('p',null,w.message),
        h('small',null,'Issued '+timeText(w.issued)))),
      !warnings.length&&h('p',null,'No active approved warnings. This does not confirm an area is safe.'),
      report&&h('section',{className:'panel pred-panel'},h('h2',null,'Submit a report for review'),h(ReportForm,{pin,setPin})));
  }
  window.predictionUnmount=()=>{if(root){root.unmount();root=null}};
  window.predictionMount=()=>{let el=document.getElementById('prediction-root');if(el){root=ReactDOM.createRoot(el);root.render(h(Workspace))}};
  let publicEl=document.getElementById('prediction-public-root');
  if(publicEl){root=ReactDOM.createRoot(publicEl);root.render(h(PublicView))}
})();
