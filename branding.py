"""Strict custom emoji palette: never inject Unicode emoji or substitute IDs."""
import logging
from store import config

def configured():
    return {k:int(v) for k,v in config()['emoji_ids'].items() if str(v).isdigit()}

def resolve(bot,key):
    eid=configured().get(key)
    if not eid:return None
    cached=getattr(bot,'xora_custom_emojis',{}).get(eid)
    if cached:return cached
    e=bot.get_emoji(eid)
    return e if e and e.available and e.is_usable() else None

def title(bot,key,text):
    e=resolve(bot,key)
    return f'{e}  {text}' if e else str(text)

async def refresh(bot,guild_id):
    found={}
    wanted=set(configured().values())
    if not wanted:
        bot.xora_custom_emojis={}
        return {}
    for guild in bot.guilds:
        for e in guild.emojis:
            if e.id in wanted and e.available and e.is_usable():found[e.id]=e
    try:
        for e in await bot.fetch_application_emojis():
            if e.id in wanted:found[e.id]=e
    except Exception:
        logging.warning('Unable to fetch application emojis; using accessible server emojis.')
    guild=bot.get_guild(guild_id)
    if guild and wanted.difference(found):
        try:
            for e in await guild.fetch_emojis():
                if e.id in wanted and e.available:found[e.id]=e
        except Exception:
            logging.warning('Unable to refresh configured server emoji IDs.')
    bot.xora_custom_emojis=found
    missing=[f'{k}:{v}' for k,v in configured().items() if v not in found]
    if missing:logging.warning('Configured custom emojis unavailable (no replacements): %s',', '.join(missing))
    else:logging.info('All %s configured custom emojis resolved.',len(wanted))
    return found

def status(bot):
    return [dict(key=k,id=str(v),available=bool(resolve(bot,k)),name=getattr(resolve(bot,k),'name','')) for k,v in config()['emoji_ids'].items()]
