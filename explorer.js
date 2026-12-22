const $=id=>document.getElementById(id);
const dedicated=!!document.querySelector('[data-standard]');
const demoPage=!!document.querySelector('[data-demography]');
const educationPage=!!document.querySelector('[data-education]');
const basPage=!!document.querySelector('[data-bas]');
const isBas=src=>['bas-status','bas-industry','bas-sector'].includes(src);
let bas,basUI;
const housingPage=!!document.querySelector('[data-housing]');
const quartilePage=!!document.querySelector('[data-quartiles]');
const standalone=document.querySelector('main')?.dataset.view||'';
let income,standard,quartiles,demographic,housing,education,referenceGroups,names={},points=[],seq=0;
const cache=new Map();
const libraries=new Map();
function library(url,css=false){
 if(libraries.has(url))return libraries.get(url);
 const p=new Promise((resolve,reject)=>{
 const el=document.createElement(css?'link':'script');
 if(css){el.rel='stylesheet';el.href=url}else{el.src=url;el.async=true}
 el.onload=()=>resolve();el.onerror=()=>{el.remove();reject(Error('Bibliotek kunde inte laddas: '+url))};
 document.head.append(el);
 });
 libraries.set(url,p);p.catch(()=>{if(libraries.get(url)===p)libraries.delete(url)});
 return p;
}
const ensurePlotly=()=>library('https://cdn.plot.ly/plotly-2.35.2.min.js');
const ensurePapa=()=>library('https://cdn.jsdelivr.net/npm/papaparse@5.4.1/papaparse.min.js');
const ensureLeaflet=()=>Promise.all([library('https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css',true),library('https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js')]);

function withinReference(code,scope,selected){
 const municipality=code.slice(0,4);
 if(scope==='all')return true;
 if(scope==='county')return municipality.slice(0,2)===selected.slice(0,2);
 if(scope==='local')return municipality===selected;
 const group=referenceGroups?.[scope]?.[selected]?.id;
 return group!==undefined&&referenceGroups?.[scope]?.[municipality]?.id===group;
}
function referenceLabel(scope,selected,other=false){
 if(scope==='all')return other?'Övriga Sverige':'Hela Sverige';
 if(scope==='county')return other?'Övriga länet':'Kommunens län';
 if(scope==='local')return municipalities.find(m=>m.value===selected)?.name||selected;
 const g=referenceGroups?.[scope]?.[selected];
 return (other?'Övriga i ':'')+(scope==='fa'?'FA25: ':'SKR 2023: ')+(g?.name||'Okänd grupp')+(scope==='skr'&&g?' ('+g.id+')':'');
}
function updateReferenceInfo(){
 const selected=$('focus').value,scope=$('comparison').value;
 const members=municipalities.filter(m=>withinReference(m.value,scope,selected));
 $('referenceInfo').textContent=referenceLabel(scope,selected)+' · '+members.length+' kommuner';
 $('referenceInfo').title=members.map(m=>m.name).join(', ');
}

const incomeIndex=(component,measure)=>income.components.indexOf(component)*income.measures.length+income.measures.indexOf(measure);
let analysisAxes=null;
let mapSeq=0, mapInstance=null, mapLayer=null, mapAbort=null, mapGeometryKey=null, mapFeatures=null;
const geoCache=new Map();
async function loadCounty(version,county,signal){
 const key=version+'-'+county;
 if(geoCache.has(key)){const hit=geoCache.get(key);geoCache.delete(key);geoCache.set(key,hit);return hit}
 const response=await fetch('geo/'+(county.length===4?'municipal/':'')+'deso-'+key+'.bin',{signal});if(!response.ok)throw Error('Geografiska data saknas: '+county);
 if(typeof DecompressionStream!=='function')throw Error('Kartorna kräver en modern webbläsare med gzip-stöd.');
 const data=await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).json();if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 geoCache.set(key,data);while(geoCache.size>2)geoCache.delete(geoCache.keys().next().value);return data;
}
// At high zoom, show only original geometry for intersecting counties.
 // Never mix overview and original polygons on the same visible map.
 let viewportDetail=null,viewportAbort=null,viewportSeq=0,viewportTimer=null;
 function stopViewportDetail(){
 viewportSeq++;clearTimeout(viewportTimer);viewportAbort?.abort();viewportAbort=null;
 if(viewportDetail?.layer)viewportDetail.layer.remove();
 viewportDetail=null;
 }
 function scheduleViewportDetail(){
 clearTimeout(viewportTimer);
 viewportTimer=setTimeout(()=>{refreshViewportDetail()},180);
 }
 async function refreshViewportDetail(){
 const state=viewportDetail;
 if(!state||!mapInstance||state.token!==mapSeq)return;
 const seq=++viewportSeq;viewportAbort?.abort();
 if(mapInstance.getZoom()<9){
 if(state.layer){state.layer.remove();state.layer=null}
 if(!mapInstance.hasLayer(mapLayer))mapLayer.addTo(mapInstance);
 state.key=null;$('mapDetailInfo').textContent='Översiktsgeometri (25 m). Zooma in för originaldetalj.';
 return;
 }
 // Select by original county bounds. The build supplies bounds from full geometry.
 const view=mapInstance.getBounds().pad(.1);
 const counties=Object.entries(state.bounds).filter(([code,b])=>state.counties.includes(code)&&view.intersects(L.latLngBounds([b[1],b[0]],[b[3],b[2]]))).map(([code])=>code).sort();
 const key=counties.join(',');
 if(state.layer&&state.key===key)return;
 if(state.layer){state.layer.remove();state.layer=null;state.key=null}
 if(!mapInstance.hasLayer(mapLayer))mapLayer.addTo(mapInstance);
 if(!counties.length){$('mapDetailInfo').textContent='Ingen originalgeometri i kartvyn.';return}
 const controller=new AbortController();viewportAbort=controller;
 $('mapDetailInfo').textContent='Läser originaldetalj för synliga län…';
 try{
 const ordered=[];let next=0;
 await Promise.all(Array.from({length:Math.min(3,counties.length)},async()=>{
 while(next<counties.length&&!controller.signal.aborted){
 const i=next++;ordered[i]=(await loadCounty('2025',counties[i],controller.signal)).features;
 }
 }));
 if(controller.signal.aborted||seq!==viewportSeq||viewportDetail!==state||state.token!==mapSeq)return;
 const layer=L.geoJSON({type:'FeatureCollection',features:ordered.flat().filter(state.include)},{
 style:state.style,onEachFeature:(f,l)=>{
 l.bindTooltip(state.tooltip(f),{sticky:true});
 l.on({mouseover:()=>l.setStyle({weight:2,color:'#17283c'}),mouseout:()=>layer.resetStyle(l)});
 }});
 // Swap entire visible representation; no mixed-resolution boundary seams.
 mapLayer.remove();layer.addTo(mapInstance);state.layer=layer;state.key=key;
 $('mapDetailInfo').textContent='Fullständig originalgeometri i kartvyn · '+counties.length+' länspaket. Färgklasser avser valt kartområde.';
 }catch(e){
 if(controller.signal.aborted||seq!==viewportSeq||viewportDetail!==state)return;
 controller.abort();
 if(!mapInstance.hasLayer(mapLayer))mapLayer.addTo(mapInstance);
 $('mapDetailInfo').textContent='Originaldetalj kunde inte laddas. Översikten visas. Panorera eller zooma för nytt försök.';
 }
 }
const mapColors=['#eff3ff','#bdd7e7','#6baed6','#3182bd','#08519c'];
function invalidateMap(){
 stopViewportDetail();mapSeq++;mapAbort?.abort();
 if(mapLayer&&mapInstance.hasLayer(mapLayer))mapLayer.remove();
 $('mapRun').disabled=!ready;
 $('mapInfo').textContent='Visa karta för aktuella filter.';
 $('mapLegend').replaceChildren();
}
async function renderMap(){
 stopViewportDetail();if($('mapDetailInfo'))$('mapDetailInfo').textContent='';
 const token=++mapSeq,year=$('year').value,sex=$('sex').value,selected=$('focus').value,scope=$('mapScope').value,a=$('mapAxis').value;
 const version=Number(year)>=2024?'2025':'2018';
 const groupScope=scope==='fa'||scope==='skr';
 const broad=scope==='all'||groupScope;
 const include=f=>withinReference(f.properties.desokod,scope,selected);
 const overview=standalone==='map'&&broad&&version==='2025'&&!$('mapFullDetail').checked;
 if($('mapFullDetail'))$('mapFullDetail').disabled=!broad||version!=='2025';
 const geometryKey=version+'-'+scope+'-'+(overview?'overview-':'')+(scope==='all'?'all':scope==='county'?selected.slice(0,2):groupScope?referenceGroups?.[scope]?.[selected]?.id??selected:selected);
 const reuse=mapLayer!==null&&mapGeometryKey===geometryKey&&mapFeatures!==null;
 const wasVisible=reuse&&(mapInstance.hasLayer(mapLayer)||(overview&&mapInstance.getZoom()>=9));
 mapAbort?.abort();const controller=new AbortController();mapAbort=controller;
 if($('mapEducationInfo')){
 const isEducation=axisSource(a)==='education';
 $('mapEducationInfo').hidden=!isEducation;
 if(isEducation){const source=educationSource(year);$('mapEducationInfo').textContent='SCB '+source.table+' · '+source.age_by_year[year]+' år · DeSO '+source.deso_version+'. Åldersbrott 2023 (25–64 → 25–65 år); geografibrott 2024 (DeSO 2018 → 2025). Könsuppdelning saknas.';}
 }
 if($('mapBasInfo')){
 const selectedBas=isBas(axisSource(a));
 $('mapBasInfo').hidden=!selectedBas;
 if(selectedBas){const kind=basKind(axisSource(a)),age=$(a+'a').value,role=$(a+'c').value,share=$(a+'m').value==='Andel (%)',source=bas.packages['bas-'+kind+'-deso-'+year];
 const denom=share?(kind==='status'?(role==='unemployed'?'Arbetslöshet: arbetskraften som nämnare.':'Befolkningen som nämnare.'):'Publicerat antal sysselsatta som nämnare.'):'Publicerat antal personer.';
 $('mapBasInfo').textContent='SCB '+source.source+' · '+age.replace('-','–')+' år · '+sex+' · DeSO '+source.geography_version+'. '+denom+' Statistik efter bostadens belägenhet. Geografibrott 2024.';}
 }
 $('mapRun').disabled=true;$('mapInfo').textContent=reuse?'Uppdaterar statistik…':'Läser statistik och geometrier…';
 $('mapLegend').replaceChildren();
 if(!reuse&&mapLayer){mapLayer.remove();mapLayer=null;mapGeometryKey=null;mapFeatures=null}
 try{
 const [stat,manifest]=await Promise.all([axis(a,year,sex),load('geo/manifest.json'),ensureLeaflet()]);
 if(token!==mapSeq)return;
 if(manifest[version].source_epsg!==3006||manifest[version].geojson_epsg!==4326)throw Error('Kartans koordinatsystem kunde inte verifieras.');
 const counties=scope==='all'?manifest[version].counties:groupScope?[...new Set(municipalities.filter(m=>withinReference(m.value,scope,selected)).map(m=>m.value.slice(0,2)))].sort():[scope==='local'?selected:selected.slice(0,2)];
 if(!counties.length)throw Error('Ingen verifierad jämförelsegrupp för vald kommun.');
 const features=reuse?mapFeatures:[];
 if(!reuse&&overview){
 const response=await fetch('geo/overview/sweden-2025.bin',{signal:controller.signal});
 if(!response.ok)throw Error('Översiktskartan saknas. Välj full detalj för att visa originalgeometrier.');
 const data=await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).json();
 if(token!==mapSeq)return;
 if(data.features.length!==6160)throw Error('Ofullständig översiktskarta');
 features.push(...data.features.filter(include));
 }else if(!reuse){
 // Fetch up to six county packages concurrently; preserve manifest order and exact geometry.
 const ordered=Array(counties.length);let next=0,completed=0;
 const workers=Array.from({length:Math.min(6,counties.length)},async()=>{
 while(next<counties.length){
 if(token!==mapSeq||controller.signal.aborted)return;
 const i=next++,county=counties[i];
 const data=await loadCounty(version,county,controller.signal);
 if(token!==mapSeq||controller.signal.aborted)return;
 ordered[i]=data.features;
 $('mapInfo').textContent='Läser geometrier ('+(++completed)+'/'+counties.length+')…';
 }
 });
 await Promise.all(workers);
 if(token!==mapSeq||controller.signal.aborted)return;
 for(const group of ordered)for(const f of group)if(include(f))features.push(f);
 }
 if(!features.length)throw Error('Inga geometrier för valt kartområde.');
 if(axisSource(a)==='education'&&educationSource(year).deso_version!==version)throw Error('Utbildningspaketets och kartans geografiversioner skiljer sig.');
 if(isBas(axisSource(a))){
 if(stat.geographyVersion!==version)throw Error('Arbetsmarknadspaketets och kartans geografiversioner skiljer sig.');
 const expected=[...stat.areaCodes].filter(code=>withinReference(code,scope,selected));
 const observed=new Set(features.map(f=>f.properties.desokod));
 if(expected.length!==features.length||observed.size!==features.length||expected.some(code=>!observed.has(code)))throw Error('Arbetsmarknadspaketets och kartans områdeskoder skiljer sig.');
 }
 const valid=features.map(f=>stat.values.get(f.properties.desokod)).filter(Number.isFinite);
 const lo=valid.length?Math.min(...valid):0,hi=valid.length?Math.max(...valid):0;
 const width=(hi-lo)/5;
 const color=v=>!Number.isFinite(v)?'#b7bdc5':width===0?mapColors[2]:mapColors[Math.max(0,Math.min(4,Math.floor((v-lo)/width)))];
 const lookup=names[version];
 if(!mapInstance){mapInstance=L.map('mapPlot',{preferCanvas:true,attributionControl:true});mapInstance.attributionControl.addAttribution('Geodata: SCB');mapInstance.setView([65.6,22.1],9);if(standalone==='map')mapInstance.on('moveend zoomend',scheduleViewportDetail)}
 if(token!==mapSeq)return;
 const style=f=>({color:'#536578',weight:.55,opacity:.8,fillColor:color(stat.values.get(f.properties.desokod)),fillOpacity:.85});
 const tooltip=(f)=>{
 const code=f.properties.desokod,v=stat.values.get(code),entry=lookup[code]||[];
 const tip=document.createElement('div');
 for(const line of [entry[0]||code, (entry[1]||code.slice(0,4))+' · '+code,stat.title+': '+(Number.isFinite(v)?fmt(v):'Saknat värde')]){const div=document.createElement('div');div.textContent=line;tip.append(div)}
 return tip;
 };
 if(reuse){
 mapLayer.options.style=style;
 mapLayer.setStyle(style);
 mapLayer.eachLayer(layer=>layer.setTooltipContent(tooltip(layer.feature)));
 if(!mapInstance.hasLayer(mapLayer))mapLayer.addTo(mapInstance);
 }else{
 mapLayer=L.geoJSON({type:'FeatureCollection',features},{
 style,
 onEachFeature:(f,layer)=>{
 layer.bindTooltip(tooltip(f),{sticky:true});
 layer.on({mouseover:()=>layer.setStyle({weight:2,color:'#17283c'}),mouseout:()=>mapLayer?.resetStyle(layer)});
 }}).addTo(mapInstance);
 mapGeometryKey=geometryKey;mapFeatures=features;
 }
 // Scope changes must not leave a running zoom animation that can override a subsequent user zoom.
 mapInstance.invalidateSize({animate:false,pan:false});
 if(!reuse||!wasVisible){mapInstance.stop();mapInstance.fitBounds(mapLayer.getBounds(),{padding:[15,15],maxZoom:12,animate:false});}
 const legend=$('mapLegend');
 const addLegend=(c,label)=>{const span=document.createElement('span');span.style.cssText='display:inline-flex;align-items:center;gap:6px;margin:6px 12px 6px 0';const sw=document.createElement('span');sw.style.cssText='display:inline-block;width:18px;height:12px;background:'+c;span.append(sw,document.createTextNode(label));legend.append(span)};
 if(valid.length){if(width===0)addLegend(mapColors[2],fmt(lo));else for(let i=0;i<5;i++)addLegend(mapColors[i],fmt(lo+i*width)+' – '+fmt(i===4?hi:lo+(i+1)*width))}
 addLegend('#b7bdc5','Saknat värde');
 $('mapTitle').textContent='Geografisk fördelning – '+stat.title+' ('+year+')';
 $('mapInfo').textContent=features.length.toLocaleString('sv-SE')+' DeSO · '+valid.length.toLocaleString('sv-SE')+' med giltigt värde · DeSO '+version+(overview?' · Översiktsgeometri (25 m, bevarad yttergräns)':' · Fullständig geometri');
 if(groupScope)$('mapInfo').textContent+=' · '+referenceLabel(scope,selected);
 if(axisSource(a)==='education'||isBas(axisSource(a)))$('mapInfo').textContent+=' · SCB '+stat.source;
 if(overview){
 const quality=await load('geo/overview/quality.json');
 if(token!==mapSeq)return;
 viewportDetail={token,bounds:quality.county_bounds,counties,include,style,tooltip,layer:null,key:null};
 $('mapDetailInfo').textContent='Översiktsgeometri (25 m). Zooma in för originaldetalj.';
 scheduleViewportDetail();
 }
 }catch(e){controller.abort();if(token===mapSeq){if(mapLayer&&mapInstance.hasLayer(mapLayer))mapLayer.remove();$('mapInfo').textContent=e.message}}
 finally{if(token===mapSeq)$('mapRun').disabled=false}
}

