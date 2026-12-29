const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const ctx={
  localStorage:{getItem:()=>null,setItem:()=>{}},
  document:{addEventListener:()=>{},getElementById:()=>null},
  window:{addEventListener:()=>{}},
  state:{cameras:[],sightings:[],detections:[]}
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('static/geo.js','utf8'),ctx);
for(const z of [2,8,15,19]){
  for(const [lat,lon] of [[0,0],[12.9,80.2],[-45,-120],[80,179.9]]){
    const xy=ctx.geoProject(lat,lon,z),p=ctx.geoUnproject(xy[0],xy[1],z);
    assert.ok(Math.abs(p.lat-lat)<1e-7);
    assert.ok(Math.abs(p.lon-lon)<1e-7);
  }
}
ctx.state={cameras:[{id:1,name:'Gate',location:'Forest',lat:12,lon:80}],sightings:[{id:2,lat:13,lon:81,status:'Verified'}],detections:[]};
assert.equal(ctx.geoPoints().length,2);
ctx.geoFit();
assert.ok(vm.runInContext('geo.zoom',ctx)>=2);
console.log('Map projection, marker and fit tests passed');
