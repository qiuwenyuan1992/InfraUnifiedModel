import json
import unittest
from pathlib import Path

from cloudbee_adapter import MAP_IN, classify


class VirtualDiskEvidenceTest(unittest.TestCase):
    def test_source_strategies(self):
        rows = {row['id']: row for row in json.loads(Path(MAP_IN).read_text())}
        for sid, bucket, detail in ((1966, 'dict_gap', 'Failed'), (1967, 'adapter_gap', 'Optimal'),
                                    (1964, 'adapter_gap', 'Optimal'), (2010, 'adapter_gap', 'vd_fw')):
            with self.subTest(strategy_id=sid):
                row = rows[sid]
                code, evidence = classify(row['expr'], row['fault_type'])
                self.assertIsNone(code)
                self.assertEqual(evidence[0], bucket)
                self.assertIn(detail, evidence[1])
        self.assertEqual(classify(rows[1965]['expr'], rows[1965]['fault_type'])[0], 'storage.vd.rebuilding')

    def test_confirmed_degraded(self):
        for guard in ('', '$.raid_tools == arcconf AND '):
            with self.subTest(guard=guard):
                self.assertEqual(classify(guard + '$.vd_state.[:].state == Degraded', '阵列卡故障')[0],
                                 'storage.vd.degraded')

    def test_ambiguous_virtual_disk_evidence(self):
        state = '$.vd_state.[:].state'
        for expr in (f'{state} != Failed', f'{state} == Unknown', f'{state} == Degraded-ish',
                     f'{state} == Degraded OR {state} == Failed',
                     f'{state} == Unknown OR {state} == Degraded',
                     f'$.raid_tools == ssacli AND {state} == Interim Recovery OR {state} == Failed',
                     '$.vd_fw != Failed', '$.raid_tools == arcconf'):
            with self.subTest(expr=expr):
                code, evidence = classify(expr, '阵列卡故障')
                self.assertIsNone(code)
                self.assertEqual(evidence[0], 'adapter_gap')


class ClockEvidenceTest(unittest.TestCase):
    metric = 'DCGM_FI_DEV_CLOCK_THROTTLE_REASONS'

    def test_active_reasons(self):
        for value, reason in {
            '4': 'sw-power-cap', '8': 'hw-slowdown', '32': 'sw-thermal',
            '64': 'hw-thermal', '72': 'hw-slowdown+hw-thermal',
            '128': 'hw-power-brake', '136': 'hw-slowdown+hw-power-brake',
            '192': 'hw-thermal+hw-power-brake',
            '200': 'hw-slowdown+hw-thermal+hw-power-brake',
            '0x41': 'hw-thermal',
        }.items():
            with self.subTest(value=value):
                self.assertEqual(classify(f'{self.metric} == {value}', 'GPU故障'),
                                 ('gpu.clock.throttled', 'clock-reasons:' + reason))
        self.assertEqual(classify('DCGM_FI_DEV_CLOCKS_EVENT_REASONS == 64', 'GPU故障')[0],
                         'gpu.clock.throttled')

    def test_unproven_or_unavailable_reasons(self):
        for predicate in ('== 0', '== 1', '== 2', '== 3', '== 16', '== 256',
                          '!= 0', '> 0', '== 64 OR other_metric > 0', '== 0x7ffffffffffffff0'):
            with self.subTest(predicate=predicate):
                self.assertIsNone(classify(f'{self.metric} {predicate}', 'GPU故障')[0])

    def test_other_observations(self):
        self.assertEqual(classify('DCGM_FI_DEV_XID_ERRORS == 43', 'GPU故障')[0], 'gpu.xid.43')
        self.assertEqual(classify('$.gpu_temp[:].temperature > 83', 'GPU故障')[0], 'gpu.temp.limit')
        for rhs in ('$.gpu_power[:].Current Power Limit', '250'):
            with self.subTest(rhs=rhs):
                code, (bucket, _) = classify(f'$.gpu_power[:].Power Draw >= {rhs}', 'GPU故障')
                self.assertIsNone(code)
                self.assertEqual(bucket, 'dict_gap')
