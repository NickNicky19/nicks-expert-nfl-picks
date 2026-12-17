import unittest, json, gzip, copy
from forecast import snapshot, origins, git, estimate, role, select, log, side, learn, profile, attach, bucket

class ForecastTests(unittest.TestCase):
    def test_support(self):
        self.assertIsNone(estimate([(1,1)]*40))
        self.assertIsNone(estimate([(i%3,None if i>=21 else 1) for i in range(40)]))
        self.assertEqual(estimate([(i%3,int(i<13)) for i in range(20)]),.6)
        self.assertEqual(side(dict(prob=.4),'cal'),'under')
        self.assertEqual(side(dict(prob=.6),'cal'),'over')
        self.assertIsNone(side(dict(prob=.59),'cal'))
    def test_target(self):
        with self.assertRaises(AssertionError):log({'log':[dict(w=8)]},8)
        with self.assertRaises(AssertionError):learn([dict(w=9)],{},{},9)
        self.assertEqual(profile({6:('NO','DET',{'pass_att':0},.75)},'pass_yd'),(0,.75))
        self.assertIsNone(profile({6:('NO','DET',{},.75)},'pass_yd'))
    def test_comparables(self):
        self.assertEqual(role(10,9,'rush_att',(None,10),[]),(9,9,0,0))
        p,r,n,g=role(10,9,'rush_att',((10,.9),10),[(1,20,10,10,.9),(1,0,10,2,.1)])
        self.assertEqual((p,n,g),(10,2,1))
        self.assertGreater(r,p)
    def test_own_list(self):
        a=[dict(k='pass_att',g='1',p=str(i),full=35,raw=35,line=30.5,eligible=True,external=True,prob=.65) for i in range(14)]
        a.append(a[0])
        self.assertEqual(len(select(a,'cal')['over']),12)
        self.assertEqual(select(a,'full')['over'][:4],[0,1,10,11])
        self.assertEqual(select([dict(a[0],prob=.35)],'cal')['under'],[])
    def test_leakage(self):
        w,src,at,games,ref,_=next(x for x in origins() if x[0]==9)
        b=json.loads(git(src['revision'],src['path'],src['sha256']))
        a=snapshot(b,[],at,games,ref)
        for p in b['players']:p['actual']={'pass_yd':9999}
        for g in b['games']:g['home_score']=9999
        self.assertEqual(a,snapshot(b,[],at,games,ref))

if __name__=='__main__': unittest.main()
