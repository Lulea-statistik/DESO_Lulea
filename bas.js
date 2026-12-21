/* BAS – shared numeric functions and page profiles. Original SCB counts remain intact. */
const basAges=['15-74','16-64','16-65','16-66','20-64','20-65','20-66'];
const basStatus={employed:'Sysselsatta',unemployed:'Arbetslösa',labour_force:'Arbetskraften',outside:'Utanför arbetskraften',population:'Befolkning totalt'};
const basRates={employed:['000002NS','Sysselsättningsgrad'],unemployed:['000002NN','Arbetslöshet'],labour_force:['000002NK','Arbetskraftsdeltagande']};
const basSmall={employed:'0000089X',unemployed:'0000089W',labour_force:'0000089V',outside:'0000089Z',population:'0000089Y'};
const basRef={employed:'000002NT',unemployed:'000002NM',labour_force:'000002NL',population:'000002NU'};
const basSni={'A-U+US':'Totalt sysselsatta','A':'Jordbruk, skogsbruk, fiske','B+C':'Industri och utvinning','D+E':'Energi och miljö','F':'Bygg','G':'Handel','H':'Transport och magasinering','I':'Hotell och restaurang','J':'Information och kommunikation','K':'Finans och försäkring','L':'Fastighet','M+N':'Företagstjänster','O':'Offentlig förvaltning och försvar','P':'Utbildning','Q':'Vård och omsorg','R+S+T+U':'Kultur, fritid och övriga tjänster','US':'Uppgift saknas'};
const basSectors={'010':'Totalt sysselsatta','030':'Näringslivet','550':'Offentlig förvaltning'};
const basThemes={status:'Arbetsmarknadsstatus',industry:'Näringsgren (SNI 2007)',sector:'Sektor'};
const basSex=sex=>sex==='män'?'1':sex==='kvinnor'?'2':'1+2';
const basKind=src=>src.slice(4);
const basCategories=kind=>kind==='status'?basStatus:kind==='industry'?basSni:basSectors;
const basTotal=kind=>kind==='status'?'population':kind==='industry'?'A-U+US':'010';
const basLabel=(kind,role,share)=>kind==='status'&&share?(basRates[role]?.[1]||'Andel utanför arbetskraften'):basCategories(kind)[role];
const basPath=(kind,level,year)=>'data/bas-'+kind+'-'+level+'-'+year+'.json';
function basIndex(pack,selection){
 let index=0;
 for(const dim of pack.axis_order){
  const values=pack.axes[dim],code=selection[dim]??(values.length===1?values[0]:null),offset=values.indexOf(code);
  if(offset<0)return -1;
  index=index*values.length+offset;
 }
 return index;
}
function basPair(pack,row,kind,role,sex,age,level){
 const ref=level==='reference',base={Kon:basSex(sex),Alder:age};
 const get=selection=>{const i=basIndex(pack,{...base,...selection});const v=i<0?null:row?.[i];return Number.isFinite(v)&&v>=0?v:null};
 const status=r=>{
  if(ref&&r==='outside'){
   const v=['000002NR','000002NP','000002NQ','000002NO'].map(ContentsCode=>get({ContentsCode}));
   return v.every(Number.isFinite)?v.reduce((a,b)=>a+b,0):null;
  }
  return get({ContentsCode:(ref?basRef:basSmall)[r]});
 };
 if(kind==='status')return {n:status(role),d:status(role==='unemployed'?'labour_force':'population')};
 const dim=kind==='industry'?'SNI2007':'ArbetsSektor';
 return {n:get({[dim]:role}),d:get({[dim]:basTotal(kind)})};
}
function basValue(pair,share){return Number.isFinite(pair.n)&&(!share||Number.isFinite(pair.d)&&pair.d>0)?(share?100*pair.n/pair.d:pair.n):null}
function basValidAge(age,year){return !['16-66','20-66'].includes(age)||Number(year)>=2026}
function basAgeOptions(a){
 const kind=basKind($(a+'s').value),age=$(a+'a'),old=age.value,year=$('year').value||bas.years.at(-1),role=$(a+'c').value,share=$(a+'m').value==='Andel (%)';
 if(kind!=='status'){opts(a+'a',[{value:'15-74',label:'15–74 år'}],'15-74');age.disabled=true;return}
 const years=standalone==='time'?bas.years:[year];
 const eligible=basAges.filter(v=>years.some(y=>basValidAge(v,y)));
 const available=eligible.filter(v=>years.some(y=>{
  if(!basValidAge(v,y))return false;
  const c=basUI.availability[y]?.deso?.[v]?.coverage_by_measure;
  return !c||c[basSmall[role]]?.non_null>0&&(!share||c[basSmall[role==='unemployed'?'labour_force':'population']]?.positive>0);
 }));
 const ages=available.length?available:eligible;
 opts(a+'a',ages.map(v=>({value:v,label:v.replace('-','–')+' år'})),ages.includes(old)?old:ages.includes('20-64')?'20-64':ages[0]);age.disabled=false;
}
function updateBasMeasure(a){
 if(!isBas($(a+'s').value))return;
 const kind=basKind($(a+'s').value),m=$(a+'m'),old=m.value,options=$(a+'c').value===basTotal(kind)?['Antal personer']:['Antal personer','Andel (%)'];
 opts(a+'m',options,options.includes(old)?old:options[0]);m.disabled=options.length===1;
 basAgeOptions(a);
}
function configureBas(a,initial){
 const kind=basKind($(a+'s').value),c=$(a+'c'),m=$(a+'m');
 const priorRole=c.value;
 const cats=basCategories(kind),fallback=kind==='status'?(a==='x'?'employed':'unemployed'):kind==='industry'?'B+C':'030';
 opts(a+'c',Object.entries(cats).map(([value,label])=>({value,label})),!initial&&Object.hasOwn(cats,c.value)?c.value:fallback);
 opts(a+'m',['Antal personer','Andel (%)'],initial||!Object.hasOwn(cats,priorRole)?'Andel (%)':m.value||'Andel (%)');
 updateBasMeasure(a); c.style.backgroundColor='';updateSexFilter();
}
async function basAxis(a,year,sex){
 const kind=basKind($(a+'s').value),role=$(a+'c').value,age=$(a+'a').value,share=$(a+'m').value==='Andel (%)';
 const p=await load(basPath(kind,'deso',year)),values=new Map();
 if(basValidAge(age,year))for(const [code,row] of Object.entries(p.rows)){
  const v=basValue(basPair(p,row,kind,role,sex,age,'deso'),share);if(v!==null)values.set(code,v);
 }
 return {values,title:basLabel(kind,role,share)+' · '+(share?'%':'Antal personer')+' · '+age.replace('-','–')+' år · '+sex,source:bas.packages['bas-'+kind+'-deso-'+year].source,geographyVersion:bas.packages['bas-'+kind+'-deso-'+year].geography_version,areaCodes:new Set(Object.keys(p.rows)),group:sex};
}
function basProfileControls(){
 const kind=$('basTheme').value,year=$('year').value,age=$('basAge'),old=age.value;
 const ages=kind==='status'?basAges.filter(a=>basValidAge(a,year)):['15-74'];
 opts('basAge',ages.map(v=>({value:v,label:v.replace('-','–')+' år'})),ages.includes(old)?old:ages.includes('20-64')?'20-64':ages[0]);
 age.disabled=kind!=='status';
 const roles=Object.keys(basCategories(kind)).filter(r=>r!==basTotal(kind)||$('basMeasure').value==='count');
 const oldRole=$('basAreaRole').value;
 opts('basAreaRole',roles.map(value=>({value,label:basLabel(kind,value,$('basMeasure').value==='share')})),roles.includes(oldRole)?oldRole:roles[0]);
}
function basAggregate(entries,p,kind,role,sex,age,share){
 const pairs=entries.map(([,row])=>basPair(p,row,kind,role,sex,age,'deso')).filter(v=>basValue(v,share)!==null);
 const n=pairs.length?pairs.reduce((s,v)=>s+v.n,0):null,d=pairs.length&&pairs.every(v=>Number.isFinite(v.d))?pairs.reduce((s,v)=>s+v.d,0):null;
 return {value:basValue({n,d},share),n,d,valid:pairs.length,total:entries.length};
}
function basOfficialRate(rate,code,sex,age,role){
 const cc=basRates[role]?.[0];if(!cc)return null;
 const i=rate.columns.findIndex(c=>c[0]===basSex(sex)&&c[1]===age&&c[2]===cc);
 const v=rate.regions[code]?.[i]?.[0];return Number.isFinite(v)?v:null;
}
async function renderBasProfiles(){
 const year=$('year').value,kind=$('basTheme').value,age=$('basAge').value,share=$('basMeasure').value==='share',role=$('basAreaRole').value,sex=$('sex').value,selected=$('focus').value,scope=$('comparison').value;
 const ids=['year','basTheme','basAge','basMeasure','basAreaRole','sex','focus','comparison'],token=filterKey(...ids),current=()=>token===filterKey(...ids);
 $('basProfileInfo').textContent='Läser arbetsmarknadsprofil…';
 if(!bas.years.includes(year)){for(const id of ['basProfile','basCounts','basReferences'])Plotly.purge(id);$('basProfileInfo').textContent='Arbetsmarknadsstatistik saknas för '+year;return true}
 const [p,ref,rate]=await Promise.all([load(basPath(kind,'deso',year)),load(basPath(kind,'reference',year)),kind==='status'&&share?load('data/bas-rates-'+year+'.json'):null]);
 if(!current())return false;
 const all=Object.entries(p.rows),local=all.filter(([k])=>k.startsWith(selected)),other=all.filter(([k])=>!k.startsWith(selected)&&withinReference(k,scope,selected));
 const label=municipalities.find(m=>m.value===selected)?.name||selected;
 const roles=Object.keys(basCategories(kind)).filter(r=>r!==basTotal(kind)||!share);
 const cats=roles.map(r=>basLabel(kind,r,share)),unit=share?'Andel (%)':'Antal personer',config={responsive:true,displaylogo:false};
 const layout={barmode:'group',yaxis:{title:unit,automargin:true,rangemode:'tozero'},xaxis:{automargin:true,tickangle:-30},margin:{l:85,r:20,t:20,b:145},legend:{orientation:'h'}};
 const groupTrace=(entries,name,color)=>{
  const sums=roles.map(r=>basAggregate(entries,p,kind,r,sex,age,share));
  return {type:'bar',name,x:cats,y:sums.map(v=>v.value),customdata:sums.map(v=>[v.n,v.d,v.valid,v.total]),marker:{color},hovertemplate:'%{x}<br>Värde: %{y:.2f}<br>Antal: %{customdata[0]}<br>Nämnare: %{customdata[1]}<br>Giltiga DeSO: %{customdata[2]} / %{customdata[3]}<extra>%{fullData.name}</extra>'};
 };
 await Plotly.react('basProfile',[groupTrace(local,label,'#2563eb'),...(other.length?[groupTrace(other,referenceLabel(scope,selected,true),'#94a3b8')]:[])],layout,config);
 if(!current())return false;
 const lookup=names[year>='2024'?'2025':'2018'];
 const sorted=local.map(([code,row])=>{const pair=basPair(p,row,kind,role,sex,age,'deso');return {code,pair,value:basValue(pair,share)}}).filter(v=>v.value!==null).sort((a,b)=>b.value-a.value||a.code.localeCompare(b.code));
 await Plotly.react('basCounts',[{type:'bar',name:basLabel(kind,role,share),x:sorted.map(v=>v.code),y:sorted.map(v=>v.value),customdata:sorted.map(v=>[lookup[v.code]?.[0]||v.code,v.pair.n,v.pair.d]),marker:{color:'#2563eb'},hovertemplate:'%{customdata[0]} · %{x}<br>Värde: %{y:.2f}<br>Antal: %{customdata[1]}<br>Nämnare: %{customdata[2]}<extra></extra>'}],layout,config);
 if(!current())return false;
 const refs=[[selected,label,'#2563eb'],[selected.slice(0,2),'Kommunens län','#94a3b8'],['00','Riket','#475569']];
 await Plotly.react('basReferences',refs.map(([code,name,color])=>{
  const pairs=roles.map(r=>basPair(ref,ref.rows[code],kind,r,sex,age,'reference'));
  const ys=roles.map((r,i)=>{
   if(!basValidAge(age,year))return null;
   if(kind==='status'&&share&&basRates[r])return basOfficialRate(rate,code,sex,age,r);
   return basValue(pairs[i],share);
  });
  return {type:'bar',name,x:cats,y:ys,customdata:pairs.map((v,i)=>[v.n,v.d,kind==='status'&&share&&basRates[roles[i]]?'Publicerad SCB-andel':'Beräknad från publicerade antal']),marker:{color},hovertemplate:'%{x}<br>Värde: %{y:.2f}<br>Antal: %{customdata[0]}<br>Nämnare: %{customdata[1]}<br>%{customdata[2]}<extra>%{fullData.name}</extra>'};
 }),layout,config);
 if(!current())return false;
 $('basProfileInfo').textContent=label+' · '+year+' · '+age.replace('-','–')+' år · '+sex+' · '+sorted.length+' av '+local.length+' DeSO med giltigt värde för '+basLabel(kind,role,share)+'.';
 return true;
}


