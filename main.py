import os, asyncio, time, logging, secrets, re, io, json, datetime as dt, random
from pathlib import Path
from collections import defaultdict,deque
from dotenv import load_dotenv
load_dotenv()
import discord, chess, aiohttp
from discord.ext import commands
from discord import app_commands
from defaults import EMOJIS, AUDITS
import branding,webhooks
from log_format import mention, role_fields, permission_delta, changed_fields, value_text
from verification import Verification
from message_audit import MessageAudit,prune
from store import config,get,put,record,ROOT,ticket_panel_groups
logging.basicConfig(level=logging.INFO)
GUILD=int(os.environ['GUILD_ID'])
TOKEN=os.environ['DISCORD_TOKEN']
intents=discord.Intents.default();intents.members=True;intents.messages=True;intents.message_content=True
bot=commands.Bot(command_prefix='!',intents=intents,allowed_mentions=discord.AllowedMentions.none())
locks=defaultdict(asyncio.Lock)
NO=discord.AllowedMentions.none()
def emb(title,desc='',icon=None):
    e=discord.Embed(title=branding.title(bot,icon,title)[:256] if icon else title[:256],description=desc[:4096] or None,colour=int(config()['color'].lstrip('#'),16),timestamp=discord.utils.utcnow())
    avatar=getattr(getattr(bot,'user',None),'display_avatar',None)
    e.set_author(name='XORA ESPORTS',icon_url=str(avatar.url) if avatar else None)
    e.set_footer(text='XORA HELPER  |  XORA ESPORTS')
    return e
def emoji(k):return branding.resolve(bot,k)
def heading(k,title):return branding.title(bot,k,title)
def channel(id): 
    return bot.get_channel(int(id)) if str(id).isdigit() else None
def role_ids(member): return {str(r.id) for r in member.roles}
def guild_ok(g): return g is not None and g.id==GUILD
def safe_member(m): return isinstance(m,discord.Member) and m.guild.me and m.id!=m.guild.owner_id and m.id!=bot.user.id and m.top_role<m.guild.me.top_role
def admin(m): return isinstance(m,discord.Member) and m.guild_permissions.administrator
async def log(kind,detail,ticket=False,file=None,when=None):
    stamp=when or discord.utils.utcnow()
    ts=int(stamp.timestamp())
    fields=detail if isinstance(detail,dict) else {'Details':str(detail)}
    record(kind,'\n'.join(f'{k}: {v}' for k,v in fields.items()),ts)
    key='ticket_alt' if ticket else 'voice' if kind=='voice' else 'join' if kind in ('member_join','member_leave') else 'gavel' if kind in ('kick','ban','timeout','warn','case_open','case_edit','case_close','security','automod') else 'staff' if kind in ('user_roles','verification') else 'logs'
    title={'user_roles':'User Role Update','verification':'Member Verification','voice':'Voice Activity','timeout':'Member Timeout','automod':'Automoderation','security':'Security Alert','ticket_high_authority_request':'High Authority Request'}.get(kind,kind.replace('_',' ').title())
    c=config()
    ch=channel(c['ticket_log'] if ticket else c['audit_routes'].get(kind) or c['audit_log'])
    if ch:
        # A compact one-line-per-label layout, matching the role-update format.
        lines=[]
        ordered=dict(fields)
        updater=ordered.pop('Role Updater',None)
        for name,value in ordered.items():
            value=str(value) if value is not None and value!='' else 'None'
            if len(value)>1100:value=value[:1097]+'...'
            lines.append(f'**{name}:** {value}')
        lines.extend([f'**Date:** <t:{ts}:D>',f'**Time:** <t:{ts}:T>'])
        if updater is not None:lines.append(f'**Role Updater:** {updater}')
        body='\n'.join(lines)
        if len(body)>4096:
            tail=f'\n**Date:** <t:{ts}:D>\n**Time:** <t:{ts}:T>'
            if updater is not None:tail+=f'\n**Role Updater:** {updater}'
            body=body[:4096-len(tail)-4]+'...'+tail
        e=emb(title,body,icon=key);e.timestamp=stamp
        try:await webhooks.send(ch,bot,e,file=file)
        except (discord.HTTPException,ValueError):
            logging.warning('Webhook log failed; attempting direct Xora Helper delivery. Check Manage Webhooks.')
            try:await ch.send(embed=e,allowed_mentions=NO,**({'file':file} if file and not file.fp.closed else {}))
            except discord.HTTPException:logging.exception('Log delivery failed; check channel permissions')
verification=Verification(bot,GUILD,emb,log)
async def reply(i,text): 
    if i.response.is_done(): await i.followup.send(text,ephemeral=True)
    else: await i.response.send_message(text,ephemeral=True)
def ticket_data(cid): return get('tickets',{}).get(str(cid))
def save_ticket(cid,t):
    data=get('tickets',{});data[str(cid)]=t;put('tickets',data)
message_audit=MessageAudit(GUILD,log,ticket_data)
def staff(m,t): return admin(m) or bool(role_ids(m)&set(t['roles']+config()['high_roles']))
def button(label,cid,style=discord.ButtonStyle.secondary,em=None,row=None):
    return discord.ui.Button(label=label,custom_id=cid,style=style,emoji=emoji(em) if em else None,row=row)