let timeSeq=0,timeAbort=null;
// Compact column cache, bounded to three complete 14-year series.
const timeColumns=new Map();
async function timeColumn(path,idx,signal){
 const key=path+'#'+idx;
 if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 if(timeColumns.has(key)){const hit=timeColumns.get(key);timeColumns.delete(key);timeColumns.set(key,hit);return hit}
 let rows;
 if(cache.has(path))rows=await cache.get(path);
 else{
 rows=await fetchStatisticJSON(path,signal);
 }
 if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 const values=[];
 for(const [code,row] of Object.entries(rows)){const v=row[idx];if(Number.isFinite(v))values.push([code,v])}
 timeColumns.set(key,values);
 while(timeColumns.size>42)timeColumns.delete(timeColumns.keys().next().value);
 return values;
}
async function housingTimeColumn(path,year,category,share,signal){
 const key=path+'#housing:'+category+':'+share;
 if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 if(timeColumns.has(key)){const hit=timeColumns.get(key);timeColumns.delete(key);timeColumns.set(key,hit);return hit}
 const rows=cache.has(path)?await cache.get(path):await fetchStatisticJSON(path,signal);
 if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 const source=housingSource(year),idx=category===housingTotalLabel?-1:source.categories.indexOf(category);
 if(idx<0&&category!==housingTotalLabel)throw Error('Okänd upplåtelseform');
 const values=[];
 for(const [code,row] of Object.entries(rows)){
  const v=housingValue(row,idx,share);
  if(v!==null)values.push([code,v,share?housingTotal(row):1,share?row[idx]:null]);
 }
 timeColumns.set(key,values);
 while(timeColumns.size>42)timeColumns.delete(timeColumns.keys().next().value);
 return values;
}
async function educationTimeColumn(year,role,share,signal,level='deso'){
 const path='data/education-'+level+'-'+year+'.json',key=path+'#education:'+role+':'+share;
 if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 if(timeColumns.has(key)){const hit=timeColumns.get(key);timeColumns.delete(key);timeColumns.set(key,hit);return hit}
 const rows=cache.has(path)?await cache.get(path):await fetchStatisticJSON(path,signal);
 if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 const source=educationSource(year),values=[];
 for(const [code,row] of Object.entries(rows)){
 const v=educationValue(row,role,share,source);
 if(v!==null)values.push([code,v,share?educationValue(row,'total',false,source):1,share?educationValue(row,role,false,source):null]);
 }
 timeColumns.set(key,values);while(timeColumns.size>42)timeColumns.delete(timeColumns.keys().next().value);
 return values;
}
function educationTimeSegments(points,deso){
 return deso?[points.filter(p=>p.year<2023),points.filter(p=>p.year===2023),points.filter(p=>p.year>=2024)]:[points.filter(p=>p.year<2023),points.filter(p=>p.year>=2023)];
}
async function renderEducationReferenceTime(results,selected,label,title,share,token){
 if(!$('educationReferenceSection')||token!==timeSeq)return;
 const codes=[selected,selected.slice(0,2),'00'];
 const labels=[label+' – SCB kommun','Kommunens län – SCB','Riket – SCB'];
 const colors=['#2563eb','#64748b','#111827'];
 const traces=[];
 for(let i=0;i<codes.length;i++){
 const points=results.map(({year,values})=>({year,value:values.get(codes[i])??null}));
 for(const [j,segment] of educationTimeSegments(points,false).entries()){
 if(!segment.length)continue;
 traces.push({type:'scatter',mode:'lines+markers',name:labels[i],legendgroup:codes[i],showlegend:j===0,x:segment.map(p=>p.year),y:segment.map(p=>p.value?.[0]??null),customdata:segment.map(p=>[p.value?.[2]??null,p.value?.[1]??null]),connectgaps:false,line:{color:colors[i],width:2},marker:{color:colors[i]},hovertemplate:'År: %{x}<br>'+title+': %{y:.2f}'+(share?' %<br>Antal: %{customdata[0]}<br>Nämnare: %{customdata[1]}':'')+'<extra>%{fullData.name}</extra>'});
 }}
 $('educationReferenceSection').hidden=false;
 await Plotly.react('educationReferencePlot',traces,{margin:{l:85,r:20,t:55,b:70},xaxis:{title:'År',dtick:1},yaxis:{title:title,automargin:true},legend:{orientation:'h'},shapes:[{type:'line',xref:'x',yref:'paper',x0:2022.5,x1:2022.5,y0:0,y1:1,line:{dash:'dot',color:'#9ca3af'}}],annotations:[{x:2022.5,y:1,xref:'x',yref:'paper',text:'25–64 → 25–65 år',showarrow:false,yshift:12}]},{responsive:true,displaylogo:false});
}
function invalidateTime(){
 timeSeq++;timeAbort?.abort();$('timeRun').disabled=!ready;$('timeInfo').textContent='Beräkna tidsserien för aktuella filter.';Plotly.purge('timePlot');
}
function quantileSorted(a,p){
 if(!a.length)return null;
 const i=(a.length-1)*p,j=Math.floor(i);return a[j]+(a[Math.min(j+1,a.length-1)]-a[j])*(i-j);
}
async function renderTime(){
 timeAbort?.abort();const controller=new AbortController();timeAbort=controller;
 const token=++timeSeq,a=$('timeAxis').value,selected=$('focus').value,comparison=$('comparison').value,sex=$('sex').value;
 const src=axisSource(a),c=$(a+'c').value,m=$(a+'m').value,age=$(a+'a').value;
 const demo=isDemographic(src)?demographicSpec(src,c,m,sex):null;
 const isHousing=src==='housing',housingShare=isHousing&&m==='Andel (%)',isEducation=src==='education',educationShare=isEducation&&m==='Andel (%)';
 const isBasTime=isBas(src),basShare=isBasTime&&m==='Andel (%)',kind=isBasTime?basKind(src):null;
 const years=(isBasTime?bas.years:isEducation?education.years:isHousing?housing.years:demo?demo.source.years:src==='quartiles'?quartiles.years:src==='standard'?standard.years:income.years).slice().sort();
 if($('timeYearCoverage'))$('timeYearCoverage').textContent=years[0]+'–'+years[years.length-1]+' · hela tidsserien';
 const isCount=src==='income'&&c==='Antal personer totalt';
 const title=isBasTime?basLabel(kind,c,basShare)+' · '+m+' · '+age.replace('-','–')+' år · '+sex:isEducation?educationLabels[c]+' · '+m:isHousing?c+' · '+m:demo?demo.title:src==='quartiles'?c+' · Inkomstfördelning':src==='standard'?c+' · '+age:isCount?c+' · '+sex:c+' · '+m+' · '+sex;
 const label=municipalities.find(v=>v.value===selected)?.name||selected;
 const other=referenceLabel(comparison,selected,true);
 const count=(isBasTime&&!basShare)||(isEducation&&!educationShare)||(isHousing&&!housingShare)||isCount||(demo&&!demo.share)||((src==='standard'||src==='quartiles')&&c==='Antal personer totalt');
 // Only weights published for the same population and source are used.
 const weightIdx=src==='standard'&&!count?standard.ages.indexOf(age)*3+standard.measures.indexOf('Antal personer totalt'):src==='quartiles'&&(c.startsWith('Kvartil ')||c==='Medelvärde, tkr')?quartiles.measures.indexOf('Antal personer totalt'):null;
 const weighted=Number.isInteger(weightIdx)&&weightIdx>=0;
 const choices=[{value:'median',label:'Median per DeSO med kvartilintervall'},{value:'mean',label:'Medelvärde per DeSO'},...(count?[{value:'sum',label:isHousing?'Summa av bostadsantal':src==='household'?'Totalt antal hushåll':'Totalt antal personer'}]:[]),...(housingShare?[{value:'housingWeighted',label:'Andel av summerat bostadsbestånd'}]:[]),...(educationShare?[{value:'educationWeighted',label:'Andel av summerat antal personer'}]:[]),...(basShare?[{value:'basWeighted',label:'Andel av summerat BAS-underlag'}]:[]),...(weighted?[{value:'weighted',label:'Befolkningsvägt medelvärde (uppskattat)'}]:[])];
 let control=$('timeAggregation');
 if(!control&&standalone==='time'){
  const wrap=document.createElement('label');wrap.style.cssText='display:inline-flex;margin:0 12px 8px 0';wrap.textContent='Redovisningsmått';
  control=document.createElement('select');control.id='timeAggregation';control.onchange=renderTime;wrap.append(control);$('timeRun').before(wrap);
  const note=$('timePlot').nextElementSibling?.querySelector('small');
  if(note){note.replaceChildren();const method=document.createElement('span');method.id='timeMethod';note.append(method,document.createTextNode(' Serien bryts mellan 2023 och 2024 på grund av ny DeSO-indelning. Inkomstbelopp visas som publicerade, utan egen prisomräkning. Antal giltiga områden visas i hover.'))}
 }let mode='median';
 if(control){const old=control.value;opts('timeAggregation',choices,choices.some(o=>o.value===old)?old:'median');mode=control.value;}
 const metric=mode==='median'?'Median per DeSO':mode==='mean'?'Medelvärde per DeSO':mode==='sum'?'Summa av publicerade DeSO-värden':mode==='housingWeighted'?'Andel av summerat bostadsbestånd':mode==='educationWeighted'?'Andel av summerat antal personer':mode==='basWeighted'?'Andel av summerat BAS-underlag':'Befolkningsvägt medelvärde (uppskattat)';
 const results=[[],[]],referenceResults=[];
 if($('educationReferenceSection')){$('educationReferenceSection').hidden=true;Plotly.purge('educationReferencePlot');}
 if($('timeEducationInfo'))$('timeEducationInfo').hidden=!isEducation;
 if($('basReferenceSection')){$('basReferenceSection').hidden=true;Plotly.purge('basReferencePlot');}
 if($('timeBasInfo')){
  $('timeBasInfo').hidden=!isBasTime;
  if(isBasTime){const sources=[...new Set(years.flatMap(y=>['deso','reference'].map(level=>bas.packages['bas-'+kind+'-'+level+'-'+y].source)))];$('timeBasInfo').textContent='SCB BAS · '+sources.join(' / ')+' · Fast åldersgrupp '+age.replace('-','–')+' år. '+(kind==='status'?(c==='unemployed'?'Arbetslöshetens nämnare är arbetskraften. ':'Nämnaren för andelar är befolkningen. '):'Andelar av publicerat antal sysselsatta 15–74 år. ')+'Saknade värden visas som luckor; ny DeSO-indelning från 2024.';}
 }
 $('timeRun').disabled=true;$('timeInfo').textContent='Läser årsdata…';$('timeTitle').textContent=metric+' – '+title+' i '+label+', '+years[0]+'–'+years[years.length-1];
 if($('timeMethod'))$('timeMethod').textContent=mode==='basWeighted'?'Andel = summan av giltiga täljare dividerad med summan av motsvarande positiva nämnare. Inte ett officiellt kommunvärde.':mode==='educationWeighted'?'Andel = summan av personer i vald utbildningskategori dividerad med summan av alla fem kategorier, inklusive uppgift saknas. Endast kompletta områden med positiv nämnare ingår; inte en officiell kommunandel.':mode==='sum'&&isBasTime?'Summa av publicerade giltiga DeSO-antal; saknade områden ingår inte. Separata officiella referensvärden visas nedan.':mode==='sum'&&isEducation?'Summa av publicerade giltiga DeSO-antal för vald kategori; saknade områden ingår inte. Separata officiella referensvärden visas nedan.':mode==='median'?(isHousing?'Oviktad median och kvartilintervall för giltiga DeSO. Inte kommunens samlade bostadsbestånd eller bostadsandel.':'Oviktad median och kvartilintervall för giltiga DeSO. Inte kommunens befolkningsvägda statistik.'):mode==='mean'?'Oviktat medelvärde: varje DeSO väger lika.':mode==='sum'?(isHousing?'Summa av giltiga DeSO-antal för vald upplåtelseform. Saknade områden ingår inte; summeringen kan avvika från officiell kommunstatistik.':'Summa av publicerade giltiga DeSO-antal. Saknade områden ingår inte. Statistikunderlaget kan avvika från folkbokförd befolkning; CKM kan påverka summeringar.'):mode==='housingWeighted'?'Andel = summan av bostäder i vald upplåtelseform dividerad med summan av samtliga fyra kategorier (inklusive uppgift saknas). Endast områden med kompletta kategorier och positiv total ingår. Inte oviktat medel av DeSO-andelar.':'Viktat med publicerat antal personer för samma källa och åldersgrupp. Endast områden med giltiga värden och positiva vikter ingår. Avrundade områdesvärden ger en uppskattning, inte ett officiellt kommunvärde.';
 try{
 // Bounded parallel downloads; retain only the selected column for each year.
 const idx=isBasTime||isEducation||isHousing?null:src==='quartiles'?quartiles.measures.indexOf(c):src==='standard'?standard.ages.indexOf(age)*3+standard.measures.indexOf(c):isCount?incomeIndex('nettoinkomst','Antal personer totalt'):incomeIndex(c,m);
 let completed=0;
 const jobs=years.map(year=>({year,path:isBasTime?basPath(kind,'deso',year):isEducation?'data/education-deso-'+year+'.json':isHousing?'data/housing-deso-'+year+'.json':demo?demographicPath(src,year,demo.group):src==='quartiles'?'data/quartiles-'+year+'.json':src==='standard'?'data/standard-'+year+'.json':'data/'+encodeURIComponent(year+'-'+sex)+'.json'}));
 for(let offset=0;offset<jobs.length;offset+=4){
 if(token!==timeSeq)return;
 const batch=await Promise.all(jobs.slice(offset,offset+4).map(async({year,path})=>{
 const data=isBasTime?await basTimeColumn(year,kind,c,sex,age,basShare,controller.signal):isEducation?await educationTimeColumn(year,c,educationShare,controller.signal):isHousing?await housingTimeColumn(path,year,c,housingShare,controller.signal):demo?demographicValues(src,demo,await fetchStatisticJSON(path,controller.signal)):await timeColumn(path,idx,controller.signal);
 const weights=mode==='weighted'?new Map(await timeColumn(path,weightIdx,controller.signal)):null;
 const groups=[[],[]],expected=[0,0];
 for(const code of Object.keys(names[year>='2024'?'2025':'2018']))if(withinReference(code,comparison,selected))expected[Number(code.startsWith(selected))]++;
 for(const [code,v,housingWeight,housingNumerator] of data){if(withinReference(code,comparison,selected)){const w=mode==='housingWeighted'||mode==='educationWeighted'||mode==='basWeighted'?housingWeight:weights?weights.get(code):1;if(Number.isFinite(w)&&w>0)groups[Number(code.startsWith(selected))].push({v,w,housingNumerator})}}
 const summary=groups.map((group,g)=>{const v=group.map(p=>p.v).sort((a,b)=>a-b),weight=group.reduce((a,p)=>a+p.w,0),sum=group.reduce((a,p)=>a+p.v*p.w,0);return {year:Number(year),n:v.length,expected:expected[g],weight,q1:quantileSorted(v,.25),median:quantileSorted(v,.5),q3:quantileSorted(v,.75),value:!v.length?null:mode==='sum'?sum:mode==='median'?quantileSorted(v,.5):mode==='housingWeighted'||mode==='educationWeighted'||mode==='basWeighted'?100*group.reduce((a,p)=>a+p.housingNumerator,0)/weight:sum/weight}});
 if(token===timeSeq)$('timeInfo').textContent='Läser årsdata ('+(++completed)+'/'+years.length+')…';
 const refs=isBasTime?await basTimeColumn(year,kind,c,sex,age,basShare,controller.signal,'reference'):isEducation?await educationTimeColumn(year,c,educationShare,controller.signal,'reference'):null;
 return {summary,refs,year};
 }));
 if(token!==timeSeq)return;
 for(const {summary,refs,year} of batch){for(let g=0;g<2;g++)results[g].push(summary[g]);if(refs)referenceResults.push({year:Number(year),values:new Map(refs.map(([code,...v])=>[code,v]))});}
 }
 const traces=[];
 for(let g=0;g<2;g++){
 if(!results[g].some(p=>p.n))continue;
 const color=g?'#2563eb':'#6b7280',name=g?label:other;
 for(const [j,segment] of (isEducation?educationTimeSegments(results[g],true):[results[g].filter(p=>p.year<2024),results[g].filter(p=>p.year>=2024)]).entries()){
 if(!segment.length)continue;
 const x=segment.map(p=>p.year);
 const band=g?'rgba(37,99,235,0.15)':'rgba(107,114,128,0.14)';
 if(mode==='median'){
 traces.push({type:'scatter',mode:'lines',x,y:segment.map(p=>p.q1),line:{width:0},hoverinfo:'skip',showlegend:false,legendgroup:name});
 traces.push({type:'scatter',mode:'lines',x,y:segment.map(p=>p.q3),line:{width:0},fill:'tonexty',fillcolor:band,hoverinfo:'skip',showlegend:false,legendgroup:name});
 traces.push({type:'scatter',mode:'lines+markers',name,legendgroup:name,showlegend:j===0,x,y:segment.map(p=>p.median),customdata:segment.map(p=>[p.n,p.q1,p.q3,p.expected]),line:{color,width:2},marker:{color},connectgaps:false,error_y:{type:'data',symmetric:false,array:segment.map(p=>p.n?p.q3-p.median:0),arrayminus:segment.map(p=>p.n?p.median-p.q1:0),visible:isEducation?segment.length===1:j===1,color,thickness:1},hovertemplate:'År: %{x}<br>Median: %{y:.2f}<br>Q1: %{customdata[1]:.2f}<br>Q3: %{customdata[2]:.2f}<br>Giltiga DeSO: %{customdata[0]} av %{customdata[3]}<extra>'+name+'</extra>'});
 }else{
 traces.push({type:'scatter',mode:'lines+markers',name,legendgroup:name,showlegend:j===0,x,y:segment.map(p=>p.value),customdata:segment.map(p=>[p.n,p.expected,p.weight]),line:{color,width:2},marker:{color},connectgaps:false,hovertemplate:'År: %{x}<br>'+metric+': %{y:.2f}<br>Giltiga DeSO: %{customdata[0]} av %{customdata[1]}'+(mode==='weighted'?'<br>Viktunderlag: %{customdata[2]} personer':mode==='housingWeighted'?'<br>Nämnare: %{customdata[2]} bostäder':mode==='educationWeighted'||mode==='basWeighted'?'<br>Nämnare: %{customdata[2]} personer':'')+'<extra>'+name+'</extra>'});
 }
 }}
 if(token!==timeSeq)return;
 await Plotly.react('timePlot',traces,{margin:{l:85,r:20,t:50,b:70},xaxis:{title:'År',dtick:1},yaxis:{title:metric+' · '+title,automargin:true},legend:{orientation:'h'},shapes:[{type:'line',xref:'x',yref:'paper',x0:2023.5,x1:2023.5,y0:0,y1:1,line:{dash:'dot',color:'#9ca3af'}},...(isEducation?[{type:'line',xref:'x',yref:'paper',x0:2022.5,x1:2022.5,y0:0,y1:1,line:{dash:'dot',color:'#9ca3af'}}]:[])],annotations:[{x:2023.5,y:1,xref:'x',yref:'paper',text:'Ny DeSO-indelning',showarrow:false,yshift:12},...(isEducation?[{x:2022.5,y:1,xref:'x',yref:'paper',text:'25–64 → 25–65 år',showarrow:false,yshift:32}]:[])]},{responsive:true,displaylogo:false});
 if(isBasTime&&token===timeSeq)await renderBasReferenceTime(referenceResults,selected,label,title,kind,c,basShare,token);
 if(isEducation&&token===timeSeq)await renderEducationReferenceTime(referenceResults,selected,label,title,educationShare,token);
 if(token===timeSeq)$('timeInfo').textContent=(mode==='median'?'Median och kvartilintervall (Q1–Q3)':metric)+' · '+years.length+' år · '+label+((isBasTime||mode==='sum'||mode==='housingWeighted'||mode==='educationWeighted'||mode==='basWeighted')&&results.some(g=>g.some(p=>p.expected&&p.n<p.expected))?' · Ofullständig DeSO-täckning förekommer; se hover.':'');
 }catch(e){if(token===timeSeq){$('timeInfo').textContent=e.message;Plotly.purge('timePlot')}}finally{if(token===timeSeq)$('timeRun').disabled=false}
}

// The numeric trace retains its true diagonal; a separate neutral overlay
// colors self-comparisons without changing r, difference, or sample size.
function triangularCorrelationTraces(common,z,colorbar){
 const lower=z.map((row,i)=>row.map((v,j)=>j<=i?v:null));
 const diagonal=z.map((row,i)=>row.map((_,j)=>i===j?1:null));
 return [{...common,z:lower,opacity:1,showscale:true,colorbar},
 {type:'heatmap',x:common.x,y:common.y,z:diagonal,zmin:0,zmax:1,colorscale:[[0,'#b7bdc5'],[1,'#b7bdc5']],opacity:1,showscale:false,hoverinfo:'skip',hoverongaps:false}];
}
function pairCorrelation(a,b){
 let n=0,mx=0,my=0,xx=0,yy=0,xy=0;
 for(const [code,x] of a){if(!b.has(code))continue;const y=b.get(code);n++;const dx=x-mx,dy=y-my;mx+=dx/n;my+=dy/n;xx+=dx*(x-mx);yy+=dy*(y-my);xy+=dx*(y-my)}
 return {n,r:n>=3&&xx>0&&yy>0?Math.max(-1,Math.min(1,xy/Math.sqrt(xx*yy))):null};
}
let corrSeq=0;
let corrSelectedPair=null;
async function drawCorrelationPair(vars,xName,yName,year,selected,scope,token,measure,age,sex,scroll=false){
 if(token!==corrSeq)return;
 const x=vars.find(v=>v.name===xName),y=vars.find(v=>v.name===yName);if(!x||!y)return;
 corrSelectedPair=[xName,yName];
 if(scroll&&$('corrHistoryX')){$('corrHistoryX').value=xName;$('corrHistoryY').value=yName;invalidateCorrelationHistory();}
 const lookup=names[year>='2024'?'2025':'2018'];
 const groups=[[],[]];
 for(const [code,v] of x.values)if(y.values.has(code))groups[Number(code.startsWith(selected))].push({code,x:v,y:y.values.get(code)});
 const result=pairCorrelation(x.values,y.values);
 const label=v=>vars.find(item=>item.name===v)?.title|| (income.components.includes(v)?v+' · '+measure+' · '+sex:v.startsWith('Inkomstfördelning: ')?v:v+' · '+age+' (%)');
 $('corrPairTitle').textContent='Valt samband – '+year;
 $('corrPairInfo').textContent=referenceLabel(scope,selected)+' · Pearson r = '+(result.r===null?'ej definierad':fmt(result.r))+' · |r| = '+(result.r===null?'ej definierad':fmt(Math.abs(result.r)))+' · n = '+result.n;
 $('corrPairSection').hidden=false;
 const traces=groups.map((g,i)=>({type:'scattergl',mode:'markers',name:i?(municipalities.find(m=>m.value===selected)?.name||selected):referenceLabel(scope,selected,true),x:g.map(p=>p.x),y:g.map(p=>p.y),customdata:g.map(p=>[lookup[p.code]?.[0]||p.code,lookup[p.code]?.[1]||'',p.code]),hovertemplate:'%{customdata[0]} (DeSO)<br>%{customdata[1]} · %{customdata[2]}<br>X: %{x}<br>Y: %{y}<extra></extra>',marker:{color:i?'#2563eb':'#9ca3af',size:i?9:5,opacity:i?.95:.4}})).filter(t=>t.x.length);
 await Plotly.react('corrPairPlot',traces,{xaxis:{title:label(xName),automargin:true},yaxis:{title:label(yName),automargin:true},margin:{l:100,r:25,t:20,b:100},legend:{orientation:'h'}},{responsive:true,displaylogo:false});
 if(scroll&&token===corrSeq)$('corrPairSection').scrollIntoView({block:'start',behavior:'smooth'});
}
async function renderGeographicCorrelations(buildVars,year,selected,reference,absolute,token){
 const local=buildVars(code=>code.startsWith(selected));
 const other=buildVars(code=>!code.startsWith(selected)&&withinReference(code,reference,selected));
 const labels=local.map(v=>v.name),n=labels.length;
 const matrix=vars=>{
 const z=Array.from({length:n},()=>Array(n).fill(null)),counts=Array.from({length:n},()=>Array(n).fill(0));
 for(let i=0;i<n;i++)for(let j=i;j<n;j++){const p=pairCorrelation(vars[i].values,vars[j].values);z[i][j]=z[j][i]=p.r;counts[i][j]=counts[j][i]=p.n}
 return {z,counts};
 };
 const a=matrix(local),b=matrix(other);
 const convert=v=>v===null?null:absolute?Math.abs(v):v;
 const limit=absolute?1:2;
 const diff=a.z.map((row,i)=>row.map((v,j)=>v===null||b.z[i][j]===null?null:convert(v)-convert(b.z[i][j])));
 const name=municipalities.find(m=>m.value===selected)?.name||selected;
 $('corrGeoLocalTitle').textContent=name+' – '+year;
 $('corrGeoRefTitle').textContent=referenceLabel(reference,selected,true)+' – '+year;
 $('corrGeoInfo').textContent='Referensen exkluderar '+name+'. '+(absolute?'Differens: |r kommun| − |r referens|.':'Differens: r kommun − r referens.')+' Skillnaderna är deskriptiva, inte signifikanstestade.';
 const details=a.z.map((row,i)=>row.map((v,j)=>[v===null?'saknas':v.toFixed(3),b.z[i][j]===null?'saknas':b.z[i][j].toFixed(3),a.counts[i][j],b.counts[i][j]]));
 const diverging=[[0,'#b91c1c'],[.5,'#ffffff'],[1,'#2563eb']];
 for(const [id,z,difference] of [['corrGeoLocal',a.z.map(row=>row.map(convert)),false],['corrGeoRef',b.z.map(row=>row.map(convert)),false],['corrGeoDiff',diff,true]]){
 if(token!==corrSeq)return;
 const common={type:'heatmap',x:labels,y:labels,customdata:details,zmin:difference?-limit:absolute?0:-1,zmax:difference?limit:1,colorscale:!difference&&absolute?[[0,'#ffffff'],[1,'#2563eb']]:diverging,hoverongaps:false,hovertemplate:'%{y} × %{x}<br>Visat värde: %{z:.3f}<br>r kommun: %{customdata[0]} (n=%{customdata[2]})<br>r referens: %{customdata[1]} (n=%{customdata[3]})<extra></extra>'};
 await Plotly.react(id,triangularCorrelationTraces(common,z,{title:difference?(absolute?'Δ|r|':'Δr'):(absolute?'|r|':'r')}),{height:Math.max(650,n*31+300),margin:{l:290,r:65,t:20,b:300},xaxis:{tickangle:-60,automargin:true},yaxis:{autorange:'reversed',automargin:true}},{responsive:true,displaylogo:false});
 }
}
function correlationVariables(rows,std,qr,measure,age,within){
 const vars=income.components.map(c=>({name:c,values:new Map()}));
 const by=new Map(vars.map(v=>[v.name,v.values]));
 for(const [code,row] of Object.entries(rows)){if(!within(code))continue;for(const [component,values] of by){const v=row[incomeIndex(component,measure)];if(Number.isFinite(v))values.set(code,v)}}
 const start=standard.ages.indexOf(age)*3;
 for(let i=0;i<2;i++){const values=new Map();for(const [code,row] of Object.entries(std))if(within(code)&&Number.isFinite(row[start+i]))values.set(code,row[start+i]);vars.push({name:standard.measures[i].replace(', procent',''),values})}
 for(let i=0;i<quartiles.measures.length;i++){const values=new Map();for(const [code,row] of Object.entries(qr))if(within(code)&&Number.isFinite(row[i]))values.set(code,row[i]);vars.push({name:'Inkomstfördelning: '+quartiles.measures[i],values})}
 return vars;
 }

