'use strict';
const $=s=>document.querySelector(s), el=(tag,txt,cls)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;if(cls)x.className=cls;return x};
let S,C,tab='Overview',dirty=false,savedTicketKeys=new Set();
const tabs=['Overview','Tickets','Security','Verification','Audit logs','Welcome','Social feeds','Announcements','Cases & transcripts'];
async function api(path,method='GET',body){const r=await fetch('/api/'+path,{method,headers:{'Content-Type':'application/json','X-CSRF':S?.csrf||''},body:body===undefined?undefined:JSON.stringify(body)});if(!r.ok)throw Error(await r.text());return r.json()}
function status(s){$('#status').textContent=s}
function change(){dirty=true;status('Unsaved changes')}
function card(title,...children){const c=el('section',undefined,'card');c.append(el('h2',title),...children);return c}
function field(label,node){const l=el('label',label);l.append(node);return l}
function input(obj,key,label,type='text'){const x=el(type==='textarea'?'textarea':'input');if(type!=='textarea')x.type=type;x.value=obj[key]??'';x.oninput=()=>{obj[key]=type==='number'?Number(x.value):x.value;change()};return field(label,x)}
function check(obj,key,label){const x=el('input');x.type='checkbox';x.checked=!!obj[key];x.onchange=()=>{obj[key]=x.checked;change()};const l=el('label',undefined,'check');l.append(x,el('span',label));return l}
function select(obj,key,label,options,multi=false,track=true){const x=el('select');x.multiple=multi;if(!multi)x.append(new Option('Not configured',''));for(const o of options)x.append(new Option(o.name,o.id));if(multi)for(const o of x.options)o.selected=(obj[key]||[]).includes(o.value);else x.value=obj[key]||'';x.onchange=()=>{obj[key]=multi?[...x.selectedOptions].map(o=>o.value):x.value;if(track)change()};return field(label,x)}
const ch=()=>S.channels.filter(x=>x.type==='text').map(x=>({...x,name:'#'+x.name})), cats=()=>S.channels.filter(x=>x.type==='category'), roles=()=>S.roles;
function button(label,fn,cls){const b=el('button',label,cls);b.onclick=fn;return b}
function grid(...x){const d=el('div',undefined,'fields');d.append(...x);return d}
function listfield(obj,key,label){let v={value:(obj[key]||[]).join('\n')};const l=input(v,'value',label,'textarea');l.querySelector('textarea').oninput=e=>{obj[key]=e.target.value.split('\n').map(s=>s.trim()).filter(Boolean);change()};return l}
function navigate(t){tab=t;render()}
function render(){
 const root=$('#content');root.replaceChildren();$('#heading').textContent=tab;$('#server').textContent=S.server;$('#connection').textContent=S.online?'Discord connected':'Connecting to Discord';$('#nav').replaceChildren(...tabs.map(t=>button(t,()=>navigate(t),t===tab?'active':'')));
 if(tab==='Overview'){
  const hero=el('div',undefined,'hero');const banner=el('img');banner.src='/static/banner.png';banner.alt='Xora Esports';hero.append(banner);root.append(hero);
  const d=el('div',undefined,'grid');for(const [k,v] of Object.entries({...S.stats,members:S.members}).filter(([k])=>k!=='by_type')){const c=el('div',undefined,'card');c.append(el('div',k.toUpperCase(),'muted'),el('div',String(v),'value'));d.append(c)}root.append(d);root.append(card('Applications by type',...Object.entries(S.stats.by_type).map(([k,v])=>el('p',(C.tickets[k]?.name||k)+' — '+v))),card('Recent activity',...S.events.slice(0,15).map(event)));
 }else if(tab==='Tickets'){
  const target={channel:''};root.append(card('Ticket panel',input(C,'panel_title','Panel title'),input(C,'panel_description','Panel description','textarea'),select(C,'ticket_log','Ticket log channel',ch()),select(C,'high_roles','High authority roles (Ctrl/Cmd to select multiple)',roles(),true),select(target,'channel','Publish panel to',ch(),false,false),button('Publish ticket panel',async()=>{try{if(dirty)throw Error('Save changes before publishing.');await api('panel','POST',target);status('Panel published.')}catch(e){status(e.message)}},'primary')));
  root.append(card('Custom ticket types',
    el('p','Create additional applications, support requests, reports or other ticket workflows. Disable saved types instead of deleting them so existing tickets and statistics are retained. Republish after saving changes.'),
    button('+ Create ticket type',()=>{
      if(Object.keys(C.tickets).length>=30){status('Maximum 30 ticket types, including disabled types.');return}
      const bytes=crypto.getRandomValues(new Uint8Array(12));
      const key='custom-'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
      C.tickets[key]={name:'New ticket type',description:'Describe the purpose of this ticket.',emoji:'ticket',category:'',roles:[],enabled:true,sections:[{name:'General Information',questions:[{text:'How can we help you?',options:[]}]}]};
      change();render();document.getElementById('type-'+key)?.scrollIntoView({block:'start',behavior:'smooth'});
    },'primary')));
  for(const [key,t] of Object.entries(C.tickets)){
   if(t.enabled===undefined)t.enabled=true;
   const c=card(t.name,grid(input(t,'name','Display name'),select(t,'category','Ticket category',cats()),select(t,'roles','Staff roles (multi-select)',roles(),true),select(t,'emoji','Emoji slot',S.emojis.map(e=>({id:e.key,name:e.key.replaceAll('_',' ')})))),input(t,'description','Description','textarea'),check(t,'enabled','Enabled for new tickets'));
   c.id='type-'+key;
   if(!savedTicketKeys.has(key))c.append(button('Discard unsaved type',()=>{delete C.tickets[key];change();render()},'danger'));

   t.sections.forEach((s,si)=>{const box=el('div',undefined,'section');box.append(input(s,'name','Section title'),button('Remove section',()=>{t.sections.splice(si,1);change();render()},'danger'));
    s.questions.forEach((q,qi)=>{const r=el('div',undefined,'question');r.append(input(q,'text','Question','textarea'),listfield(q,'options','Dropdown options (one per line; blank = typed answer)'),button('Remove',()=>{s.questions.splice(qi,1);change();render()},'danger'));box.append(r)});box.append(button('+ Add question',()=>{s.questions.push({text:'New question',options:[]});change();render()}));c.append(box)});
   c.append(button('+ Add section',()=>{t.sections.push({name:'New section',questions:[{text:'New question',options:[]}]});change();render()}));root.append(c)
  }
 }else if(tab==='Security'){
  root.append(card('Enforcement mode',check(C,'security_live','Enable live punishments (off = log-only)'),el('p','Test in a separate server first. The server owner, bot, configured users and trusted roles are exempt.'),select(C,'trusted_roles','Trusted roles',roles(),true),listfield(C,'trusted_users','Trusted user IDs (one per line)'),listfield(C,'blocked_words','Prohibited words or phrases (one per line)'),check(C,'nsfw_enabled','Enable external NSFW moderation (requires OpenAI key; sends messages/images to moderation API)')));
  const c=card('Security rules',el('p','Each rule has its own action. Threshold and window apply to spam, mass kicks and mass bans.'));
  for(const [k,r] of Object.entries(C.rules)){const x=el('div',undefined,'rule');x.append(check(r,'enabled',k.replaceAll('_',' ')),select(r,'action','Punishment',['log','timeout','strip','kick','ban','kick_both'].map(id=>({id,name:id}))),input(r,'minutes','Minutes','number'),input(r,'threshold','Threshold','number'),input(r,'window','Window (seconds)','number'));c.append(x)}root.append(c)
 }else if(tab==='Verification'){
  const v=C.verification;
  root.append(card('Member Verification',check(v,'enabled','Enable verification'),grid(select(v,'channel','Verification channel',ch()),select(v,'role','Verified role',roles()),select(v,'unverified_role','Optional role to remove',roles()),input(v,'minimum_age_days','Minimum account age (days)','number')),select(v,'mode','Verification mode',[{id:'one_click',name:'One click — instant role assignment'},{id:'challenge',name:'Image CAPTCHA — select the matching code'}]),el('p','One-click mode is a role gate, not proof of humanity. Image challenge adds a private code-selection step. Use a role below the bot with no moderation permissions.'),input(v,'title','Panel title'),input(v,'description','Panel description','textarea'),input(v,'button','Button label'),button('Publish verification panel',async()=>{try{if(dirty)throw Error('Save changes before publishing.');await api('verification-panel','POST',{});status('Verification panel published.')}catch(e){status(e.message)}},'primary')));
 }else if(tab==='Audit logs'){
  root.append(card('Default audit destination',select(C,'audit_log','Default channel',ch()),el('p','Blank event routes use the default audit channel. Ticket logs are separate.')));
  const c=card('Event routing');for(const k of Object.keys(C.audit_routes))c.append(select(C.audit_routes,k,k.replaceAll('_',' '),ch()));root.append(c,card('Recent logs',...S.events.map(event)))
 }else if(tab==='Welcome'){root.append(card('Welcome message',check(C.welcome,'enabled','Enable welcome messages'),select(C.welcome,'channel','Welcome channel',ch()),input(C.welcome,'title','Title'),input(C.welcome,'description','Message','textarea'),el('p','Variables: {mention}, {username}, {server}')))}
 else if(tab==='Social feeds'){root.append(card('Social notification subscriptions',el('p','Optional: use NotifyMe separately or configure native social notifications here if you have API access. No accounts are enabled by default.')));
  C.social.forEach((s,n)=>root.append(card('Subscription '+(n+1),grid(select(s,'platform','Platform',['youtube','x','tiktok','twitch'].map(id=>({id,name:id}))),input(s,'account','Account (@username)'),select(s,'channel','Destination',ch())),check(s,'enabled','Enabled'),el('p',S.social_status?.[n]?.status||'Save to start monitoring'),button('Remove',()=>{C.social.splice(n,1);change();render()},'danger'))));root.append(button('+ Add subscription',()=>{C.social.push({platform:'youtube',account:'',channel:'',enabled:true});change();render()},'primary'))
 }else if(tab==='Announcements'){root.append(card('Brand settings',input(C,'color','Embed accent color','color'),input(C,'website_url','Official website (HTTPS)'),input(C,'player_requirements','Player requirements','textarea'),input(C,'guidelines','Community guidelines','textarea'),el('p','Publish using /sendguidelines, /sendrequirements or /sendwebsite in Discord.')),card('Custom emoji IDs',el('p','Enter your own Discord emoji IDs. Blank or unavailable IDs are omitted.'),...S.emojis.map(e=>grid(input(C.emoji_ids,e.key,e.key.replaceAll('_',' ')+' emoji ID'),el('p',e.available?'Available: '+e.name:e.id?'Unavailable — check access':'Not configured')))))}
 else{const c=card('Active moderation cases');for(const [k,v] of Object.entries(S.cases)){c.append(el('h3','#'+k),el('p',v.members+' — '+v.information))}if(!Object.keys(S.cases).length)c.append(el('p','No active cases.'));const t=card('Ticket transcripts');for(const id of S.transcripts){const a=el('a','Download ticket '+id+'.txt');a.href='/api/transcript/'+id;const p=el('p');p.append(a);t.append(p)}if(!S.transcripts.length)t.append(el('p','No closed tickets yet.'));root.append(c,t)}
}
function event(e){const r=el('div',undefined,'event');r.append(el('span',new Date(e.ts*1000).toLocaleString(),'muted'),el('strong',e.kind.replaceAll('_',' ')),el('span',e.detail,'log-detail'));return r}
async function load(){S=await api('state');C=S.config;savedTicketKeys=new Set(Object.keys(C.tickets));dirty=false;$('#login').hidden=true;$('#app').hidden=false;render();status('')}
$('#login-form').onsubmit=async e=>{e.preventDefault();try{await api('login','POST',{password:$('#password').value});$('#password').value='';await load()}catch(e){$('#login-error').textContent=e.message}};
$('#refresh').onclick=async()=>{if(dirty&&!confirm('Discard unsaved changes?'))return;try{await load()}catch(e){status(e.message)}};
$('#save').onclick=async()=>{try{await api('config','PUT',C);await load();status('Settings saved.')}catch(e){status(e.message)}};
$('#logout').onclick=async()=>{try{await api('logout','POST',{});location.reload()}catch(e){status(e.message)}};
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
load().catch(()=>{});