class Dispatch(discord.ui.View):
    def __init__(self,items):
        super().__init__(timeout=None)
        for item in items:
            item.callback=self.handle
            self.add_item(item)
    async def handle(self,i):
        try: await dispatch(i)
        except Exception:
            logging.exception('Ticket interaction');await reply(i,'Operation failed. Check bot permissions and Railway logs.')
def controls():
    return Dispatch([button('Claim','er:claim',discord.ButtonStyle.primary,'hand'),button('Unclaim','er:unclaim',em='hand'),button('High authority','er:escalate',em='staff'),button('Close','er:close',discord.ButtonStyle.danger,'x')])
def submit_view(): return Dispatch([button('Submit section','er:submit',discord.ButtonStyle.success,'button')])
def choice_view(options):
    return Dispatch([discord.ui.Select(custom_id='er:answer',placeholder='Select your answer',options=[discord.SelectOption(label=x[:100],value=str(n)) for n,x in enumerate(options)])])
def panel_view(k,t): return Dispatch([button(t['name'][:80],f'er:open:{k}',discord.ButtonStyle.primary,t['emoji'])])
class Panel(discord.ui.LayoutView):
    def __init__(self,with_banner=False,keys=None,snapshot=None):
        super().__init__(timeout=None)
        c=snapshot if snapshot is not None else config()
        if keys is None:
            groups=ticket_panel_groups(c)
            keys=groups[0] if groups else []
        container=discord.ui.Container(discord.ui.TextDisplay(f"## {heading('ticket',c['panel_title'])}\n{c['panel_description']}"),accent_colour=int(c['color'].lstrip('#'),16))
        if with_banner:container.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem('attachment://banner.png',description='Xora Esports banner')))
        for k in keys:
            t=c['tickets'][k]
            b=button(t['name'][:80],f'er:open:{k}',discord.ButtonStyle.primary,t['emoji'])
            async def cb(i):
                try:await dispatch(i)
                except Exception:
                    logging.exception('Panel interaction');await reply(i,'Ticket creation failed. Check permissions and configuration.')
            b.callback=cb
            container.add_item(discord.ui.Separator())
            container.add_item(discord.ui.Section(discord.ui.TextDisplay(f"**{t['name']}**\n{t['description']}"),accessory=b))
        self.add_item(container)
async def publish_panel(ch):
    await branding.refresh(bot,GUILD)
    c=config()
    groups=ticket_panel_groups(c)
    if not groups:raise ValueError('Enable at least one ticket type before publishing.')
    for n,keys in enumerate(groups):
        kwargs={'view':Panel(with_banner=(n==0),keys=keys,snapshot=c)}
        if n==0:kwargs['file']=discord.File(Path(__file__).parent/'static/banner.png',filename='banner.png')
        await ch.send(**kwargs)
async def open_ticket(i,k):
    c=config(); cfg=c['tickets'].get(k)
    if not cfg or not cfg.get('enabled',True): return await reply(i,'This ticket type is unavailable.')
    async with locks[f'open:{i.user.id}']:
        cfg=config()['tickets'].get(k)
        if not cfg or not cfg.get('enabled',True):return await reply(i,'This ticket type is unavailable.')
        if any(t['owner']==str(i.user.id) and t['type']==k and t['state']!='closed' for t in get('tickets',{}).values()): return await reply(i,'You already have an open ticket of this type.')
        cat=channel(cfg['category'])
        if not isinstance(cat,discord.CategoryChannel): return await reply(i,'Staff must configure this ticket category first.')
        await i.response.defer(ephemeral=True)
        g=i.guild
        ow={g.default_role:discord.PermissionOverwrite(view_channel=False),i.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True),g.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,manage_messages=True,read_message_history=True,manage_channels=True)}
        for rid in cfg['roles']:
            r=g.get_role(int(rid))
            if r and r!=g.default_role: ow[r]=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)
        prefix=(re.sub(r'[^a-z0-9]+','-',cfg['name'].lower()).strip('-')[:45] or 'ticket') if k.startswith('custom-') else k
        ch=await g.create_text_channel(f'{prefix}-{i.user.name}'[:90],category=cat,overwrites=ow,reason='Xora ticket')
        t=dict(type=k,name=cfg['name'],owner=str(i.user.id),roles=cfg['roles'],sections=cfg['sections'],s=0,q=0,answers=[],state='question',claim='',created=int(time.time()),submitted=False,cleanup=[],history=[])
        save_ticket(ch.id,t)
        await log('ticket_open',{'Ticket':ch.mention,'Applicant':i.user.mention,'Type':cfg['name']},True)
        control=await ch.send(embed=emb(heading('ticket','Private Ticket'),'Answer the questions below. Staff may use these controls at any time.'),view=controls())
        t['cleanup'].append(str(control.id));save_ticket(ch.id,t)
        await ask(ch,t)
        await reply(i,f'Your ticket is ready: {ch.mention}')
async def ask(ch,t):
    s=t['sections'][t['s']]
    if t['q']>=len(s['questions']):
        t['state']='submit'
        msg=await ch.send(embed=emb(s['name'],'Review your answers above, then submit this section.'),view=submit_view())
    else:
        t['state']='question'; q=s['questions'][t['q']]
        msg=await ch.send(embed=emb(s['name'],f"**Question {len(t['answers'])+1} of {sum(len(x['questions']) for x in t['sections'])}**  |  Section {t['s']+1}/{len(t['sections'])}\n\n{q['text']}\n\n"+ ('Select an option below.' if q['options'] else 'Type your answer in this channel.'),icon='question'),view=choice_view(q['options']) if q['options'] else None)
    t['cleanup'].append(str(msg.id));t['prompt']=str(msg.id);save_ticket(ch.id,t)
