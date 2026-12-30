import os,tempfile,unittest,copy
os.environ.setdefault('DATA_DIR',tempfile.mkdtemp())
os.environ.setdefault('GUILD_ID','123456789012345678')
os.environ.setdefault('DISCORD_TOKEN','dummy')
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock,patch
import discord
from defaults import DEFAULT
from store import config,put
import main,message_audit,social,webhooks
class V3(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.c=copy.deepcopy(DEFAULT);self.c['audit_log']='111';self.c['ticket_log']='222';put('config',self.c)
    async def test_brand_migration(self):
        c=copy.deepcopy(self.c);c['color']='#e51d2a';c['panel_title']='My panel';put('config',c)
        self.assertEqual(config()['color'],'#e51d2a');self.assertEqual(config()['panel_title'],'My panel')
        c['color']='#abcdef';put('config',c);self.assertEqual(config()['color'],'#abcdef')
    async def test_raw_edit_delete(self):
        log=AsyncMock();audit=message_audit.MessageAudit(1,log,lambda _:None)
        m=Obj(id=10,guild=Obj(id=1),channel=Obj(id=2),author=Obj(id=3,bot=False),content='Before',attachments=[])
        audit.observe(m);self.assertEqual(message_audit.recall(10)['content'],'Before')
        p=Obj(guild_id=1,channel_id=2,message_id=10,cached_message=None,data={'content':'After'})
        await audit.edit(p);self.assertEqual(log.call_args.args[1]['Before'],'Before');self.assertEqual(log.call_args.args[1]['After'],'After')
        await audit.edit(p);self.assertEqual(log.await_count,1)
        await audit.delete(p);self.assertEqual(log.call_args.args[1]['Deleted Content'],'After');self.assertIsNone(message_audit.recall(10))
    async def test_bulk_and_ticket_cleanup(self):
        log=AsyncMock();audit=message_audit.MessageAudit(1,log,lambda c:{'state':'open','cleanup':['12']} if c==2 else None)
        for i in (11,12):message_audit.remember(1,2,i,{'author':'3','bot':False,'content':'Text','attachments':[]})
        await audit.bulk(Obj(guild_id=1,channel_id=2,message_ids={11,12},cached_messages=[]))
        self.assertEqual(log.call_args.args[1]['Messages Deleted'],1);self.assertTrue(log.call_args.kwargs['ticket'])
    async def test_unknown_deleted_message(self):
        log=AsyncMock();audit=message_audit.MessageAudit(1,log,lambda _:None)
        await audit.delete(Obj(guild_id=1,channel_id=2,message_id=4242,cached_message=None))
        self.assertIn('Unavailable',log.call_args.args[1]['Deleted Content'])
    async def test_handles_and_identity(self):
        self.assertEqual(social.normalize('x',' @XoraEsports '),'xoraesports')
        self.assertEqual(social.normalize('tiktok','@Xora.Esports'),'xora.esports')
        self.assertEqual(social.normalize('youtube','UC'+'A'*22),'UC'+'A'*22)
        with patch.dict(os.environ,{'X_BEARER_TOKEN':'test'}),patch('social.fetch',new=AsyncMock(return_value={'data':{'id':'123'}})) as f:
            self.assertEqual(await social.resolve_id(None,'x','test_handle_v3'),'123')
            self.assertIn('/by/username/',f.call_args.args[1])
        with patch.dict(os.environ,{'YOUTUBE_API_KEY':'test'}),patch('social.fetch',new=AsyncMock(return_value={'items':[{'id':'UC'+'B'*22}]})) as f:
            self.assertEqual(await social.resolve_id(None,'youtube','test_handle_v3'),'UC'+'B'*22)
            self.assertEqual(f.call_args.kwargs['params']['forHandle'],'@test_handle_v3')
    async def test_tiktok_poll(self):
        with patch('social.tiktok_token',new=AsyncMock(return_value='test')),patch('social.fetch',new=AsyncMock(return_value={'data':{'user':{'username':'XoraEsports'}}})),patch('social.post',new=AsyncMock(return_value={'data':{'videos':[{'id':'1','title':'Hello','share_url':'https://www.tiktok.com/@xoraesports/video/1'}]},'error':{'code':'ok'}})):
            items=await social.tiktok_poll(None,'xoraesports');self.assertEqual(items[0][0],'1')
            with self.assertRaises(social.FeedError):await social.tiktok_poll(None,'different')
    async def test_social_dedup_external_handle(self):
        self.c['social']=[{'platform':'tiktok','account':'@XoraEsports','channel':'111','enabled':True}];put('config',self.c)
        bot=Obj(get_channel=lambda _:Obj())
        with patch('social.webhooks.send',new=AsyncMock()) as send,patch('social.branding.title',return_value='TikTok'):
            a=await social.deliver(bot,main.emb,'tiktok','xoraesports','unique-123','Video','https://www.tiktok.com/@xoraesports/video/123')
            b=await social.deliver(bot,main.emb,'tiktok','@XORAESPORTS','unique-123','Video','https://www.tiktok.com/@xoraesports/video/123')
            self.assertEqual((a,b),(1,0));self.assertEqual(send.await_count,1)
    async def test_webhook_name_and_logo(self):
        hook=Obj(token='fake',avatar=Obj(url='https://cdn.discordapp.com/logo.png'),send=AsyncMock())
        channel=Obj(id=98765,webhooks=AsyncMock(return_value=[]),create_webhook=AsyncMock(return_value=hook))
        bot=Obj(user=Obj(id=1),get_emoji=lambda _:None)
        await webhooks.send(channel,bot,discord.Embed(title='Requirements'),link='https://example.com')
        self.assertEqual(channel.create_webhook.call_args.kwargs['name'],'Xora Helper')
        self.assertEqual(channel.create_webhook.call_args.kwargs['avatar'],webhooks.LOGO.read_bytes())
        self.assertEqual(hook.send.call_args.kwargs['username'],'Xora Helper')
        self.assertEqual(hook.send.call_args.kwargs['view'].children[0].url,'https://example.com')
        # second send uses existing hook rather than creating more
        await webhooks.send(channel,bot,discord.Embed(title='Guidelines'));self.assertEqual(channel.create_webhook.await_count,1)
if __name__=='__main__':unittest.main()
