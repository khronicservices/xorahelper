"""Raw event logging with bounded persistent snapshots; no bulk history scraping."""
import time,json,io,logging
import discord
from store import DB,config
DB.execute('CREATE TABLE IF NOT EXISTS message_snapshots(id TEXT PRIMARY KEY, guild TEXT, channel TEXT, updated INTEGER,payload TEXT NOT NULL)')
DB.execute('CREATE INDEX IF NOT EXISTS snapshot_updated ON message_snapshots(updated)')
DB.commit()
MAX_ROWS=50000
RETENTION=7*86400
last_prune=0
def prune():
    global last_prune
    now=int(time.time())
    if now-last_prune<300:return
    with DB:
        DB.execute('DELETE FROM message_snapshots WHERE updated<?',(now-RETENTION,))
        DB.execute('DELETE FROM message_snapshots WHERE id IN (SELECT id FROM message_snapshots ORDER BY updated DESC LIMIT -1 OFFSET ?)',(MAX_ROWS,))
    last_prune=now
def from_message(m):
    return {'author':str(m.author.id),'bot':bool(m.author.bot),'content':m.content,'attachments':[a.url for a in m.attachments]}
def from_payload(data,prior=None):
    a=data.get('author') or {};d=dict(prior or {})
    if a.get('id'):d['author']=str(a['id']);d['bot']=bool(a.get('bot',False))
    if 'content' in data:d['content']=data['content'] or ''
    if 'attachments' in data:d['attachments']=[x.get('url','') for x in data['attachments'] if x.get('url')]
    return d
def remember(g,c,mid,snap):
    if snap.get('bot'):return
    with DB:DB.execute('INSERT INTO message_snapshots VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET updated=excluded.updated,payload=excluded.payload',(str(mid),str(g),str(c),int(time.time()),json.dumps(snap,ensure_ascii=False)))
    prune()
def recall(mid):
    r=DB.execute('SELECT payload,updated FROM message_snapshots WHERE id=?',(str(mid),)).fetchone()
    if r and int(time.time())-r[1]<=RETENTION:return json.loads(r[0])
    return None
def forget(mid):
    with DB:DB.execute('DELETE FROM message_snapshots WHERE id=?',(str(mid),))
def enabled(kind,ticket=False):
    c=config()
    return bool(c.get('ticket_log')) if ticket else bool(c['audit_routes'].get(kind) or c['audit_log'])
def text(s):
    if not s or 'content' not in s:return 'Unavailable (message was not observed)'
    return s['content'] or '(No text)'
def attachment_text(s):
    if not s or 'attachments' not in s:return 'Unavailable'
    return '\n'.join(s['attachments']) or 'None'
def author_text(s):
    return f'<@{s["author"]}>' if s and s.get('author') else 'Unknown'
def details(mid,c,s):
    return {'User':author_text(s),'Channel':f'<#{c}>','Message ID':str(mid),'Deleted Content':text(s),'Attachments':attachment_text(s)}
def attachment(fields,name):
    # Full content is attached when it would otherwise exceed the clean embed limit.
    if not any(len(str(v))>1050 for v in fields.values()):return None
    raw='\n\n'.join(f'{k}: {v}' for k,v in fields.items())
    return discord.File(io.BytesIO(raw.encode('utf8')),filename=name)
def previous(mid,cached):
    return recall(mid) or (from_message(cached) if cached else None)
def changed(before,after):
    return before is None or any(k in after and before.get(k)!=after[k] for k in ('content','attachments'))
class MessageAudit:
    def __init__(self,guild_id,log,ticket_data):self.guild_id=guild_id;self.log=log;self.ticket_data=ticket_data
    def scope(self,c,mid):
        t=self.ticket_data(c)
        # Ticket questionnaire cleanup is intentionally excluded. Other ticket chat is
        # logged only to the private ticket log destination.
        if t and (t.get('state')=='question' or str(mid) in {str(x) for x in t.get('cleanup',[])}):return None
        return bool(t)
    def observe(self,m):
        ticket=self.scope(m.channel.id,m.id)
        if ticket is None or m.author.bot or not m.guild or m.guild.id!=self.guild_id:return
        if enabled('message_delete',ticket) or enabled('message_edit',ticket):
            remember(m.guild.id,m.channel.id,m.id,from_message(m))
    async def delete(self,p):
        if p.guild_id!=self.guild_id:return
        t=self.scope(p.channel_id,p.message_id);s=previous(p.message_id,p.cached_message);forget(p.message_id)
        if t is None or not enabled('message_delete',t) or (s and s.get('bot')):return
        fields=details(p.message_id,p.channel_id,s)
        await self.log('message_delete',fields,ticket=t,file=attachment(fields,f'message-{p.message_id}.txt'))
    async def edit(self,p):
        if p.guild_id!=self.guild_id:return
        t=self.scope(p.channel_id,p.message_id);data=p.data
        if t is None or not ('content' in data or 'attachments' in data):return # ignore embed-only updates
        if not enabled('message_edit',t) and not enabled('message_delete',t):return
        before=previous(p.message_id,p.cached_message);after=from_payload(data,before)
        if after.get('bot') or (before and before.get('bot')):return
        delta=changed(before,after)
        remember(p.guild_id,p.channel_id,p.message_id,after)
        if not delta or not enabled('message_edit',t):return
        fields={'User':author_text(after),'Channel':f'<#{p.channel_id}>','Before':text(before),'After':text(after),'Message':f'https://discord.com/channels/{p.guild_id}/{p.channel_id}/{p.message_id}'}
        if 'attachments' in data and (before or {}).get('attachments')!=after.get('attachments'):
            fields['Attachments Before']=attachment_text(before);fields['Attachments After']=attachment_text(after)
        await self.log('message_edit',fields,ticket=t,file=attachment(fields,f'edit-{p.message_id}.txt'))
    async def bulk(self,p):
        if p.guild_id!=self.guild_id:return
        cached={m.id:m for m in p.cached_messages}
        batches={False:[],True:[]}
        for mid in sorted(p.message_ids):
            t=self.scope(p.channel_id,mid);s=previous(mid,cached.get(mid));forget(mid)
            if t is None or not enabled('message_delete',t) or (s and s.get('bot')):continue
            batches[t].append(details(mid,p.channel_id,s))
        for t,items in batches.items():
            if not items:continue
            raw='\n\n'.join('\n'.join(f'{k}: {v}' for k,v in x.items()) for x in items)
            file=discord.File(io.BytesIO(raw.encode('utf8')),filename=f'bulk-delete-{p.channel_id}.txt')
            await self.log('message_delete',{'Channel':f'<#{p.channel_id}>','Messages Deleted':len(items),'Details':'Bulk deletion • message details attached'},ticket=t,file=file)
