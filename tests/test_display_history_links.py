import copy
import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import display_history_links as links


class Links(unittest.TestCase):
    def test_proof(self):
        s = dict(observation_id='sample',completed=True,player_id='45',team='A',opponent='B',
                 week=2,season=2026,event_id='123',statistic='pass_int',value=0,
                 participation_evidence={'value':5},available_at='2026-11-01T12:00:00Z')
        row = dict(state='SUPPLEMENTAL_KNOWN',source=s,identity=[2026,2,'123','45','pass_int'],observation_id='sample')
        m = dict(forecast_season=2026,forecast_week=8,cutoff='2026-11-02T12:00:00Z',admission={'records':[row]})
        self.assertEqual(len(links.supplemental(m,[s])),1)
        for bad in (dict(cutoff='2026-10-31T00:00:00Z'),dict(forecast_week=2),dict(forecast_season=2025),
                    dict(admission={'records':[row,row]})):
            with self.assertRaises(ValueError):
                links.supplemental(dict(m,**bad),[s])
        for wrong in (dict(player_id='99'),dict(team='B'),dict(event_id='111'),dict(completed=False)):
            with self.assertRaises(ValueError):
                links.supplemental(m,[dict(s,**wrong)])
        with self.assertRaises(KeyError):
            links.supplemental(m,[])
