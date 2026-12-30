import os,tempfile,copy,unittest
os.environ.setdefault('DATA_DIR',tempfile.mkdtemp(prefix='custom-tickets-test-'))
from defaults import DEFAULT
from store import config,get,put,stats,validate_ticket_types,ticket_panel_groups,MAX_TICKET_TYPES
def key(n):return 'custom-'+f'{n:024x}'
def custom(n,enabled=True,category='123456789012345678'):
    return dict(name=f'Custom Ticket {n}',description='A new workflow',emoji='ticket',category=category,roles=[],enabled=enabled,sections=[dict(name='Info',questions=[dict(text='Explain your request',options=[])])])
class TicketTests(unittest.TestCase):
    def setUp(self):
        self.c=copy.deepcopy(DEFAULT);put('config',self.c);put('tickets',{})
    def validate(self,c):
        return validate_ticket_types(c,config(),lambda *args:None,lambda *args:None)
    def test_existing_migration(self):
        self.assertEqual(set(config()['tickets']),set(DEFAULT['tickets']))
        self.assertTrue(all(t.get('enabled',True) for t in config()['tickets'].values()))
        self.assertEqual(get('config')['tickets'],self.c['tickets'])
    def test_new_type_roundtrip(self):
        c=copy.deepcopy(self.c);c['tickets'][key(1)]=custom(1)
        self.validate(c);put('config',c)
        self.assertIn(key(1),config()['tickets'])
        self.assertIn(key(1),sum(ticket_panel_groups(config()),[]))
        self.assertEqual(stats()['by_type'][key(1)],0)
    def test_disable_keeps_records(self):
        c=copy.deepcopy(self.c);c['tickets'][key(1)]=custom(1)
        put('config',c)
        put('tickets',{'42':{'name':'Former title','type':key(1),'state':'open','sections':copy.deepcopy(c['tickets'][key(1)]['sections'])}})
        c['tickets'][key(1)]['enabled']=False
        c['tickets'][key(1)]['name']='Renamed'
        self.validate(c);put('config',c)
        self.assertNotIn(key(1),sum(ticket_panel_groups(config()),[]))
        self.assertEqual(stats()['by_type'][key(1)],1)
        self.assertEqual(get('tickets')['42']['name'],'Former title')
        del c['tickets'][key(1)]
        with self.assertRaises(ValueError):self.validate(c)
    def test_multi_message_groups_and_text(self):
        c=copy.deepcopy(self.c)
        for n in range(MAX_TICKET_TYPES-len(c['tickets'])):
            t=custom(n);t['description']='x'*1200;c['tickets'][key(n)]=t
        self.validate(c)
        groups=ticket_panel_groups(c)
        self.assertEqual(len(sum(groups,[])),MAX_TICKET_TYPES)
        for group in groups:
            self.assertLessEqual(len(group),6)
            self.assertLessEqual(sum(len(c['tickets'][k]['name'])+len(c['tickets'][k]['description'])+12 for k in group)+len(c['panel_title'])+len(c['panel_description'])+100,3400)
    def test_validation(self):
        for bad in [custom(1,category=''),{**custom(1),'emoji':'invalid'},{**custom(1),'enabled':'yes'},{**custom(1),'sections':[]}]:
            c=copy.deepcopy(self.c);c['tickets'][key(1)]=bad
            with self.assertRaises(ValueError):self.validate(c)
        c=copy.deepcopy(self.c);c['tickets'][key(1)]=custom(1,False,'')
        self.validate(c)
        c['tickets']['bad:key']=custom(2)
        with self.assertRaises(ValueError):self.validate(c)
    def test_all_disabled(self):
        c=copy.deepcopy(self.c)
        for t in c['tickets'].values():t['enabled']=False
        self.assertEqual(ticket_panel_groups(c),[])
    def test_legacy_orphan_stats(self):
        put('tickets',{'42':{'type':'retired-type','state':'closed'}})
        self.assertEqual(stats()['by_type']['retired-type'],1)
if __name__=='__main__':unittest.main()