async def answer(ch,t,value,msgid=None):
    s=t['sections'][t['s']];q=s['questions'][t['q']]
    t['answers'].append(dict(section=s['name'],question=q['text'],answer=value))
    if msgid:t['cleanup'].append(str(msgid))
    t['q']+=1;save_ticket(ch.id,t);await ask(ch,t)
def transcript_text(ch,t,messages):
    return f"XORA ESPORTS | {t['name']}\nTicket {ch.id} | Applicant {t['owner']}\n\n"+'\n\n'.join(f"{a['section']}\n{a['question']}\n{a['answer']}" for a in t['answers'])+'\n\nConversation\n'+'\n'.join(messages)
async def finish(ch,t):
    # Preserve full text answers before deleting the questionnaire.
    t['submitted']=True;t['state']='open';save_ticket(ch.id,t)
    for mid in t['cleanup']:
        try: await ch.get_partial_message(int(mid)).delete()
        except discord.HTTPException: pass
    # Keep full answers, organize by section and avoid cutting the next question in half.
    pages=[]
    current_section=None
    blocks=[]
    def flush():
        if blocks:
            pages.append((current_section,'\n\n'.join(blocks)))
            blocks.clear()
    for n,a in enumerate(t['answers'],1):
        if a['section']!=current_section:
            flush();current_section=a['section']
        header=f"**{n}. {a['question']}**"
        value=a['answer'] or '(No answer)'
        chunks=[value[x:x+1500] for x in range(0,len(value),1500)]
        for x,chunk in enumerate(chunks):
            block=(header if x==0 else f'**{n}. Answer continued**')+'\n'+chunk
            if len('\n\n'.join(blocks+[block]))>3650:flush()
            blocks.append(block)
    flush()
    def submission(page,n):
        section,content=page
        return emb(f"{t['name']} | {n}/{len(pages)}",f"**Applicant:** <@{t['owner']}>\n**Section:** {section}\n\n{content}",icon='ticket')
    for n,page in enumerate(pages,1):
        try:await webhooks.send(ch,bot,submission(page,n),banner=(n==1))
        except (discord.HTTPException,ValueError):
            logging.exception('Xora webhook submission failed')
            # Keep applicant data accessible even if webhook permission is absent.
            await ch.send(embed=submission(page,n))
    await ch.send(embed=emb('Application Submitted','Your responses have been recorded. A staff member will assist you shortly.',icon='ticket_alt'),view=controls())
    await log('ticket_submitted',{'Ticket':ch.mention,'Applicant':f'<@{t["owner"]}>'},True)
async def close_ticket(i,t):
    ch=i.channel
    messages=[]
    async for m in ch.history(limit=None,oldest_first=True):
        messages.append(f"{m.created_at.isoformat()} | {m.author} ({m.author.id}): {m.content}"+' '.join(a.url for a in m.attachments))
    txt=transcript_text(ch,t,messages)
    path=ROOT/'transcripts';path.mkdir(exist_ok=True);p=path/f'{ch.id}.txt';p.write_text(txt,encoding='utf8')
    await log('ticket_close',{'Ticket':ch.name,'Applicant':f'<@{t["owner"]}>','Closed By':i.user.mention,'Transcript':'Attached to this log'},True,discord.File(p))
    t['state']='closed';t['closed']=int(time.time());save_ticket(ch.id,t)
    await reply(i,'Ticket archived.');await ch.delete(reason='Confirmed ticket closure')
async def dispatch(i):
    if not guild_ok(i.guild): return await reply(i,'Not available in this server.')
    act=i.data['custom_id'].split(':')
    if act[1]=='open': return await open_ticket(i,act[2])
    async with locks[i.channel_id]:
        t=ticket_data(i.channel_id)
        if not t or t['state']=='closed': return await reply(i,'Ticket not found or closed.')
        owner=str(i.user.id)==t['owner']; is_staff=staff(i.user,t)
        a=act[1]
        if a in ('answer','submit'):
            if not owner or str(i.message.id)!=t.get('prompt'): return await reply(i,'This prompt is not yours or is no longer active.')
            await i.response.defer(ephemeral=True)
            if a=='answer' and t['state']=='question':
                opts=t['sections'][t['s']]['questions'][t['q']]['options']
                n=int(i.data['values'][0])
                if opts and 0<=n<len(opts): await answer(i.channel,t,opts[n])
            elif a=='submit' and t['state']=='submit':
                t['s']+=1;t['q']=0
                if t['s']==len(t['sections']): await finish(i.channel,t)
                else: await ask(i.channel,t)
            return await reply(i,'Saved.')
        if a=='close':
            if not(owner or is_staff): return await reply(i,'Not authorized.')
            return await i.response.send_message('Permanently archive and close this ticket?',view=Confirm(i.user.id),ephemeral=True)
        if not is_staff: return await reply(i,'Staff only.')
        if a=='claim':
            if t['claim']: return await reply(i,'Already claimed.')
            t['claim']=str(i.user.id)
        elif a=='unclaim':
            if t['claim']!=str(i.user.id) and not admin(i.user): return await reply(i,'Only claimant or an administrator can unclaim.')
            t['claim']=''
        elif a=='escalate':
            roles=[]
            for rid in config()['high_roles']:
                r=i.guild.get_role(int(rid))
                if r and r!=i.guild.default_role:
                    await i.channel.set_permissions(r,view_channel=True,send_messages=True,read_message_history=True); roles.append(r.mention)
            await i.channel.send('High authority requested. '+' '.join(roles),allowed_mentions=discord.AllowedMentions(roles=True))
        else: return
        save_ticket(i.channel_id,t)
        await log('ticket_high_authority_request' if a=='escalate' else 'ticket_'+a,{'Ticket':i.channel.mention,'Applicant':f'<@{t["owner"]}>','Performed By':i.user.mention,'Assigned Staff':f'<@{t["claim"]}>' if t['claim'] else 'Unclaimed'},True)
        await reply(i,'Updated.')
