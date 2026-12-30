"""Old telemetry remains readable when mixing driver and launcher updates."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import monitor, session
ROW = (b'Byonix dxvk tid=220 ms=2000 copies=0 dc=0/0/0 present=90/220000/8200 '
       b'gpu=0/0/0 latency=90/200000/8000 map=1277x1008 frames=90 avg=22222 '
       b'p95=25817 direct=90 compose=0 wake=0 ready=88 p99=27940 longest=27940 slow=0')

class EmptyPlanes(unittest.TestCase):
    def test_skip_counts_do_not_change_fps(self):
        before=session.dxvk_sample(ROW)
        after=session.dxvk_sample(ROW+b' emptyDraws=8100 emptyClears=1440')
        self.assertIn('отрисовок 90', monitor.caption(after))
        self.assertEqual(after.pop('empty_draws'),90)
        self.assertEqual(after.pop('empty_clears'),16)
        self.assertEqual(before,after)
        self.assertNotIn('Пропущено',monitor.caption(before))
    def test_reject_broken_counters(self):
        for suffix in (b' emptyClears=1',b' emptyDraws=1',b' emptyDraws=bad emptyClears=1',
                       b' emptyDraws=-1 emptyClears=50',b' emptyDraws=1 emptyClears=4294967296'):
            self.assertFalse(session.dxvk_sample(ROW+suffix))