const corrDemoIds={age:'corrAgePlot',background:'corrBackgroundPlot',birth_region:'corrBirthPlot',civil_status:'corrCivilPlot',household:'corrHouseholdPlot'};
function corrDataset(){return $('corrDataset')?.value||'income'}
function corrDemoMode(){return $('corrDemoMeasure')?.value||'share'}
function corrHousingMode(){return $('corrHousingMeasure')?.value||'share'}
function corrEducationMode(){return $('corrEducationMeasure')?.value||'share'}
function corrBasMode(){return $('corrBasMeasure')?.value||'share'}
function corrBasAge(){return $('corrBasAge')?.value||'20-64'}
const corrHasBas=d=>['table','bas','basCombined'].includes(d);
const corrBasIds={status:'corrBasStatusPlot',industry:'corrBasIndustryPlot',sector:'corrBasSectorPlot'};
const corrHasIncome=d=>['income','combined','housingCombined','educationCombined','basCombined'].includes(d);
const corrHasDemo=d=>['table','demographic','combined','housingCombined','educationCombined','basCombined'].includes(d);
const corrHasHousing=d=>['table','housing','housingCombined','educationCombined','basCombined'].includes(d);
const corrHasEducation=d=>['table','education','educationCombined','basCombined'].includes(d);
function educationCorrelationDefs(mode){return [...(mode==='count'?['total']:[]),...educationSource(education.years.at(-1)).category_roles,'post_secondary'].map(role=>({role,name:'Utbildningsnivå: '+educationLabels[role]}));}
function housingCorrelationDefs(mode){return [...(mode==='count'?[housingTotalLabel]:[]),...housingSource(housing.years.at(-1)).categories].map(category=>({category,name:'Bostadsbestånd: '+category}));}
function demoCorrelationDefs(mode){
 return Object.entries(demographicTopics).flatMap(([topic,label])=>{
 const source=demographic.sources[topic];
 return source.categories.flatMap((c,i)=>{
 const total=i===source.total_index;
 if(total&&(mode==='share'||!['age','household'].includes(topic)))return [];
 return [{topic,category:c,name:label+': '+c,measure:mode==='share'?'Andel (%)':'Antal'}];
 });
 });
}
function correlationYears(dataset){
 const socioeconomic=income.years.filter(y=>standard.years.includes(y)&&quartiles.years.includes(y));
 const demoYears=demographic.sources.age.years.filter(y=>Object.values(demographic.sources).every(src=>src.years.includes(y)));
 const sets=[...(corrHasIncome(dataset)?[socioeconomic]:[]),...(corrHasDemo(dataset)?[demoYears]:[]),...(corrHasHousing(dataset)?[housing.years]:[]),...(corrHasEducation(dataset)?[education.years]:[]),...(corrHasBas(dataset)?[bas.years]:[])];
 return sets[0].filter(y=>sets.every(s=>s.includes(y))).slice().sort();
}
function updateCorrelationControls(initial=false){
 const dataset=corrDataset(),mode=corrDemoMode(),old=$('year').value,years=correlationYears(dataset);
 opts('year',years.slice().reverse(),years.includes(old)?old:years[years.length-1]);
 $('corrMeasure').disabled=!corrHasIncome(dataset);$('corrAge').disabled=!corrHasIncome(dataset);$('corrDemoMeasure').disabled=!corrHasDemo(dataset);$('corrHousingMeasure').disabled=!corrHasHousing(dataset);$('corrEducationMeasure').disabled=!corrHasEducation(dataset);
 for(const id of ['corrIncomeSection','corrStandardSection','corrQuartileSection'])$(id).hidden=!corrHasIncome(dataset);
 $('corrDemoSection').hidden=!corrHasDemo(dataset);
 $('corrHousingSection').hidden=!corrHasHousing(dataset);
 $('corrEducationSection').hidden=!corrHasEducation(dataset);
 $('corrBasSection').hidden=!corrHasBas(dataset);
 $('corrBasMeasure').disabled=!corrHasBas(dataset);$('corrBasAge').disabled=!corrHasBas(dataset);
 if(corrHasBas(dataset)){const ages=basAges.filter(a=>years.some(y=>basValidAge(a,y)));const prior=corrBasAge();opts('corrBasAge',ages.map(value=>({value,label:value.replace('-','–')+' år'})),ages.includes(prior)?prior:'20-64');}
 const labels=[...(corrHasIncome(dataset)?[...income.components,...standard.measures.slice(0,2).map(v=>v.replace(', procent','')),...quartiles.measures.map(v=>'Inkomstfördelning: '+v)]:[]),...(corrHasDemo(dataset)?demoCorrelationDefs(mode).map(v=>v.name):[]),...(corrHasHousing(dataset)?housingCorrelationDefs(corrHousingMode()).map(v=>v.name):[]),...(corrHasEducation(dataset)?educationCorrelationDefs(corrEducationMode()).map(v=>v.name):[]),...(corrHasBas(dataset)?basCorrelationDefs(corrBasMode()).map(v=>v.name):[])];
 for(const [id,fallback] of [['corrHistoryX',labels[0]],['corrHistoryY',corrHasIncome(dataset)?'nettoinkomst':labels[1]]]){
 const old=$(id).value;opts(id,labels,labels.includes(old)?old:fallback);
 }
 for(const [id,fallback] of [['corrHistoryFrom','2011'],['corrHistoryTo','2023']]){
 const old=$(id).value;opts(id,years,years.includes(old)?old:years.includes(fallback)?fallback:years[id==='corrHistoryFrom'?0:years.length-1]);
 }
 if(corrSelectedPair&&!corrSelectedPair.every(v=>labels.includes(v))){corrSelectedPair=null;$('corrPairSection').hidden=true;}
 updateSexFilter();
}
async function loadCorrelationVariables(year,sex,measure,age,dataset,mode,housingMode=corrHousingMode(),educationMode=corrEducationMode(),basMode=corrBasMode(),basAge=corrBasAge()){
 const jobs=[];
 if(corrHasIncome(dataset))jobs.push(Promise.all([load('data/'+encodeURIComponent(year+'-'+sex)+'.json'),load('data/standard-'+year+'.json'),load('data/quartiles-'+year+'.json')]).then(([rows,std,qr])=>correlationVariables(rows,std,qr,measure,age,()=>true)));
 if(corrHasDemo(dataset))jobs.push(Promise.all([load(demographicPath('age',year,sex)),load(demographicPath('household',year,'totalt'))]).then(([pop,house])=>demoCorrelationDefs(mode).map(v=>{
 const spec=demographicSpec(v.topic,v.category,v.measure,sex);
 return {name:v.name,topic:v.topic,title:spec.title,values:demographicValues(v.topic,spec,v.topic==='household'?house:pop)};
 })));
 if(corrHasHousing(dataset))jobs.push(load('data/housing-deso-'+year+'.json').then(rows=>{
 const source=housingSource(year),share=housingMode==='share';
 return housingCorrelationDefs(housingMode).map(v=>{
 const idx=v.category===housingTotalLabel?-1:source.categories.indexOf(v.category),values=new Map();
 if(idx<0&&v.category!==housingTotalLabel)throw Error('Okänd upplåtelseform');
 for(const [code,row] of Object.entries(rows)){const value=housingValue(row,idx,share);if(value!==null)values.set(code,value)}
 return {name:v.name,topic:'housing',title:v.category+' · '+(share?'Andel (%)':'Antal bostäder'),values};
 });
 }));
 if(corrHasEducation(dataset))jobs.push(load('data/education-deso-'+year+'.json').then(rows=>{
 const source=educationSource(year),share=educationMode==='share';
 return educationCorrelationDefs(educationMode).map(v=>{
 const values=new Map();for(const [code,row] of Object.entries(rows)){const value=educationValue(row,v.role,share,source);if(value!==null)values.set(code,value)}
 return {name:v.name,topic:'education',title:educationLabels[v.role]+' · '+(share?'Andel (%)':'Antal personer')+' · '+source.age_by_year[year]+' år',values};
 });
 }));
 if(corrHasBas(dataset))for(const kind of Object.keys(basThemes))jobs.push(load(basPath(kind,'deso',year)).then(pack=>basCorrelationVariables(pack,year,kind,basMode,sex,basAge)));
 return (await Promise.all(jobs)).flat();
}
function filterCorrelationVariables(vars,within){return vars.map(v=>({...v,values:new Map([...v.values].filter(([k])=>within(k)))}))}
let corrHistorySeq=0;
async function historyVariables(year,sex,measure,age,within){
 return filterCorrelationVariables(await loadCorrelationVariables(year,sex,measure,age,corrDataset(),corrDemoMode()),within);
}
function historyMatrix(vars){
 const n=vars.length,z=Array.from({length:n},()=>Array(n).fill(null)),counts=Array.from({length:n},()=>Array(n).fill(0));
 for(let i=0;i<n;i++)for(let j=i;j<n;j++){const p=pairCorrelation(vars[i].values,vars[j].values);z[i][j]=z[j][i]=p.r;counts[i][j]=counts[j][i]=p.n}
 return {labels:vars.map(v=>v.name),z,counts};
}
function invalidateCorrelationHistory(){
 corrHistorySeq++;
 if(!$('corrHistoryInfo'))return;
 $('corrHistoryRun').disabled=false;
 $('corrHistoryInfo').textContent='Beräkna historik för aktuella filter.';
 for(const id of ['corrHistoryPlot','corrHistoryStart','corrHistoryEnd','corrHistoryDiff','corrHistoryUp','corrHistoryDown'])if($(id).data)Plotly.purge(id);
}
async function renderCorrelationHistory(){
 const token=++corrHistorySeq,selected=$('focus').value,sex=$('sex').value,measure=$('corrMeasure').value,age=$('corrAge').value,reference=$('corrGeoReference').value,absolute=$('corrMode').value==='absolute';
 const from=$('corrHistoryFrom').value,to=$('corrHistoryTo').value;
 const xName=$('corrHistoryX').value,yName=$('corrHistoryY').value;
 const scope=$('corrHistoryScope').value;
 const dataset=corrDataset(),demoMode=corrDemoMode(),housingMode=corrHousingMode(),educationMode=corrEducationMode(),basMode=corrBasMode(),basAge=corrBasAge();
 const educationPair=[xName,yName].some(v=>v.startsWith('Utbildningsnivå: '));
 const years=correlationYears(dataset);
 const local=code=>code.startsWith(selected),other=code=>!local(code)&&withinReference(code,reference,selected);
 const within=scope==='local'?local:other;
 const name=municipalities.find(m=>m.value===selected)?.name||selected,refLabel=referenceLabel(reference,selected,true);
 const convert=v=>v===null?null:absolute?Math.abs(v):v;
 const rankStrength=v=>Math.abs(v);
 $('corrHistoryRun').disabled=true;
 $('corrHistoryInfo').textContent='Beräknar historik…';
 try{
 if(Number(from)>=Number(to))throw Error('Slutåret måste vara senare än startåret.');
 const series=[];
 const batchSize=corrHasBas(dataset)?1:3;
 for(let offset=0;offset<years.length;offset+=batchSize){
 if(token!==corrHistorySeq)return;
 const batch=await Promise.all(years.slice(offset,offset+batchSize).map(async year=>{
 const vars=await loadCorrelationVariables(year,sex,measure,age,dataset,demoMode,housingMode,educationMode,basMode,basAge);
 const by=new Map(vars.map(v=>[v.name,v.values]));
 const pair=predicate=>pairCorrelation(new Map([...by.get(xName)].filter(([k])=>predicate(k))),new Map([...by.get(yName)].filter(([k])=>predicate(k))));
 const entry={year:Number(year),local:pair(local),other:pair(other)};
 if(year===from||year===to){const filtered=vars.map(v=>({name:v.name,values:new Map([...v.values].filter(([k])=>within(k)))}));entry.matrix=historyMatrix(filtered);}
 return entry;
 }));
 if(token!==corrHistorySeq)return;
 series.push(...batch);
 $('corrHistoryInfo').textContent='Beräknar historik ('+series.length+'/'+years.length+')…';
 }
 const a=series.find(v=>v.year===Number(from)).matrix,b=series.find(v=>v.year===Number(to)).matrix;
 const labels=a.labels,n=labels.length,limit=absolute?1:2;
 const traces=[];
 for(const [key,label,color] of [['local',name,'#2563eb'],['other',refLabel,'#64748b']]){
 for(const [i,segment] of (educationPair?educationTimeSegments(series,true):[series.filter(v=>v.year<2024),series.filter(v=>v.year>=2024)]).entries()){
 if(!segment.length)continue;
 traces.push({type:'scatter',mode:'lines+markers',name:label,legendgroup:key,showlegend:i===0,x:segment.map(v=>v.year),y:segment.map(v=>convert(v[key].r)),customdata:segment.map(v=>[v[key].r,v[key].n]),connectgaps:false,line:{color},marker:{color},hovertemplate:'%{x}<br>Visat värde: %{y:.3f}<br>r: %{customdata[0]:.3f}<br>n: %{customdata[1]}<extra>'+label+'</extra>'});
 }}
 $('corrHistoryTitle').textContent='6. Korrelation över tid – '+xName+' × '+yName;
 await Plotly.react('corrHistoryPlot',traces,{xaxis:{dtick:1,title:'År'},yaxis:{range:[absolute?0:-1,1],title:absolute?'|Pearson r|':'Pearson r'},shapes:[{type:'line',xref:'x',yref:'paper',x0:2023.5,x1:2023.5,y0:0,y1:1,line:{dash:'dot',color:'#64748b'}},...(educationPair?[{type:'line',xref:'x',yref:'paper',x0:2022.5,x1:2022.5,y0:0,y1:1,line:{dash:'dot',color:'#64748b'}}]:[])],annotations:[{xref:'x',yref:'paper',x:2023.5,y:1,text:'Ny DeSO-indelning',showarrow:false,yshift:12},...(educationPair?[{xref:'x',yref:'paper',x:2022.5,y:1,text:'Ändrad åldersgrupp',showarrow:false,yshift:30}]:[])],margin:{l:70,r:30,t:65,b:60},legend:{orientation:'h'}},{responsive:true,displaylogo:false});
 if(token!==corrHistorySeq)return;
 const diff=a.z.map((row,i)=>row.map((v,j)=>v===null||b.z[i][j]===null?null:convert(b.z[i][j])-convert(v)));
 const details=a.z.map((row,i)=>row.map((v,j)=>[v===null?'saknas':v.toFixed(3),b.z[i][j]===null?'saknas':b.z[i][j].toFixed(3),a.counts[i][j],b.counts[i][j]]));
 const diverging=[[0,'#b91c1c'],[.5,'#ffffff'],[1,'#2563eb']];
 for(const [id,z,difference] of [['corrHistoryStart',a.z.map(row=>row.map(convert)),false],['corrHistoryEnd',b.z.map(row=>row.map(convert)),false],['corrHistoryDiff',diff,true]]){
 if(token!==corrHistorySeq)return;
 const common={type:'heatmap',x:labels,y:labels,customdata:details,zmin:difference?-limit:absolute?0:-1,zmax:difference?limit:1,colorscale:!difference&&absolute?[[0,'#ffffff'],[1,'#2563eb']]:diverging,hoverongaps:false,hovertemplate:'%{y} × %{x}<br>Visat värde: %{z:.3f}<br>r '+from+': %{customdata[0]} (n=%{customdata[2]})<br>r '+to+': %{customdata[1]} (n=%{customdata[3]})<extra></extra>'};
 await Plotly.react(id,triangularCorrelationTraces(common,z,{title:difference?(absolute?'Δ|r|':'Δr'):(absolute?'|r|':'r')}),{height:Math.max(650,n*31+300),margin:{l:290,r:65,t:20,b:300},xaxis:{tickangle:-60,automargin:true},yaxis:{autorange:'reversed',automargin:true}},{responsive:true,displaylogo:false});
 }
 const pairs=[];
 for(let i=0;i<n;i++)for(let j=i+1;j<n;j++){
 const v=a.z[i][j],w=b.z[i][j];if(v===null||w===null)continue;
 pairs.push({label:labels[i]+' × '+labels[j],value:rankStrength(w)-rankStrength(v),before:v,after:w,nBefore:a.counts[i][j],nAfter:b.counts[i][j]});
 }
 for(const [id,sign,color] of [['corrHistoryUp',1,'#2563eb'],['corrHistoryDown',-1,'#b91c1c']]){
 if(token!==corrHistorySeq)return;
 const items=pairs.filter(p=>sign*p.value>0).sort((a,b)=>sign*(b.value-a.value)||a.label.localeCompare(b.label,'sv')).slice(0,10);
 await Plotly.react(id,[{type:'bar',orientation:'h',x:items.map(p=>p.value),y:items.map(p=>p.label),customdata:items.map(p=>[p.before,p.after,p.nBefore,p.nAfter]),marker:{color},hovertemplate:'%{y}<br>Δ|r|: %{x:.3f}<br>r '+from+': %{customdata[0]:.3f} (n=%{customdata[2]})<br>r '+to+': %{customdata[1]:.3f} (n=%{customdata[3]})<extra></extra>'}],{height:Math.max(220,items.length*48+100),margin:{l:300,r:35,t:20,b:55},yaxis:{autorange:'reversed',automargin:true},xaxis:{title:'Förändring i |r|',range:sign>0?[0,1]:[-1,0]},annotations:items.length?[]:[{text:'Inga samband i denna riktning',xref:'paper',yref:'paper',x:.5,y:.5,showarrow:false}]},{responsive:true,displaylogo:false});
 }
 if(token!==corrHistorySeq)return;
 $('corrHistoryStartTitle').textContent=from;
 $('corrHistoryEndTitle').textContent=to;
 $('corrHistoryInfo').textContent=(scope==='local'?name:refLabel)+' · '+from+'–'+to+' · '+pairs.length+' jämförbara unika variabelpar. '+(Number(from)<2024&&Number(to)>=2024?'Varning: DeSO-indelningen ändrades mellan 2023 och 2024. ':'')+(corrHasEducation(dataset)&&Number(from)<2023&&Number(to)>=2023?'Varning: utbildningspopulationen ändrades från 25–64 till 25–65 år 2023. ':'')+(corrHasBas(dataset)?'BAS: samma statusålder '+basAge.replace('-','–')+' år alla år; näringsgren och sektor 15–74 år. Saknade värden ger luckor. ':'')+'Deskriptiva förändringar, inte signifikanstestade.';
 }catch(e){if(token===corrHistorySeq)$('corrHistoryInfo').textContent=e.message}
 finally{if(token===corrHistorySeq)$('corrHistoryRun').disabled=false}
}
async function renderCorrelation(){
 const token=++corrSeq,year=$('year').value,sex=$('sex').value,selected=$('focus').value,comparison=$('comparison').value;
 const scope=$('corrScope').value==='local'?'local':comparison;
 const within=code=>withinReference(code,scope,selected);
 const measure=$('corrMeasure').value,age=$('corrAge').value;
 $('corrInfo').textContent='Beräknar korrelationer…';
 try{
 const dataset=standalone==='correlation'?corrDataset():'income',demoMode=corrDemoMode();
 const allVars=await loadCorrelationVariables(year,sex,measure,age,dataset,demoMode);
 if(token!==corrSeq)return false;
 const buildVars=within=>filterCorrelationVariables(allVars,within);
 const vars=buildVars(within);
 const labels=vars.map(v=>v.name),z=[],counts=[];
 for(let i=0;i<vars.length;i++){z.push(Array(vars.length).fill(null));counts.push(Array(vars.length).fill(0))}for(let i=0;i<vars.length;i++)for(let j=i;j<vars.length;j++){const result=pairCorrelation(vars[i].values,vars[j].values);z[i][j]=z[j][i]=result.r;counts[i][j]=counts[j][i]=result.n}
 const name=municipalities.find(m=>m.value===selected)?.name||selected;
 $('corrTitle').textContent='Korrelationsmatris – '+year;
 $('corrInfo').textContent=referenceLabel(scope,selected)+(corrHasIncome(dataset)?' · '+measure+' · '+sex+' (inkomst) · '+age+' (ekonomisk standard) · Inkomstfördelning: samtliga personer':'')+(corrHasDemo(dataset)?' · Demografi: '+(demoMode==='share'?'andel (%)':'antal')+' · '+sex+' (hushåll: totalt)':'')+(corrHasHousing(dataset)?' · Bostadsbestånd: '+(corrHousingMode()==='share'?'andel (%)':'antal')+' · totalt':'')+(corrHasEducation(dataset)?' · Utbildningsnivå: '+(corrEducationMode()==='share'?'andel (%)':'antal')+' · '+educationSource(year).age_by_year[year]+' år · SCB '+educationSource(year).table:'')+(corrHasBas(dataset)?' · BAS: '+(corrBasMode()==='share'?'andel (%)':'antal')+' · '+sex+' · status '+corrBasAge().replace('-','–')+' år · näringsgren/sektor 15–74 år · SCB '+[...new Set(Object.keys(basThemes).map(k=>bas.packages['bas-'+k+'-deso-'+year].source))].join(' / '):'');
 const layoutFor=labels=>({height:Math.max(500,labels.length*31+300),margin:{l:290,r:65,t:20,b:300},xaxis:{tickangle:-60,automargin:true},yaxis:{autorange:'reversed',automargin:true}});
 const draw=async(id,indices)=>{
 const names=indices.map(i=>labels[i]);
 const absolute=$('corrMode').value==='absolute';
 const signed=indices.map(i=>indices.map(j=>z[i][j]));
 const values=signed.map(row=>row.map(v=>absolute&&v!==null?Math.abs(v):v));
 const ns=indices.map(i=>indices.map(j=>counts[i][j]));
 const common={type:'heatmap',x:names,y:names,customdata:ns,text:signed.map(row=>row.map(v=>v===null?'':v.toFixed(3))),zmin:absolute?0:-1,zmax:1,colorscale:absolute?[[0,'#ffffff'],[1,'#2563eb']]:[[0,'#b91c1c'],[.5,'#ffffff'],[1,'#2563eb']],hoverongaps:false,hovertemplate:'%{y} × %{x}<br>r: %{text}<br>'+(absolute?'|r|: %{z:.3f}<br>':'')+'n: %{customdata}<extra></extra>'};
 await Plotly.react(id,triangularCorrelationTraces(common,values,{title:absolute?'|Pearson r|':'Pearson r'}),layoutFor(names),{responsive:true,displaylogo:false});
 const gd=$(id);gd.dataset.sex=sex;gd.dataset.year=year;gd.dataset.correlationDataset=dataset;gd.dataset.corrScope=scope;gd.dataset.corrSelected=selected;if(corrHasBas(dataset)){gd.dataset.basMode=corrBasMode();gd.dataset.basAge=corrBasAge()}if(gd._corrClick)gd.removeListener('plotly_click',gd._corrClick);
 gd._corrClick=e=>{const p=e.points?.[0];if(p&&p.curveNumber!==1&&p.x!==p.y&&Number.isFinite(p.z))drawCorrelationPair(vars,p.x,p.y,year,selected,scope,token,measure,age,sex,true).catch(err=>{$('corrPairInfo').textContent=err.message})};gd.on('plotly_click',gd._corrClick);
 };
 if(standalone==='correlation'){
 const groups=[];
 if(corrHasIncome(dataset)){
 const n=income.components.length;
 groups.push(['corrIncomePlot',Array.from({length:n},(_,i)=>i)],['corrStandardPlot',[n,n+1]],['corrQuartilePlot',Array.from({length:quartiles.measures.length},(_,i)=>n+2+i)]);
 }
 if(corrHasDemo(dataset))for(const [topic,id] of Object.entries(corrDemoIds))groups.push([id,vars.flatMap((v,i)=>v.topic===topic?[i]:[])]);
 if(corrHasHousing(dataset))groups.push(['corrHousingPlot',vars.flatMap((v,i)=>v.topic==='housing'?[i]:[])]);
 if(corrHasEducation(dataset))groups.push(['corrEducationPlot',vars.flatMap((v,i)=>v.topic==='education'?[i]:[])]);
 if(corrHasBas(dataset))for(const [kind,id] of Object.entries(corrBasIds))groups.push([id,vars.flatMap((v,i)=>v.topic==='bas-'+kind?[i]:[])]);
 groups.push(['corrPlot',vars.map((v,i)=>i)]);
 for(const [id,indices] of groups){if(token!==corrSeq)return false;await draw(id,indices);}

 if($('corrGeoEnabled').checked&&token===corrSeq)await renderGeographicCorrelations(buildVars,year,selected,$('corrGeoReference').value,$('corrMode').value==='absolute',token);
 if(corrSelectedPair&&token===corrSeq)await drawCorrelationPair(vars,...corrSelectedPair,year,selected,scope,token,measure,age,sex);
 }else{
 // Retain original single-matrix data structure on the legacy pages for compatibility.
 await Plotly.react('corrPlot',[{type:'heatmap',x:labels,y:labels,z,customdata:counts,zmin:-1,zmax:1,colorscale:[[0,'#b91c1c'],[.5,'#ffffff'],[1,'#2563eb']],hoverongaps:false,hovertemplate:'%{y} × %{x}<br>r: %{z:.3f}<br>n: %{customdata}<extra></extra>',colorbar:{title:'Pearson r'}}],layoutFor(labels),{responsive:true,displaylogo:false});
 }

 }catch(e){if(token===corrSeq){$('corrInfo').textContent=e.message;for(const id of ['corrPlot','corrIncomePlot','corrStandardPlot','corrQuartilePlot','corrHousingPlot','corrEducationPlot',...Object.values(corrBasIds),...Object.values(corrDemoIds)])if($(id))Plotly.purge(id)}return false}
}