class Confirm(discord.ui.View):
    def __init__(self,uid): super().__init__(timeout=60);self.uid=uid
    @discord.ui.button(label='Confirm close',style=discord.ButtonStyle.danger)
    async def yes(self,i,b):
        if i.user.id!=self.uid:return await reply(i,'Not authorized.')
        async with locks[i.channel_id]:
            t=ticket_data(i.channel_id)
            if not t or t['state']=='closed' or not (str(i.user.id)==t['owner'] or staff(i.user,t)):return await reply(i,'Not authorized.')
            await i.response.defer(ephemeral=True);await close_ticket(i,t)
    @discord.ui.button(label='Cancel',style=discord.ButtonStyle.secondary)
    async def no(self,i,b): await i.response.edit_message(content='Closure cancelled.',view=None)
# Security
DANGEROUS=('administrator','manage_guild','manage_channels','manage_roles','manage_webhooks','ban_members','kick_members','moderate_members','manage_messages','manage_events')
def trusted(m):
    c=config();return not m or m.id in (m.guild.owner_id,bot.user.id) or str(m.id) in c['trusted_users'] or bool(role_ids(m)&set(c['trusted_roles']))
async def punish(rule,m,detail,added=None):
    c=config();r=c['rules'].get(rule,{})
    if not r.get('enabled') or not m or trusted(m):return
    action=r['action']
    await log('security',{'User':m.mention,'Rule':rule.replace('_',' ').title(),'Details':detail,'Configured Punishment':action.replace('_',' ').title(),'Mode':'Live' if c['security_live'] else 'Monitor only'})
    if not c['security_live'] or action=='log':return
    try:
        if safe_member(m):
            if action=='timeout' and not m.guild_permissions.administrator:
                await m.timeout(dt.timedelta(minutes=int(r['minutes'])),reason=f'Xora security: {rule}')
            elif action=='strip':
                roles=[x for x in m.roles if not x.is_default() and not x.managed and x<m.guild.me.top_role and any(getattr(x.permissions,p) for p in DANGEROUS)]
                if roles:await m.remove_roles(*roles,reason=f'Xora security: {rule}')
            elif action in ('kick','kick_both'): await m.kick(reason=f'Xora security: {rule}')
            elif action=='ban': await m.ban(reason=f'Xora security: {rule}',delete_message_seconds=0)
        if action=='kick_both' and added and safe_member(added):await added.kick(reason='Unauthorized bot addition')
    except discord.HTTPException as e:await log('security',{'User':m.mention,'Rule':rule,'Status':'Enforcement failed','Error':str(e)})
def hit(rule,uid):
    r=config()['rules'][rule];
    if not r['enabled']:return False
    now=int(time.time()); key=f'counter:{rule}:{uid}'
    vals=[x for x in get(key,[]) if now-x<int(r['window'])];vals.append(now);put(key,vals)
    if len(vals)>=int(r['threshold']):put(key,[]);return True
    return False
async def classify(m):
    c=config()
    if not c['nsfw_enabled'] or not os.getenv('OPENAI_API_KEY'):return False
    items=[]
    if m.content:items.append({'type':'text','text':m.content})
    for a in m.attachments[:4]:
        if a.content_type and a.content_type.startswith('image/') and a.size<=10_000_000:items.append({'type':'image_url','image_url':{'url':a.url}})
    if not items:return False
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
            async with s.post('https://api.openai.com/v1/moderations',headers={'Authorization':'Bearer '+os.environ['OPENAI_API_KEY']},json={'model':'omni-moderation-latest','input':items}) as r:
                r.raise_for_status();d=await r.json();return any(x['categories'].get('sexual',False) or x['categories'].get('sexual/minors',False) for x in d['results'])
    except Exception:logging.warning('NSFW classifier unavailable');return False
@bot.event
async def on_message(m):
    if m.author.bot or not guild_ok(m.guild):return
    message_audit.observe(m)
    if not trusted(m.author):
        if hit('spam',m.author.id):await punish('spam',m.author,'Message rate exceeded')
        if re.search(r'(?:discord\.gg/|discord(?:app)?\.com/invite/)',m.content,re.I):await punish('invite',m.author,'Invite link')
        if any(re.search(r'(?<!\w)'+re.escape(w)+r'(?!\w)',m.content,re.I) for w in config()['blocked_words'] if w):await punish('profanity',m.author,'Configured prohibited expression')
        if config()['rules']['nsfw']['enabled'] and await classify(m):
            await punish('nsfw',m.author,'Classifier flagged sexual content')
            if config()['security_live']:
                try:await m.delete()
                except discord.HTTPException:pass
                return
    async with locks[m.channel.id]:
        t=ticket_data(m.channel.id)
        if t and t['owner']==str(m.author.id) and t['state']=='question':
            q=t['sections'][t['s']]['questions'][t['q']]
            if not q['options'] and (m.content or m.attachments):
                await answer(m.channel,t,(m.content+'\n'+' '.join(a.url for a in m.attachments)).strip(),m.id)
