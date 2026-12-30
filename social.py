"""Handle-first social feeds, official APIs, and a signed external event path."""
import os,asyncio,logging,re,time,hashlib,xml.etree.ElementTree as ET
from urllib.parse import urlparse,quote
import aiohttp
from store import config,get,put,record
import branding,webhooks
LOCK=asyncio.Lock()
HOSTS={'youtube':{'youtube.com','www.youtube.com','youtu.be'},'x':{'x.com','twitter.com','www.x.com','www.twitter.com'},'tiktok':{'tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com'},'twitch':{'twitch.tv','www.twitch.tv'}}
LABELS={'youtube':'YouTube','x':'X','tiktok':'TikTok','twitch':'Twitch'}
STATUS={}
class FeedError(Exception):pass
def normalize(platform,account):
    a=str(account).strip()
    if a.startswith('@'):a=a[1:]
    if platform=='youtube' and re.fullmatch(r'UC[A-Za-z0-9_-]{22}',a):return a
    if platform=='x' and a.isascii() and a.isdigit():return a
    if not re.fullmatch(r'[\w.\-]{1,100}',a,re.UNICODE):raise ValueError('Enter a username / handle, not a URL')
    if platform in ('x','twitch') and not re.fullmatch(r'[A-Za-z0-9_]{1,50}',a):raise ValueError('Invalid account handle')
    return a.casefold()
def key_for(sub):
    p,a=sub['platform'],normalize(sub['platform'],sub['account'])
    return f'{p}:{a}:{sub["channel"]}'
def status(sub,msg):
    STATUS[key_for(sub)]={'status':msg,'checked':int(time.time())}
def status_for(sub):
    try:return STATUS.get(key_for(sub),{'status':'Waiting for first check','checked':None})
    except ValueError:return {'status':'Invalid handle','checked':None}
def valid_url(platform,url):
    if platform not in HOSTS or not isinstance(url,str):return False
    v=urlparse(url)
    return v.scheme=='https' and v.hostname in HOSTS[platform] and not v.username and not v.password
def seen_list(sub):
    # Read v2's original-case key too so a redeploy doesn't replay history.
    current=get('social:'+key_for(sub),[])
    old=get(f"social:{sub['platform']}:{sub['account']}:{sub['channel']}",[])
    return list(dict.fromkeys([*current,*old]))[-200:]
async def notify(bot,emb,sub,post_id,title,url):
    p=sub['platform'];a=normalize(p,sub['account'])
    if not valid_url(p,url) or not str(post_id):raise ValueError('Invalid notification URL or post ID')
    async with LOCK:
        seen=seen_list(sub)
        if str(post_id) in seen:return 0
        ch=bot.get_channel(int(sub['channel']))
        if not ch:raise FeedError('Destination channel unavailable')
        icon='twitter' if p=='x' else p
        label='Live on Twitch' if p=='twitch' else 'New video' if p in ('youtube','tiktok') else 'New post'
        e=emb(branding.title(bot,icon,f'{LABELS[p]} | {label}'),str(title or 'New content')[:3000])
        e.add_field(name='Account',value=a if (p=='youtube' and a.startswith('UC')) or (p=='x' and a.isdigit()) else '@'+a,inline=True)
        await webhooks.send(ch,bot,e,link=url,link_label='Watch live' if p=='twitch' else 'View post')
        put('social:'+key_for(sub),(seen+[str(post_id)])[-200:]);record('social',f'Platform: {LABELS[p]}\nAccount: {sub["account"]}\nPost: {url}')
        return 1
async def deliver(bot,emb,platform,account,post_id,title,url):
    if not valid_url(platform,url) or not str(post_id):raise ValueError('Invalid notification')
    a=normalize(platform,account);count=0
    for sub in config()['social']:
        if not sub.get('enabled',True) or sub['platform']!=platform or normalize(platform,sub['account'])!=a:continue
        count+=await notify(bot,emb,sub,post_id,title,url)
        status(sub,'External event received')
    return count
