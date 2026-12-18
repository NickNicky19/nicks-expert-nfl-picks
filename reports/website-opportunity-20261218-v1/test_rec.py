from forecast_rec import *
from unittest.mock import patch
import unittest
class Test(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(estimate(8,4,30,[(0,30)]*4),(2,4))
        self.assertEqual(estimate(8,4,30,[(8,30)]*4),(4,8))
        self.assertLess(estimate(8,4,30,[(8,40)]*4)[0],4)
    def test_multiple(self):
        p=dict(pos='QB',id='1',game_id='g',team='A',opp='B',proj=dict(pass_att=32))
        r=dict(k='pass_att',provider=True,base=32,g='g',team='A',opp='B',p='1')
        self.assertTrue(unique_qbs({'1':p},[r]))
        self.assertFalse(unique_qbs({'1':p,'2':dict(p,id='2')},[r]))
    def test_history(self):
        r=dict(w=10,k='rec',team='A',opp='D',g='g',p='1',pos='WR',base=4,raw=4,provider=True,external=False)
        prior={(j,'1'):(dict(r,w=j,opp='B'),('q',30))for j in range(6,10)}
        h=[(j,dict(rec_tgt=0,_presence=dict(original_row=dict(opponent='B'))),dict(rec_tgt=0)) for j in range(9,5,-1)]
        def call():
            with patch('forecast_rec.component',side_effect=[8,4]), patch('forecast_rec.played',return_value=h):
                return predict(r,{}, {('g','A','D'):('q',30)},prior)
        self.assertEqual(call()['intensity'],2)
        prior[6,'1'][0]['team']='T'
        self.assertEqual(call()['reason'],'history_support')
        prior[6,'1'][0]['team']='A'
        del h[0][1]['rec_tgt']
        self.assertEqual(call()['reason'],'history_support')
        h.append((11,{},{}))
        with self.assertRaises(AssertionError):call()
if __name__=='__main__':unittest.main()