@bot.event
async def on_audit_log_entry_create(e):
    if not guild_ok(e.guild):return
    n=e.action.name; target=e.target; actor=e.guild.get_member(e.user_id) if e.user_id else None
    if e.user_id==bot.user.id and n!='member_role_update':return
    if not actor and e.user_id:
        try:actor=await e.guild.fetch_member(e.user_id)
        except discord.HTTPException:pass
    rule=None;kind=n
    if n in ('channel_create','channel_delete','role_create','role_delete','guild_update'):
        rule='server_edit' if n=='guild_update' else n
        kind=rule
        if n=='guild_update' and any(hasattr(e.after,p) for p in ('verification_level','explicit_content_filter','mfa_level','default_notifications','raid_alerts_disabled','safety_alerts_channel')):rule='safety_edit'
        if n.startswith('channel_') and (getattr(target,'type',None) or getattr(e.before,'type',None) or getattr(e.after,'type',None))==discord.ChannelType.category:kind=n.replace('channel','category')
    elif n.startswith('automod_rule_'):rule='safety_edit';kind='automod'
    elif n=='role_update':
        before=getattr(e.before,'permissions',None);after=getattr(e.after,'permissions',None)
        if before is not None and after is not None:
            kind='role_permissions'
            if any(getattr(after,p) and not getattr(before,p) for p in DANGEROUS):rule='dangerous_permission'
        else:kind='role_name'
    elif n.startswith('overwrite_'):kind='category_permissions' if (getattr(target,'type',None) or getattr(e.before,'type',None) or getattr(e.after,'type',None))==discord.ChannelType.category else 'channel_permissions'
    elif n=='channel_update':kind='category_name' if (getattr(target,'type',None) or getattr(e.before,'type',None) or getattr(e.after,'type',None))==discord.ChannelType.category else 'channel_name'
    elif n=='kick':kind='kick';rule='mass_kick' if actor and hit('mass_kick',actor.id) else None
    elif n=='ban':kind='ban';rule='mass_ban' if actor and hit('mass_ban',actor.id) else None
    elif n=='bot_add':rule='bot_add';kind='security'
    elif n=='member_update':
        if hasattr(e.after,'timed_out_until'):kind='timeout'
        elif hasattr(e.after,'nick'):kind='nickname'
        else:return
    elif n=='member_role_update':kind='user_roles'
    if kind in AUDITS:
        updater=mention(actor,fallback_id=e.user_id)
        if kind=='user_roles':
            fields=role_fields(e)
        else:
            subject='Role' if kind.startswith('role_') else 'Category' if kind.startswith('category_') else 'Channel' if kind.startswith('channel_') else 'User' if kind in ('timeout','nickname','kick','ban') else 'Target'
            tag='role' if subject=='Role' else 'channel' if subject in ('Channel','Category') else 'user'
            fields={subject:mention(target,tag) if subject!='Target' else value_text(target)}
            target_name=getattr(target,'name',None) or getattr(e.before,'name',None) or getattr(e.after,'name',None)
            if kind.endswith(('_create','_delete')):
                if target_name:fields['Name']=target_name
                fields['Created By' if kind.endswith('_create') else 'Deleted By']=updater
            elif kind=='role_permissions':
                fields.update(permission_delta(getattr(e.before,'permissions',None),getattr(e.after,'permissions',None)))
                fields['Updated By']=updater
            elif kind in ('channel_permissions','category_permissions'):
                extra=getattr(e,'extra',None)
                if extra and getattr(extra,'id',None):
                    target_kind='role' if isinstance(extra,discord.Role) or getattr(extra,'type',None) is discord.Role else 'user' if isinstance(extra,(discord.Member,discord.User)) or getattr(extra,'type',None) in (discord.Member,discord.User) else None
                    fields['Permission Target']=mention(extra,target_kind) if target_kind else str(extra.id)
                fields.update(changed_fields(e));fields['Updated By']=updater
            elif kind in ('category_name','channel_name','role_name') and hasattr(e.after,'name'):
                fields['Old Name']=getattr(e.before,'name','Unknown')
                fields['New Name']=getattr(e.after,'name','Unknown')
                fields['Renamed By']=updater
            elif kind=='nickname':
                fields['Old Nickname']=getattr(e.before,'nick',None) or 'None'
                fields['New Nickname']=getattr(e.after,'nick',None) or 'None'
                fields['Updated By']=updater
            elif kind=='timeout':
                until=getattr(e.after,'timed_out_until',None)
                fields['Timeout Until']=f'<t:{int(until.timestamp())}:F>' if isinstance(until,dt.datetime) else 'Removed'
                fields['Moderator']=updater
            else:
                fields.update(changed_fields(e));fields['Performed By']=updater
            if e.reason or kind in ('kick','ban','timeout'):fields['Reason']=e.reason or 'Not specified'
        await log(kind,fields,when=e.created_at)
        if kind=='role_permissions' and hasattr(e.after,'name'):
            await log('role_name',{'Role':mention(target,'role'),'Old Name':getattr(e.before,'name','Unknown'),'New Name':e.after.name,'Renamed By':updater},when=e.created_at)
    if rule and actor:
        added=None
        if n=='bot_add' and target:
            try:added=await e.guild.fetch_member(target.id)
            except discord.HTTPException:pass
        await punish(rule,actor,f'{n}: {target}',added)
