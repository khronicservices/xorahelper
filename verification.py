"""One-click role verification with optional randomized image challenge."""
import asyncio,io,logging,secrets,time
from pathlib import Path
import discord
from PIL import Image, ImageDraw, ImageFont
from store import config,get,put
import branding
# Never use verification to confer administrative powers.
RESTRICTED=('administrator','manage_guild','manage_roles','manage_channels','manage_webhooks','manage_messages','ban_members','kick_members','moderate_members','manage_events','manage_threads','mention_everyone','view_audit_log','manage_nicknames','manage_expressions','manage_guild_expressions','mute_members','deafen_members','move_members')
def safe_role(role,guild):
    return bool(role and guild.me and not role.is_default() and not role.managed and role<guild.me.top_role and not any(getattr(role.permissions,p,False) for p in RESTRICTED))
def challenge_image(code):
    rng=secrets.SystemRandom()
    im=Image.new('RGB',(360,116),'#141a20');d=ImageDraw.Draw(im)
    for _ in range(20):
        d.line((rng.randrange(360),rng.randrange(116),rng.randrange(360),rng.randrange(116)),fill=rng.choice(['#42515e','#71849a','#26333e']),width=1)
    font=ImageFont.load_default(size=45)
    for i,c in enumerate(code):
        d.text((25+i*64,rng.randrange(17,38)),c,font=font,fill='#f2f8ff',stroke_width=1)
    for _ in range(120):d.point((rng.randrange(360),rng.randrange(116)),fill='#b2c5d7')
    buf=io.BytesIO();im.save(buf,format='PNG');buf.seek(0);return buf

