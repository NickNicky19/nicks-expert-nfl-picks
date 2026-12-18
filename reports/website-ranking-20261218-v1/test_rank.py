import unittest
from rank import *
class Test(unittest.TestCase):
    def test_sign(self):
        r=dict(k='rec',line=4.5,full=3,role=6,p='a',n=5)
        x=signal(r,'under',{}, {})
        self.assertLess(x['agree'],0)
        self.assertEqual(x['error'],x['full'])
        y=signal(r,'under',{'rec':1},{('a','rec'):[2,3]})
        self.assertAlmostEqual(y['error'],x['full']*6/9)
    def test_unique_games(self):
        rows=[dict(g=g)for g in [1,1,1,2,3,2,4,4,4,4,4,4,5]]
        self.assertEqual(spread(rows,list(range(13))),[0,3,4,6,1,5,7,2,8,9,10,11,12])
    def test_clock(self):
        with self.assertRaises(AssertionError):errors(dict(week=13,season=2026,players=[]),[{'w':13}])
    def test_invariance(self):
        snaps=parents();s=snaps[-1];src=s['source']
        b=json.loads(git(src['revision'],src['path'],src['sha256']))
        earlier=[r for t in snaps[:-1] for r in t['rows']]
        v=make(s,b,earlier)
        for p in b['players']:p['actual']={'pass_yd':999}
        for g in b['games']:g['away_score']=999
        self.assertEqual(make(s,b,earlier),v)
if __name__=='__main__':unittest.main()