@bot.event
async def on_voice_state_update(m,b,a):
    if not guild_ok(m.guild):return
    if b.channel!=a.channel:await log('voice',{'User':m.mention,'Action':'Joined' if not b.channel else 'Left' if not a.channel else 'Moved','Previous Channel':b.channel.mention if b.channel else 'None','Current Channel':a.channel.mention if a.channel else 'None'})
    if b.mute!=a.mute:await log('mute',{'User':m.mention,'Server Mute':'Enabled' if a.mute else 'Removed','Voice Channel':a.channel.mention if a.channel else 'None'})
@bot.event
async def on_member_join(m):
    if not guild_ok(m.guild):return
    await log('member_join',{'User':m.mention,'Username':str(m),'User ID':str(m.id)})
    w=config()['welcome'];ch=channel(w['channel'])
    if w['enabled'] and ch:
        try:await webhooks.send(ch,bot,emb(heading('join',w['title']),w['description'].replace('{mention}',m.mention).replace('{username}',str(m)).replace('{server}',m.guild.name)),banner=True)
        except (discord.HTTPException,ValueError):logging.exception('Welcome webhook could not be delivered')
@bot.event
async def on_member_remove(m):
    if guild_ok(m.guild):await log('member_leave',{'User':m.mention,'Username':str(m),'User ID':str(m.id)})
@bot.event
async def on_raw_message_delete(p):await message_audit.delete(p)
@bot.event
async def on_raw_message_edit(p):await message_audit.edit(p)
@bot.event
async def on_raw_bulk_message_delete(p):await message_audit.bulk(p)
@bot.event
async def on_automod_action_execution(e):
    if guild_ok(e.guild):await log('automod',{'User':f'<@{e.user_id}>','Rule ID':str(e.rule_id),'Action':str(e.action.type)})
def mod(i,m=None):
    return guild_ok(i.guild) and i.user.guild_permissions.moderate_members and (m is None or (safe_member(m) and m.id!=i.user.id and (i.user.id==i.guild.owner_id or i.user.top_role>m.top_role)))
def permission(i,p):return guild_ok(i.guild) and getattr(i.user.guild_permissions,p,False)
@bot.tree.command(name='timeout',description='Timeout a server member in minutes')
async def timeout_cmd(i:discord.Interaction,member:discord.Member,minutes:app_commands.Range[int,1,40320],reason:str='No reason provided'):
    if not mod(i,member) or member.guild_permissions.administrator:return await reply(i,'Permission or role hierarchy prevents this action.')
    await member.timeout(dt.timedelta(minutes=minutes),reason=f'{i.user}: {reason}');await log('timeout',{'User':member.mention,'Duration':f'{minutes} minutes','Moderator':i.user.mention,'Reason':reason});await reply(i,'Timeout applied.')
@bot.tree.command(name='kick',description='Kick a server member')
async def kick_cmd(i:discord.Interaction,member:discord.Member,reason:str='No reason provided'):
    if not permission(i,'kick_members') or not safe_member(member) or (i.user.id!=i.guild.owner_id and i.user.top_role<=member.top_role):return await reply(i,'Not authorized or hierarchy restricted.')
    await member.kick(reason=f'{i.user}: {reason}');await log('kick',{'User':member.mention,'Moderator':i.user.mention,'Reason':reason});await reply(i,'Member kicked.')
    if hit('mass_kick',i.user.id):await punish('mass_kick',i.user,'Command threshold')
@bot.tree.command(name='ban',description='Ban a server member')
async def ban_cmd(i:discord.Interaction,member:discord.Member,reason:str='No reason provided'):
    if not permission(i,'ban_members') or not safe_member(member) or (i.user.id!=i.guild.owner_id and i.user.top_role<=member.top_role):return await reply(i,'Not authorized or hierarchy restricted.')
    await member.ban(reason=f'{i.user}: {reason}',delete_message_seconds=0);await log('ban',{'User':member.mention,'Moderator':i.user.mention,'Reason':reason});await reply(i,'Member banned.')
    if hit('mass_ban',i.user.id):await punish('mass_ban',i.user,'Command threshold')
@bot.tree.command(name='warn',description='Record a formal warning')
async def warn(i:discord.Interaction,member:discord.Member,reason:str):
    if not mod(i,member):return await reply(i,'Not authorized.')
    await log('warn',{'User':member.mention,'Moderator':i.user.mention,'Reason':reason})
    try:await member.send(embed=emb('Xora Esports | Warning',reason))
    except discord.HTTPException:pass
    await reply(i,'Warning recorded.')
@bot.tree.command(name='opencase',description='Open a moderation case')
async def opencase(i:discord.Interaction,members:str,information:str):
    if not mod(i):return await reply(i,'Staff only.')
    cases=get('cases',{});cid=str(i.id);cases[cid]=dict(members=members,information=information,created_by=str(i.user.id),status='open');put('cases',cases)
    await log('case_open',{'Case ID':cid,'Users Involved':members,'Information':information,'Opened By':i.user.mention});await reply(i,f'Case #{cid} created.')
