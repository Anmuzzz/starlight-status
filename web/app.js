'use strict';
const $=id=>document.getElementById(id), root=document.documentElement;
let samples=[],hours=1;
try{root.dataset.theme=localStorage.getItem('status-theme')||'dark'}catch{root.dataset.theme='dark'}
$('theme').onclick=()=>{root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';try{localStorage.setItem('status-theme',root.dataset.theme)}catch{} chart()};
document.querySelectorAll('[data-hours]').forEach(b=>b.onclick=()=>{hours=Number(b.dataset.hours);document.querySelectorAll('[data-hours]').forEach(x=>x.setAttribute('aria-pressed',x===b));chart()});
function chart(){
 const canvas=$('chart'),r=canvas.getBoundingClientRect(),d=Math.min(devicePixelRatio||1,2);if(!r.width)return;
 canvas.width=r.width*d;canvas.height=r.height*d;const c=canvas.getContext('2d');c.scale(d,d);
 const w=r.width,h=r.height,p=18,rows=samples.filter(s=>s.time>=Date.now()/1000-hours*3600),css=getComputedStyle(root);
 c.strokeStyle=css.getPropertyValue('--line');c.lineWidth=1;
 for(let i=0;i<=4;i++){let y=p+(h-2*p)*i/4;c.beginPath();c.moveTo(p,y);c.lineTo(w-p,y);c.stroke()}
 for(const [key,color] of [['cpu','--primary'],['memory','--ok']]){
  c.strokeStyle=css.getPropertyValue(color);c.lineWidth=2;c.beginPath();
  rows.forEach((s,i)=>{const x=p+(w-2*p)*(s.time-(Date.now()/1000-hours*3600))/(hours*3600),y=h-p-(h-2*p)*s[key]/100;i?c.lineTo(x,y):c.moveTo(x,y)});c.stroke();
 }
}
async function refresh(){
 try{
  const response=await fetch('/metrics',{cache:'no-store'});if(!response.ok)throw Error();
  const data=await response.json();samples=data.samples;const s=samples.at(-1);if(!s||Date.now()/1000-s.time>180)throw Error();
  $('host').textContent=data.host;
  for(const k of ['cpu','memory','disk']){$(k).textContent=s[k]+'%';$(k+'-bar').value=s[k]}
  const healthy=Object.values(s.services).every(Boolean);$('health').textContent=healthy?'Работает':'Есть сбои';$('health').classList.toggle('error',!healthy);
  $('updated').textContent='Обновлено '+new Date(s.time*1000).toLocaleString('ru-RU')+' · Аптайм '+Math.floor(s.uptime/86400)+' дн. '+Math.floor(s.uptime%86400/3600)+' ч';
  $('services').replaceChildren(...Object.entries(s.services).map(([name,ok])=>{const row=document.createElement('div'),label=document.createElement('span'),state=document.createElement('span');label.textContent=name;state.textContent=ok?'Доступен':'Недоступен';state.style.color=ok?'var(--ok)':'var(--bad)';row.append(label,state);return row}));chart();
 }catch{$('health').textContent='Нет данных';$('health').classList.add('error');$('updated').textContent='Не удалось получить свежие метрики.'}
}
new ResizeObserver(chart).observe($('chart'));refresh();setInterval(refresh,60000);
