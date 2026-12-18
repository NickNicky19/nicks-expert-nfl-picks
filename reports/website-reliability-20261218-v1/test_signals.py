import unittest
from signals import *
class SignalTests(unittest.TestCase):
    def test_exclude_target_and_require_games(self):
        r=dict(p='a',opp='X')
        obs=[('a','X',6,100)]*10+[('b','X',6,4)]*27+[('q','Y',7,1)]
        self.assertIsNone(defense_factor(r,obs)[0])
        ratio,d=defense_factor(r,obs+[('b','X',7,4),('b','X',8,4)])
        self.assertEqual(d['prior_games'],3)
        self.assertEqual(d['reference'],3.25)
        self.assertLess(ratio,1)
    def test_work(self):
        hist=[(j,{'rec_tgt':0},{})for j in range(4)]
        self.assertEqual(dispersion(hist,'rec'),(4,0))
        self.assertEqual(dispersion(hist,'rush_att'),(0,None))
        profiles={i:(4,1)for i in range(8)}
        profiles[9]=(4,0)
        self.assertGreater(workload_factor(dict(p=9),profiles)[0],1)
        profiles.pop(2)
        self.assertIsNone(workload_factor(dict(p=9),profiles)[0])
    def test_cluster(self):
        p=[(1,0,10,10,.9),(1,0,10,10,.9),(2,10,10,10,.9),(3,10,10,10,.9)]
        t=((10,.9),10)
        x,y,n,g=role(10,10,'rush_att',t,p)
        r=dict(base=10,full=10,line=8.5,k='rush_att',role=y,pool=x,n=n,games=g)
        m,diag=peer_factor(r,t,p)
        self.assertEqual(diag['weeks'],3)
        self.assertEqual(diag['max_movement'],abs(10-y))
        self.assertEqual(m,0)
    def test_leakage(self):
        snaps=inputs();s=snaps[-1];src=s['source']
        b=json.loads(git(src['revision'],src['path'],src['sha256']))
        prev=[r for t in snaps[:-1]for r in t['rows']]
        orig=signals(s,b,prev)
        for p in b['players']:p['actual']={'rec':99}
        for g in b['games']:g['away_score']=99
        self.assertEqual(signals(s,b,prev),orig)
        with self.assertRaises(AssertionError):signals(s,b,prev+[s['rows'][0]])
if __name__=='__main__':unittest.main()