async def fetch(s,url,**kwargs):
    async with s.get(url,**kwargs) as r:
        if r.status==402:raise FeedError('Provider HTTP 402: billing or credits required. Check developer account credits.')
        if r.status!=200:raise FeedError(f'Provider HTTP {r.status}; verify API credentials, permissions or quota')
        return await r.json()
async def post(s,url,**kwargs):
    async with s.post(url,**kwargs) as r:
        if r.status==402:raise FeedError('Provider HTTP 402: billing or credits required. Check developer account credits.')
        if r.status!=200:raise FeedError(f'Provider HTTP {r.status}; verify API credentials, permissions or quota')
        return await r.json()
async def resolve_id(s,p,a):
    key=f'handle:{p}:{a}';cached=get(key,{})
    if cached.get('expires',0)>time.time():return cached['id']
    if p=='x':
        if not os.getenv('X_BEARER_TOKEN'):raise FeedError('Set X_BEARER_TOKEN in Railway')
        if a.isdigit():return a
        d=await fetch(s,'https://api.x.com/2/users/by/username/'+quote(a,safe=''),headers={'Authorization':'Bearer '+os.environ['X_BEARER_TOKEN']})
        ident=d.get('data',{}).get('id')
    elif p=='youtube':
        if re.fullmatch(r'UC[A-Za-z0-9_-]{22}',a):return a
        if not os.getenv('YOUTUBE_API_KEY'):raise FeedError('Set YOUTUBE_API_KEY for YouTube @handles')
        d=await fetch(s,'https://www.googleapis.com/youtube/v3/channels',params={'part':'id','forHandle':'@'+a,'key':os.environ['YOUTUBE_API_KEY']})
        ident=next((x['id'] for x in d.get('items',[])),None)
    else:return a
    if not ident:raise FeedError('Account not found')
    put(key,{'id':ident,'expires':time.time()+7*86400});return ident
TWITCH_TOKEN={}
async def twitch_token(s):
    cid=os.getenv('TWITCH_CLIENT_ID');sec=os.getenv('TWITCH_CLIENT_SECRET')
    if not cid or not sec:raise FeedError('Set TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET')
    if TWITCH_TOKEN.get('expires',0)>time.time()+60:return TWITCH_TOKEN['token']
    d=await post(s,'https://id.twitch.tv/oauth2/token',data={'client_id':cid,'client_secret':sec,'grant_type':'client_credentials'})
    TWITCH_TOKEN.update(token=d['access_token'],expires=time.time()+int(d.get('expires_in',3600)))
    return d['access_token']
async def tiktok_token(s):
    refresh=os.getenv('TIKTOK_REFRESH_TOKEN','')
    cid=os.getenv('TIKTOK_CLIENT_KEY');sec=os.getenv('TIKTOK_CLIENT_SECRET')
    if refresh and cid and sec:
        # Rotated refresh credentials persist privately on the volume. Replacing the
        # initial refresh token in Railway starts a fresh authorization.
        key='tiktok-oauth:'+hashlib.sha256(refresh.encode()).hexdigest()[:20]
        saved=get(key,{})
        if saved.get('expires',0)>time.time()+120:return saved['access']
        d=await post(s,'https://open.tiktokapis.com/v2/oauth/token/',data={'client_key':cid,'client_secret':sec,'grant_type':'refresh_token','refresh_token':saved.get('refresh',refresh)})
        if not d.get('access_token'):raise FeedError('TikTok OAuth refresh denied; reconnect account')
        put(key,{'access':d['access_token'],'refresh':d.get('refresh_token',saved.get('refresh',refresh)),'expires':time.time()+int(d.get('expires_in',86400))})
        return d['access_token']
    if os.getenv('TIKTOK_ACCESS_TOKEN'):return os.environ['TIKTOK_ACCESS_TOKEN']
    raise FeedError('Connect TikTok Display API credentials or use authenticated external events')
