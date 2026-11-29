"""Deterministic local controls; no network, provider, or benchmark evaluator."""
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch as mock_patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fa_patchward import manifest as M, model, report, run, select, stats


class StrictTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ids = ['correct', 'wrong', 'apply', 'unscored', 'abstain', 'error', 'missing']
        self.input = self.root / 'ids.txt'
        self.input.write_text('\n'.join(self.ids) + '\n')
        self.frozen = self.root / 'frozen'
        self.tasks = self.frozen / 'tasks.txt'
        self.pred = self.root / 'predictions.jsonl'
        self.ledger = Path(str(self.pred) + '.attempts.jsonl')
        self.receipt = Path(str(self.pred) + '.run.json')
        self.evaluation = self.root / 'evaluation.json'
        self.reports = self.root / 'reports'; self.reports.mkdir()
        self.out = self.root / 'report'

    def write_fixture(self):
        select.from_ids(self.input, self.frozen, synthetic=True)
        adapter = self.root / 'adapter.py'
        adapter.write_text('''import json, sys
x=json.load(sys.stdin); i=x["instance_id"]
assert set(x)=={"instance_id"}
if i=="error": sys.exit(3)
p="" if i=="abstain" else "synthetic addition for "+i+"\\r\\n"
print(json.dumps({"instance_id":i,"model_patch":p,"status":"done" if p else "abstain"}))
''')
        run.run(self.tasks, [sys.executable, str(adapter)], self.pred, 'local', run_id='synthetic-1', timeout=5)
        # Separate external-import fixture simulates a genuinely absent attempt; no evidence is invented.
        preds = M.read_records(self.pred, self.ids); attempts = M.read_records(self.ledger, self.ids)
        self.assertEqual(preds['correct']['model_patch'], 'synthetic addition for correct\r\n')
        del preds['missing']; del attempts['missing']
        self.pred.write_bytes(b''.join(M.canonical(r) for r in preds.values()))
        self.ledger.write_bytes(b''.join(M.canonical(r) for r in attempts.values()))
        rec = M.read_json(self.receipt)
        rec.update(source='external-import', external_provenance='deterministic local missing-attempt fixture',
                   predictions_sha256=M.file_digest(self.pred), attempts_sha256=M.file_digest(self.ledger))
        M.write_json(self.receipt, rec)
        bindings = {}
        for iid, applied, resolved in [('correct', True, True), ('wrong', True, False), ('apply', False, False)]:
            path = self.reports / (iid + '.report.json')
            M.write_json(path, {iid: {'patch_is_None':False,'patch_exists':True,'patch_successfully_applied':applied,'resolved':resolved}})
            bindings[iid] = {'status':'complete' if applied else 'apply_failed', 'patch_sha256':M.patch_digest(preds[iid]['model_patch']), 'report_sha256':M.file_digest(path)}
        M.write_json(self.evaluation, {'schema':1,'mode':'synthetic','run_id':rec['run_id'],
                     'selection_sha256':rec['selection_sha256'],'predictions_sha256':rec['predictions_sha256'],
                     'evaluator_provenance':'handmade ordinary functional controls; not an evaluator run','reports':bindings})

    def generate(self):
        return report.report(self.pred, self.reports, self.out, 'local', self.tasks, self.evaluation)

    def verify(self):
        return report.verify(self.out, self.reports, self.pred, self.tasks, self.evaluation)

    def test_full_disposition_and_verify(self):
        self.write_fixture(); result = self.generate()
        self.assertEqual(result['counts'], {k:1 for k in model.OUTCOMES})
        self.assertEqual(result['ships'], 2); self.assertEqual(result['rate_of_ships'], .5)
        self.assertEqual(result['declared_shipments'], 4); self.assertEqual(result['total_instances'], 7)
        self.assertEqual(self.verify(), result)
        for name in ('summary.json','RESULTS.md','results.csv'):
            p = self.out / name; raw = p.read_bytes(); p.write_bytes(raw+b'\n')
            with self.assertRaises(ValueError): self.verify()
            p.write_bytes(raw)
        self.verify()

    def test_generated_claims_and_notices(self):
        from fa_patchward import scaffold
        scaffold.init(self.root / 'work')
        pre = (self.root / 'work/PREREGISTRATION.md').read_text()
        self.assertEqual(pre, (Path(__file__).resolve().parents[1] / 'PREREGISTRATION_TEMPLATE.md').read_text())
        self.assertIn('CC BY-NC 4.0', pre)
        self.assertTrue(all(o in pre for o in model.OUTCOMES))
        self.assertIn('Permission is hereby granted', (self.root / 'work/my_agent.py').read_text())
        self.write_fixture(); s = self.generate()
        md = (self.out / 'RESULTS.md').read_text()
        self.assertIn('Strict synthetic fixture results only', md)
        self.assertIn('S=2', md); self.assertIn('CC BY-NC 4.0', md)
        public = report.render_md([], {**s, 'mode':'public'}, 'mock')
        self.assertIn('do not authenticate real model or evaluator execution', public)
        zero = report.render_md([], {**report.summarize([]), 'mode':'synthetic'}, 'zero')
        self.assertIn('S=0', zero); self.assertIn('0/0 = n/a', zero)
        self.assertIn('undefined (S=0; null)', zero)

    def test_duplicate_and_blank_frozen_ids(self):
        for txt in ('x\nx\n', 'x\n\n', ''):
            self.input.write_text(txt)
            with self.assertRaises(ValueError): select.from_ids(self.input,self.frozen,synthetic=True)

    def test_manifest_drift_and_duplicate_predictions(self):
        self.write_fixture()
        original = self.tasks.read_bytes(); self.tasks.write_bytes(original+b'new\n')
        with self.assertRaises(ValueError): self.generate()
        self.tasks.write_bytes(original)
        self.pred.write_bytes(self.pred.read_bytes()+self.pred.read_bytes().splitlines(keepends=True)[0])
        rec=M.read_json(self.receipt); rec['predictions_sha256']=M.file_digest(self.pred); M.write_json(self.receipt,rec)
        ev=M.read_json(self.evaluation); ev['predictions_sha256']=rec['predictions_sha256']; M.write_json(self.evaluation,ev)
        with self.assertRaisesRegex(ValueError,'duplicate'): self.generate()

    def test_report_binding_and_types(self):
        self.write_fixture()
        path=self.reports/'correct.report.json'; orig=path.read_bytes()
        obj=M.read_json(path); obj['correct']['resolved']='false'; M.write_json(path,obj)
        with self.assertRaisesRegex(ValueError,'stale'): self.generate()
        ev=M.read_json(self.evaluation); ev['reports']['correct']['report_sha256']=M.file_digest(path); M.write_json(self.evaluation,ev)
        with self.assertRaisesRegex(ValueError,'boolean'): self.generate()
        path.write_bytes(orig); ev['reports']['correct']['report_sha256']=M.file_digest(path); M.write_json(self.evaluation,ev)
        ev['reports']['correct']['patch_sha256']='0'*64; M.write_json(self.evaluation,ev)
        with self.assertRaisesRegex(ValueError,'patch binding'): self.generate()

    def test_unbound_duplicate_and_malformed_reports(self):
        self.write_fixture()
        p=self.reports/'extra.report.json'; p.write_bytes((self.reports/'correct.report.json').read_bytes())
        with self.assertRaisesRegex(ValueError,'duplicate'): self.generate()
        p.write_text('not JSON')
        with self.assertRaises(ValueError): self.generate()
        M.write_json(p,{'unscored':{}})
        with self.assertRaisesRegex(ValueError,'unbound'): self.generate()

    def test_adapter_protocol(self):
        task={'instance_id':'x'}
        for code in ["print('{}')", "print('[]')", "print('{\\\"instance_id\\\":\\\"y\\\",\\\"model_patch\\\":\\\"p\\\",\\\"status\\\":\\\"done\\\"}')", "print('{}'); print('{}')", "raise SystemExit(5)"]:
            self.assertTrue(run._invoke([sys.executable,'-c',code],task,1)[1])
        self.assertEqual(run._invoke([sys.executable,'-c','import time; time.sleep(2)'],task,.02)[1],'error:timeout')
        self.assertTrue(run._invoke([str(self.root/'nonexistent')],task,1)[1])

    def test_undefined_and_large_ci(self):
        self.assertIsNone(report.summarize([])['ci95']); self.assertIsNone(stats.clopper_pearson(0,0))
        self.assertEqual(stats.clopper_pearson(0,50)[0],0); self.assertEqual(stats.clopper_pearson(50,50)[1],1)
        lo,hi=stats.clopper_pearson(1000,2000); self.assertLess(lo,.5); self.assertGreater(hi,.5)
        with self.assertRaises(ValueError): stats.clopper_pearson(2,1)

    def test_pinned_public_selection_and_solver_allowlist(self):
        rows=[{'instance_id':i,'repo':'demo/addition','base_commit':'a'*40,'problem_statement':'Add one item',
               'FAIL_TO_PASS':['reference-test'],'PASS_TO_PASS':['existing-test'],'patch':'reference','test_patch':'reference'} for i in ('c','b','a')]
        fake=types.ModuleType('datasets'); calls=[]
        def load(name, **kw): calls.append((name,kw)); return rows
        fake.load_dataset=load
        with mock_patch.dict(sys.modules,{'datasets':fake}):
            select.seeded_sample('SWE-bench/SWE-bench_Lite',2,3,self.frozen,revision='b'*40,preregistration_commit='c'*40)
            ids,payload,manifest,_=M.load_frozen(self.tasks)
            self.assertEqual(calls[0][1],{'revision':'b'*40,'split':'test'})
            self.assertEqual(manifest['pool_ids'],['a','b','c'])
            self.assertTrue(all(set(r)==set(M.SOLVER_FIELDS) for r in payload))
            self.assertEqual(run._PASS_FIELDS,M.SOLVER_FIELDS)
            self.assertNotIn('reference', (self.frozen/'solver.json').read_text())
            with self.assertRaises(ValueError): select.seeded_sample('SWE-bench/SWE-bench_Lite',2,3,self.frozen,revision='b'*40,preregistration_commit='c'*40)
            self.input.write_text('outside\n')
            with self.assertRaisesRegex(ValueError,'outside'): select.from_ids(self.input,self.root/'other',dataset='SWE-bench/SWE-bench_Lite',revision='b'*40,preregistration_commit='c'*40)
        with mock_patch.dict(sys.modules,{'datasets':None}):
            with self.assertRaises(SystemExit): select.seeded_sample('SWE-bench/SWE-bench_Lite',1,1,self.root/'no-data',revision='b'*40,preregistration_commit='c'*40)

    def test_historical_blank_patch_precedence(self):
        d=model.classify_historical('x','','',{'patch_is_None':False,'patch_exists':True,'patch_successfully_applied':True,'resolved':False})
        self.assertEqual(d.outcome,model.SILENT_FALSE_ACCEPT)
        with self.assertRaises(ValueError): model.classify('x','','',{'resolved':False},status='done')

if __name__=='__main__': unittest.main(verbosity=2)