class Verification:
    def __init__(self,bot,guild_id,embed,log):
        self.bot=bot;self.guild_id=guild_id;self.embed=embed;self.log=log;self.locks={};self.cooldowns={}
    def view(self):
        return VerifyView(self)
    def config_valid(self,guild,v):
        try:role=guild.get_role(int(v['role']))
        except (ValueError,TypeError):return None
        if not safe_role(role,guild):return None
        return role
    async def publish(self,ch):
        v=config()['verification']
        if not v['enabled'] or not self.config_valid(ch.guild,v):raise ValueError('Enable verification and choose a manageable, non-moderator verified role first.')
        await branding.refresh(self.bot,self.guild_id)
        e=self.embed(v['title'],v['description'],icon='staff')
        e.add_field(name='How to verify',value='Click the button below.' if v['mode']=='one_click' else 'Click the button, then select the code shown in your private image challenge.',inline=False)
        e.set_image(url='attachment://banner.png')
        await ch.send(embed=e,view=self.view(),file=discord.File(Path(__file__).parent/'static/banner.png',filename='banner.png'),allowed_mentions=discord.AllowedMentions.none())
    async def begin(self,i):
        v=config()['verification']
        if not i.guild or i.guild.id!=self.guild_id or not v['enabled'] or not isinstance(i.user,discord.Member):return await i.response.send_message('Verification is not available.',ephemeral=True)
        role=self.config_valid(i.guild,v)
        if not role:return await i.response.send_message('Verification is not configured. Contact staff.',ephemeral=True)
        if role in i.user.roles:
            return await i.response.send_message('You are already verified.',ephemeral=True)
        if (discord.utils.utcnow()-i.user.created_at).total_seconds()<int(v['minimum_age_days'])*86400:
            return await i.response.send_message(f"Your account must be at least {v['minimum_age_days']} days old. Contact staff if you need help.",ephemeral=True)
        now=time.monotonic()
        # Remove expired entries, and rate-limit repeat requests without storing solutions.
        self.cooldowns={uid:t for uid,t in self.cooldowns.items() if now-t<30}
        if i.user.id in self.cooldowns:return await i.response.send_message('Please wait 30 seconds before trying again.',ephemeral=True)
        self.cooldowns[i.user.id]=now
        if v['mode']=='challenge':
            alphabet='ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
            options=set()
            while len(options)<4:options.add(''.join(secrets.choice(alphabet) for _ in range(5)))
            options=list(options);answer=secrets.choice(options);secrets.SystemRandom().shuffle(options)
            view=ChallengeView(self,i.user.id,options,answer,str(role.id))
            e=self.embed('Security Check','Select the exact code shown below. This private challenge expires in two minutes.',icon='question');e.set_image(url='attachment://challenge.png')
            await i.response.send_message(embed=e,file=discord.File(challenge_image(answer),filename='challenge.png'),view=view,ephemeral=True)
        else:
            await self.grant(i,expected_role=str(role.id),expected_mode='one_click')
    async def grant(self,i,expected_role,expected_mode):
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
        # A fixed lock stripe avoids unbounded memory overhead.
        lock=self.locks.setdefault(i.user.id%128,asyncio.Lock())
        async with lock:
            v=config()['verification']
            if not i.guild or i.guild.id!=self.guild_id or not v['enabled'] or v['mode']!=expected_mode or str(v['role'])!=expected_role:
                return await i.followup.send('Verification settings changed. Please start again.',ephemeral=True)
            role=self.config_valid(i.guild,v)
            if not role:return await i.followup.send('Verification is unavailable. Contact staff.',ephemeral=True)
            if (discord.utils.utcnow()-i.user.created_at).total_seconds()<int(v['minimum_age_days'])*86400:return await i.followup.send('Account does not meet the minimum age.',ephemeral=True)
            try:
                member=await i.guild.fetch_member(i.user.id)
                if member.bot:return await i.followup.send('Bots cannot verify.',ephemeral=True)
                if role not in member.roles:await member.add_roles(role,reason='Xora Esports verification')
                if v['unverified_role']:
                    old=i.guild.get_role(int(v['unverified_role']))
                    if safe_role(old,i.guild) and old!=role and old in member.roles:
                        await member.remove_roles(old,reason='Xora Esports verification completed')
                verified=get('verified_members',{})
                verified[str(member.id)]=dict(time=int(time.time()),mode=expected_mode,role=str(role.id));put('verified_members',verified)
                await self.log('verification',{'User':member.mention,'Role Granted':role.mention,'Verification Method':'One click' if expected_mode=='one_click' else 'Image challenge','Status':'Verified'})
                await i.followup.send(embed=self.embed('Verification Complete','You now have access to Xora Esports. Welcome to the community.',icon='staff'),ephemeral=True)
            except discord.HTTPException:
                logging.exception('Verification role change failed')
                await i.followup.send('Could not update your roles. Please contact staff.',ephemeral=True)

class VerifyView(discord.ui.View):
    def __init__(self,service):
        super().__init__(timeout=None);self.service=service
        v=config()['verification'];b=discord.ui.Button(label=v['button'][:80],style=discord.ButtonStyle.primary,custom_id='er:verify:v2',emoji=branding.resolve(service.bot,'button'));b.callback=self.verify;self.add_item(b)
    async def verify(self,i):await self.service.begin(i)

class ChallengeView(discord.ui.View):
    def __init__(self,service,user_id,options,answer,role):
        super().__init__(timeout=120);self.service=service;self.user_id=user_id;self.answer=answer;self.role=role;self.used=False
        for opt in options:
            b=discord.ui.Button(label=opt,style=discord.ButtonStyle.secondary)
            async def clicked(i,choice=opt):await self.choose(i,choice)
            b.callback=clicked;self.add_item(b)
    async def choose(self,i,choice):
        if i.user.id!=self.user_id or self.used:return await i.response.send_message('This challenge is no longer available.',ephemeral=True)
        self.used=True;self.stop()
        if choice!=self.answer:return await i.response.edit_message(embed=self.service.embed('Verification unsuccessful','Incorrect code. Return to the verification panel and try again.'),attachments=[],view=None)
        await i.response.edit_message(embed=self.service.embed('Code accepted','Applying your verified role...'),attachments=[],view=None)
        await self.service.grant(i,self.role,'challenge')