@bot.tree.command(name='editcase',description='Update a moderation case')
async def editcase(i:discord.Interaction,case_id:str,information:str,members:str=''):
    if not mod(i):return await reply(i,'Staff only.')
    cases=get('cases',{});c=cases.get(case_id)
    if not c:return await reply(i,'Case not found.')
    c['information']=information
    if members:c['members']=members
    put('cases',cases);await log('case_edit',{'Case ID':case_id,'Information':information,'Edited By':i.user.mention});await reply(i,'Updated.')
@bot.tree.command(name='closecase',description='Close and remove active moderation case')
async def closecase(i:discord.Interaction,case_id:str):
    if not mod(i):return await reply(i,'Staff only.')
    cases=get('cases',{});c=cases.pop(case_id,None)
    if not c:return await reply(i,'Case not found.')
    put('cases',cases);await log('case_close',{'Case ID':case_id,'Closed By':i.user.mention,'Users Involved':c['members'],'Information':c['information']});await reply(i,'Case removed; closure logged.')
@bot.tree.command(name='cases',description='List active moderation cases')
async def cases_cmd(i:discord.Interaction):
    if not mod(i):return await reply(i,'Staff only.')
    await reply(i,('\n'.join(f'{k}: {v["members"]}' for k,v in get('cases',{}).items()) or 'No active cases.')[:1900])
@bot.tree.command(name='serverlock',description='Lock default-role channel access and snapshot original overwrites')
async def serverlock(i:discord.Interaction):
    if not permission(i,'administrator'):return await reply(i,'Administrator only.')
    async with locks['serverlock']:
        if get('lock_snapshot',None) is not None:return await reply(i,'Already locked; unlock first.')
        await i.response.defer(ephemeral=True)
        g=i.guild;snap={};put('lock_snapshot',snap);fail=0
        # Include categories, then only unsynced channels. Synced children follow categories.
        for ch in sorted(g.channels,key=lambda c:0 if isinstance(c,discord.CategoryChannel) else 1):
            if not isinstance(ch,(discord.TextChannel,discord.VoiceChannel,discord.StageChannel,discord.CategoryChannel,discord.ForumChannel)):continue
            if not isinstance(ch,discord.CategoryChannel) and ch.permissions_synced and ch.category:continue
            if ticket_data(ch.id):continue
            ow=ch.overwrites_for(g.default_role);snap[str(ch.id)]=[ow.send_messages,ow.connect,ow.send_messages_in_threads,ow.create_public_threads,ow.create_private_threads];put('lock_snapshot',snap)
            ow.send_messages=False;ow.connect=False;ow.send_messages_in_threads=False;ow.create_public_threads=False;ow.create_private_threads=False
            try:await ch.set_permissions(g.default_role,overwrite=ow,reason='Xora server lock')
            except discord.HTTPException:fail+=1
        await log('server_lock',{'Moderator':i.user.mention,'Channels Processed':len(snap),'Failures':fail});await reply(i,f'Lock attempted on {len(snap)} targets; {fail} failures. Explicit role allows can override @everyone.')
@bot.tree.command(name='serverunlock',description='Restore saved default role channel permissions')
async def serverunlock(i:discord.Interaction):
    if not permission(i,'administrator'):return await reply(i,'Administrator only.')
    async with locks['serverlock']:
        snap=get('lock_snapshot',None)
        if snap is None:return await reply(i,'No saved lock.')
        await i.response.defer(ephemeral=True);remaining={}
        for cid,vals in snap.items():
            ch=channel(cid)
            if not ch:continue
            ow=ch.overwrites_for(i.guild.default_role);ow.send_messages,ow.connect,ow.send_messages_in_threads,ow.create_public_threads,ow.create_private_threads=vals
            try:await ch.set_permissions(i.guild.default_role,overwrite=None if ow.is_empty() else ow,reason='Xora server unlock')
            except discord.HTTPException:remaining[cid]=vals
        put('lock_snapshot',remaining or None);await log('server_unlock',{'Moderator':i.user.mention,'Pending Restorations':len(remaining)});await reply(i,f'Unlocked; {len(remaining)} failed restorations.')
@bot.tree.command(name='sendverification',description='Publish the configured member verification panel')
async def sendverification(i:discord.Interaction):
    if not permission(i,'administrator'):return await reply(i,'Administrator only.')
    await i.response.defer(ephemeral=True,thinking=True)
    try:await verification.publish(i.channel)
    except ValueError as e:return await reply(i,str(e))
    await reply(i,'Verification panel published.')
@bot.tree.command(name='sendticketpanel',description='Publish the configured ticket panel')
async def sendticketpanel(i:discord.Interaction):
    if not permission(i,'administrator'):return await reply(i,'Administrator only.')
    await i.response.defer(ephemeral=True)
    try:await publish_panel(i.channel)
    except ValueError as e:return await reply(i,str(e))
    await reply(i,'Panel published.')
async def announcement(i,title,body,link=None):
    if not permission(i,'manage_messages'):return await reply(i,'Manage Messages required.')
    await i.response.defer(ephemeral=True)
    try:
        e=emb(title,body,icon='logs')
        await webhooks.send(i.channel,bot,e,banner=True,link=link,link_label='Visit Xora Esports')
    except (discord.HTTPException,ValueError):
        logging.exception('Announcement webhook failed')
        return await reply(i,'Could not publish Xora Helper webhook. Check Manage Webhooks and channel permissions.')
    await reply(i,'Published.')
