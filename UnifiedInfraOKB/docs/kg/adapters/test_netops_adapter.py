import json
from pathlib import Path
import unittest

import netops_adapter as adapter


class BgpPolicyTests(unittest.TestCase):
    def test_explicit_session_down(self):
        for name in ('BGP peer down', '【故障】设备BGP邻居中断', 'BGP会话断开'):
            with self.subTest(name=name):
                self.assertEqual(adapter.classify(name)[1], 'net.protocol.bgp.peer_down')

    def test_not_evidence_of_session_down(self):
        for name in ('设备BGP邻居异常', 'BGP peer count down', 'BGP邻居数量减少',
                     'BGP peer down count', 'BGP peer down recovered', 'BGP路由撤回'):
            with self.subTest(name=name):
                self.assertEqual(adapter.classify(name), (None, None))

    def test_generated_policy_dispositions(self):
        artifact = json.loads(Path(adapter.OUT).read_text())
        gaps = {r['strategy_id']: r for r in artifact['unmapped']['adapter_gap']}
        mapped = {r['strategy_id']: r for r in artifact['mappings']}
        for sid in (254, 815, 1780):
            with self.subTest(strategy_id=sid):
                self.assertNotIn(sid, mapped)
                self.assertIn('Established', gaps[sid]['reason'])
        for sid in (1909, 1910):
            self.assertEqual(mapped[sid]['stable_code'], 'net.traffic.overrun')
        self.assertEqual(artifact['adapter_version'], adapter.ADAPTER_VERSION)
        self.assertTrue(all(r['adapter_version'] == adapter.ADAPTER_VERSION for r in mapped.values()))
