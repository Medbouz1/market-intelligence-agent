"""Cost of the whole block: 700 members and 260 sessions in pure Python, under five seconds."""
import time
import unittest

from market_intelligence import quant

from tests.test_quant_block import full_world, wave
from tests.test_quant_fakes import weekdays

MEMBERS, SESSIONS, LIMIT_S = {"S&P 500": 503, "Nasdaq 100": 101, "CAC 40": 40, "Euro Stoxx 50": 56}, 260, 5.0


def large_world():
    """The edition of ``full_world`` with four panels, 700 members in all."""
    world, days = full_world(SESSIONS), weekdays(SESSIONS)
    world.series = [entry for entry in world.series if entry["kind"] != "panel"]
    world.members = {}
    for index, size in MEMBERS.items():
        paths = [wave(SESSIONS, 40 + i, 0.004 - i / 60000, -0.003, 0.002) for i in range(size)]
        world.panel(index, "close", {"T" + str(i): list(zip(days, path)) for i, path in enumerate(paths)})
        world.panel(index, "volume", {"T" + str(i): [(d, 1e6 + i) for d in days] for i in range(size)})
        world.members[index] = {"T" + str(i): {"name": "Société " + str(i), "sector": "Fictif"} for i in range(size)}
    return world


class TestPerformance(unittest.TestCase):
    def test_the_whole_block_under_five_seconds(self):
        self.assertEqual(sum(MEMBERS.values()), 700)
        world = large_world()
        bundle, snapshot, options = world.bundle(), world.snapshot(), world.options()
        start = time.perf_counter()
        block = quant.build(bundle, snapshot, world.cfg, **options)
        elapsed = time.perf_counter() - start
        self.assertEqual([row["covered"] for row in block["breadth"]], list(MEMBERS.values()))
        self.assertEqual(list(block)[:-1], list(quant.SUB_BLOCKS))
        self.assertLess(elapsed, LIMIT_S)


if __name__ == "__main__":
    unittest.main()