/* Annual compact columns retain numerator and denominator for exact weighted shares. */
async function basTimeColumn(year,kind,role,sex,age,share,signal,level='deso'){
 const path=basPath(kind,level,year),key=path+'#time:'+role+':'+sex+':'+age+':'+share;
 if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 if(timeColumns.has(key)){const hit=timeColumns.get(key);timeColumns.delete(key);timeColumns.set(key,hit);return hit}
 if(!basValidAge(age,year))return [];
 const official=level==='reference'&&kind==='status'&&share&&!!basRates[role];
 const [pack,rate]=await Promise.all([cache.has(path)?cache.get(path):fetchStatisticJSON(path,signal),official?fetchStatisticJSON('data/bas-rates-'+year+'.json',signal):null]);
 if(signal.aborted)throw new DOMException('Avbruten','AbortError');
 const values=[];
 for(const [code,row] of Object.entries(pack.rows)){
  const pair=basPair(pack,row,kind,role,sex,age,level);
  const v=official?basOfficialRate(rate,code,sex,age,role):basValue(pair,share);
  if(v!==null)values.push([code,v,pair.d,pair.n]);
 }
 timeColumns.set(key,values);while(timeColumns.size>42)timeColumns.delete(timeColumns.keys().next().value);
 return values;
}
async function renderBasReferenceTime(results,selected,label,title,kind,role,share,token){
 if(!$('basReferenceSection')||token!==timeSeq)return;
 const codes=[selected,selected.slice(0,2),'00'],labels=[label+' – SCB kommun','Kommunens län – SCB','Riket – SCB'],colors=['#2563eb','#64748b','#111827'];
 const method=kind==='status'&&share&&basRates[role]?'Publicerad SCB-andel':kind==='status'&&role==='outside'?'Beräknat från fyra publicerade statusgrupper'+(share?' och publicerad befolkning':''):share?'Beräknad från publicerade antal':'Publicerat SCB-antal';
 const traces=codes.map((code,i)=>({type:'scatter',mode:'lines+markers',name:labels[i],legendgroup:code,x:results.map(p=>p.year),y:results.map(p=>p.values.get(code)?.[0]??null),customdata:results.map(p=>[p.values.get(code)?.[2]??null,p.values.get(code)?.[1]??null,method]),connectgaps:false,line:{color:colors[i],width:2},marker:{color:colors[i]},hovertemplate:'År: %{x}<br>'+title+': %{y:.2f}'+(share?' %<br>Antal: %{customdata[0]}<br>Nämnare: %{customdata[1]}':'')+'<br>%{customdata[2]}<extra>%{fullData.name}</extra>'}));
 $('basReferenceSection').hidden=false;
 $('basReferenceMethod').textContent=method+'. '+(kind==='sector'&&role==='030'?'SCB:s definition av näringslivet kan skilja sig mellan DeSO och kommun-/läns-/riksstatistik. ':'')+'Ingen DeSO-gränsändring 2024 på referensnivå. Saknade värden visas som luckor.';
 await Plotly.react('basReferencePlot',traces,{margin:{l:85,r:20,t:30,b:70},xaxis:{title:'År',dtick:1},yaxis:{title,automargin:true},legend:{orientation:'h'}},{responsive:true,displaylogo:false});
}

/* BAS correlations use resident-side DeSO counts, never municipal reference rates. */
function basCorrelationDefs(mode){
 const share=mode==='share';
 return Object.keys(basThemes).flatMap(kind=>Object.keys(basCategories(kind)).filter(role=>!share||role!==basTotal(kind)).map(role=>({kind,role,name:'Arbetsmarknad – '+basThemes[kind]+': '+basLabel(kind,role,share)})));
}
function basCorrelationVariables(pack,year,kind,mode,sex,statusAge){
 const age=kind==='status'?statusAge:'15-74',share=mode==='share';
 const defs=basCorrelationDefs(mode).filter(v=>v.kind===kind);
 return defs.map(v=>{
  const values=new Map();
  if(basValidAge(age,year))for(const [code,row] of Object.entries(pack.rows)){
   const value=basValue(basPair(pack,row,kind,v.role,sex,age,'deso'),share);
   if(value!==null)values.set(code,value);
  }
  return {name:v.name,topic:'bas-'+kind,title:basLabel(kind,v.role,share)+' · '+(share?'Andel (%)':'Antal personer')+' · '+age.replace('-','–')+' år · '+sex,values};
 });
}
