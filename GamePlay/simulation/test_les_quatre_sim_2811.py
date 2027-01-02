"""Rule tests for les_quatre_sim_2811.py. Run: python3 -m unittest test_les_quatre_sim_2811"""
import random
import unittest

from les_quatre_sim_2811 import Config, Game, ARCHIVE, COVENANT, CITADEL, NOMADS

# pids: Archive 0-3 (Grandmaster, Cryptographer, Counsel, Schemer),
#       Covenant 4-7 (Prophet, Visionary, Healer, Zealot),
#       Citadel 8-11 (Marshal, Auditor, Gatekeeper, Enforcer),
#       Nomads 12-15 (Captain, Shadow, Smuggler, Trapper)


def new(cfg=None):
    return Game(random.Random(0), cfg or Config())


class RulesTests(unittest.TestCase):
    def test_layout(self):
        g = new()
        self.assertEqual(g.players[3].role, "Schemer")
        self.assertEqual(g.players[11].role, "Enforcer")
        self.assertEqual(g.players[15].role, "Trapper")

    def test_revenge_starts_on_night_3(self):
        g = new()
        self.assertEqual(g.revenge_houses(2), [])
        self.assertEqual(g.revenge_houses(3), [ARCHIVE, COVENANT, CITADEL, NOMADS])  # all tied, default

    def test_revenge_only_smallest_house(self):
        g = new()
        for p in g.players:
            if p.house == NOMADS and p.cls != "Lame":
                p.alive = False  # Nomads now have 1 member, the others have 4
        self.assertEqual(g.revenge_houses(3), [NOMADS])

    def test_revenge_ties_none(self):
        g = new(Config(revenge_ties="none"))
        self.assertEqual(g.revenge_houses(3), [])

    def test_enforcer_blocks_once_then_power_is_gone(self):
        g = new()
        g.night(3, {"enforcer": (11, [5]), "revenge": {ARCHIVE: 5}})
        self.assertTrue(g.players[5].alive)
        self.assertEqual(g.by["Enforcer"].strikes, 0)
        g.night(4, {"revenge": {ARCHIVE: 5}})
        self.assertFalse(g.players[5].alive)

    def test_smuggler_blocks_only_first_nomad_attack(self):
        g = new()
        g.night(3, {"smuggler": 14, "revenge": {ARCHIVE: 12, COVENANT: 13}})
        self.assertTrue(g.players[12].alive)   # first attack blocked
        self.assertFalse(g.players[13].alive)  # second attack lands
        self.assertEqual(g.by["Smuggler"].strikes, 1)

    def test_gatekeeper_bans_house_attacker_from_citadel(self):
        g = new()
        g.night(3, {"gatekeeper": (10, ARCHIVE), "revenge": {ARCHIVE: 8}})
        self.assertTrue(g.players[8].alive)
        self.assertEqual(g.by["Gatekeeper"].strikes, 1)

    def test_revenge_skipped_if_lame_dead(self):
        g = new()
        g.players[3].alive = False  # Archive's Lame (Schemer)
        g.night(3, {"revenge": {ARCHIVE: 5}})
        self.assertTrue(g.players[5].alive)

    def test_healer_protects_covenant(self):
        g = new()
        g.night(3, {"healer": 6, "revenge": {ARCHIVE: 4}})
        self.assertTrue(g.players[4].alive)
        self.assertEqual(g.by["Healer"].strikes, 1)

    def test_trap_on_own_house_is_not_active(self):
        g = new()
        g.night(1, {"trap": (15, 13)})  # Trapper on a Nomad
        self.assertEqual(g.by["Trapper"].uses, 2)
        self.assertEqual(g.by["Trapper"].activations, 0)

    def test_trap_kills_only_if_target_power_struck(self):
        g = new()
        g.night(1, {"trap": (15, 4)})  # Prophet has not used a power
        self.assertTrue(g.players[4].alive)
        self.assertEqual(g.by["Trapper"].strikes, 1)

    def test_trap_kills_when_target_struck(self):
        g = new()
        g.night(1, {"summon": [4], "trap": (15, 4)})  # Prophet summons, so the power struck
        self.assertFalse(g.players[4].alive)
        self.assertEqual(g.by["Trapper"].strikes, 0)

    def test_chef_night1_safe_protects_chef_from_trap(self):
        g = new(Config(chef_night1_safe=True))
        g.night(1, {"summon": [0], "trap": (15, 0)})
        self.assertTrue(g.players[0].alive)
        g2 = new()
        g2.night(1, {"summon": [0], "trap": (15, 0)})
        self.assertFalse(g2.players[0].alive)

    def test_schemer_mark_on_archive_not_activated(self):
        g = new()
        g.night(1, {"schemer": (3, 0)})
        self.assertEqual(g.by["Schemer"].activations, 0)
        self.assertNotIn("Schemer", g.marks)

    def test_schemer_fires_when_archive_member_votes_for_mark(self):
        g = new()
        g.night(1, {"schemer": (3, 4)})  # mark Prophet (Covenant)
        votes = {i: 8 for i in range(16) if i != 8}  # everyone votes for Marshal (8)
        votes[1] = 4                                  # Archive member Cryptographer votes for Prophet
        votes[8] = 9
        g.execute(votes)
        self.assertTrue(g.players[8] is not None and not g.players[8].alive)  # executed
        self.assertEqual(g.pending, [(4, "trap")])
        self.assertEqual(g.by["Schemer"].strikes, 0)

    def test_counsel_saves_archive_member(self):
        g = new()
        votes = {i: 3 for i in range(16) if i != 3}   # Schemer (Archive) gets the most votes
        votes[3] = 9
        votes[4] = 9
        votes[5] = 9                                    # Auditor is second
        g.execute(votes)
        self.assertTrue(g.players[3].alive)
        self.assertFalse(g.players[9].alive)
        self.assertEqual(g.by["Counsel"].strikes, 1)

    def test_majority_win(self):
        g = new()
        for p in g.players:
            if p.house == COVENANT or (p.house == CITADEL and p.pid != 8) \
                    or (p.house == NOMADS and p.pid not in (12, 13)):
                p.alive = False
        self.assertEqual(len(g.living()), 7)  # 4 Archive + 3 others: Archive has a majority
        self.assertEqual(g.check_win(), (ARCHIVE, "majority"))

    def test_last_house_standing(self):
        g = new()
        for p in g.players:
            if p.house != ARCHIVE:
                p.alive = False
        self.assertEqual(g.check_win(), (ARCHIVE, "last house"))

    def test_dead_player_cannot_act(self):
        g = new()
        g.players[3].alive = False
        g.night(1, {"schemer": (3, 4)})
        self.assertEqual(g.by["Schemer"].activations, 0)


if __name__ == "__main__":
    unittest.main()