let extraSeq=0;
async function renderExtra(){
 if(!analysisAxes)return false;
 const token=++extraSeq,year=$('year').value,selected=$('focus').value,comparison=$('comparison').value;
 const within=code=>withinReference(code,comparison,selected);
 const name=municipalities.find(m=>m.value===selected)?.name||selected;
 const a=analysisAxes[$('boxAxis').value],records=axisRecords(a).filter(p=>within(p.region));
 const by=new Map();for(const p of records){const code=p.region.slice(0,4);if(!by.has(code))by.set(code,[]);by.get(code).push(p.value)}
 const others=[...by].filter(([code])=>code!==selected).sort((a,b)=>b[1].length-a[1].length||a[0].localeCompare(b[0])).slice(0,10);
 const groups=[['Jämförelseunderlag',records.map(p=>p.value),'#6b7280'],[name,by.get(selected)||[],'#2563eb'],...others.map(([code,v])=>[municipalities.find(m=>m.value===code)?.name||code,v,'#9ca3af'])].filter(g=>g[1].length);
 $('boxTitle').textContent='Kommunjämförelse – '+a.title+' ('+year+')';
 await Plotly.react('boxPlot',groups.map(([label,values,color])=>({type:'box',name:label+' (n='+values.length+')',y:values,marker:{color},boxpoints:'outliers',quartilemethod:'linear'})),{margin:{l:85,r:20,t:20,b:140},yaxis:{title:a.title,automargin:true},xaxis:{tickangle:-35,automargin:true},showlegend:false},{responsive:true,displaylogo:false});
 if(!dedicated||token!==extraSeq)return;
 const data=await load('data/standard-'+year+'.json');if(token!==extraSeq)return;
 const measure=Number($('ageMeasure').value), groupsAge=[[],[]], counts=[[],[]];
 for(let i=0;i<standard.ages.length;i++){
  const sums=[0,0],n=[0,0];
  for(const [code,row] of Object.entries(data)){if(!within(code))continue;const v=row[i*3+measure];if(!Number.isFinite(v))continue;const g=Number(code.startsWith(selected));sums[g]+=v;n[g]++}
  for(let g=0;g<2;g++){groupsAge[g].push(n[g]?sums[g]/n[g]:null);counts[g].push(n[g])}
 }
 $('ageTitle').textContent=standard.measures[measure]+' – åldersprofil ('+year+')';
 $('ageInfo').textContent='Antal giltiga DeSO i '+name+': '+standard.ages.map((a,i)=>a+' '+counts[1][i]).join(' · ');
 await Plotly.react('agePlot',groupsAge.map((v,i)=>({type:'bar',name:i?name:referenceLabel(comparison,selected,true),x:standard.ages,y:v,customdata:counts[i],marker:{color:i?'#2563eb':'#9ca3af'},hovertemplate:'%{x}<br>Medel: %{y:.2f} %<br>n: %{customdata}<extra></extra>'})).filter((_,i)=>counts[i].some(n=>n>0)),{barmode:'group',margin:{l:75,r:20,t:20,b:80},yaxis:{title:'Oviktat medel av DeSO-andelar (%)',rangemode:'tozero'},legend:{orientation:'h'}},{responsive:true,displaylogo:false});
}


// Preserve exact statistical coordinates; overlapping points share a complete area list.
function pointHover(id,groups,xKey,yKey,xLabel,yLabel){
 const selected=$('focus').value,byPosition=new Map();
 const key=(x,y)=>JSON.stringify([x,y]);
 for(const g of groups)for(const p of g){
  const k=key(p[xKey],p[yKey]);
  if(!byPosition.has(k))byPosition.set(k,[]);
  byPosition.get(k).push(p);
 }
 for(const list of byPosition.values())list.sort((a,b)=>Number(b.region.startsWith(selected))-Number(a.region.startsWith(selected))||a.region.localeCompare(b.region));
 const escape=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
 const texts=groups.map(g=>g.map(p=>{
  const list=byPosition.get(key(p[xKey],p[yKey])),local=list.filter(v=>v.region.startsWith(selected)),first=local[0]||p;
  return '<b>'+escape(first.regso)+' (RegSO)</b><br>Kommun: '+escape(first.kommun)+'<br>DeSO: '+escape(first.region)+'<br>'+escape(xLabel)+': '+fmt(p[xKey])+'<br>'+escape(yLabel)+': '+fmt(p[yKey])+(list.length>1?'<br><b>'+list.length+' DeSO på samma punkt</b> · '+local.length+' i vald kommun<br>Se fullständig lista under diagrammet':'');
 }));
 const panel=$(id+'Areas'),body=panel.querySelector('tbody'),heading=panel.querySelector('summary');
 function show(event){
  const hit=event.points?.[0];if(!hit)return;
  const list=byPosition.get(key(hit.x,hit.y));if(!list)return;
  heading.textContent=list.length+' DeSO på punkten · '+xLabel+': '+fmt(hit.x)+' · '+yLabel+': '+fmt(hit.y);
  const fragment=document.createDocumentFragment();
  for(const p of list){const tr=document.createElement('tr');if(p.region.startsWith(selected))tr.className='local';
   for(const v of [p.regso,p.kommun,p.region,fmt(p[xKey]),fmt(p[yKey])]){const td=document.createElement('td');td.textContent=v;tr.append(td)}fragment.append(tr)}
  body.replaceChildren(fragment);panel.open=true;
 }
 function bind(){
  const gd=$(id);if(gd._areaHover){gd.removeListener('plotly_hover',gd._areaHover);gd.removeListener('plotly_click',gd._areaHover)}
  gd._areaHover=show;gd.on('plotly_hover',show);gd.on('plotly_click',show);
  body.replaceChildren();heading.textContent='Hovra eller klicka på en punkt för att se DeSO och RegSO';panel.open=false;
  const headers=panel.querySelectorAll('th');headers[3].textContent=xLabel;headers[4].textContent=yLabel;
 }
 return {texts,bind};
}

function axisRecords(a){
 const year=$('year').value, lookup=names[year>='2024'?'2025':'2018'];
 return [...a.values].map(([region,value])=>({region,value,regso:lookup[region]?.[0]||region,kommun:lookup[region]?.[1]||region.slice(0,4)}));
}
function distributionBins(records,selected){
 if(!records.length)return {centers:[],width:1,other:[],local:[],otherN:0,localN:0};
 let lo=Math.min(...records.map(p=>p.value)),hi=Math.max(...records.map(p=>p.value));
 const count=hi===lo?1:Math.min(30,Math.max(5,Math.ceil(Math.sqrt(records.length))));
 const width=hi===lo?1:(hi-lo)/count;
 if(hi===lo)lo-=0.5;
 const bins=[Array(count).fill(0),Array(count).fill(0)], totals=[0,0];
 for(const p of records){const g=Number(p.region.startsWith(selected));const i=Math.max(0,Math.min(count-1,Math.floor((p.value-lo)/width)));bins[g][i]++;totals[g]++}
 return {centers:Array.from({length:count},(_,i)=>lo+(i+.5)*width),width,other:bins[0].map(v=>totals[0]?100*v/totals[0]:0),local:bins[1].map(v=>totals[1]?100*v/totals[1]:0),otherN:totals[0],localN:totals[1]};
}
async function renderDistributions(){
 if(!analysisAxes)return;
 const selected=$('focus').value,comparison=$('comparison').value,municipality=municipalities.find(m=>m.value===selected)?.name||selected;
 const h=analysisAxes[$('histAxis').value],r=analysisAxes[$('rankAxis').value];
 const records=axisRecords(h).filter(p=>withinReference(p.region,comparison,selected));
 const b=distributionBins(records,selected);
 $('histTitle').textContent='Fördelning per DeSO – '+h.title+' ('+$('year').value+')';
 const otherLabel=referenceLabel(comparison,selected,true);
 const traces=[{type:'bar',name:otherLabel+' (n='+b.otherN+')',x:b.centers,y:b.other,width:b.width,marker:{color:'#9ca3af'},opacity:.65},{type:'bar',name:municipality+' (n='+b.localN+')',x:b.centers,y:b.local,width:b.width,marker:{color:'#2563eb'},opacity:.65}].filter((_,i)=>i?b.localN:b.otherN);
 await Plotly.react('histPlot',traces,{barmode:'overlay',margin:{l:65,r:20,t:20,b:100},xaxis:{title:h.title,automargin:true},yaxis:{title:'Andel DeSO (%)'},legend:{orientation:'h'}},{responsive:true,displaylogo:false});
 const dir=$('rankOrder').value==='asc'?1:-1;
 const ranked=axisRecords(r).sort((a,b)=>dir*(a.value-b.value)||a.region.localeCompare(b.region));
 let rank=0,previous;
 ranked.forEach((p,i)=>{if(i===0||p.value!==previous)rank=i+1;p.rank=rank;previous=p.value});
 const local=ranked.filter(p=>p.region.startsWith(selected));
 $('rankTitle').textContent='Nationell ranking – '+r.title+' ('+$('year').value+')';
 $('rankInfo').textContent=municipality+': '+local.length+' av '+ranked.length+' DeSO med giltigt värde.';
 const groups=[ranked.filter(p=>!p.region.startsWith(selected)),local];
 const rankHover=pointHover('rankPlot',groups,'rank','value','Placering',r.title);
 await Plotly.react('rankPlot',groups.map((g,i)=>({type:'scattergl',mode:'markers',name:i?municipality:'Övriga Sverige',x:g.map(p=>p.rank),y:g.map(p=>p.value),customdata:g.map(p=>[p.regso,p.kommun,p.region]),hovertext:rankHover.texts[i],hovertemplate:'%{hovertext}<extra></extra>',hoverlabel:{bgcolor:'#ffffff',font:{color:'#17283c'},bordercolor:'#64748b'},marker:{color:i?'#2563eb':'#9ca3af',size:i?9:4,opacity:i?.95:.35}})),{margin:{l:85,r:20,t:20,b:70},xaxis:{title:'Nationell placering (1 = '+(dir===1?'lägst':'högst')+')'},yaxis:{title:r.title,automargin:true},legend:{orientation:'h'},hovermode:'closest'},{responsive:true,displaylogo:false});
 rankHover.bind();
}

let municipalities=[], page=0, sortKey='regso', sortDir=1, ready=false;
const fmt=v=>Number.isFinite(v)?v.toLocaleString('sv-SE',{maximumFractionDigits:2}):'–';
function closeMunicipality(){
 $('focusList').hidden=true;$('focusSearch').setAttribute('aria-expanded','false');
 $('focusSearch').value=municipalities.find(m=>m.value===$('focus').value)?.label||'';
}
function municipalityOptions(all=false){
 const selected=$('focus').value,q=all?'':$('focusSearch').value.toLocaleLowerCase('sv-SE');
 const choices=municipalities.filter(v=>v.label.toLocaleLowerCase('sv-SE').includes(q)||v.value.includes(q));
 const list=$('focusList');list.replaceChildren(...choices.map(v=>{
 const el=document.createElement('button');el.type='button';el.setAttribute('role','option');el.setAttribute('aria-selected',String(v.value===selected));el.textContent=v.label;
 el.onclick=()=>{$('focus').value=v.value;closeMunicipality();$('focus').dispatchEvent(new Event('change'));};return el;
 }));
 list.hidden=false;$('focusSearch').setAttribute('aria-expanded','true');
}

function regression(p){
 const n=p.length;if(n<2)return null;
 const mx=p.reduce((s,v)=>s+v.x,0)/n,my=p.reduce((s,v)=>s+v.y,0)/n;
 let xx=0,yy=0,xy=0,lo=Infinity,hi=-Infinity;
 for(const v of p){const dx=v.x-mx,dy=v.y-my;xx+=dx*dx;yy+=dy*dy;xy+=dx*dy;lo=Math.min(lo,v.x);hi=Math.max(hi,v.x)}
 if(xx===0||yy===0)return null;
 const slope=xy/xx,intercept=my-slope*mx,r=Math.max(-1,Math.min(1,xy/Math.sqrt(xx*yy)));
 return {n,r,r2:r*r,slope,intercept,lo,hi};
}
function renderTable(){
 const selected=$('focus').value, data=points.filter(p=>$('tableScope').value==='all'||p.region.startsWith(selected));
 data.sort((a,b)=>sortDir*(typeof a[sortKey]==='number'?a[sortKey]-b[sortKey]:String(a[sortKey]).localeCompare(String(b[sortKey]),'sv'))||a.region.localeCompare(b.region));
 const max=Math.max(0,Math.ceil(data.length/100)-1);page=Math.min(max,page);
 const cols=[['regso','RegSO-namn'],['kommun','Kommun'],['region','DeSO'],['x',points[0]?.x_variable||'X'],['y',points[0]?.y_variable||'Y']];
 const head=document.createElement('tr');
 for(const [key,label] of cols){const th=document.createElement('th'),b=document.createElement('button');b.textContent=label+(sortKey===key?(sortDir===1?' ↑':' ↓'):' ↕');th.setAttribute('aria-sort',sortKey===key?(sortDir===1?'ascending':'descending'):'none');b.onclick=()=>{sortDir=sortKey===key?-sortDir:1;sortKey=key;page=0;renderTable()};th.append(b);head.append(th)}
 $('valuesTable').tHead.replaceChildren(head);
 const body=document.createDocumentFragment();
 for(const p of data.slice(page*100,page*100+100)){const tr=document.createElement('tr');if(p.region.startsWith(selected))tr.className='local';for(const [key] of cols){const td=document.createElement('td');td.textContent=typeof p[key]==='number'?fmt(p[key]):p[key];tr.append(td)}body.append(tr)}
 $('valuesTable').tBodies[0].replaceChildren(body);
 $('tableStatus').textContent=data.length?('Visar '+(page*100+1)+'–'+Math.min(data.length,(page+1)*100)+' av '+data.length+' områden'):'Inga områden';
 $('prevPage').disabled=page===0;$('nextPage').disabled=page>=max;
}
if($('focusSearch')&&$('focusList')&&$('focusToggle')){
$('focusSearch').oninput=()=>municipalityOptions();
$('focusSearch').onfocus=()=>{$('focusSearch').select();municipalityOptions(true)};
$('focusToggle').onclick=()=>{if(!$('focusList').hidden)closeMunicipality();else{$('focusSearch').focus();municipalityOptions(true)}};
$('focusSearch').onkeydown=e=>{if(e.key==='Escape'){closeMunicipality();e.preventDefault()}else if(e.key==='ArrowDown'){municipalityOptions();$('focusList').querySelector('button')?.focus();e.preventDefault()}else if(e.key==='Enter'){ $('focusList').querySelector('button')?.click();e.preventDefault()}};
document.addEventListener('click',e=>{if(!e.target.closest('.municipality-combo'))closeMunicipality()});
$('focusList').addEventListener('keydown',e=>{if(e.key==='Escape'){closeMunicipality();$('focusSearch').focus();closeMunicipality()}else if(e.key==='ArrowDown'||e.key==='ArrowUp'){const next=e.key==='ArrowDown'?e.target.nextElementSibling:e.target.previousElementSibling;next?.focus();e.preventDefault()}});

}
if($('tableScope'))$('tableScope').onchange=()=>{page=0;renderTable()};
if($('prevPage'))$('prevPage').onclick=()=>{page--;renderTable()};
if($('nextPage'))$('nextPage').onclick=()=>{page++;renderTable()};
if($('regression'))$('regression').onchange=()=>{if(ready)render()};

