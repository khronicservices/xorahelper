import os,hmac,hashlib,secrets,time,json,re
from pathlib import Path
from aiohttp import web
from defaults import DEFAULT
from store import config,put,get,stats,recent,ROOT,record,validate_ticket_types
from social import deliver,normalize,status_for
from urllib.parse import urlsplit
import branding
from verification import safe_role
GUILD=int(os.environ['GUILD_ID'])
STATIC=Path(__file__).parent/'static'
PASSWORD=os.environ.get('DASHBOARD_PASSWORD','')
SECRET=os.environ.get('SESSION_SECRET','')
if len(PASSWORD)<16 or len(SECRET)<32:raise RuntimeError('Set DASHBOARD_PASSWORD (16+ chars) and SESSION_SECRET (32+ chars).')
def sign(s):return hmac.new(SECRET.encode(),s.encode(),hashlib.sha256).hexdigest()
def token():
    x=f'{int(time.time())+43200}.{secrets.token_hex(20)}';return x+'.'+sign(x)
def session(r):
    t=r.cookies.get('xora_session','')
    try:
        x,signature=t.rsplit('.',1)
        if int(x.split('.')[0])>time.time() and hmac.compare_digest(signature,sign(x)):return t
    except ValueError:pass
    return None
def auth(r,write=False):
    t=session(r)
    if not t:raise web.HTTPUnauthorized(text='Sign in required')
    if write and not hmac.compare_digest(r.headers.get('X-CSRF',''),sign(t)):raise web.HTTPForbidden(text='Invalid CSRF token')
    return t
def validate(c,g):
    if set(c)!=set(DEFAULT):raise ValueError('Unexpected configuration fields')
    if not re.fullmatch('#[0-9a-fA-F]{6}',c['color']):raise ValueError('Color must be #RRGGBB')
    if not g:raise ValueError('Bot must be connected')
    import discord
    def ch(x,cat=False):
        if x and (not isinstance(x,str) or not x.isdigit() or not isinstance(g.get_channel(int(x)),discord.CategoryChannel if cat else discord.TextChannel)):raise ValueError('Invalid channel or category: '+str(x))
    def roles(xs):
        if not isinstance(xs,list) or any(not isinstance(x,str) or not x.isdigit() or not g.get_role(int(x)) or int(x)==g.id for x in xs):raise ValueError('Invalid role selection')
    ch(c['audit_log']);ch(c['ticket_log']);ch(c['welcome']['channel'])
    v=c['verification'];ch(v['channel'])
    if v['mode'] not in ('one_click','challenge') or not 0<=int(v['minimum_age_days'])<=3650:raise ValueError('Invalid verification settings')
    if not v['title'] or len(v['title'])>200 or not v['description'] or len(v['description'])>3500 or not 1<=len(v['button'])<=80:raise ValueError('Invalid verification panel text')
    for key in ('role','unverified_role'):
        rid=v[key]
        if rid and (not str(rid).isdigit() or not safe_role(g.get_role(int(rid)),g)):raise ValueError('Verification roles must be manageable non-moderator roles below the bot')
    if v['role'] and v['role']==v['unverified_role']:raise ValueError('Verified and unverified roles must be different')
    if v['enabled'] and (not v['role'] or not v['channel']):raise ValueError('Choose a verified role and verification channel')
    if set(c['audit_routes'])!=set(DEFAULT['audit_routes']):raise ValueError('Audit keys changed')
    for x in c['audit_routes'].values():ch(x)
    roles(c['high_roles']);roles(c['trusted_roles'])
    if any(not isinstance(x,str) or not x.isdigit() for x in c['trusted_users']):raise ValueError('Invalid trusted user ID')
    validate_ticket_types(c,config(),ch,roles)
    if set(c['rules'])!=set(DEFAULT['rules']):raise ValueError('Security rules cannot be removed')
    for r in c['rules'].values():
        if r['action'] not in ('log','timeout','strip','kick','kick_both','ban') or not 0<=int(r['minutes'])<=40320 or (r['action']=='timeout' and int(r['minutes'])<1) or not 1<=int(r['threshold'])<=100 or not 0<=int(r['window'])<=604800:raise ValueError('Invalid punishment')
    for s in c['social']:
        ch(s['channel'])
        if s['platform'] not in ('youtube','x','tiktok','twitch') or not s['account'] or not s['channel']:raise ValueError('Invalid social subscription')
        normalize(s['platform'],s['account'])
    if set(c['emoji_ids'])!=set(DEFAULT['emoji_ids']) or any(not isinstance(v,str) or (v and not re.fullmatch(r'[0-9]{17,22}',v)) for v in c['emoji_ids'].values()):raise ValueError('Emoji IDs must be blank or numeric Discord IDs')
    url=c['website_url']
    if not isinstance(url,str) or len(url)>512:raise ValueError('Invalid website URL')
    if url:
        u=urlsplit(url)
        if u.scheme!='https' or not u.hostname or u.username or u.password or any(ch.isspace() for ch in url):raise ValueError('Website must be a valid HTTPS URL')
    if not isinstance(c['player_requirements'],str) or not 1<=len(c['player_requirements'])<=4000:raise ValueError('Requirements must be 1–4000 characters')
    if len(c['guidelines'])>4000:raise ValueError('Guidelines max 4000 characters')
    return c
