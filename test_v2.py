import os,tempfile,unittest,copy,asyncio
os.environ.setdefault('DATA_DIR',tempfile.mkdtemp())
os.environ.setdefault('GUILD_ID','123456789012345678')
os.environ.setdefault('DISCORD_TOKEN','dummy')
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock,patch
import discord
from defaults import DEFAULT,EMOJIS
from store import get,put,config
import main,branding
from log_format import role_fields,permission_delta
from verification import challenge_image,safe_role
class UpgradeTests(unittest.TestCase):
    def test_migration_preserves_existing(self):
        original=copy.deepcopy(DEFAULT);original.pop('verification');original['audit_routes'].pop('verification');original['panel_title']='Customized'
        put('config',original)
        c=config()
        self.assertEqual(c['panel_title'],'Customized')
        self.assertIn('verification',c);self.assertIn('verification',c['audit_routes'])
        self.assertEqual(c['tickets'],original['tickets'])
        put('config',DEFAULT)
    def test_role_diff(self):
        entry=Obj(target=Obj(id=123),before=Obj(roles=[Obj(id=10),Obj(id=11)]),after=Obj(roles=[Obj(id=12)]),user=None,user_id=456)
        self.assertEqual(role_fields(entry),{'User':'<@123>','Roles Added':'<@&12>','Roles Removed':'<@&10>, <@&11>','Role Updater':'<@456>'})
        entry.before=Obj(roles=[]);self.assertEqual(role_fields(entry)['Roles Removed'],'None')
    def test_permissions(self):
        b=discord.Permissions(send_messages=True);a=discord.Permissions(manage_roles=True)
        result=permission_delta(b,a)
        self.assertIn('Manage Roles',result['Permissions Added']);self.assertIn('Send Messages',result['Permissions Removed'])
    def test_no_unicode_emoji_fallback(self):
        bot=Obj(get_emoji=lambda x:None,xora_custom_emojis={})
        for k in EMOJIS:
            self.assertIsNone(branding.resolve(bot,k));self.assertEqual(branding.title(bot,k,'Heading'),'Heading')
        c=copy.deepcopy(DEFAULT);c['emoji_ids']['button']='123456789012345678';put('config',c)
        bot.xora_custom_emojis[123456789012345678]=discord.PartialEmoji(name='button',id=123456789012345678)
        self.assertEqual(branding.resolve(bot,'button').id,123456789012345678)
        put('config',DEFAULT)
    def test_captcha_png(self):
        self.assertEqual(challenge_image('Q7M2V').read(8),b'\x89PNG\r\n\x1a\n')
class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_persistent_components(self):
        async with main.bot:
            assert main.verification.view().is_persistent()
            assert main.Panel(with_banner=True).is_persistent()
            self.assertIn('sendverification',[x.name for x in main.bot.tree.get_commands()])
    async def test_compact_log(self):
        fake_channel=Obj(send=AsyncMock())
        async def sender(ch,bot,e,**kw):await ch.send(embed=e)
        with patch('main.channel',return_value=fake_channel),patch('main.webhooks.send',new=sender):
            await main.log('user_roles',{'User':'<@1>','Roles Added':'<@&2>','Roles Removed':'None','Role Updater':'<@3>'})
        msg=fake_channel.send.call_args.kwargs['embed'].description
        expected=['**User:** <@1>','**Roles Added:** <@&2>','**Roles Removed:** None','**Date:**','**Time:**','**Role Updater:** <@3>']
        pos=[msg.index(x) for x in expected];self.assertEqual(pos,sorted(pos))
if __name__=='__main__':unittest.main()
