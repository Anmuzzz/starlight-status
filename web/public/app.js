'use strict';
const $=id=>document.getElementById(id);
let space=null;
try{space=JSON.parse(localStorage.getItem('starlight-space')||'null');document.documentElement.dataset.theme=localStorage.getItem('status-theme')||'dark'}catch{}
$('theme').onclick=()=>{const r=document.documentElement;r.dataset.theme=r.dataset.theme==='dark'?'light':'dark';try{localStorage.setItem('status-theme',r.dataset.theme)}catch{}};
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
async function refresh(){
 if(!valid(space))return;
 try{
  const data=await api('api/metrics',{headers:{Authorization:'Bearer '+space.reader},cache:'no-store'});
  $('notice').textContent=data.hosts.length?'Обновлено '+new Date(data.now*1000).toLocaleTimeString('ru-RU'):'Пока нет серверов. Запусти агент по команде выше.';
  $('hosts').replaceChildren(...data.hosts.map(host=>{
   const el=document.createElement('article');el.className='host';
   const title=document.createElement('h3');title.textContent=host.name;el.append(title);
   const s=host.samples.at(-1);if(!s)return el;
   const state=document.createElement('p');state.className='sub';state.textContent=data.now-s.time<180?'В сети':'Нет свежих данных';el.append(state);
   const metrics=document.createElement('div');metrics.className='metrics';
   for(const [key,label] of [['cpu','Процессор'],['memory','Память'],['disk','Диск']]){
    const card=document.createElement('article'),name=document.createElement('h4'),value=document.createElement('strong'),bar=document.createElement('progress');
    name.textContent=label;value.textContent=s[key]+'%';bar.max=100;bar.value=s[key];card.append(name,value,bar);metrics.append(card);
   }el.append(metrics);return el;
  }));
 }catch(e){$('notice').textContent='Не удалось загрузить метрики. '+e.message}
}
show();setInterval(refresh,60000);
