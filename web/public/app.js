'use strict';
const $=id=>document.getElementById(id);
let space=null;
try{space=JSON.parse(localStorage.getItem('starlight-space')||'null')}catch{}
const root=document.documentElement, preference=matchMedia('(prefers-color-scheme: dark)');
let chosen=null;
try{const saved=localStorage.getItem('status-theme');if(saved==='dark'||saved==='light')chosen=saved}catch{}
function applyTheme(){
 const dark=(chosen||(preference.matches?'dark':'light'))==='dark';
 root.dataset.theme=dark?'dark':'light';
 $('theme').textContent=dark?'☼':'☾';
 $('theme').setAttribute('aria-label',dark?'Включить светлую тему':'Включить тёмную тему');
 $('theme').setAttribute('aria-pressed',String(dark));
}
applyTheme();
$('theme').onclick=()=>{chosen=root.dataset.theme==='dark'?'light':'dark';applyTheme();try{localStorage.setItem('status-theme',chosen)}catch{}};
preference.addEventListener('change',()=>{if(!chosen)applyTheme()});
function save(s){space=s;try{localStorage.setItem('starlight-space',JSON.stringify(s))}catch{} show()}
function valid(s){return s&&typeof s.reader==='string'&&typeof s.writer==='string'&&/^[\w-]{40,60}$/.test(s.reader)&&/^[\w-]{40,60}$/.test(s.writer)}
function show(){
 $('welcome').hidden=valid(space);$('workspace').hidden=!valid(space);$('error').textContent='';
 if(!valid(space))return;
 const url=location.origin+location.pathname.replace(/\/$/,'');
 $('command').textContent="curl -fsS '"+url+"/agent.py' -o starlight-agent.py\nSTARLIGHT_STATUS_TOKEN='"+space.writer+"' python3 starlight-agent.py --url '"+url+"' --name 'My server'";
 refresh();
}
async function api(path,options={}){const r=await fetch(path,options);if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
$('create').onclick=async()=>{try{$('create').disabled=true;save(await api('api/create',{method:'POST'}))}catch(e){$('error').textContent='Не удалось создать пространство. '+e.message}finally{$('create').disabled=false}};
$('restore').onclick=()=>$('file').click();
$('file').onchange=async()=>{try{const f=$('file').files[0];if(!f||f.size>4096)throw Error();const s=JSON.parse(await f.text());if(!valid(s))throw Error();await api('api/metrics',{headers:{Authorization:'Bearer '+s.reader}});save(s)}catch{$('error').textContent='Файл ключей недействителен.'}finally{$('file').value=''}};
$('backup').onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(space)],{type:'application/json'}));a.download='starlight-status-keys.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)};
$('switch').onclick=()=>{space=null;try{localStorage.removeItem('starlight-space')}catch{}show()};
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText($('command').textContent);$('copy').textContent='Скопировано';setTimeout(()=>$('copy').textContent='Скопировать команду',1800)}catch{$('error').textContent='Выдели и скопируй команду вручную.'}};
$('refresh').onclick=refresh;
function dateTime(t){return t?new Date(t*1000).toLocaleString('ru-RU'):'—'}
function duration(seconds){
 if(!Number.isFinite(seconds)||seconds<0)return '—';
 const m=Math.floor(seconds/60),d=Math.floor(m/1440),h=Math.floor(m%1440/60);
 return (d?d+' д ':'')+h+' ч '+(m%60)+' мин';
}
function chart(samples,now){
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
 svg.setAttribute('viewBox','0 0 600 140');svg.setAttribute('role','img');
 svg.setAttribute('aria-label','История CPU, памяти и диска за 24 часа');svg.classList.add('history-chart');
 for(let i=0;i<=4;i++){
  const line=document.createElementNS(ns,'line'),y=10+i*30;
  for(const [k,v] of Object.entries({x1:8,y1:y,x2:592,y2:y}))line.setAttribute(k,v);
  line.setAttribute('class','grid-line');svg.append(line);
 }
 for(const key of ['cpu','memory','disk']){
  const points=samples.filter(s=>s.time>=now-86400).map(s=>[8+584*(s.time-(now-86400))/86400,130-1.2*s[key]]);
  if(!points.length)continue;
  const path=document.createElementNS(ns,'path');
  path.setAttribute('d',points.map(([x,y],i)=>(i?'L':'M')+x.toFixed(1)+' '+y.toFixed(1)).join(' '));
  path.setAttribute('class','series '+key);svg.append(path);
 }
 return svg;
}
function detailsFor(host,now,wasOpen){
 const detail=document.createElement('details');detail.className='host-details';detail.dataset.host=host.id;
 detail.open=wasOpen===undefined?true:wasOpen;
 const summary=document.createElement('summary');summary.textContent='Подробная статистика';detail.append(summary);
 const facts=document.createElement('dl');facts.className='facts';
 for(const [label,value] of [
  ['Аптайм при последнем отчёте',duration(host.samples.at(-1)?.uptime??host.last_seen-host.boot_time)],
  ['Последняя загрузка (оценка)',dateTime(host.boot_time)],
  ['Зафиксировано ребутов',String(host.reboots)],
  ['Покрытие отчётами за 24 ч',host.coverage==null?'—':host.coverage+'%'],
  ['Первый отчёт',dateTime(host.first_seen)],['Последний отчёт',dateTime(host.last_seen)]
 ]){
  const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=value;facts.append(dt,dd);
 }
 detail.append(facts);
 const heading=document.createElement('h4');heading.textContent='Нагрузка за 24 часа';detail.append(heading,chart(host.samples,now));
 const legend=document.createElement('p');legend.className='chart-legend';
 for(const [key,label] of [['cpu','● CPU'],['memory','● RAM'],['disk','● Диск']]){
  const item=document.createElement('span');item.className=key;item.textContent=label;legend.append(item);
 }detail.append(legend);
 const events=document.createElement('h4');events.textContent='Последние перезагрузки';detail.append(events);
 if(!host.events.length){const p=document.createElement('p');p.className='sub';p.textContent='Перезагрузок с момента подключения не зафиксировано.';detail.append(p)}
 else{
  const list=document.createElement('ul');
  for(const event of host.events){const li=document.createElement('li');li.textContent=dateTime(event.boot_time)+' · обнаружено '+dateTime(event.detected);list.append(li)}
  detail.append(list);
 }
 return detail;
}
async function refresh(){
 if(!valid(space))return;
 try{
  const data=await api('api/metrics',{headers:{Authorization:'Bearer '+space.reader},cache:'no-store'});
  $('notice').textContent=data.hosts.length?'Обновлено '+new Date(data.now*1000).toLocaleTimeString('ru-RU'):'Пока нет серверов. Запусти агент по команде выше.';
  const open=new Map([...document.querySelectorAll('.host-details')].map(d=>[d.dataset.host,d.open]));
  $('hosts').replaceChildren(...data.hosts.map(host=>{
   const el=document.createElement('article');el.className='host';
   const title=document.createElement('h3');title.textContent=host.name;el.append(title);
   const s=host.samples.at(-1);
   const state=document.createElement('p');state.className='sub';state.textContent=data.now-host.last_seen<180?'В сети':'Нет свежих данных';el.append(state);
   if(!s){el.append(detailsFor(host,data.now,open.get(host.id)));return el}
   const metrics=document.createElement('div');metrics.className='metrics';
   for(const [key,label] of [['cpu','Процессор'],['memory','Память'],['disk','Диск']]){
    const card=document.createElement('article'),name=document.createElement('h4'),value=document.createElement('strong'),bar=document.createElement('progress');
    name.textContent=label;value.textContent=s[key]+'%';bar.max=100;bar.value=s[key];card.append(name,value,bar);metrics.append(card);
   }el.append(metrics,detailsFor(host,data.now,open.get(host.id)));return el;
  }));
 }catch(e){$('notice').textContent='Не удалось загрузить метрики. '+e.message}
}
show();setInterval(refresh,60000);
