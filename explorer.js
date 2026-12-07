const $=id=>document.getElementById(id);
const dedicated=!!document.querySelector('[data-standard]');
let income,standard,names={},points=[],seq=0;
const cache=new Map();
async function load(path,type='json'){
 if(!cache.has(path)){const p=fetch(path).then(async r=>{if(!r.ok)throw Error('Data saknas: '+path);if(type==='csv'){const v=Papa.parse(await r.text(),{header:true,skipEmptyLines:true});if(v.errors.length)throw Error('CSV-fel: '+path);return v.data}return r.json()});cache.set(path,p);p.catch(()=>cache.delete(path))}
 return cache.get(path)
}
function opts(id,values,selected){$(id).replaceChildren(...values.map(v=>new Option(v.label??v,v.value??v)));if(selected&&values.some(v=>(v.value??v)===selected))$(id).value=selected}
function configure(a,initial=false){
 const isStandard=$(a+'s').value==='standard';
 const c=$(a+'c'),m=$(a+'m'),age=$(a+'a');
 const oldC=c.value,oldM=m.value,oldA=age.value;
 opts(a+'a',standard.ages,oldA||'totalt ålder');age.disabled=!isStandard;
 if(isStandard){opts(a+'c',standard.measures,initial?(a==='x'?standard.measures[0]:standard.measures[1]):oldC);opts(a+'m',['Enligt variabel']);m.disabled=true}
 else{opts(a+'c',income.components,initial?(a==='x'?'löneinkomst':'nettoinkomst'):oldC);opts(a+'m',income.measures,oldM==='Enligt variabel'||!oldM?'Medelvärde för samtliga, tkr':oldM);m.disabled=false}
 $('sex').disabled=['x','y'].every(v=>$(v+'s').value==='standard');
}
async function axis(a,year,sex){
 const src=$(a+'s').value,c=$(a+'c').value,m=$(a+'m').value,age=$(a+'a').value;
 const values=new Map();
 if(src==='standard'){
 const idx=standard.ages.indexOf(age)*3+standard.measures.indexOf(c);
 const rows=await load('data/standard-'+year+'.json');
 for(const [code,row] of Object.entries(rows)){if(Number.isFinite(row[idx]))values.set(code,row[idx])}
 return {values,title:c+' · '+age,source:'TAB6685',group:age}
 }
 const rows=await load('data/'+encodeURIComponent(year+'-'+sex)+'.csv','csv');
 for(const row of rows){if(row.component===c&&row.measure===m&&row.value.trim()!==''&&Number.isFinite(Number(row.value)))values.set(row.region,Number(row.value))}
 return {values,title:c+' · '+m+' · '+sex,source:'TAB6683',group:sex}
}
async function render(){
 const token=++seq,year=$('year').value,sex=$('sex').value;
 $('export').disabled=true;$('status').textContent='Läser statistik…';
 try{
 const [x,y]=await Promise.all([axis('x',year,sex),axis('y',year,sex)]);
 if(token!==seq)return;
 const lookup=names[year>='2024'?'2025':'2018'];
 points=[...x.values].filter(([code])=>y.values.has(code)).map(([region,v])=>({region,regso:lookup[region]?.[0]||'RegSO-namn saknas',kommun:lookup[region]?.[1]||region.slice(0,4),x:v,y:y.values.get(region),year,x_variable:x.title,y_variable:y.title,x_source:x.source,y_source:y.source}));
 const selected=$('focus').value,groups=[points.filter(p=>!p.region.startsWith(selected)),points.filter(p=>p.region.startsWith(selected))];
 const traces=groups.map((g,i)=>({type:'scattergl',mode:'markers',name:i?'Luleå':'Övriga Sverige',x:g.map(p=>p.x),y:g.map(p=>p.y),customdata:g.map(p=>[p.regso,p.kommun,p.region]),hovertemplate:'<b>%{customdata[0]}</b> (RegSO)<br>Kommun: %{customdata[1]}<br>DeSO: %{customdata[2]}<br>'+x.title+': %{x}<br>'+y.title+': %{y}<extra></extra>',marker:{color:i?'#2563eb':'#9ca3af',size:i?9:5,opacity:i?.95:.35}}));
 await Plotly.react('plot',traces,{margin:{l:110,r:25,t:20,b:110},xaxis:{title:x.title,automargin:true},yaxis:{title:y.title,automargin:true},legend:{orientation:'h'},hovermode:'closest'},{responsive:true,displaylogo:false});
 if(token!==seq)return;
 $('status').textContent=points.length.toLocaleString('sv-SE')+' områden med båda värdena · '+groups[1].length+' framhävda · '+year+(points.length?'':' · Inga gemensamma värden');$('export').disabled=!points.length;
 }catch(e){if(token!==seq)return;$('status').textContent=e.message;Plotly.purge('plot')}
}
$('export').onclick=()=>{const url=URL.createObjectURL(new Blob(['\ufeff',Papa.unparse(points)],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='deso-'+$('year').value+'.csv';a.click();URL.revokeObjectURL(url)};
(async()=>{try{
 [income,standard,names['2018'],names['2025']]=await Promise.all(['manifest.json','standard-manifest.json','names-2018.json','names-2025.json'].map(p=>load('data/'+p)));
 opts('year',income.years.filter(y=>standard.years.includes(y)).reverse());opts('sex',income.sexes,'totalt');opts('focus',[{value:'2580',label:'Luleå (2580)'}]);
 for(const a of ['x','y']){opts(a+'s',dedicated?[{value:'standard',label:'Ekonomisk standard'}]:[{value:'income',label:'Inkomststruktur'},{value:'standard',label:'Ekonomisk standard'}]);configure(a,true)}
 for(const el of document.querySelectorAll('select'))el.onchange=()=>{if(el.id==='xs'||el.id==='ys')configure(el.id[0]);render()};
 await render()
 }catch(e){$('status').textContent=e.message}})();