const annualStatisticPath=path=>/^data\/(?:standard-|quartiles-|demographic-|household-|housing-deso-|education-(?:deso|reference|regso)-|bas-(?:status|industry|sector)-(?:deso|regso|reference)-|bas-rates-)?\d{4}(?:-[^.]+)?\.json$/.test(path);
async function fetchStatisticJSON(path,signal){
 if(annualStatisticPath(path)&&typeof DecompressionStream==='function'){
 const response=await fetch(path.replace(/\.json$/,'.bin'),{signal});
 if(!response.ok)throw Error('Data saknas: '+path);
 return new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).json();
 }
 const response=await fetch(path,{signal});
 if(!response.ok)throw Error('Data saknas: '+path);
 return response.json();
}
async function load(path){
 if(!cache.has(path)){const p=fetchStatisticJSON(path);cache.set(path,p);p.catch(()=>{if(cache.get(path)===p)cache.delete(path)})}
 const result=cache.get(path);if(/^data\/(?:standard-|quartiles-|demographic-|household-|housing-deso-|education-(?:deso|reference|regso)-|bas-(?:status|industry|sector)-(?:deso|regso|reference)-|bas-rates-)?\d{4}(?:-[^.]+)?\.json$/.test(path)){cache.delete(path);cache.set(path,result);const annual=[...cache.keys()].filter(k=>/^data\/(?:standard-|quartiles-|demographic-|household-|housing-deso-|education-(?:deso|reference|regso)-|bas-(?:status|industry|sector)-(?:deso|regso|reference)-|bas-rates-)?\d{4}(?:-[^.]+)?\.json$/.test(k));while(annual.length>(standalone==='correlation-table'?9:standalone==='correlation'&&corrDataset()==='basCombined'?10:standalone==='correlation'&&corrDataset()==='educationCombined'?7:6))cache.delete(annual.shift())}return result
}
function opts(id,values,selected){$(id).replaceChildren(...values.map(v=>new Option(v.label??v,v.value??v)));if(selected&&values.some(v=>(v.value??v)===selected))$(id).value=selected}
const demographicTopics={age:'Ålder och folkmängd',background:'Svensk/utländsk bakgrund',birth_region:'Födelseregion',civil_status:'Civilstånd',household:'Hushållstyp'};
const isDemographic=src=>Object.hasOwn(demographicTopics,src);
function axisSource(a){const src=$(a+'s')?.value;return src==='demography'?$(a+'Topic')?.value||'age':src}
function installDemographicTopic(a){
 const source=$(a+'s'),wrap=document.createElement('label'),select=document.createElement('select');
 wrap.id=a+'TopicWrap';wrap.textContent='Demografiskt tema';wrap.style.display='none';
 select.id=a+'Topic';select.disabled=true;wrap.append(select);source.closest('label').after(wrap);
 opts(select.id,Object.entries(demographicTopics).map(([value,label])=>({value,label})),a==='x'?'age':'background');
}
function syncDemographicTopic(a){
 const active=$(a+'s')?.value==='demography',wrap=$(a+'TopicWrap'),select=$(a+'Topic');
 if(wrap){wrap.style.display=active?'':'none';select.disabled=!active;}
}
const axisHasSex=a=>isBas(axisSource(a))||axisSource(a)==='income'||(isDemographic(axisSource(a))&&axisSource(a)!=='household');
function demographicSpec(src,c,m,sex){
 const source=demographic.sources[src],idx=source.categories.indexOf(c),group=src==='household'?'totalt':sex;
 if(idx<0)throw Error('Okänd demografisk variabel');
 return {source,idx,group,share:m==='Andel (%)',title:demographicTopics[src]+' – '+c+' · '+(m==='Andel (%)'?'Andel (%)':src==='household'?'Antal hushåll':'Antal personer')+(src==='household'?'':' · '+group)};
}
function demographicPath(src,year,sex){return 'data/'+(src==='household'?'household-'+year:'demographic-'+encodeURIComponent(year+'-'+sex))+'.json'}
function demographicValues(src,spec,pack){
 const {source,idx,share}=spec,values=new Map();
 for(const [code,row] of Object.entries(src==='household'?pack:pack.rows)){
 const total=src==='household'?row[source.total_index]:src==='age'?row.age[source.total_index]:Object.hasOwn(pack.total_overrides[code]||{},src)?pack.total_overrides[code][src]:row.age[demographic.sources.age.total_index];
 const v=src==='household'?row[idx]:src==='age'?row.age[idx]:idx===source.total_index?total:row[src][idx-(idx>source.total_index?1:0)];
 if(Number.isFinite(v)&&(!share||(Number.isFinite(total)&&total>0)))values.set(code,share?100*v/total:v);
 }
 return values;
}
function updateDemographicMeasure(a){
 const src=axisSource(a);if(!isDemographic(src))return;
 const source=demographic.sources[src],total=source.categories[source.total_index],m=$(a+'m'),old=m.value;
 const options=$(a+'c').value===total?['Antal']:['Antal','Andel (%)'];
 opts(a+'m',options,options.includes(old)?old:options[0]);m.disabled=options.length===1;
}
const housingTotalLabel='Totalt antal bostäder';
function housingSource(year){
 const source=Object.entries(housing.sources).find(([,v])=>v.years.includes(String(year)));
 if(!source)throw Error('Bostadsstatistik saknas för '+year);
 return {table:source[0],...source[1]};
}
function housingTotal(row){
 return row.length===4&&row.every(v=>Number.isFinite(v)&&v>=0)?row.reduce((s,v)=>s+v,0):null;
}
function housingValue(row,idx,share){
 const total=housingTotal(row),v=idx===-1?total:row[idx];
 if(!Number.isFinite(v)||share&&(!(total>0)))return null;
 return share?100*v/total:v;
}
function updateHousingMeasure(a){
 if(axisSource(a)!=='housing')return;
 const m=$(a+'m'),old=m.value,options=$(a+'c').value===housingTotalLabel?['Antal bostäder']:['Antal bostäder','Andel (%)'];
 opts(a+'m',options,options.includes(old)?old:options[0]);m.disabled=options.length===1;
}
const educationLabels={total:'Totalt antal personer',pre_secondary:'Förgymnasial utbildning',secondary:'Gymnasial utbildning',post_secondary_short:'Eftergymnasial utbildning, kortare än 3 år',post_secondary_long:'Eftergymnasial utbildning, 3 år eller mer',unknown:'Uppgift om utbildningsnivå saknas',post_secondary:'Eftergymnasial utbildning totalt'};
function educationSource(year){
 const entry=Object.entries(education.sources).find(([,v])=>v.years.includes(String(year)));
 if(!entry)throw Error('Utbildningsstatistik saknas för '+year);
 return {table:entry[0],...entry[1]};
}
function educationValue(row,role,share,source){
 const roles=source.category_roles;
 const complete=Array.isArray(row)&&row.length===roles.length&&row.every(v=>Number.isFinite(v)&&v>=0);
 const total=complete?row.reduce((a,b)=>a+b,0):null;
 const at=r=>row?.[roles.indexOf(r)];
 const short=at('post_secondary_short'),long=at('post_secondary_long');
 const value=role==='total'?total:role==='post_secondary'?(Number.isFinite(short)&&Number.isFinite(long)?short+long:null):at(role);
 if(!Number.isFinite(value)||value<0||share&&!(total>0))return null;
 return share?100*value/total:value;
}
function updateEducationMeasure(a){
 if(axisSource(a)!=='education')return;
 const m=$(a+'m'),old=m.value,options=$(a+'c').value==='total'?['Antal personer']:['Antal personer','Andel (%)'];
 opts(a+'m',options,options.includes(old)?old:options[0]);m.disabled=options.length===1;
}
function updateAvailableYears(initial=false){
 if(!demoPage&&!housingPage&&!educationPage&&!basPage&&!standalone)return;
 if(standalone==='correlation')return;
 const sources=(standalone?['x']:['x','y']).map(a=>axisSource(a));
 const yearsFor=src=>isBas(src)?bas.years:src==='education'?education.years:src==='housing'?housing.years:isDemographic(src)?demographic.sources[src].years:src==='income'?income.years:src==='standard'?standard.years:quartiles.years;
 const years=yearsFor(sources[0]).filter(y=>sources.every(src=>yearsFor(src).includes(y))).slice().sort().reverse();
 const old=$('year').value;
 opts('year',years,initial&&(demoPage||housingPage||educationPage||basPage||(standalone==='map'||standalone==='time')&&(sources[0]==='education'||isBas(sources[0])))?years[0]:years.includes(old)?old:years[0]);
}
function updateSexFilter(){
 const el=$('sex'),label=el.closest('label').querySelector('span');
 const correlation=standalone==='correlation';
 const x=axisHasSex('x'),y=axisHasSex('y');
 const enabled=correlation?corrHasIncome(corrDataset())||corrHasDemo(corrDataset())||corrHasBas(corrDataset()):x||y||basPage;
 const old=el.value;
 const values=enabled?income.sexes:['totalt'];
 const display=v=>({value:v,label:v==='totalt'?'Totalt':v.charAt(0).toUpperCase()+v.slice(1)});
 if(JSON.stringify([...el.options].map(o=>o.value))!==JSON.stringify(values)||el.options[0]?.text!==display(values[0]).label)opts('sex',values.map(display),values.includes(old)?old:'totalt');
 el.disabled=!enabled;
 label.textContent=correlation?(!enabled?'Kön (saknar könsuppdelning)':corrDataset()==='income'?'Kön (inkomststruktur)':corrDataset()==='demographic'?'Kön (demografi)':corrDataset()==='bas'?'Kön (arbetsmarknad)':corrDataset()==='basCombined'?'Kön (inkomst, demografi och arbetsmarknad)':'Kön (inkomststruktur och demografi)'):standalone?(x?'Kön':'Kön (saknar könsuppdelning)'):x&&y?'Kön':x?'Kön (bara X-axel)':y?'Kön (bara Y-axel)':'Kön (saknar könsuppdelning)';
 label.title=correlation?'Påverkar inkomststruktur, könsuppdelad demografi och arbetsmarknad; övriga källor avser totalt.':enabled?'Kön påverkar valda könsuppdelade variabler; hushåll avser alltid totalt.':'Valda variabler saknar könsuppdelning. Totalt används.';
}
function configure(a,initial=false){
 syncDemographicTopic(a);
 const isStandard=axisSource(a)==='standard',isQuartiles=axisSource(a)==='quartiles';
 const c=$(a+'c'),m=$(a+'m'),age=$(a+'a');
 const oldC=c.value,oldM=m.value,oldA=age.value;
 const src=axisSource(a);
 if(isBas(src)){configureBas(a,initial);return;}
 if(src==='education'){
 const source=educationSource(education.years.at(-1));
 opts(a+'c',['total',...source.category_roles,'post_secondary'].map(value=>({value,label:educationLabels[value]})),initial||(standalone==='map'||standalone==='time')&&!Object.hasOwn(educationLabels,oldC)?(a==='x'?'post_secondary':'total'):oldC);
 opts(a+'a',[{value:'education',label:'25–64 / 25–65 år'}],'education');age.disabled=true;
 opts(a+'m',['Antal personer','Andel (%)'],(initial&&a==='x'||(standalone==='map'||standalone==='time')&&!Object.hasOwn(educationLabels,oldC))?'Andel (%)':oldM);updateEducationMeasure(a);c.style.backgroundColor='';updateSexFilter();return;
 }
 if(src==='housing'){
 const cats=housingSource(housing.years.at(-1)).categories;
 opts(a+'c',[housingTotalLabel,...cats],initial?(a==='x'?'hyresrätt':housingTotalLabel):oldC);
 opts(a+'a',standard.ages,'totalt ålder');age.disabled=true;
 opts(a+'m',['Antal bostäder','Andel (%)'],initial&&a==='x'?'Andel (%)':oldM);updateHousingMeasure(a);c.style.backgroundColor='';updateSexFilter();return;
 }
 if(isDemographic(src)){
 const source=demographic.sources[src];
 opts(a+'c',source.categories.filter((v,i)=>src==='age'||src==='household'||i!==source.total_index),oldC);
 opts(a+'a',standard.ages,'totalt ålder');age.disabled=true;
 opts(a+'m',['Antal','Andel (%)'],oldM);updateDemographicMeasure(a);c.style.backgroundColor='';
 updateSexFilter();return;
 }
 opts(a+'a',standard.ages,oldA||'totalt ålder');age.disabled=!isStandard;
 if(isQuartiles){opts(a+'c',quartiles.measures,quartiles.measures.includes(oldC)?oldC:quartiles.measures[a==='x'?4:5]);opts(a+'m',['Enligt variabel']);m.disabled=true}
 else if(isStandard){opts(a+'c',standard.measures,initial?(a==='x'?standard.measures[0]:standard.measures[1]):oldC);opts(a+'m',['Enligt variabel']);m.disabled=true}
 else{opts(a+'c',income.components,initial?(a==='x'?'löneinkomst':'nettoinkomst'):oldC);opts(a+'m',income.measures,oldM==='Enligt variabel'||!oldM?'Medelvärde för samtliga, tkr':oldM);m.disabled=false}
 {
 const count='Antal personer totalt';
 if(!isStandard&&!isQuartiles){
 const option=new Option(count,count);c.append(option);
 if(oldC===count||oldM===count)c.value=count;
 if(oldM===count)m.value='Medelvärde för samtliga, tkr';
 for(const o of [...m.options])if(o.value===count)o.remove();
 }
 if(oldC===count)c.value=count;
 for(const o of c.options)if(o.value===count)o.style.backgroundColor='#e5f3e5';
 updatePersonCountStyle(a);
 }
 updateSexFilter();
}
function updatePersonCountStyle(a){
 const c=$(a+'c'),m=$(a+'m');if(!c||!m)return;
 const count=c.value==='Antal personer totalt';
 c.style.backgroundColor=count?'#e5f3e5':'';
 if(axisSource(a)==='income'){
 if(count){if(![...m.options].some(o=>o.value==='Enligt variabel'))m.append(new Option('Enligt variabel','Enligt variabel'));m.value='Enligt variabel';m.disabled=true}
 else{if(m.value==='Enligt variabel')m.value='Medelvärde för samtliga, tkr';for(const o of [...m.options])if(o.value==='Enligt variabel')o.remove();m.disabled=false;}
 }
}
async function axis(a,year,sex){
 const src=axisSource(a),c=$(a+'c').value,m=$(a+'m').value,age=$(a+'a').value;
 if(isBas(src))return basAxis(a,year,sex);
 if(src==='education'){
 const source=educationSource(year),share=m==='Andel (%)',rows=await load('data/education-deso-'+year+'.json'),values=new Map();
 for(const [code,row] of Object.entries(rows)){const v=educationValue(row,c,share,source);if(v!==null)values.set(code,v);}
 return {values,title:educationLabels[c]+' · '+m+' · '+source.age_by_year[year]+' år',source:source.table,group:'Totalt'};
 }
 if(src==='housing'){
 const source=housingSource(year),idx=c===housingTotalLabel?-1:source.categories.indexOf(c),share=m==='Andel (%)';
 if(idx<0&&c!==housingTotalLabel)throw Error('Okänd upplåtelseform');
 const rows=await load('data/housing-deso-'+year+'.json'),values=new Map();
 for(const [code,row] of Object.entries(rows)){const v=housingValue(row,idx,share);if(v!==null)values.set(code,v);}
 return {values,title:c+' · '+m,source:source.table,group:'Totalt'};
 }
 if(isDemographic(src)){
 const spec=demographicSpec(src,c,m,sex),pack=await load(demographicPath(src,year,spec.group));
 return {values:demographicValues(src,spec,pack),title:spec.title,source:spec.source.table,group:spec.group};
 }
 const values=new Map();
 if(src==='quartiles'){
 const idx=quartiles.measures.indexOf(c),rows=await load('data/quartiles-'+year+'.json');
 for(const [code,row] of Object.entries(rows))if(Number.isFinite(row[idx]))values.set(code,row[idx]);
 return {values,title:c+' · Inkomstfördelning',source:'TAB6684',group:'Samtliga'};
 }
 if(src==='standard'){
 const idx=standard.ages.indexOf(age)*3+standard.measures.indexOf(c);
 const rows=await load('data/standard-'+year+'.json');
 for(const [code,row] of Object.entries(rows)){if(Number.isFinite(row[idx]))values.set(code,row[idx])}
 return {values,title:c+' · '+age,source:'TAB6685',group:age}
 }
 const rows=await load('data/'+encodeURIComponent(year+'-'+sex)+'.json');
 const isCount=c==='Antal personer totalt';
 const idx=isCount?incomeIndex('nettoinkomst','Antal personer totalt'):incomeIndex(c,m);for(const [code,row] of Object.entries(rows)){if(Number.isFinite(row[idx]))values.set(code,row[idx])}
 return {values,title:isCount?c+' · '+sex:c+' · '+m+' · '+sex,source:'TAB6683',group:sex}
}
let lockedRanges=null,renderedAxisKey=null,scatterUpdating=false;
function axisKey(){
 return JSON.stringify(['xs','xTopic','xa','xc','xm','ys','yTopic','ya','yc','ym'].map(id=>$(id).value));
}
function currentRanges(){
 const layout=$('plot')._fullLayout;
 const x=layout?.xaxis?.range,y=layout?.yaxis?.range;
 return x?.length===2&&y?.length===2&&[...x,...y].every(Number.isFinite)?{x:[...x],y:[...y]}:null;
}
function unlockAxes(message='Spridningsdiagrammets X- och Y-skala.'){
 lockedRanges=null;$('axisLock').checked=false;$('axisLockInfo').textContent=message;
}
if($('axisLock'))$('axisLock').onchange=()=>{
 if($('axisLock').checked){
  lockedRanges=currentRanges();
  if(!lockedRanges){unlockAxes();return}
  $('axisLockInfo').textContent='Låst till nuvarande skala. Värden utanför intervallet kan döljas.';
  Plotly.relayout('plot',{'xaxis.range':lockedRanges.x,'yaxis.range':lockedRanges.y,'xaxis.autorange':false,'yaxis.autorange':false});
 }else{
  unlockAxes();Plotly.relayout('plot',{'xaxis.autorange':true,'yaxis.autorange':true});
 }
};

// Cache only successfully rendered chart groups. A superseded or failed run never marks a group current.
const chartStates=new Map();
let lastInlineTimeKey=null,lastInlineMapKey=null;
const filterKey=(...ids)=>JSON.stringify(ids.map(id=>$(id)?.value??null));
const axisFilterKey=a=>filterKey('year',a+'s',a+'Topic',a+'c',a+'m',a+'a',axisHasSex(a)?'sex':null);
async function chartGroup(name,key,work){
 const previous=chartStates.get(name);
 if(previous?.key===key){if(previous.done)return;if(previous.pending)return previous.pending;}
 const state={key,done:false};chartStates.set(name,state);
 state.pending=(async()=>{try{const ok=await work();if(chartStates.get(name)===state&&ok!==false)state.done=true}
 catch(e){if(chartStates.get(name)===state)chartStates.delete(name);throw e}finally{state.pending=null}})();return state.pending;
}
function invalidatePendingCharts(){
 for(const [name,state] of chartStates)if(!state.done)chartStates.delete(name);
}
function refreshDistributions(){
 const geo=filterKey('focus','comparison');
 return chartGroup('distribution',JSON.stringify([geo,axisFilterKey($('histAxis').value),axisFilterKey($('rankAxis').value),filterKey('rankOrder','histAxis','rankAxis')]),renderDistributions);
}
function refreshExtra(){
 return chartGroup('extra',JSON.stringify([filterKey('focus','comparison','boxAxis','ageMeasure'),axisFilterKey($('boxAxis').value)]),renderExtra);
}
function refreshCorrelation(){
 return chartGroup('correlation',filterKey('year','sex','focus','comparison','corrScope','corrMeasure','corrAge'),renderCorrelation);
}
function refreshQuartile(){
 return chartGroup('quartile',filterKey('year','focus','quartileOrder'),renderQuartilePage);
}
function refreshDeep(){
 return chartGroup('deep',filterKey('year','focus','comparison'),renderDeepCharts);
}

