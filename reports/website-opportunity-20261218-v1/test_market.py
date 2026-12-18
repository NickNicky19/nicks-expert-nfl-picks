import unittest
from market import *
class Market(unittest.TestCase):
    def setUp(self):
        self.a=dict(ordinal=0,book_id='fixture',selection_id='O',side='over',price=1.9,identity_ok=True,
            excluded_brand=False,brand='other',deleted=False,is_live=False,alternate=False,period='full_incl_ot',
            line=21.5,same_line=True,seen_ms=10)
        self.b=dict(self.a,side='under',selection_id='U')
    def test_exact(self):
        self.assertEqual(len(panel()['rows']),27)
        self.assertEqual(len(pairs([self.a,self.b,self.a],20,10)),1)
        for field,bad in dict(excluded_brand=True,identity_ok=False,is_live=True,alternate=True,period='half',price=1.,
            same_line=False,line=22.5,book_id='diff',seen_ms=9,brand='').items():
            self.assertFalse(pairs([self.a,dict(self.b,**{field:bad})],20,10))
    def test_no_resurrection(self):
        for withdrawn in [dict(deleted=True),dict(price=None),dict(price=1.0),dict(line=22.5,same_line=False)]:
            self.assertFalse(pairs([dict(self.b,seen_ms=15,**withdrawn),self.a,self.b],20,10))
        self.assertTrue(pairs([self.a,self.b,dict(self.b,seen_ms=21,deleted=True)],20,10))
        self.assertFalse(pairs([self.a,self.b,dict(self.b,price=1.98)],20,10))
if __name__=='__main__':unittest.main()
