import json
from pathlib import Path
import unittest


class Reports(unittest.TestCase):
    def test_reports(self):
        docs = Path(__file__).resolve().parents[2]/'docs'
        rows = json.loads((docs/'enterprise-results.json').read_text())
        held = {r['strategy']:r for r in rows if r['split']=='held'}
        self.assertEqual(set(held),{'dense','lexical','hybrid','reranked','adaptive'})
        for row in rows:
            self.assertEqual(row['n'],80)
            for key in ('precision','mrr','recall','ndcg','correct','faithfulness','abstention'):
                self.assertTrue(0<=row[key]<=1)
        self.assertGreaterEqual(held['reranked']['recall'],0.85)
        self.assertGreaterEqual(held['adaptive']['ndcg'],0.85)
