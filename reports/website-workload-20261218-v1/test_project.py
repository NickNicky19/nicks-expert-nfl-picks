import unittest
from project import *
class Tests(unittest.TestCase):
    def test_volume(self):
        self.assertEqual(shift(8,[0,0,4,4]),7)
        self.assertEqual(shift(8,[10,10,0,0]),10)
        self.assertIsNone(shift(8,[None,0,3,3]))
        self.assertIsNone(shift(8,[0,0,3,None]))
        self.assertEqual(shift(4,[0,0,9,9]),3)
    def test_law(self):
        self.assertAlmostEqual(tail([1,1],1.5,1,.5),1)
        self.assertAlmostEqual(tail([1,1],1.5,1,1.5),.5)
        self.assertAlmostEqual(tail([0,2],1,.5,.5),.375)
        self.assertAlmostEqual(sum(tail([0,2,4,3],5,.6,j+.5) for j in range(12)),3)
    def test_timing(self):
        with self.assertRaises(AssertionError):played(dict(id='a',log=[dict(w=15)]),15)
    def test_isolation(self):
        s=read()[-1];src=s['source'];b=json.loads(git(src['revision'],src['path'],src['sha256']))
        p=next(p for p in b['players'] if len(played(p,15))>=4)
        self.assertFalse(played(dict(p,team='?'),15))
        orig=make(s,b)
        for p in b['players']:p['actual']={'rec':123}
        for g in b['games']:g['home_score']=999
        self.assertEqual(make(s,b),orig)
        self.assertEqual(ranking.POLICY['top_n'],12)
if __name__=='__main__':unittest.main()
