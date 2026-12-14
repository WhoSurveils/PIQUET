import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import unittest
from piqb.score import score, DOMAINS, apply_result, normurl  # PIQB 2.0.0's own tests, verbatim but for this import

def good(): return [dict(domain=d,risk='major',verdict='VERIFIED') for d in DOMAINS]
class ScoreTests(unittest.TestCase):
    def test_perfect(self):
        s=score(good(),43,list(range(1,44)),True); self.assertEqual(s['score'],10.0);self.assertTrue(s['decision'].startswith('RECOMMEND'))
    def test_critical(self):
        r=good();r.append(dict(domain='fact',risk='critical',verdict='FALSE'));self.assertLessEqual(score(r,1,[1],True)['score'],4.99)
    def test_material(self):
        r=good();r.append(dict(domain='number',risk='major',verdict='MISLEADING'));self.assertLessEqual(score(r,1,[1],True)['score'],7.99)
    def test_unsupported(self):
        r=good();r.append(dict(domain='source',risk='major',verdict='UNSUPPORTED'));s=score(r,1,[1],True);self.assertLessEqual(s['score'],8.99);self.assertEqual(s['decision'],'HOLD')
    def test_missing(self): self.assertLessEqual(score(good(),2,[1],True)['score'],6.99)
    def test_untested(self):
        r=good();r.append(dict(domain='map',risk='minor',verdict='UNTESTED'));self.assertEqual(score(r,1,[1],True)['decision'],'HOLD');self.assertLessEqual(score(r,1,[1],True)['score'],6.99)
    def test_empty(self): self.assertEqual(score([],1,[],False)['score'],1.0)
    def test_no_map(self): self.assertEqual(score([r for r in good() if r['domain']!='map'],1,[1],True)['decision'],'HOLD')
    def test_example(self):
        r=good();r[0]['verdict']='QUALIFIED';s=score(r,1,[1],True);self.assertEqual(s['raw_score'],8.65);self.assertEqual(s['score'],8.65)
class EvidenceTests(unittest.TestCase):
    def row(self):
        return dict(id='P1',external=True,printed_source='Official record',claim='Example claim',domain='fact',risk='major',page=1,anchor='row 1')
    def test_invented_link_cannot_pass(self):
        r=self.row(); result=dict(id='P1',verdict='VERIFIED',evidence='Example evidence',urls=['https://example.com/not-retrieved'],provenance_verdict='VERIFIED',provenance_evidence='Example')
        src=apply_result(r,result,{normurl('https://example.com/actual')},1,'mock.json');self.assertEqual(r['verdict'],'UNSUPPORTED');self.assertEqual(src['verdict'],'UNSUPPORTED')
    def test_no_search_cannot_pass(self):
        r=self.row();url='https://example.com/actual'; result=dict(id='P1',verdict='VERIFIED',evidence='Example evidence',urls=[url],provenance_verdict='VERIFIED',provenance_evidence='Example')
        apply_result(r,result,{normurl(url)},0,'mock.json');self.assertEqual(r['verdict'],'UNSUPPORTED')
    def test_missing_provenance_cannot_pass(self):
        r=self.row();r['printed_source']='NONE';url='https://example.com/actual'; result=dict(id='P1',verdict='VERIFIED',evidence='Example evidence',urls=[url],provenance_verdict='VERIFIED',provenance_evidence='Example')
        src=apply_result(r,result,{normurl(url)},1,'mock.json');self.assertEqual(r['verdict'],'VERIFIED');self.assertEqual(src['verdict'],'UNSUPPORTED')
if __name__=='__main__': unittest.main()