// Defer expensive analysis groups until a chart or its controls approaches the viewport.
const progressiveGroups={bas:['basProfile','basCounts','basReferences'],education:['educationProfile','educationCounts','educationReferences'],housing:['housingProfile','housingCounts'],demography:['demoPyramid','demoHousehold','demoBackground','demoBirth','demoCivil'],distribution:['histPlot','rankPlot'],extra:['boxPlot','agePlot'],correlation:['corrPlot'],quartile:['quartilePlot','nationalPlot'],deep:['weightedPlot','quartileRatioPlot','incomeRatioPlot','quadrantPlot']};
const activatedGroups=new Set();
let progressiveObserver=null,progressiveQueue=Promise.resolve();
function groupRefresh(name){return ({bas:()=>chartGroup('bas',filterKey('year','focus','comparison','sex','basTheme','basAge','basMeasure','basAreaRole'),renderBasProfiles),education:()=>chartGroup('education',filterKey('year','focus','comparison','educationAreaMeasure'),renderEducationProfiles),housing:()=>chartGroup('housing',filterKey('year','focus','comparison'),renderHousingProfiles),demography:()=>chartGroup('demography',filterKey('year','focus','sex'),renderDemographicProfiles),distribution:refreshDistributions,extra:refreshExtra,correlation:refreshCorrelation,quartile:refreshQuartile,deep:refreshDeep})[name]()}
function activateChartGroup(name){
 if(!progressiveGroups[name]?.some(id=>$(id)))return Promise.resolve();
 activatedGroups.add(name);
 const token=seq;
 progressiveQueue=progressiveQueue.catch(()=>{}).then(async()=>{
 if(token!==seq||!analysisAxes)return;
 await groupRefresh(name);
 }).catch(e=>{if(token===seq)$('status').textContent=e.message});
 return progressiveQueue;
}
function setupProgressiveCharts(){
 for(const [name,ids] of Object.entries(progressiveGroups)){
 const nodes=ids.map(id=>$(id)).filter(Boolean);
 if(!nodes.length)continue;
 if(!('IntersectionObserver' in window)){activatedGroups.add(name);continue}
 if(!progressiveObserver)progressiveObserver=new IntersectionObserver(entries=>{
 for(const entry of entries)if(entry.isIntersecting){
 const group=entry.target.dataset.progressiveGroup;
 if(!activatedGroups.has(group))activateChartGroup(group);
 progressiveObserver.unobserve(entry.target);
 }
 },{rootMargin:'500px 0px'});
 for(const node of nodes){
 node.dataset.progressiveGroup=name;
 if(!node.style.height&&!node.style.minHeight)node.style.minHeight='320px';
 node.textContent='Diagrammet laddas när du närmar dig det.';
 progressiveObserver.observe(node);
 }
 }
}
async function refreshActivatedCharts(token){
 for(const name of activatedGroups){if(token!==seq)return;await groupRefresh(name)}
}
async function render(){
 updateReferenceInfo();
 if(standalone){$('status').textContent='';if(standalone==='correlation'){await renderCorrelation();return;}if(standalone==='time')await renderTime();else await renderMap();return;}
 const token=++seq,year=$('year').value,sex=$('sex').value;
 if(basPage){$('basYearInfo').textContent=bas.years.includes(year)?'Arbetsmarknadsstatistik '+year+' · DeSO '+(year>='2024'?'2025':'2018')+' · SCB BAS. Åldersval anpassas till respektive måtts tillgänglighet.':'Arbetsmarknadsstatistik saknas för '+year;}
 if(educationPage){
 const source=education.years.includes(year)?educationSource(year):null;
 $('educationYearInfo').textContent=source?'Utbildningsstatistik '+year+' · '+source.age_by_year[year]+' år · DeSO '+source.deso_version+' · SCB '+source.table:'Utbildningsstatistik saknas för '+year;
 if(activatedGroups.has('education')&&chartStates.get('education')?.key!==filterKey('year','focus','comparison','educationAreaMeasure'))$('educationProfileInfo').textContent='Läser utbildningsprofil…';
 }
 if(demoPage&&activatedGroups.has('demography')&&chartStates.get('demography')?.key!==filterKey('year','focus','sex')){demoSeq++;$('demoProfileInfo').textContent='Läser demografiska profiler…';}
 const key=axisKey();if(renderedAxisKey!==null&&key!==renderedAxisKey)unlockAxes('Axellåset återställt eftersom variabelvalet ändrades.');
 scatterUpdating=true;$('axisLock').disabled=true;
 if($('timeAxis')&&$('mapAxis')){
 const timeKey=JSON.stringify([axisFilterKey($('timeAxis').value),filterKey('focus','comparison')]);
 const mapKey=JSON.stringify([axisFilterKey($('mapAxis').value),filterKey('focus','mapScope')]);
 if(timeKey!==lastInlineTimeKey){invalidateTime();lastInlineTimeKey=timeKey}
 if(mapKey!==lastInlineMapKey){invalidateMap();lastInlineMapKey=mapKey}
 }
if(quartilePage){const nextDeep=filterKey('year','focus','comparison');if(!chartStates.get('deep')?.done||chartStates.get('deep')?.key!==nextDeep){deepSeq++;$('deepTimeRun').disabled=true;$('deepTimeInfo').textContent='Beräkna historik för vald kommun.';Plotly.purge('weightedTimePlot');Plotly.purge('dissimilarityPlot');}}corrSeq++;extraSeq++;invalidatePendingCharts();analysisAxes=null;
 $('export').disabled=true;$('status').classList.remove('deso-sr-only');$('status').textContent='Läser statistik…';
 try{
 const [x,y]=await Promise.all([axis('x',year,sex),axis('y',year,sex)]);
 if(token!==seq)return;
 const lookup=names[year>='2024'?'2025':'2018'];
 points=[...x.values].filter(([code])=>y.values.has(code)).map(([region,v])=>({region,regso:lookup[region]?.[0]||'RegSO-namn saknas',kommun:lookup[region]?.[1]||region.slice(0,4),x:v,y:y.values.get(region),year,x_variable:x.title,y_variable:y.title,x_source:x.source,y_source:y.source}));
 const selected=$('focus').value, comparison=$('comparison').value;
 points=points.filter(p=>withinReference(p.region,comparison,selected));
 const groups=[points.filter(p=>!p.region.startsWith(selected)),points.filter(p=>p.region.startsWith(selected))];
 const municipality=municipalities.find(m=>m.value===selected)?.name||selected;
 const otherLabel=referenceLabel(comparison,selected,true);
 const scatterHover=pointHover('plot',groups,'x','y',x.title,y.title);
 const traces=groups.map((g,i)=>({type:'scattergl',mode:'markers',name:i?municipality+' ('+g.length.toLocaleString('sv-SE')+')':otherLabel,x:g.map(p=>p.x),y:g.map(p=>p.y),customdata:g.map(p=>[p.regso,p.kommun,p.region]),hovertext:scatterHover.texts[i],hovertemplate:'%{hovertext}<extra></extra>',hoverlabel:{bgcolor:'#ffffff',font:{color:'#17283c'},bordercolor:'#64748b'},marker:{color:i?'#2563eb':'#9ca3af',size:i?9:5,opacity:i?.95:.35}}));
 const fit=regression(points), localFit=regression(groups[1]);
 const stats=$('regStats');stats.replaceChildren();stats.classList.add('r2-stats');
 for(const [label,f,n,color] of [['Jämförelseunderlag',fit,points.length,'#64748b'],[municipality,localFit,groups[1].length,'#2563eb']]){
  const item=document.createElement('div');item.className='r2-item';
  const title=document.createElement('strong');title.textContent=label+' · R² = '+(f?fmt(f.r2):'–');
  const meter=document.createElement('progress');meter.max=1;meter.value=f?Math.max(0,Math.min(1,f.r2)):0;meter.style.accentColor=color;meter.setAttribute('aria-label',label+' R²');meter.hidden=!f;
  const detail=document.createElement('small');detail.textContent='n = '+n.toLocaleString('sv-SE')+(f?' · r = '+fmt(f.r)+' · lutning = '+fmt(f.slope):' · regression ej definierad');
  item.append(title,meter,detail);stats.append(item);
 }
 if($('regression').checked&&fit){traces.push({type:'scatter',mode:'lines',name:'Regression – jämförelseunderlag',x:[fit.lo,fit.hi],y:[fit.intercept+fit.slope*fit.lo,fit.intercept+fit.slope*fit.hi],line:{color:'#b91c1c',dash:'dash',width:2},hoverinfo:'skip'})}
 if($('regression').checked&&localFit&&comparison!=='local'){traces.push({type:'scatter',mode:'lines',name:'Regression – '+municipality,x:[localFit.lo,localFit.hi],y:[localFit.intercept+localFit.slope*localFit.lo,localFit.intercept+localFit.slope*localFit.hi],line:{color:'#2563eb',width:2},hoverinfo:'skip'})}
 await Plotly.react('plot',traces,{margin:{l:110,r:25,t:20,b:110},xaxis:{title:x.title,automargin:true,...(lockedRanges?{range:lockedRanges.x,autorange:false}:{autorange:true})},yaxis:{title:y.title,automargin:true,...(lockedRanges?{range:lockedRanges.y,autorange:false}:{autorange:true})},legend:{orientation:'h'},hovermode:'closest'},{responsive:true,displaylogo:false});
 if(token!==seq)return;
 renderedAxisKey=key;scatterUpdating=false;$('axisLock').disabled=!currentRanges();
 const gd=$('plot');if(gd._axisLockRelayout)gd.removeListener('plotly_relayout',gd._axisLockRelayout);
 gd._axisLockRelayout=()=>{if(scatterUpdating||!lockedRanges||!$('axisLock').checked)return;const r=currentRanges();if(r&&JSON.stringify(r)!==JSON.stringify(lockedRanges))Plotly.relayout(gd,{'xaxis.range':lockedRanges.x,'yaxis.range':lockedRanges.y,'xaxis.autorange':false,'yaxis.autorange':false});};gd.on('plotly_relayout',gd._axisLockRelayout);
 scatterHover.bind();
 $('status').textContent=points.length.toLocaleString('sv-SE')+' områden med båda värdena · '+groups[1].length+' framhävda · '+year+(points.length?'':' · Inga gemensamma värden');$('status').classList.toggle('deso-sr-only',points.length>0);$('export').disabled=!points.length;page=0;renderTable();analysisAxes={x,y};await refreshActivatedCharts(token);
 }catch(e){if(token!==seq)return;scatterUpdating=false;$('axisLock').disabled=true;unlockAxes();$('status').textContent=e.message;points=[];analysisAxes=null;extraSeq++;corrSeq++;chartStates.clear();if($('corrPlot'))Plotly.purge('corrPlot');Plotly.purge('boxPlot');if(dedicated)Plotly.purge('agePlot');Plotly.purge('histPlot');Plotly.purge('rankPlot');renderTable();$('regStats').textContent='';Plotly.purge('plot')}
}
if($('export'))$('export').onclick=async()=>{try{await ensurePapa();const url=URL.createObjectURL(new Blob(['\ufeff',Papa.unparse(points)],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='deso-'+$('year').value+'.csv';a.click();URL.revokeObjectURL(url)}catch(e){$('status').textContent=e.message}};
(async()=>{try{
 if(standalone==='correlation-table'){await initCorrelationTable();return;}
 const plotLibrary=standalone==='map'?Promise.resolve():ensurePlotly();
 // Await both concurrently and handle library failure without an unhandled rejection.
 const [metadata]=await Promise.all([Promise.all(['manifest.json','standard-manifest.json','quartiles-manifest.json','names-2018.json','names-2025.json','reference-groups.json','demographic-manifest.json'].map(p=>load('data/'+p))),plotLibrary]);
 [income,standard,quartiles,names['2018'],names['2025'],referenceGroups,demographic]=metadata;
 if(basPage||standalone==='map'||standalone==='time'||standalone==='correlation')[bas,basUI]=await Promise.all([load('data/bas-manifest.json'),load('data/bas-ui.json')]);
 if(basPage||educationPage||standalone==='map'||standalone==='time'||standalone==='correlation')education=await load('data/education-manifest.json');
 if(basPage||educationPage||housingPage||standalone==='map'||standalone==='time'||standalone==='correlation')housing=await load('data/housing-manifest.json');
 opts('year',income.years.filter(y=>standard.years.includes(y)&&quartiles.years.includes(y)).reverse());opts('sex',income.sexes,'totalt');const mun=new Map();for(const lookup of Object.values(names))for(const [code,entry] of Object.entries(lookup)){const id=code.slice(0,4);mun.set(id,entry[1])}
 municipalities=[...mun].map(([value,name])=>({value,name,label:name})).sort((a,b)=>a.name.localeCompare(b.name,'sv'));
 opts('focus',municipalities,'2580');closeMunicipality();
 if(standalone==='correlation'){
 const requested=new URLSearchParams(location.search).get('source');if(requested==='education'||requested==='bas'||requested==='basCombined')$('corrDataset').value=requested;
 updateSexFilter();
 opts('corrMeasure',income.measures,'Medelvärde för samtliga, tkr');opts('corrAge',standard.ages,'totalt ålder');
 updateCorrelationControls(true);
 for(const id of ['corrDataset','corrDemoMeasure','corrHousingMeasure','corrEducationMeasure','corrBasMeasure','corrBasAge'])$(id).onchange=()=>{updateCorrelationControls();invalidateCorrelationHistory();render()};
 $('corrHistoryRun').onclick=renderCorrelationHistory;
 for(const id of ['corrHistoryX','corrHistoryY','corrHistoryFrom','corrHistoryTo','corrHistoryScope'])$(id).onchange=invalidateCorrelationHistory;
 for(const id of ['year','sex','focus','comparison','corrMeasure','corrAge','corrScope','corrMode','corrGeoReference'])$(id).onchange=()=>{if(id==='focus')closeMunicipality();invalidateCorrelationHistory();render()};
 $('corrGeoEnabled').onchange=()=>{$('corrGeoSection').hidden=!$('corrGeoEnabled').checked;render()};
 ready=true;await render();return;
 }
 for(const a of standalone?['x']:['x','y']){installDemographicTopic(a);opts(a+'s',[...(dedicated?[{value:'standard',label:'Ekonomisk standard'},{value:'quartiles',label:'Inkomstfördelning'}]:[{value:'income',label:'Inkomststruktur'},{value:'standard',label:'Ekonomisk standard'},{value:'quartiles',label:'Inkomstfördelning'}]),{value:'demography',label:'Demografi'},...((basPage||standalone==='map'||standalone==='time')?Object.entries(basThemes).map(([k,label])=>({value:'bas-'+k,label:'Arbetsmarknad: '+label})):[]),...((basPage||educationPage||standalone==='map'||standalone==='time')?[{value:'education',label:'Utbildningsnivå'}]:[]),...((basPage||educationPage||housingPage||standalone==='map'||standalone==='time')?[{value:'housing',label:'Bostadsbestånd'}]:[])]);if(quartilePage)$(a+'s').value='quartiles';if(standalone){const requested=new URLSearchParams(location.search).get('source');$(a+'s').value=(standalone==='map'||standalone==='time')&&(requested==='bas'||isBas(requested))?(requested==='bas'?'bas-status':requested):(standalone==='map'||standalone==='time')&&requested==='education'?'education':'standard';}if(standalone){const requested=new URLSearchParams(location.search).get('source');if(requested==='demography'||isDemographic(requested)){ $(a+'s').value='demography';if(isDemographic(requested))$(a+'Topic').value=requested; }}if(demoPage)$(a+'s').value='demography';if(housingPage)$(a+'s').value='housing';if(educationPage)$(a+'s').value='education';if(basPage)$(a+'s').value='bas-status';configure(a,true)}
 if(demoPage){$('yc').value='utländsk bakgrund';updateDemographicMeasure('y');$('ym').value='Andel (%)';}updateAvailableYears(true);
 if(basPage||standalone==='map'||standalone==='time'){for(const a of standalone?['x']:['x','y'])if(isBas(axisSource(a)))basAgeOptions(a);if(basPage)basProfileControls();}
 for(const el of document.querySelectorAll('select:not(#tableScope):not(#histAxis):not(#rankAxis):not(#rankOrder):not(#boxAxis):not(#ageMeasure):not(#corrMeasure):not(#corrAge):not(#corrScope):not(#timeAxis):not(#mapAxis):not(#mapScope):not(#quartileOrder):not(#educationAreaMeasure):not(#basTheme):not(#basAge):not(#basMeasure):not(#basAreaRole)'))el.onchange=()=>{if(['xs','ys','xTopic','yTopic'].includes(el.id)){configure(el.id[0]);updateAvailableYears();}if(el.id==='xc'||el.id==='yc'){updatePersonCountStyle(el.id[0]);updateDemographicMeasure(el.id[0]);updateHousingMeasure(el.id[0]);updateEducationMeasure(el.id[0]);if(basPage||standalone==='map'||standalone==='time')updateBasMeasure(el.id[0]);}if((basPage||standalone==='map'||standalone==='time')&&['year','xs','ys','xm','ym'].includes(el.id)){for(const a of standalone?['x']:['x','y'])if(isBas(axisSource(a)))basAgeOptions(a);if(basPage)basProfileControls();}if(el.id==='focus')closeMunicipality();render()};
 if(standalone){if(standalone==='time')$('timeRun').onclick=renderTime;else{$('mapScope').onchange=renderMap;$('mapRun').onclick=renderMap;$('mapFullDetail').onchange=renderMap;}ready=true;await render();return;}
 for(const id of ['histAxis','rankAxis','rankOrder'])$(id).onchange=()=>activateChartGroup('distribution');
 for(const id of ['boxAxis','ageMeasure'])if($(id))$(id).onchange=()=>activateChartGroup('extra');
 if(!demoPage&&!housingPage&&!educationPage&&!basPage){opts('corrMeasure',income.measures,'Medelvärde för samtliga, tkr');opts('corrAge',standard.ages,'totalt ålder');}for(const id of ['corrMeasure','corrAge','corrScope'])if($(id))$(id).onchange=()=>activateChartGroup('correlation');
 if($('mapAxis')){$('mapAxis').onchange=invalidateMap;$('mapScope').onchange=invalidateMap;$('mapRun').onclick=renderMap;}
 for(const details of document.querySelectorAll('.legacy-analysis'))details.addEventListener('toggle',()=>{if(!details.open)return;const gd=details.querySelector('#timePlot');if(gd?.data)Plotly.Plots.resize(gd);if(details.querySelector('#mapPlot')&&mapInstance){mapInstance.invalidateSize();if(mapLayer)mapInstance.fitBounds(mapLayer.getBounds(),{padding:[15,15],maxZoom:12});}});
 if($('timeAxis')){$('timeAxis').onchange=invalidateTime;$('timeRun').onclick=renderTime;}
 if(quartilePage)$('deepTimeRun').onclick=renderDeepTime;
 if(quartilePage)$('quartileOrder').onchange=()=>activateChartGroup('quartile');
 if(educationPage)$('educationAreaMeasure').onchange=()=>activateChartGroup('education');
 if(basPage)for(const id of ['basTheme','basAge','basMeasure','basAreaRole'])$(id).onchange=()=>{if(id!=='basAreaRole')basProfileControls();activateChartGroup('bas')};
 setupProgressiveCharts();ready=true;await render()
 }catch(e){$('status').textContent=e.message}})();

let housingSeq=0;
async function renderHousingProfiles(){
 const token=++housingSeq,year=$('year').value,selected=$('focus').value,scope=$('comparison').value;
 const label=municipalities.find(m=>m.value===selected)?.name||selected;
 const current=()=>token===housingSeq&&year===$('year').value&&selected===$('focus').value&&scope===$('comparison').value;
 $('housingProfileInfo').textContent='Läser bostadsprofil…';
 $('housingTotal').textContent='';
 if(!housing.years.includes(year)){
  Plotly.purge('housingProfile');Plotly.purge('housingCounts');
  $('housingProfileInfo').textContent='Bostadsstatistik saknas för '+year;return;
 }
 const source=housingSource(year),cats=source.categories;
 const rows=await load('data/housing-deso-'+year+'.json');
 if(!current())return false;
 const colorFor=cat=>({'hyresrätt':'#2475b9','bostadsrätt':'#e69b42','äganderätt':'#399879','uppgift saknas':'#9ca3af'})[cat]||'#64748b';
 const all=Object.entries(rows),local=all.filter(([k])=>k.startsWith(selected)),other=all.filter(([k])=>!k.startsWith(selected)&&withinReference(k,scope,selected));
 const complete=group=>group.filter(([,r])=>housingTotal(r)!==null);
 const summarize=group=>{
  const valid=complete(group),counts=cats.map((_,i)=>valid.reduce((s,[,row])=>s+row[i],0)),total=counts.reduce((s,v)=>s+v,0);
  return {counts,total:valid.length?total:null,shares:counts.map(v=>total>0?100*v/total:null),n:valid.length,all:group.length};
 };
 const profiles=[{name:label,data:summarize(local),color:'#2563eb'},{name:referenceLabel(scope,selected,true),data:summarize(other),color:'#9ca3af'}].filter(g=>g.data.all);
 const primary=summarize(local),config={responsive:true,displaylogo:false};
 await Plotly.react('housingProfile',profiles.map(g=>({type:'bar',name:g.name,x:cats,y:g.data.shares,customdata:g.data.counts.map(v=>[v,g.data.total,g.data.n,g.data.all]),marker:{color:g.color},hovertemplate:'%{x}<br>Andel: %{y:.2f} %<br>Antal: %{customdata[0]}<br>Nämnare: %{customdata[1]}<br>Kompletta DeSO: %{customdata[2]} / %{customdata[3]}<extra>%{fullData.name}</extra>'})),{barmode:'group',yaxis:{title:'Andel av bostadsbestånd (%)',range:[0,100]},margin:{l:85,r:20,t:20,b:80},legend:{orientation:'h'}},config);
 if(!current())return false;
 const lookup=names[year>='2024'?'2025':'2018'];
 const sorted=complete(local).sort((a,b)=>housingTotal(b[1])-housingTotal(a[1])||a[0].localeCompare(b[0]));
 await Plotly.react('housingCounts',cats.map((cat,i)=>({type:'bar',name:cat,x:sorted.map(([code])=>code),y:sorted.map(([,row])=>row[i]),customdata:sorted.map(([code,row])=>[lookup[code]?.[0]||code,housingTotal(row)]),marker:{color:colorFor(cat)},hovertemplate:'%{customdata[0]} · %{x}<br>Antal: %{y}<br>Totalt: %{customdata[1]}<extra>%{fullData.name}</extra>'})),{barmode:'stack',xaxis:{tickangle:-60,automargin:true},yaxis:{title:'Antal bostäder',rangemode:'tozero'},margin:{l:75,r:20,t:20,b:140},legend:{orientation:'h'}},config);
 if(!current())return false;
 $('housingTotal').textContent=primary.total===null?'Inget komplett underlag':fmt(primary.total)+' bostäder i '+label+(primary.n===primary.all?'':' (kompletta områden)');
 $('housingProfileInfo').textContent=label+' · '+year+' · '+primary.n+' av '+primary.all+' DeSO med kompletta värden · SCB '+source.table;
 return true;
}
let demoSeq=0;
async function renderDemographicProfiles(){
 const token=++demoSeq,year=$('year').value,selected=$('focus').value,sex=$('sex').value;
 const label=municipalities.find(m=>m.value===selected)?.name||selected;
 $('demoProfileInfo').textContent='Läser demografiska profiler…';
 const [men,women,selectedPack,house]=await Promise.all([load(demographicPath('age',year,'män')),load(demographicPath('age',year,'kvinnor')),load(demographicPath('age',year,sex)),demographic.sources.household.years.includes(year)?load(demographicPath('household',year,'totalt')):Promise.resolve(null)]);
 if(token!==demoSeq||year!==$('year').value||selected!==$('focus').value||sex!==$('sex').value)return false;
 const local=map=>[...map].filter(([code])=>code.startsWith(selected));
 const summarize=map=>{const values=local(map);return {n:values.length,sum:values.length?values.reduce((s,[,v])=>s+v,0):null}};
 const ages=demographic.sources.age.categories.filter((c,i)=>i!==demographic.sources.age.total_index);
 const config={responsive:true,displaylogo:false};
 const trace=(pack,gender,sign,color)=>{const a=ages.map(c=>summarize(demographicValues('age',demographicSpec('age',c,'Antal',gender),pack)));return {type:'bar',orientation:'h',name:gender==='män'?'Män':'Kvinnor',y:ages,x:a.map(v=>v.sum===null?null:sign*v.sum),customdata:a.map(v=>[v.sum,v.n]),marker:{color},hovertemplate:'%{y}<br>Antal: %{customdata[0]}<br>DeSO: %{customdata[1]}<extra>%{fullData.name}</extra>'}};
 await Plotly.react('demoPyramid',[trace(men,'män',-1,'#3979b9'),trace(women,'kvinnor',1,'#b66b8b')],{barmode:'relative',xaxis:{title:'Antal personer (män till vänster)'},yaxis:{type:'category',categoryorder:'array',categoryarray:ages},margin:{l:100,r:25,t:35,b:60},title:{text:label+' · '+year,font:{size:15}},legend:{orientation:'h'}},config);
 for(const [src,id,pack] of [['household','demoHousehold',house],['background','demoBackground',selectedPack],['birth_region','demoBirth',selectedPack],['civil_status','demoCivil',selectedPack]]){
 if(token!==demoSeq||year!==$('year').value||selected!==$('focus').value||sex!==$('sex').value)return false;
 if(!pack){Plotly.purge(id);$(id).textContent='Statistik saknas för '+year;continue;}
 const source=demographic.sources[src],cats=source.categories.filter((c,i)=>i!==source.total_index),g=src==='household'?'totalt':sex;
 const total=demographicValues(src,demographicSpec(src,source.categories[source.total_index],'Antal',g),pack);
 const rows=cats.map(c=>{const values=local(demographicValues(src,demographicSpec(src,c,'Antal',g),pack)).filter(([k])=>Number.isFinite(total.get(k))&&total.get(k)>0);const denominator=values.reduce((s,[k])=>s+total.get(k),0),numerator=values.reduce((s,[,v])=>s+v,0);return {share:denominator?100*numerator/denominator:null,n:values.length,numerator,denominator}});
 await Plotly.react(id,[{type:'bar',orientation:'h',y:cats,x:rows.map(v=>v.share),customdata:rows.map(v=>[v.numerator,v.denominator,v.n]),marker:{color:'#3979b9'},hovertemplate:'%{y}<br>Andel: %{x:.2f} %<br>Antal: %{customdata[0]}<br>Nämnare: %{customdata[1]}<br>DeSO: %{customdata[2]}<extra></extra>'}],{xaxis:{title:'Andel (%)',rangemode:'tozero'},yaxis:{autorange:'reversed',automargin:true},margin:{l:180,r:30,t:35,b:65},title:{text:label+' · '+year+' · '+g,font:{size:15}}},config);
 }
 if(token===demoSeq){$('demoProfileInfo').textContent=label+' · '+year+' · Summerade DeSO-värden';$('demoHouseholdInfo').textContent=house?'Hushåll, samtliga':'Hushållsstatistik saknas för '+year;}
}
let quartileSeq=0;
async function renderQuartilePage(){
 const token=++quartileSeq,year=$('year').value,selected=$('focus').value,order=Number($('quartileOrder').value);
 const rows=await load('data/quartiles-'+year+'.json');
 if(token!==quartileSeq||year!==$('year').value||selected!==$('focus').value)return;
 const local=Object.entries(rows).filter(([k])=>k.startsWith(selected));
 const complete=local.filter(([k,v])=>v.slice(0,4).every(Number.isFinite));
 complete.sort((a,b)=>(b[1][order]??-Infinity)-(a[1][order]??-Infinity)||a[0].localeCompare(b[0]));
 const lookup=names[Number(year)>=2024?'2025':'2018'];
 const name=municipalities.find(m=>m.value===selected)?.name||selected;
 $('quartileTitle').textContent='Inkomstkvartiler per DeSO – '+name+' ('+year+')';
 $('quartileInfo').textContent=complete.length+' av '+local.length+' DeSO med samtliga fyra kvartilandelar';
 const codes=complete.map(([k])=>k);
 await Plotly.react('quartilePlot',[0,1,2,3].map(i=>({type:'bar',orientation:'h',name:'Kvartil '+(i+1),y:codes,x:complete.map(([k,v])=>v[i]),customdata:codes.map(k=>[lookup[k]?.[0]||k,lookup[k]?.[1]||name]),marker:{color:['#b91c1c','#f59e0b','#93c5fd','#1d4ed8'][i]},hovertemplate:'%{customdata[0]} (RegSO)<br>%{y}<br>Kvartil '+(i+1)+': %{x} %<extra></extra>'})),{barmode:'stack',height:Math.max(350,complete.length*23+100),margin:{l:110,r:25,t:20,b:60},xaxis:{title:'Andel personer (%)',range:[0,102]},yaxis:{autorange:'reversed',type:'category',categoryorder:'array',categoryarray:codes},legend:{orientation:'h'}},{responsive:true,displaylogo:false});
 if(token!==quartileSeq)return;
 const years=quartiles.years;
 await Plotly.react('nationalPlot',[4,5].map(i=>({type:'scatter',mode:'lines+markers',name:quartiles.measures[i],x:years,y:years.map(y=>quartiles.national_reference[y]?.[i]??null),connectgaps:false})),{margin:{l:80,r:20,t:20,b:70},xaxis:{title:'År',type:'category'},yaxis:{title:'Tkr'},legend:{orientation:'h'}},{responsive:true,displaylogo:false});
}

let deepSeq=0;
const quartileColors=['#b91c1c','#f59e0b','#93c5fd','#1d4ed8'];
function weightedQuartiles(entries){
 const eligible=entries.filter(([k,v])=>v.slice(0,4).every(Number.isFinite)&&Number.isFinite(v[6])&&v[6]>0);
 const total=eligible.reduce((s,[k,v])=>s+v[6],0);
 const known=entries.reduce((s,[k,v])=>s+(Number.isFinite(v[6])&&v[6]>0?v[6]:0),0);
 return {n:eligible.length,total,known,shares:[0,1,2,3].map(i=>total?eligible.reduce((s,[k,v])=>s+v[i]*v[6],0)/total:null)};
}
function dissimilarity(entries){
 const eligible=entries.filter(([k,v])=>Number.isFinite(v[0])&&Number.isFinite(v[3])&&Number.isFinite(v[6])&&v[6]>0);
 const pairs=eligible.map(([k,v])=>[v[0]*v[6]/100,v[3]*v[6]/100]);
 const a=pairs.reduce((s,v)=>s+v[0],0),b=pairs.reduce((s,v)=>s+v[1],0);
 return {n:eligible.length,value:a>0&&b>0?50*pairs.reduce((s,v)=>s+Math.abs(v[0]/a-v[1]/b),0):null};
}
async function renderDeepCharts(){
 const token=++deepSeq,year=$('year').value,selected=$('focus').value,scope=$('comparison').value;
 const rows=await load('data/quartiles-'+year+'.json');if(token!==deepSeq)return;
 const entries=Object.entries(rows),local=entries.filter(([k])=>k.startsWith(selected));
 const name=municipalities.find(m=>m.value===selected)?.name||selected;
 const lookup=names[Number(year)>=2024?'2025':'2018'];
 const w=weightedQuartiles(local),d=dissimilarity(local);
 $('deepTitle').textContent='Fördjupad inkomstfördelning – '+name+' ('+year+')';
 $('deepInfo').textContent=w.n+' av '+local.length+' DeSO ingår i viktningen · '+fmt(w.total)+' av '+fmt(w.known)+' personer med känt personantal i underlaget';
 $('dissimilarityInfo').textContent='Valt år: '+fmt(d.value)+' av 100 ('+d.n+' DeSO). Historik beräknas med knappen ovan.';
 const config={responsive:true,displaylogo:false};
 await Plotly.react('weightedPlot',[0,1,2,3].map(i=>({type:'bar',name:'Kvartil '+(i+1),x:[name+' (skattning)','Riket (SCB)'],y:[w.shares[i],quartiles.national_reference[year]?.[i]??null],marker:{color:quartileColors[i]},hovertemplate:'%{x}<br>%{y:.2f} %<extra>Kvartil '+(i+1)+'</extra>'})),{barmode:'group',yaxis:{title:'Andel personer (%)',rangemode:'tozero'},legend:{orientation:'h'},margin:{l:65,r:20,t:20,b:70}},config);
 if(token!==deepSeq)return;
 for(const [id,numerator,denominator,title] of [['quartileRatioPlot',3,0,'Kvartil 4 / kvartil 1'],['incomeRatioPlot',5,4,'Medelinkomst / medianinkomst']]){
 const vals=local.filter(([k,v])=>Number.isFinite(v[numerator])&&Number.isFinite(v[denominator])&&v[denominator]>0).map(([k,v])=>({k,r:v[numerator]/v[denominator]})).sort((a,b)=>b.r-a.r||a.k.localeCompare(b.k));
 await Plotly.react(id,[{type:'bar',orientation:'h',y:vals.map(v=>v.k),x:vals.map(v=>v.r),customdata:vals.map(v=>lookup[v.k]?.[0]||v.k),marker:{color:'#2563eb'},hovertemplate:'%{customdata} (RegSO)<br>%{y}<br>Kvot: %{x:.3f}<extra></extra>'}],{height:Math.max(350,vals.length*20+100),margin:{l:110,r:20,t:25,b:65},title:{text:vals.length+' av '+local.length+' områden',font:{size:13}},xaxis:{title},yaxis:{type:'category',autorange:'reversed'},shapes:[{type:'line',xref:'x',yref:'paper',x0:1,x1:1,y0:0,y1:1,line:{dash:'dot',color:'#64748b'}}]},config);
 if(token!==deepSeq)return;
 }
 const ps=entries.filter(([k,v])=>(withinReference(k,scope,selected))&&Number.isFinite(v[0])&&Number.isFinite(v[3])).map(([region,v])=>({region,regso:lookup[region]?.[0]||region,kommun:lookup[region]?.[1]||region.slice(0,4),x:v[0],y:v[3]}));
 const groups=[ps.filter(p=>!p.region.startsWith(selected)),ps.filter(p=>p.region.startsWith(selected))];
 const hover=pointHover('quadrantPlot',groups,'x','y','Kvartil 1 (%)','Kvartil 4 (%)');
 await Plotly.react('quadrantPlot',groups.map((g,i)=>({type:'scattergl',mode:'markers',name:i?name:'Övriga jämförelseområdet',x:g.map(p=>p.x),y:g.map(p=>p.y),customdata:g.map(p=>[p.regso,p.kommun,p.region]),hovertext:hover.texts[i],hovertemplate:'%{hovertext}<extra></extra>',marker:{color:i?'#2563eb':'#9ca3af',size:i?9:4,opacity:i?.95:.35}})),{xaxis:{title:'Kvartil 1 (%)',range:[0,100]},yaxis:{title:'Kvartil 4 (%)',range:[0,100]},shapes:[{type:'line',x0:25,x1:25,y0:0,y1:100,line:{dash:'dot',color:'#64748b'}},{type:'line',x0:0,x1:100,y0:25,y1:25,line:{dash:'dot',color:'#64748b'}}],legend:{orientation:'h'},hovermode:'closest',margin:{l:70,r:20,t:20,b:70}},config);
 if(token!==deepSeq)return;hover.bind();$('deepTimeRun').disabled=false;
}
async function renderDeepTime(){
 const token=++deepSeq,selected=$('focus').value,years=quartiles.years.slice().sort(),values=[];
 $('deepTimeRun').disabled=true;
 try{
 for(const year of years){
 if(token!==deepSeq)return;
 $('deepTimeInfo').textContent='Läser '+year+'…';
 const rows=await fetchStatisticJSON('data/quartiles-'+year+'.json');if(token!==deepSeq)return;
 const local=Object.entries(rows).filter(([k])=>k.startsWith(selected));
 values.push({year:Number(year),w:weightedQuartiles(local),d:dissimilarity(local)});
 }
 const segments=[values.filter(v=>v.year<2024),values.filter(v=>v.year>=2024)];
 const shape={type:'line',xref:'x',yref:'paper',x0:2023.5,x1:2023.5,y0:0,y1:1,line:{dash:'dot',color:'#64748b'}};
 const layout={xaxis:{title:'År',dtick:1},shapes:[shape],annotations:[{x:2023.5,y:1,xref:'x',yref:'paper',text:'Ny DeSO-indelning',showarrow:false,yshift:12}],legend:{orientation:'h'},margin:{l:65,r:20,t:40,b:70}};
 const config={responsive:true,displaylogo:false};
 const traces=[0,1,2,3].flatMap(i=>segments.filter(s=>s.length).map((s,j)=>({type:'scatter',mode:'lines+markers',name:'Kvartil '+(i+1),legendgroup:String(i),showlegend:j===0,x:s.map(v=>v.year),y:s.map(v=>v.w.shares[i]),customdata:s.map(v=>[v.w.n,v.w.total]),line:{color:quartileColors[i]},connectgaps:false,hovertemplate:'%{x}<br>%{y:.2f} %<br>DeSO: %{customdata[0]}<br>Personer: %{customdata[1]}<extra></extra>'})));
 traces.push({type:'scatter',mode:'lines',name:'Riket (SCB, samtliga kvartiler)',x:years.map(Number),y:years.map(y=>quartiles.national_reference[y]?.[0]??null),line:{color:'#64748b',dash:'dash'}});
 await Plotly.react('weightedTimePlot',traces,{...layout,yaxis:{title:'Skattad andel (%)'}},config);
 if(token!==deepSeq)return;
 await Plotly.react('dissimilarityPlot',segments.filter(s=>s.length).map((s,j)=>({type:'scatter',mode:'lines+markers',name:'Dissimilaritetsindex',showlegend:j===0,x:s.map(v=>v.year),y:s.map(v=>v.d.value),customdata:s.map(v=>v.d.n),line:{color:'#2563eb'},connectgaps:false,hovertemplate:'%{x}<br>D: %{y:.2f}<br>DeSO: %{customdata}<extra></extra>'})),{...layout,yaxis:{title:'Index (0–100)',range:[0,100]}},config);
 if(token===deepSeq)$('deepTimeInfo').textContent='Historik beräknad för '+values.length+' år.';
 }catch(e){if(token===deepSeq)$('deepTimeInfo').textContent=e.message}finally{if(token===deepSeq)$('deepTimeRun').disabled=false}
}

/* Shared panel controls, following the citizen survey page. */
(()=>{
 const css=document.createElement('style');css.textContent=`
 main>section.managed-panel>h2{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
 .deso-panel-controls{display:inline-flex;gap:6px;align-items:center;margin-left:auto}
 .deso-panel-controls button{font-size:13px;padding:5px 9px;min-height:30px}
 .managed-panel [hidden]{display:none!important}
 .managed-panel:fullscreen,.managed-panel.deso-focus{background:#fff;overflow:auto;padding:20px;box-sizing:border-box}
 .managed-panel.deso-focus{position:fixed;inset:0;z-index:10000;margin:0;border-radius:0;max-width:none}
 .r2-stats{display:flex;gap:12px;flex-wrap:wrap;margin:8px 0}
 .r2-item{display:grid;gap:5px;flex:1 1 200px;max-width:340px;padding:10px;border:1px solid #dbe3eb;border-radius:6px}
 .r2-item progress{width:100%;height:12px}
 .scatter-frame{position:relative;padding-top:34px}
 .scatter-frame>label{position:absolute;top:3px;left:8px;z-index:2;display:inline-flex!important;flex-direction:row;align-items:center;gap:6px}
 #status.deso-sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}
 `;document.head.append(css);
 const plot=$('plot'),reg=$('regression');if(plot&&reg){const frame=document.createElement('div');frame.className='scatter-frame';plot.before(frame);frame.append(reg.closest('label'),plot)}
 const panels=[];let fallback=null;
 function resize(section){requestAnimationFrame(()=>{for(const gd of section.querySelectorAll('.js-plotly-plot'))if(gd.offsetWidth&&gd.offsetHeight)Plotly.Plots.resize(gd);if(section.querySelector('#mapPlot')&&mapInstance)mapInstance.invalidateSize()})}
 // Separate the two demographic charts previously sharing one panel.
 const birth=$('demoBirth');if(birth){const heading=birth.previousElementSibling;if(heading?.tagName==='H2'){const section=document.createElement('section');birth.closest('section').after(section);section.append(heading,birth)}}
 for(const [i,section] of [...document.querySelectorAll('main > section')].entries()){
  const h=section.querySelector(':scope > h2');if(!h)continue;
  const title=h.textContent,body=document.createElement('div');body.id='deso-panel-'+i;
  for(const node of [...section.childNodes])if(node!==h)body.append(node);
  const controls=document.createElement('span');controls.className='deso-panel-controls';
  const button=(label,aria)=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.setAttribute('aria-label',aria);return b};
  const top=button('↑','Till toppen av sidan'),focus=button('⛶ Fokusläge','Fokusläge: '+title),collapse=button('−','Minimera '+title);
  collapse.setAttribute('aria-controls',body.id);collapse.setAttribute('aria-expanded','true');
  function setCollapsed(value){body.hidden=value;collapse.textContent=value?'+':'−';collapse.setAttribute('aria-expanded',String(!value));collapse.setAttribute('aria-label',(value?'Visa ':'Minimera ')+title);if(!value)resize(section)}
  function sync(){const active=document.fullscreenElement===section||fallback===section;focus.textContent=active?'Avsluta fokusläge':'⛶ Fokusläge';focus.setAttribute('aria-pressed',String(active));collapse.disabled=active;resize(section)}
  function exitFallback(){if(fallback){fallback.classList.remove('deso-focus');fallback=null;panels.forEach(p=>p.sync())}}
  collapse.onclick=()=>setCollapsed(!body.hidden);
  top.onclick=async()=>{exitFallback();if(document.fullscreenElement)await document.exitFullscreen();window.scrollTo({top:0,behavior:'smooth'})};
  focus.onclick=async()=>{if(fallback===section){exitFallback();return}if(document.fullscreenElement){await document.exitFullscreen();return}exitFallback();setCollapsed(false);try{await section.requestFullscreen()}catch{fallback=section;section.classList.add('deso-focus');sync()}};
  controls.append(top,focus,collapse);h.after(controls); // separate sibling so dynamic heading text cannot destroy controls
  const head=document.createElement('div');head.style.cssText='display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap';h.before(head);head.append(h,controls);
  section.append(body);section.classList.add('managed-panel');panels.push({sync});
 }
 document.addEventListener('fullscreenchange',()=>panels.forEach(p=>p.sync()));
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&fallback){fallback.classList.remove('deso-focus');fallback=null;panels.forEach(p=>p.sync())}});
})();

