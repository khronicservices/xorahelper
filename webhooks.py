"""One bot-owned Xora Helper webhook per destination; never reuse another app's token."""
import asyncio,logging
from pathlib import Path
import discord
import branding
from store import get,put
NAME='Xora Helper'
LOGO=Path(__file__).parent/'static/logo.png'
BANNER=Path(__file__).parent/'static/banner.png'
NO=discord.AllowedMentions.none()
_cache={}
_locks={}
async def ensure(channel,bot):
    parent=getattr(channel,'parent',None) if isinstance(channel,discord.Thread) else channel
    if not parent or not hasattr(parent,'create_webhook'):raise ValueError('This channel cannot host a webhook.')
    lock=_locks.setdefault(parent.id%128,asyncio.Lock())
    async with lock:
        cached=_cache.get(parent.id)
        if cached:return cached
        # Always install supplied Xora logo and exact name; do not touch webhooks not owned by this bot.
        hooks=await parent.webhooks()
        known=get(f'xora-webhook:{parent.id}',None)
        own=next((h for h in hooks if h.token and (str(h.id)==known or (h.name==NAME and h.user and h.user.id==bot.user.id))),None)
        if own:
            original_token=own.token
            own=await own.edit(name=NAME,avatar=LOGO.read_bytes(),reason='Refresh official Xora Helper identity')
            if not own.token:own.token=original_token
        else:
            own=await parent.create_webhook(name=NAME,avatar=LOGO.read_bytes(),reason='Official Xora Helper messages')
        if not own.token:raise ValueError('Discord did not provide an executable webhook token.')
        _cache[parent.id]=own
        if getattr(own,'id',None):put(f'xora-webhook:{parent.id}',str(own.id))
        return own
async def send(channel,bot,embed=None,*,file=None,files=None,link=None,link_label='View post',banner=False):
    """Plain embeds and link-only components use the branded webhook.
    Interactive callback buttons must use a normal bot message instead.
    """
    hook=await ensure(channel,bot)
    kwargs={'allowed_mentions':NO,'wait':True,'username':NAME}
    if embed:
        # Keep webhook avatar and embed author consistent with supplied logo.
        embed.set_author(name='XORA ESPORTS',icon_url=str(hook.avatar.url) if hook.avatar else None)
        if banner:embed.set_image(url='attachment://xora-banner.png')
        kwargs['embed']=embed
    attached=list(files or [])
    if file:attached.append(file)
    if banner:attached.append(discord.File(BANNER,filename='xora-banner.png'))
    if attached:kwargs['files']=attached
    if link:
        # A URL in the embed works even if incoming webhooks cannot send link components.
        if embed:embed.url=link
        view=discord.ui.View();view.add_item(discord.ui.Button(label=link_label,url=link,emoji=branding.resolve(bot,'button')))
        kwargs['view']=view
    if isinstance(channel,discord.Thread):kwargs['thread']=channel
    try:return await hook.send(**kwargs)
    except discord.NotFound:
        parent=channel.parent if isinstance(channel,discord.Thread) else channel
        _cache.pop(parent.id,None)
        raise
    except discord.HTTPException as e:
        if e.status!=400 or not link:raise
        # API rejected the link component (e.g. emoji access). Preserve the link in the embed.
        kwargs.pop('view',None)
        if embed:embed.add_field(name='Link',value=f'[{link_label}]({link})',inline=False)
        if banner:kwargs['files']=[discord.File(BANNER,filename='xora-banner.png')]
        elif attached:raise
        return await hook.send(**kwargs)
