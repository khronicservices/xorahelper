import unittest,os,tempfile
os.environ['DATA_DIR']=tempfile.mkdtemp()
from defaults import DEFAULT
from store import get,put,stats
class Core(unittest.TestCase):
    def test_questions(self):
        self.assertEqual([sum(len(s['questions']) for s in t['sections']) for t in DEFAULT['tickets'].values()],[15,5,2,3])
        self.assertEqual(DEFAULT['tickets']['staff']['sections'][1]['questions'][0]['options'],['High Authority','Middle Authority','Low Authority'])
    def test_rules(self):
        self.assertEqual(DEFAULT['rules']['spam']['threshold'],5)
        self.assertEqual(DEFAULT['rules']['spam']['window'],10)
        self.assertEqual(DEFAULT['rules']['nsfw']['minutes'],1440)
        self.assertFalse(DEFAULT['security_live'])
    def test_store(self):
        put('tickets',{'1':{'state':'open','type':'staff','claim':'2','submitted':True},'2':{'state':'closed','type':'support'}})
        self.assertEqual(stats()['claimed'],1)
        self.assertEqual(stats()['closed'],1)
        self.assertEqual(get('tickets')['1']['claim'],'2')
if __name__=='__main__':unittest.main()