let educationSeq=0;
async function renderEducationProfiles(){
 const token=++educationSeq,year=$('year').value,selected=$('focus').value,scope=$('comparison').value,share=$('educationAreaMeasure').value==='share';
 const current=()=>token===educationSeq&&year===$('year').value&&selected===$('focus').value&&scope===$('comparison').value&&share===($('educationAreaMeasure').value==='share');
 const label=municipalities.find(m=>m.value===selected)?.name||selected;
 $('educationProfileInfo').textContent='Läser utbildningsprofil…';$('educationTotal').textContent='';
 if(!education.years.includes(year)){
 for(const id of ['educationProfile','educationCounts','educationReferences'])Plotly.purge(id);
 $('educationProfileInfo').textContent='Utbildningsstatistik saknas för '+year;return true;
 }
 const source=educationSource(year),roles=source.category_roles,cats=roles.map(r=>educationLabels[r]);
 const [rows,refs]=await Promise.all([load('data/education-deso-'+year+'.json'),load('data/education-reference-'+year+'.json')]);
 if(!current())return false;
 const all=Object.entries(rows),local=all.filter(([k])=>k.startsWith(selected)),other=all.filter(([k])=>!k.startsWith(selected)&&withinReference(k,scope,selected));
 const complete=group=>group.filter(([,r])=>educationValue(r,'total',false,source)!==null);
 const summary=group=>{
 const valid=complete(group),counts=roles.map((_,i)=>valid.reduce((s,[,row])=>s+row[i],0)),total=valid.length?counts.reduce((s,v)=>s+v,0):null;
 return {counts,total,shares:counts.map(v=>total>0?100*v/total:null),n:valid.length,all:group.length};
 };
 const profiles=[{name:label,data:summary(local),color:'#2563eb'},{name:referenceLabel(scope,selected,true),data:summary(other),color:'#9ca3af'}].filter(g=>g.data.all);
 const primary=summary(local),config={responsive:true,displaylogo:false};
 await Plotly.react('educationProfile',profiles.map(g=>({type:'bar',name:g.name,x:cats,y:g.data.shares,customdata:g.data.counts.map(v=>[g.data.n?v:null,g.data.total,g.data.n,g.data.all]),marker:{color:g.color},hovertemplate:'%{x}<br>Andel: %{y:.2f} %<br>Antal: %{customdata[0]}<br>Nämnare: %{customdata[1]}<br>Kompletta DeSO: %{customdata[2]} / %{customdata[3]}<extra>%{fullData.name}</extra>'})),{barmode:'group',yaxis:{title:'Andel (%)',range:[0,100]},xaxis:{automargin:true},margin:{l:85,r:20,t:20,b:120},legend:{orientation:'h'}},config);
 if(!current())return false;
 const lookup=names[source.deso_version],sorted=complete(local).filter(([,r])=>!share||educationValue(r,'total',false,source)>0).sort((a,b)=>educationValue(b[1],'total',false,source)-educationValue(a[1],'total',false,source)||a[0].localeCompare(b[0]));
 const colors=['#64748b','#e69b42','#399879','#2475b9','#9ca3af'];
 await Plotly.react('educationCounts',roles.map((role,i)=>({type:'bar',name:cats[i],x:sorted.map(([code])=>code),y:sorted.map(([,r])=>educationValue(r,role,share,source)),customdata:sorted.map(([code,r])=>[lookup[code]?.[0]||code,r[i],educationValue(r,'total',false,source)]),marker:{color:colors[i]},hovertemplate:'%{customdata[0]} · %{x}<br>Antal: %{customdata[1]}<br>Totalt: %{customdata[2]}'+(share?'<br>Andel: %{y:.2f} %':'')+'<extra>%{fullData.name}</extra>'})),{barmode:'stack',xaxis:{tickangle:-60,automargin:true},yaxis:{title:share?'Andel (%)':'Antal personer',...(share?{range:[0,100]}:{rangemode:'tozero'})},margin:{l:75,r:20,t:20,b:140},legend:{orientation:'h'}},config);
 if(!current())return false;
 const refRoles=[...roles,'post_secondary'];
 const official=[[selected,label,'#2563eb'],[selected.slice(0,2),'Kommunens län','#94a3b8'],['00','Riket','#475569']];
 await Plotly.react('educationReferences',official.map(([code,name,color])=>({type:'bar',name,x:refRoles.map(r=>educationLabels[r]),y:refRoles.map(r=>educationValue(refs[code],r,true,source)),customdata:refRoles.map(r=>[educationValue(refs[code],r,false,source),educationValue(refs[code],'total',false,source)]),marker:{color},hovertemplate:'%{x}<br>Andel: %{y:.2f} %<br>Antal: %{customdata[0]}<br>Nämnare: %{customdata[1]}<extra>%{fullData.name}</extra>'})),{barmode:'group',xaxis:{automargin:true},yaxis:{title:'Andel (%)',range:[0,100]},margin:{l:75,r:20,t:20,b:130},legend:{orientation:'h'}},config);
 if(!current())return false;
 $('educationTotal').textContent=primary.total===null?'Inget komplett underlag':fmt(primary.total)+' personer i '+label+' (summa kompletta DeSO)';
 $('educationProfileInfo').textContent=label+' · '+year+' · '+primary.n+' av '+primary.all+' DeSO med kompletta värden · '+source.age_by_year[year]+' år · SCB '+source.table;
 return true;
}


