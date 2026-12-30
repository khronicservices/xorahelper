import copy,unittest
from pathlib import Path
from defaults import DEFAULT
from store import config,put
import branding,webhooks
class XoraTests(unittest.TestCase):
    def test_clean_defaults(self):
        self.assertEqual(DEFAULT['website_url'],'')
        self.assertTrue(all(not v for v in DEFAULT['emoji_ids'].values()))
        self.assertEqual(DEFAULT['social'],[])
        self.assertFalse(DEFAULT['security_live'])
        self.assertIn('Xora Esports',DEFAULT['welcome']['title'])
        self.assertNotIn('Exceed Reality',str(DEFAULT))
    def test_brand_files(self):
        self.assertEqual(webhooks.NAME,'Xora Helper')
        for p in ('logo.png','banner.png'):
            self.assertEqual((Path(__file__).parent/'static'/p).read_bytes()[:8],b'\x89PNG\r\n\x1a\n')
    def test_editable_brand(self):
        c=copy.deepcopy(DEFAULT);c['emoji_ids']['button']='123456789012345678';c['website_url']='https://example.com';put('config',c)
        self.assertEqual(branding.configured()['button'],123456789012345678)
        self.assertEqual(config()['website_url'],'https://example.com')
        put('config',DEFAULT)