async def tiktok_poll(s,a):
    tok=await tiktok_token(s);h={'Authorization':'Bearer '+tok}
    info=await fetch(s,'https://open.tiktokapis.com/v2/user/info/',params={'fields':'open_id,username'},headers=h)
    username=info.get('data',{}).get('user',{}).get('username')
    if not username:raise FeedError('TikTok user.info.profile scope required to verify @handle')
    if normalize('tiktok',username)!=a:raise FeedError('TikTok token belongs to a different @handle')
    d=await post(s,'https://open.tiktokapis.com/v2/video/list/',params={'fields':'id,title,video_description,share_url'},json={'max_count':20},headers={**h,'Content-Type':'application/json'})
    if d.get('error',{}).get('code') not in (None,'ok'):raise FeedError('TikTok video.list access denied')
    return [(v['id'],v.get('title') or v.get('video_description') or 'New TikTok video',v['share_url']) for v in d.get('data',{}).get('videos',[]) if v.get('share_url')]
async def poll(s,sub):
    p=sub['platform'];a=normalize(p,sub['account'])
    if p=='youtube':
        ident=await resolve_id(s,p,a)
        async with s.get('https://www.youtube.com/feeds/videos.xml',params={'channel_id':ident}) as r:
            if r.status!=200:raise FeedError(f'YouTube feed HTTP {r.status}')
            root=ET.fromstring(await r.text())
        ns={'a':'http://www.w3.org/2005/Atom','yt':'http://www.youtube.com/xml/schemas/2015'}
        return [(v,e.findtext('a:title',namespaces=ns),'https://www.youtube.com/watch?v='+v) for e in root.findall('a:entry',ns)[:10] if (v:=e.findtext('yt:videoId',namespaces=ns))]
    if p=='x':
        ident=await resolve_id(s,p,a);h={'Authorization':'Bearer '+os.environ['X_BEARER_TOKEN']}
        d=await fetch(s,'https://api.x.com/2/users/'+ident+'/tweets',headers=h,params={'max_results':10})
        return [(e['id'],e['text'],'https://x.com/i/status/'+e['id']) for e in d.get('data',[])]
    if p=='twitch':
        token=await twitch_token(s)
        d=await fetch(s,'https://api.twitch.tv/helix/streams',headers={'Client-ID':os.environ['TWITCH_CLIENT_ID'],'Authorization':'Bearer '+token},params={'user_login':a})
        return [(e['id'],e['title'],'https://www.twitch.tv/'+a) for e in d.get('data',[])]
    if p=='tiktok':return await tiktok_poll(s,a)
    raise FeedError('Unsupported platform')
async def social_loop(bot,emb):
    await bot.wait_until_ready()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
        while not bot.is_closed():
            results={}
            for sub in config()['social']:
                if not sub.get('enabled',True):continue
                try:
                    p=sub['platform'];a=normalize(p,sub['account']);cache_key=(p,a)
                    if cache_key not in results:results[cache_key]=await poll(s,sub)
                    data=results[cache_key]
                    seed='social-seeded:'+key_for(sub);old=f'social-seeded:{p}:{sub["account"]}:{sub["channel"]}'
                    if not get(seed,False) and not get(old,False):
                        async with LOCK:
                            put('social:'+key_for(sub),list(dict.fromkeys(seen_list(sub)+[str(x[0]) for x in data]))[-200:]);put(seed,True)
                        status(sub,'Connected; initial feed saved')
                        continue
                    for ident,title,url in reversed(data):await notify(bot,emb,sub,ident,title,url)
                    status(sub,'Connected; monitoring new posts')
                except FeedError as e:status(sub,str(e))
                except Exception as e:
                    # Never include provider URLs/headers in logs (they may include API keys).
                    status(sub,f'Check failed ({type(e).__name__}); verify connection and webhook permissions')
                    logging.warning('Social feed check failed for %s / %s: %s',sub.get('platform'),sub.get('account'),type(e).__name__)
            await asyncio.sleep(180)