/* National target-by-indicator table: same per-source values as the matrix,
   but only two Pearson calculations per variable. Plotly is loaded on demand. */
const corrTableFilters=['year','sex','corrMeasure','corrAge','corrBasAge','tableMeasure'];
let corrTableSeq=0,corrTableRows=[],corrTableContext=null,corrTableVectors=null;
let corrDetailSeq=0,corrDetailQueue=Promise.resolve();
function corrTableGroup(topic){
 return topic==='housing'?'Bostadsbestånd':topic==='education'?'Utbildningsnivå':topic.startsWith('bas-')?'Arbetsmarknad':'Demografi';
}
const corrTableHeadOrders={
 group:['group-asc','group-desc'],name:['name','name-desc'],
 low:['low-asc','low-desc','low-abs'],'low-n':['low-n-asc','low-n-desc'],
 wage:['wage-asc','wage-desc','wage-abs'],'wage-n':['wage-n-asc','wage-n-desc']
};
function corrTableSort(rows){
 const order=$('tableSort').value;
 const nameCmp=(a,b)=>a.name.localeCompare(b.name,'sv');
 if(order==='name'||order==='name-desc')return [...rows].sort((a,b)=>(order==='name'?1:-1)*nameCmp(a,b));
 if(order.startsWith('group-'))return [...rows].sort((a,b)=>(order==='group-asc'?1:-1)*a.group.localeCompare(b.group,'sv')||nameCmp(a,b));
 const parts=order.split('-'),key=parts[0],direction=parts.at(-1),metric=parts[1]==='n'?'n':'r';
 const score=r=>direction==='abs'?Math.abs(r):direction==='asc'?-r:r;
 return [...rows].sort((a,b)=>{
 const x=a[key][metric],y=b[key][metric];
 return (x===null&&y===null?0:x===null?1:y===null?-1:score(y)-score(x))||nameCmp(a,b);
 });
}
function syncCorrTableSortHeaders(){
 const order=$('tableSort').value;
 for(const button of document.querySelectorAll('[data-sort-head]')){
 const [asc,desc,abs]=corrTableHeadOrders[button.dataset.sortHead],state=order===asc?'ascending':order===desc?'descending':order===abs?'other':'none';
 const th=button.closest('th');
 // aria-sort is only set on the active column.
 if(state==='none')th.removeAttribute('aria-sort');else th.setAttribute('aria-sort',state);
 button.querySelector('.sort-mark').textContent=state==='ascending'?'↑':state==='descending'?'↓':state==='other'?'|r| ↓':'↕';
 }
}
function initCorrTableSortHeaders(){
 for(const button of document.querySelectorAll('[data-sort-head]'))button.onclick=()=>{
 const key=button.dataset.sortHead,[asc,desc]=corrTableHeadOrders[key],old=$('tableSort').value;
 // Alphabetic columns initially ascend; numeric columns initially descend.
 $('tableSort').value=old===asc?desc:old===desc?asc:['group','name'].includes(key)?asc:desc;
 renderCorrRankTable();
 };
 syncCorrTableSortHeaders();
}
function renderCorrRankTable(){
 syncCorrTableSortHeaders();
 const group=$('tableGroup').value,q=$('tableSearch').value.trim().toLocaleLowerCase('sv-SE');
 const rows=corrTableSort(corrTableRows.filter(v=>(group==='all'||group===v.group)&&(!q||(v.group+' '+v.name+' '+v.title).toLocaleLowerCase('sv-SE').includes(q))));
 const body=document.createDocumentFragment(),decimal=new Intl.NumberFormat('sv-SE',{minimumFractionDigits:3,maximumFractionDigits:3});
 for(const v of rows){
 const tr=document.createElement('tr');tr.dataset.variable=v.name;tr.dataset.group=v.group;
 const td=(value,cls)=>{const el=document.createElement('td');el.textContent=value;if(cls)el.className=cls;tr.append(el);return el};
 td(v.group,'group');td(v.name).title=v.title;
 for(const key of ['low','wage']){
 const {r,n}=v[key],el=td(r===null?'–':(r>0?'+':'')+decimal.format(r),'num r');
 el.dataset.target=key;el.dataset.r=r===null?'':String(r);el.dataset.n=String(n);
 el.title=r===null?'Ej definierad korrelation (antal giltiga par: '+n+')':v.title+' · r = '+r;
 if(r!==null){
 const b=document.createElement('button');b.type='button';b.textContent=el.textContent;b.setAttribute('aria-label','Visa spridningsdiagram: '+v.name+' och '+(key==='low'?'låg ekonomisk standard':'löneinkomst'));b.onclick=()=>openCorrDetail(v.name,key);el.replaceChildren(b);
 el.style.backgroundColor=r<0?'rgba(185,28,28,'+(0.05+Math.abs(r)*.17)+')':'rgba(37,99,235,'+(0.05+Math.abs(r)*.17)+')';el.style.color=r<0?'#8f1919':'#174d94'}
 td(n.toLocaleString('sv-SE'),'num');
 }body.append(tr)
 }
 $('corrRankTable').tBodies[0].replaceChildren(body);
 $('corrTableStatus').textContent=rows.length+' av '+corrTableRows.length+' variabler · '+(corrTableContext?'Sverige · DeSO · '+corrTableContext.year:'Inväntar data');
}
function tableAgeOptions(){
 const year=$('year').value,prior=$('corrBasAge').value,ages=basAges.filter(a=>basValidAge(a,year));
 opts('corrBasAge',ages.map(value=>({value,label:value.replace('-','–')+' år'})),ages.includes(prior)?prior:'20-64');
}
async function renderCorrelationTable(){
 const token=++corrTableSeq,year=$('year').value,sex=$('sex').value,measure=$('corrMeasure').value,age=$('corrAge').value,basAge=$('corrBasAge').value,mode=$('tableMeasure').value;
 closeCorrDetail();corrTableRows=[];corrTableContext=null;corrTableVectors=null;$('tableExport').disabled=true;$('corrRankTable').tBodies[0].replaceChildren();$('corrTableStatus').textContent='Beräknar…';$('status').textContent='Läser statistik och beräknar parvisa samband…';
 try{
 const [wages,standards,vars]=await Promise.all([
 load('data/'+encodeURIComponent(year+'-'+sex)+'.json'),load('data/standard-'+year+'.json'),
 loadCorrelationVariables(year,sex,measure,age,'table',mode,mode,mode,mode,basAge)]);
 if(token!==corrTableSeq)return;
 const lowName='Låg ekonomisk standard, procent',lowIdx=standard.ages.indexOf(age)*3+standard.measures.indexOf(lowName),wageIdx=incomeIndex('löneinkomst',measure);
 if(!standard.measures.includes(lowName)||!income.components.includes('löneinkomst')||lowIdx<0||wageIdx<0)throw Error('Målvariabler saknas i källan.');
 const col=(rows,idx)=>new Map(Object.entries(rows).filter(([,r])=>Number.isFinite(r[idx])).map(([k,r])=>[k,r[idx]]));
 const low=col(standards,lowIdx),wage=col(wages,wageIdx);
 corrTableRows=vars.map(v=>({name:v.name,title:v.title,group:corrTableGroup(v.topic),low:pairCorrelation(low,v.values),wage:pairCorrelation(wage,v.values)}));
 corrTableContext={year,sex,measure,age,basAge,mode};
 corrTableVectors={targets:{low,wage},vars:new Map(vars.map(v=>[v.name,v]))};
 renderCorrRankTable();$('tableExport').disabled=false;
 $('status').textContent=year+' · DeSO '+(year>='2024'?'2025':'2018')+' · '+(mode==='share'?'Andelar (%)':'Antal')+' · Löneinkomst: '+measure+' · '+sex+' · Ekonomisk standard: '+age+' · Utbildning '+educationSource(year).age_by_year[year]+' år';
 }catch(e){if(token===corrTableSeq){$('status').textContent='Kunde inte beräkna: '+e.message;$('corrTableStatus').textContent='Inga resultat.';}}
}
function corrTableCSV(){
 if(!corrTableContext)return;
 const {year,sex,measure,age,basAge,mode}=corrTableContext;
 const field=v=>'"'+String(v??'').replaceAll('"','""')+'"',num=v=>v===null?'':String(v).replace('.',',');
 const out=[['År','Geografi','Kön (könsuppdelade källor)','Löneinkomstmått','Ekonomisk standard – ålder','Arbetsmarknadsstatus – ålder','Variabelmått','Statistikområde','Variabel','Definition','Låg ekonomisk standard – Pearson r','Låg ekonomisk standard – antal DeSO','Löneinkomst – Pearson r','Löneinkomst – antal DeSO']];
 for(const v of corrTableSort(corrTableRows))out.push([year,'Sverige, DeSO',sex,measure,age,basAge,mode==='share'?'Andel (%)':'Antal',v.group,v.name,v.title,num(v.low.r),v.low.n,num(v.wage.r),v.wage.n]);
 const url=URL.createObjectURL(new Blob(['\ufeff',out.map(row=>row.map(field).join(';')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
 const a=document.createElement('a');a.href=url;a.download='korrelationstabell-sverige-'+year+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function initCorrelationTable(){
 [income,standard,demographic,housing,education,bas]=await Promise.all(['manifest.json','standard-manifest.json','demographic-manifest.json','housing-manifest.json','education-manifest.json','bas-manifest.json'].map(p=>load('data/'+p)));
 const sets=[standard.years,...Object.values(demographic.sources).map(s=>s.years),housing.years,education.years,bas.years];
 const years=income.years.filter(y=>sets.every(s=>s.includes(y))).sort().reverse();
 if(!years.length)throw Error('Inga gemensamma statistikår.');
 opts('year',years,years[0]);opts('sex',income.sexes.map(value=>({value,label:value[0].toUpperCase()+value.slice(1)})),'totalt');
 opts('corrMeasure',income.measures,'Medelvärde för samtliga, tkr');opts('corrAge',standard.ages,'totalt ålder');tableAgeOptions();
 for(const id of corrTableFilters){$(id).disabled=false;$(id).onchange=()=>{if(id==='year')tableAgeOptions();renderCorrelationTable()}}
 for(const id of ['tableGroup','tableSort'])$(id).onchange=renderCorrRankTable;
 initCorrTableSortHeaders();
 $('tableSearch').oninput=renderCorrRankTable;$('tableExport').onclick=corrTableCSV;
 $('corrDetailClose').onclick=closeCorrDetail;$('corrDetail').addEventListener('close',()=>{if(!$('corrDetail').open)clearCorrDetail()});
 await renderCorrelationTable();
}

function clearCorrDetail(){
 corrDetailSeq++;$('corrDetailPlot').removeAttribute('data-ready');
 $('corrDetailStats').replaceChildren();
 // Release WebGL resources once any in-flight plot has finished.
 corrDetailQueue=corrDetailQueue.catch(()=>{}).then(()=>{if(!$('corrDetail').open&&window.Plotly)Plotly.purge('corrDetailPlot')});
}
function closeCorrDetail(){
 const dialog=$('corrDetail');
 if(dialog.open)dialog.close();
 clearCorrDetail();
}
function corrDetailPoints(variable,target){
 const points=[];
 for(const [code,x] of variable)if(target.has(code))points.push({code,x,y:target.get(code)});
 return points;
}
async function openCorrDetail(name,key){
 const ctx=corrTableContext,vector=corrTableVectors?.vars.get(name),target=corrTableVectors?.targets[key],row=corrTableRows.find(v=>v.name===name);
 if(!ctx||!vector||!target||!row||row[key].r===null)return;
 const token=++corrDetailSeq,dialog=$('corrDetail'),plot=$('corrDetailPlot');
 const current=()=>token===corrDetailSeq&&dialog.open&&ctx===corrTableContext;
 plot.removeAttribute('data-ready');$('corrDetailStats').replaceChildren();
 const yTitle=key==='low'?'Låg ekonomisk standard (%) · '+ctx.age:'Löneinkomst · '+ctx.measure+' · '+ctx.sex;
 $('corrDetailTitle').textContent=name+' × '+(key==='low'?'låg ekonomisk standard':'löneinkomst');
 $('corrDetailInfo').textContent='Läser spridningsdiagram…';
 if(!dialog.open)dialog.showModal();
 try{
 const points=corrDetailPoints(vector.values,target),fit=regression(points),r=row[key].r;
 if(!fit||points.length!==row[key].n||Math.abs(fit.r-r)>1e-9)throw Error('Diagrammets underlag avviker från tabellen.');
 const [lookup]=await Promise.all([load('data/names-'+(ctx.year>='2024'?'2025':'2018')+'.json'),ensurePlotly()]);
 if(!current())return;
 const groups=[points.filter(p=>!p.code.startsWith('2580')),points.filter(p=>p.code.startsWith('2580'))];
 const traces=groups.map((g,i)=>({type:'scattergl',mode:'markers',name:(i?'Luleå':'Övriga Sverige')+' (n='+g.length.toLocaleString('sv-SE')+')',x:g.map(p=>p.x),y:g.map(p=>p.y),customdata:g.map(p=>[p.code,lookup[p.code]?.[1]||p.code.slice(0,4),lookup[p.code]?.[0]||'']),marker:{color:i?'#2563eb':'#94a3b8',size:i?8:5,opacity:i?.9:.45},hovertemplate:'DeSO %{customdata[0]}<br>%{customdata[1]} · %{customdata[2]}<br>X: %{x:.3f}<br>Y: %{y:.3f}<extra></extra>'})).filter(t=>t.x.length);
 traces.push({type:'scatter',mode:'lines',name:'Regression – hela Sverige',x:[fit.lo,fit.hi],y:[fit.intercept+fit.slope*fit.lo,fit.intercept+fit.slope*fit.hi],line:{color:'#17283c',width:2},hovertemplate:'Modellvärde: %{y:.3f}<extra></extra>'});
 const xTitle=vector.title||name,layout={xaxis:{title:{text:xTitle},automargin:true},yaxis:{title:{text:yTitle},automargin:true},margin:{l:78,r:24,t:20,b:88},legend:{orientation:'h',y:1.04},hovermode:'closest',dragmode:'zoom'};
 corrDetailQueue=corrDetailQueue.catch(()=>{}).then(async()=>{
 if(!current())return;
 await Plotly.react(plot,traces,layout,{responsive:true,displaylogo:false});
 if(!current())return;
 for(const [label,value] of [['Pearson r',r],['R²',r*r],['Antal DeSO',points.length],['Lutning',fit.slope]]){
 const el=document.createElement('div');el.className='detail-stat';el.dataset.stat=label;el.dataset.value=String(value);
 const cap=document.createElement('small');cap.textContent=label;const strong=document.createElement('strong');strong.textContent=value.toLocaleString('sv-SE',{maximumFractionDigits:label==='Antal DeSO'?0:4});el.append(cap,strong);$('corrDetailStats').append(el);
 }
 $('corrDetailInfo').textContent=ctx.year+' · Sverige · '+xTitle+' · '+yTitle;
 plot.dataset.variable=name;plot.dataset.target=key;plot.dataset.year=ctx.year;plot.dataset.ready='true';
 });
 await corrDetailQueue;
 }catch(e){if(current())$('corrDetailInfo').textContent='Kunde inte visa diagrammet: '+e.message;}
}