@bot.tree.command(name='sendrequirements',description='Publish official roster requirements')
async def requirements(i:discord.Interaction):
    await announcement(i,'Player Requirements',config()['player_requirements'])
@bot.tree.command(name='sendwebsite',description='Publish the official website')
async def website(i:discord.Interaction):
    url=config()['website_url']
    if not url:return await reply(i,'Configure your official website in Dashboard > Announcements first.')
    await announcement(i,'Official Website','Explore our organization, competitive vision and latest updates.',url)
@bot.tree.command(name='sendguidelines',description='Publish community guidelines')
async def guidelines(i:discord.Interaction):await announcement(i,'Community Guidelines',config()['guidelines'])
@bot.tree.command(name='8ball',description='Ask the magic 8-ball a question')
async def eightball(i:discord.Interaction,question:str):
    await i.response.send_message(embed=emb(heading('game','Magic 8-ball'),f'**{question[:500]}**\n{random.choice(["Absolutely.","Very likely.","Ask again later.","Not certain.","Probably not.","Definitely not."])}'))
@bot.tree.command(name='playchess',description='Start a chess game against another server member')
async def playchess(i:discord.Interaction,opponent:discord.Member):
    if opponent.bot or opponent.id==i.user.id:return await reply(i,'Choose another human member.')
    games=get('chess',{});key=str(i.channel_id)
    if key in games:return await reply(i,'A game already exists in this channel.')
    games[key]=dict(white=str(i.user.id),black=str(opponent.id),moves=[]);put('chess',games)
    await i.response.send_message(embed=emb('Chess challenge',f'<@{i.user.id}> (White) vs <@{opponent.id}> (Black)\nUse /chessmove e2e4 (or SAN e4).\n```\n{chess.Board().unicode()}\n```'))
@bot.tree.command(name='chessmove',description='Make a legal chess move (SAN or UCI)')
async def chessmove(i:discord.Interaction,move:str):
    games=get('chess',{});key=str(i.channel_id);g=games.get(key)
    if not g:return await reply(i,'No chess game here.')
    b=chess.Board()
    for x in g['moves']:b.push_uci(x)
    if str(i.user.id)!=g['white' if b.turn else 'black']:return await reply(i,'Not your turn.')
    try:
        try:m=b.parse_uci(move)
        except ValueError:m=b.parse_san(move)
        b.push(m)
    except ValueError:return await reply(i,'Illegal move.')
    g['moves'].append(m.uci());result=b.outcome(claim_draw=True)
    if result:games.pop(key)
    put('chess',games)
    await i.response.send_message(embed=emb('Chess',f'```\n{b.unicode()}\n```\n'+(f'Game over: {result.result()}' if result else f'Next: <@{g["white" if b.turn else "black"]}>')))
@bot.tree.command(name='chessresign',description='Resign your chess game')
async def chessresign(i:discord.Interaction):
    games=get('chess',{});k=str(i.channel_id);g=games.get(k)
    if not g or str(i.user.id) not in (g['white'],g['black']):return await reply(i,'No game for you.')
    games.pop(k);put('chess',games);await i.response.send_message(f'{i.user.mention} resigned.')
HELP={'Moderation':'/timeout /kick /ban /warn /opencase /editcase /closecase /cases /serverlock /serverunlock','Tickets':'/sendticketpanel /sendverification','Community':'/sendrequirements /sendwebsite /sendguidelines','Games':'/playchess /chessmove /chessresign /8ball'}
class Help(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)
        for k,v in HELP.items():
            b=discord.ui.Button(label=k)
            async def cb(i,category=k):await i.response.edit_message(embed=emb(category,HELP[category]),view=self)
            b.callback=cb;self.add_item(b)
@bot.tree.command(name='commands',description='Explore command categories')
async def commands_cmd(i:discord.Interaction):await i.response.send_message(embed=emb('Xora Esports | Commands','Choose a category.'),view=Help(),ephemeral=True)
@bot.tree.error
async def command_error(i,error):
    logging.error('Command failed: %s',error);await reply(i,'Command failed. Verify permissions, role hierarchy and input.')
@bot.event
async def on_ready():
    logging.info('Logged in as %s',bot.user)
    await branding.refresh(bot,GUILD)
async def setup():
    from dashboard import start_dashboard
    from social import social_loop
    async with bot:
        # Register persistent callbacks, including select with dummy options; actual answer is checked against stored question.
        for v in (controls(),submit_view(),choice_view(['Option'])):bot.add_view(v)
        for key,t in config()['tickets'].items():bot.add_view(panel_view(key,t))
        bot.add_view(verification.view())
        guild=discord.Object(id=GUILD);bot.tree.copy_global_to(guild=guild)
        async def sync():
            await bot.wait_until_ready();await bot.tree.sync(guild=guild)
        server=await start_dashboard(bot,publish_panel,emb,verification.publish)
        async def prune_loop():
            while True:
                prune();await asyncio.sleep(300)
        task=asyncio.create_task(social_loop(bot,emb));sync_task=asyncio.create_task(sync());prune_task=asyncio.create_task(prune_loop())
        try:await bot.start(TOKEN)
        finally:
            task.cancel();sync_task.cancel();prune_task.cancel();await server.cleanup()
if __name__=='__main__':asyncio.run(setup())