async def start_dashboard(bot,publish,embed,publish_verification):
    attempts={}
    async def login(r):
        now=time.time()
        # Global limit is deliberately conservative; dashboard is single-owner.
        recent_attempts=[x for x in attempts.get('global',[]) if now-x<300]
        if len(recent_attempts)>=12:raise web.HTTPTooManyRequests(text='Try again in five minutes.')
        recent_attempts.append(now);attempts['global']=recent_attempts
        d=await r.json()
        if not hmac.compare_digest(str(d.get('password','')),PASSWORD):raise web.HTTPUnauthorized(text='Incorrect password')
        attempts['global']=[]
        resp=web.json_response({'ok':True});resp.set_cookie('xora_session',token(),httponly=True,secure=os.getenv('INSECURE_LOCAL_COOKIE')!='1',samesite='Strict',max_age=43200,path='/');return resp
    async def logout(r):
        auth(r,True);res=web.json_response({'ok':True});res.del_cookie('xora_session',path='/');return res
    async def state(r):
        t=auth(r);g=bot.get_guild(GUILD)
        return web.json_response(dict(config=config(),social_status=[status_for(x) for x in config()['social']],csrf=sign(t),stats={**stats(),'verified':len(get('verified_members',{}))},emojis=branding.status(bot),events=recent(),online=bot.is_ready(),server=g.name if g else 'Connecting',members=g.member_count if g else 0,channels=[dict(id=str(x.id),name=x.name,type=str(x.type)) for x in g.channels] if g else [],roles=[dict(id=str(x.id),name=x.name) for x in g.roles if not x.is_default()] if g else [],cases=get('cases',{}),transcripts=[p.stem for p in (ROOT/'transcripts').glob('*.txt')]))
    async def save(r):
        auth(r,True)
        try:c=validate(await r.json(),bot.get_guild(GUILD))
        except (ValueError,TypeError,KeyError,AttributeError) as e:raise web.HTTPBadRequest(text=str(e))
        old=config()['emoji_ids'];put('config',c);record('dashboard','Configuration updated')
        if old!=c['emoji_ids']:await branding.refresh(bot,GUILD)
        return web.json_response({'ok':True})
    async def panel(r):
        auth(r,True);d=await r.json();g=bot.get_guild(GUILD);ch=g.get_channel(int(d['channel'])) if g and str(d.get('channel','')).isdigit() else None
        import discord
        if not isinstance(ch,discord.TextChannel):raise web.HTTPBadRequest(text='Select a text channel')
        try:await publish(ch)
        except (discord.HTTPException,ValueError) as e:raise web.HTTPBadRequest(text=f'Could not publish panel: {e}')
        return web.json_response({'ok':True})
    async def verify_panel(r):
        auth(r,True);g=bot.get_guild(GUILD);v=config()['verification']
        ch=g.get_channel(int(v['channel'])) if g and v['channel'] else None
        import discord
        if not isinstance(ch,discord.TextChannel):raise web.HTTPBadRequest(text='Choose and save a verification text channel first.')
        try:await publish_verification(ch)
        except (discord.HTTPException,ValueError) as e:raise web.HTTPBadRequest(text=str(e))
        return web.json_response({'ok':True})
    async def download(r):
        auth(r);id=r.match_info['id']
        if not id.isdigit():raise web.HTTPNotFound()
        p=ROOT/'transcripts'/f'{id}.txt'
        if not p.exists():raise web.HTTPNotFound()
        return web.FileResponse(p,headers={'Content-Disposition':f'attachment; filename="ticket-{id}.txt"'})
    async def hook(r):
        key=os.getenv('SOCIAL_WEBHOOK_SECRET','')
        if len(key)<32 or not hmac.compare_digest(r.headers.get('Authorization',''),'Bearer '+key):raise web.HTTPUnauthorized()
        d=await r.json()
        try:count=await deliver(bot,embed,d['platform'],d['account'],d['id'],d['title'],d['url'])
        except (KeyError,ValueError,TypeError):raise web.HTTPBadRequest(text='Invalid notification')
        except Exception:raise web.HTTPServiceUnavailable(text='Notification delivery failed; verify destination and webhook permissions')
        return web.json_response({'sent':count})
    async def health(r):return web.json_response({'status':'ok','connected':bot.is_ready()})
    async def index(r):return web.FileResponse(STATIC/'index.html')
    @web.middleware
    async def headers(r,handler):
        try:response=await handler(r)
        except web.HTTPException as e:response=e
        response.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"})
        return response
    app=web.Application(middlewares=[headers],client_max_size=512*1024)
    app.add_routes([web.get('/',index),web.get('/health',health),web.post('/api/login',login),web.post('/api/logout',logout),web.get('/api/state',state),web.put('/api/config',save),web.post('/api/panel',panel),web.post('/api/verification-panel',verify_panel),web.get('/api/transcript/{id}',download),web.post('/api/social-event',hook)])
    app.router.add_static('/static',STATIC)
    runner=web.AppRunner(app);await runner.setup();await web.TCPSite(runner,'0.0.0.0',int(os.getenv('PORT','8080'))).start();return runner
