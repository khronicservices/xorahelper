import os,tempfile,copy,unittest
os.environ.setdefault('DATA_DIR',tempfile.mkdtemp(prefix='ticket-ui-test-'))
os.environ.setdefault('GUILD_ID','123456789012345678')
os.environ.setdefault('DISCORD_TOKEN','dummy-test-token')
os.environ.setdefault('DASHBOARD_PASSWORD','test-password-at-least-16')
os.environ.setdefault('SESSION_SECRET','test-secret-at-least-32-characters')
from unittest.mock import AsyncMock,patch
from types import SimpleNamespace as O
from defaults import DEFAULT
from store import put,config,ticket_panel_groups
import main,dashboard
class PanelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.c=copy.deepcopy(DEFAULT)
        for n in range(8):
            key='custom-'+f'{n:024x}'
            self.c['tickets'][key]=dict(name='Custom '+str(n),description='Help request',emoji='ticket',category='',roles=[],enabled=True,sections=[dict(name='General',questions=[dict(text='Explain your request',options=[])])])
        put('config',self.c)
    async def test_publish_complete_panels(self):
        ch=O(send=AsyncMock())
        with patch('main.branding.refresh',new=AsyncMock()):
            await main.publish_panel(ch)
        groups=ticket_panel_groups(config())
        self.assertEqual(ch.send.await_count,len(groups))
        self.assertGreater(len(groups),1)
        for idx,(call,group) in enumerate(zip(ch.send.await_args_list,groups)):
            view=call.kwargs['view']
            self.assertTrue(view.is_persistent())
            payload=str(view.to_components())
            for k in group:self.assertIn('er:open:'+k,payload)
            self.assertEqual('file' in call.kwargs,idx==0)
            self.assertLessEqual(view.total_children_count,40)
    async def test_restart_callbacks_and_archived(self):
        k='custom-'+f'{0:024x}'
        self.c['tickets'][k]['enabled']=False;put('config',self.c)
        async with main.bot:
            for key,t in config()['tickets'].items():
                view=main.panel_view(key,t)
                self.assertTrue(view.is_persistent())
                main.bot.add_view(view)
            with patch('main.reply',new=AsyncMock()) as reply:
                await main.open_ticket(O(),k)
                reply.assert_awaited_once()
                self.assertIn('unavailable',reply.await_args.args[1])
    async def test_dashboard_validation_route(self):
        g=O(id=123456789012345678)
        for t in self.c['tickets'].values():t['enabled']=False
        dashboard.validate(self.c,g)
        self.c['tickets']['custom-'+f'{0:024x}']['enabled']=True
        with self.assertRaisesRegex(ValueError,'Choose a category'):dashboard.validate(self.c,g)
if __name__=='__main__':unittest.main()
