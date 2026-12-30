#!/usr/bin/env python3
"""Les Quatre: simulator for the rules in GamePlay/game-book.txt (after the 28-11-2026 meeting).

Scope
- 16 players: 4 Houses x 4 roles. The 20-player Citizen variant is not simulated.
- Every player acts at random (see policy()). Results show how the rules balance under
  random play. They do not measure skilled or human play.
- Each [TO CONFIRM] item in the book is a Config flag. The default is noted in Config.

Usage
  python3 les_quatre_sim_2811.py --games 10000 --out results
  python3 -m unittest test_les_quatre_sim_2811
"""
import argparse
import json
import os
import random
import statistics
from collections import Counter
from dataclasses import dataclass, field

HOUSES = ["Archive", "Covenant", "Citadel", "Nomads"]
ARCHIVE, COVENANT, CITADEL, NOMADS = range(4)
CLASSES = ["Chef", "Oeil", "Bouclier", "Lame"]
ROLE = {
    (0, "Chef"): "Grandmaster", (0, "Oeil"): "Cryptographer", (0, "Bouclier"): "Counsel", (0, "Lame"): "Schemer",
    (1, "Chef"): "Prophet", (1, "Oeil"): "Visionary", (1, "Bouclier"): "Healer", (1, "Lame"): "Zealot",
    (2, "Chef"): "Marshal", (2, "Oeil"): "Auditor", (2, "Bouclier"): "Gatekeeper", (2, "Lame"): "Enforcer",
    (3, "Chef"): "Captain", (3, "Oeil"): "Shadow", (3, "Bouclier"): "Smuggler", (3, "Lame"): "Trapper",
}
ROLE_ORDER = [ROLE[(h, c)] for h in range(4) for c in CLASSES]

# (uses, strikes) from the suggestions on branch suggest-power-uses. None = no limit.
# Chefs' Summon never fails, so it has no strike limit.
POWER = {
    "Grandmaster": (None, None), "Prophet": (None, None), "Marshal": (None, None), "Captain": (None, None),
    "Cryptographer": (2, 2), "Visionary": (2, 2),
    "Auditor": (3, 1), "Shadow": (3, 1),
    "Counsel": (3, 2),
    "Healer": (1, 2), "Smuggler": (1, 2), "Gatekeeper": (2, 2),
    "Enforcer": (None, 1), "Schemer": (None, 1), "Zealot": (None, 1),
    "Trapper": (2, 1),
}

# Chance per night that a player with a power acts (random policy).
POLICY = {"summon": 0.5, "scan": 0.4, "gatekeeper": 0.3, "enforcer": 0.3,
          "protect": 0.3, "mark": 0.5, "trap": 0.4}


@dataclass
class Config:
    # Revenge when several Houses tie for the fewest members.
    # "all" (default): every tied House attacks. "none": nobody attacks.
    revenge_ties: str = "all"
    # True: Chefs cannot be attacked on Night 1 (option b in the book). Default False (option a).
    chef_night1_safe: bool = False
    # Replaces (uses, strikes) for the named roles. Used only for sensitivity runs.
    power_overrides: dict = field(default_factory=dict)
    # Counsel save rule. "always": default. "no_archive_swap": the save only happens
    # if the replacement is not an Archive member. "margin1": the save only happens
    # if the executed member led the replacement by at most one vote.
    counsel_rule: str = "always"   # "shield": Counsel names one player each night (see execute)


CONFIGS = {
    "default": Config(),  # old Counsel rule (obsolete, kept for comparison)
    "revenge_ties_none": Config(revenge_ties="none"),
    "chef_night1_safe": Config(chef_night1_safe=True),
    "counsel_1_strike": Config(power_overrides={"Counsel": (3, 1)}),
    "counsel_off": Config(power_overrides={"Counsel": (0, 0)}),
    "counsel_shield": Config(counsel_rule="shield", power_overrides={"Counsel": (3, 2)}),
}


class Player:
    def __init__(self, pid, house, cls, overrides=None):
        self.pid = pid
        self.house = house
        self.cls = cls
        self.role = ROLE[(house, cls)]
        self.alive = True
        self.uses, self.strikes = (overrides or {}).get(self.role, POWER[self.role])
        self.activations = 0
        self.struck = 0

    def ended(self):
        return (self.uses is not None and self.uses <= 0) or (self.strikes is not None and self.strikes <= 0)


class Game:
    def __init__(self, rng, cfg=None):
        self.rng = rng
        self.cfg = cfg or Config()
        # Fixed layout: pid = house * 4 + class index (Chef 0, Oeil 1, Bouclier 2, Lame 3)
        self.players = [Player(h * 4 + i, h, c, self.cfg.power_overrides) for h in range(4)
                        for i, c in enumerate(CLASSES)]
        self.by = {p.role: p for p in self.players}
        self.protected = set()   # Enforcer's protected players; kept until the power is gone
        self.marks = {}          # Schemer / Zealot marks from tonight, checked at the vote
        self.pending = []        # (pid, cause) deaths scheduled for the next dawn
        self.stats = Counter()
        self.causes = Counter()
        self.shield = None
        self.night_no = 0
        self.cycle = 0
        self._reset_night()

    # ----- helpers -------------------------------------------------------
    def member(self, house, cls):
        return self.players[house * 4 + CLASSES.index(cls)]

    def living(self, house=None):
        return [p for p in self.players if p.alive and (house is None or p.house == house)]

    def ready(self, p):
        """Alive and able to act (uses and strikes left)."""
        return p.alive and not p.ended()

    def has_strikes(self, p):
        """Alive and able to strike. Used when a power acts on the same night it was activated."""
        return p.alive and (p.strikes is None or p.strikes > 0)

    def act(self, p):
        if p.uses is not None:
            p.uses -= 1
        p.activations += 1
        self.stats[p.role + ":act"] += 1

    def strike(self, p):
        if p.strikes is not None:
            p.strikes -= 1
        p.struck += 1
        self.struck_tonight.add(p.pid)
        self.stats[p.role + ":strike"] += 1

    def kill(self, p, cause):
        if p.alive:
            p.alive = False
            self.causes[cause] += 1

    def _reset_night(self):
        self.gate_pid = None
        self.gate_ban = None          # House banned from attacking Citadel tonight
        self.healer_on = False
        self.smuggler_on = False
        self.smuggler_used = False    # Smuggler blocks only the first attack on Nomads
        self.struck_tonight = set()
        self.victims = list(self.pending)  # yesterday's scheduled deaths, applied at this dawn
        self.pending = []

    # ----- rules ---------------------------------------------------------
    def revenge_houses(self, n):
        """Houses that get Revenge tonight: from Night 3, the House(s) with the fewest living members."""
        if n < 3:
            return []
        present = {h: len(self.living(h)) for h in range(4) if self.living(h)}
        if len(present) <= 1:
            return []
        m = min(present.values())
        houses = [h for h, c in present.items() if c == m]
        if len(houses) > 1 and self.cfg.revenge_ties == "none":
            return []
        return houses

    def hit(self, attacker_house, target, cause):
        """One attack (cause 'revenge') or trap kill (cause 'trap'), checked in the book's order.
        Victims die at dawn. Returns 'kill', 'blocked' or 'inactive'."""
        t = self.players[target]
        if not t.alive:
            return "inactive"
        if self.cfg.chef_night1_safe and self.night_no == 1 and t.cls == "Chef":
            return "inactive"
        gk = self.by["Gatekeeper"]
        if cause == "revenge" and self.gate_ban is not None and attacker_house == self.gate_ban \
                and t.house == CITADEL and self.has_strikes(gk):
            self.stats["block:gatekeeper"] += 1
            self.strike(gk)
            return "blocked"
        enf = self.by["Enforcer"]
        if target in self.protected and self.has_strikes(enf):
            self.protected = set()    # first protected player blocked: the power is gone
            self.stats["block:enforcer"] += 1
            self.strike(enf)
            return "blocked"
        if t.house == COVENANT and self.healer_on and self.has_strikes(self.by["Healer"]):
            self.stats["block:healer"] += 1
            self.strike(self.by["Healer"])
            return "blocked"
        if t.house == NOMADS and self.smuggler_on and not self.smuggler_used \
                and self.has_strikes(self.by["Smuggler"]):
            self.smuggler_used = True
            self.stats["block:smuggler"] += 1
            self.strike(self.by["Smuggler"])
            return "blocked"
        self.victims.append((target, cause))
        return "kill"

    def night(self, n, c):
        """Resolve one night in the book's order (section 10). c holds the chosen actions."""
        self.night_no = n
        self._reset_night()

        # 1. Trapper places a trap. A trap on a Nomad is not active.
        trap = None
        if c.get("trap"):
            tp, tg = c["trap"]
            tr = self.players[tp]
            if self.ready(tr) and self.players[tg].alive and self.players[tg].house != tr.house:
                self.act(tr)
                trap = (tp, tg)

        # 2. Gatekeeper bans one enemy House's attacker from attacking Citadel tonight.
        if c.get("gatekeeper"):
            gp, banned = c["gatekeeper"]
            gk = self.players[gp]
            if self.ready(gk) and banned != CITADEL and self.living(banned):
                self.act(gk)
                self.gate_pid, self.gate_ban = gp, banned

        # 3. Summons (Chefs). Never blocked.
        for sp in c.get("summon", []):
            p = self.players[sp]
            if p.cls == "Chef" and self.ready(p):
                self.act(p)
                self.strike(p)

        # 4. Protections: Enforcer (1-2 players), Healer (whole Covenant), Smuggler (whole Nomads).
        if c.get("enforcer"):
            ep, prot = c["enforcer"]
            e = self.players[ep]
            if self.ready(e):
                self.act(e)
                self.protected = {x for x in prot if self.players[x].alive}
        if c.get("healer") is not None:
            h = self.players[c["healer"]]
            if self.ready(h):
                self.act(h)
                self.healer_on = True
        if c.get("smuggler") is not None:
            s = self.players[c["smuggler"]]
            if self.ready(s):
                self.act(s)
                self.smuggler_on = True

        # Counsel shield (test rule): Counsel names one player, who is spared from the next vote.
        if self.cfg.counsel_rule == "shield" and c.get("shield") is not None:
            cn = self.by["Counsel"]
            if self.ready(cn) and self.players[c["shield"]].alive:
                self.act(cn)
                self.shield = c["shield"]

        # 5. Revenge: the House's Lame attacks the Chef's chosen target (if the Lame is alive).
        for h in self.revenge_houses(n):
            if not self.member(h, "Lame").alive:
                continue
            tgt = c.get("revenge", {}).get(h)
            if tgt is None:
                continue
            self.stats["revenge_attack"] += 1
            self.hit(h, tgt, "revenge")

        # 6. Marks (Schemer, Zealot) for tomorrow's vote. A mark on the House's own member is not activated.
        self.marks = {}
        for role, key, own in (("Schemer", "schemer", ARCHIVE), ("Zealot", "zealot", COVENANT)):
            if c.get(key):
                mp, mt = c[key]
                m = self.players[mp]
                if self.ready(m) and self.players[mt].alive and self.players[mt].house != own:
                    self.act(m)
                    self.marks[role] = (mp, mt)

        # 7. Scans: Cryptographer and Visionary always strike; Auditor on a same-House pair;
        #    Shadow when the target is a Chef.
        for sp, target in c.get("scan", {}).items():
            p = self.players[sp]
            if not self.ready(p):
                continue
            if p.role == "Auditor":
                a, b = target
                if not (self.players[a].alive and self.players[b].alive):
                    continue
                self.act(p)
                if self.players[a].house == self.players[b].house:
                    self.strike(p)
            elif p.role == "Shadow":
                if not self.players[target].alive:
                    continue
                self.act(p)
                if self.players[target].cls == "Chef":
                    self.strike(p)
            else:
                if not self.players[target].alive:
                    continue
                self.act(p)
                self.strike(p)

        # 8. Trap kill: the target dies only if their power struck tonight.
        #    Same protection checks as step 5 (Enforcer, Healer, Smuggler). No Gatekeeper check.
        if trap:
            tp, tg = trap
            tr = self.players[tp]
            if self.players[tg].alive and tg in self.struck_tonight and self.has_strikes(tr):
                if self.hit(tr.house, tg, "trap") == "kill":
                    self.strike(tr)
                    self.stats["trap_kill"] += 1

        # 9. Dawn: deaths are announced.
        self._dawn()

    def _dawn(self):
        for pid, cause in self.victims:
            self.kill(self.players[pid], cause)
        self.victims = []

    def _decide(self, tally):
        """Most votes is executed. A tie goes to a re-vote, then a random draw among the still tied."""
        top = max(tally.values())
        tied = [p for p, k in tally.items() if k == top]
        if len(tied) == 1:
            return tied[0]
        self.stats["revote"] += 1
        alive = [p.pid for p in self.living()]
        re = Counter()
        for v in alive:
            re[self.rng.choice([x for x in tied if x != v])] += 1
        top2 = max(re.values())
        tied2 = [p for p, k in re.items() if k == top2]
        if len(tied2) == 1:
            return tied2[0]
        self.stats["tie_random"] += 1
        return self.rng.choice(tied2)

    def execute(self, votes):
        """Run one day's vote: tally, Counsel, execution, then the Schemer and Zealot checks.
        votes maps each voter to the player they voted against."""
        tally = Counter(votes.values())
        chosen = self._decide(tally)
        saved = False

        if self.cfg.counsel_rule == "shield":
            shield, self.shield = self.shield, None
            cn = self.by["Counsel"]
            ranked = [p for p in tally if p != chosen]
            if shield is not None and chosen == shield and self.has_strikes(cn) and ranked:
                top = max(tally[p] for p in ranked)
                save = self.rng.choice([p for p in ranked if tally[p] == top])
                self.strike(cn)
                self.stats["counsel_save"] += 1
                chosen = save
                saved = True

        # Counsel: if an Archive member would be executed, the next most-voted player is executed instead.
        if self.cfg.counsel_rule != "shield" and self.players[chosen].house == ARCHIVE:
            counsel = self.by["Counsel"]
            ranked = [p for p in tally if p != chosen]
            if self.ready(counsel) and ranked:
                top = max(tally[p] for p in ranked)
                save = self.rng.choice([p for p in ranked if tally[p] == top])
                if self._counsel_allows(chosen, save, tally):
                    self.act(counsel)
                    self.strike(counsel)
                    self.stats["counsel_save"] += 1
                    chosen = save
                    saved = True


        self.kill(self.players[chosen], "vote")

        # Schemer / Zealot checks, after the execution.
        if "Schemer" in self.marks:
            mp, mt = self.marks["Schemer"]
            m = self.players[mp]
            if m.alive and self.players[mt].alive and self.has_strikes(m):
                if any(self.players[v].house == ARCHIVE for v, t in votes.items() if t == mt):
                    self.strike(m)
                    self.pending.append((mt, "trap"))
                    self.stats["schemer_fire"] += 1
        if "Zealot" in self.marks:
            mp, mt = self.marks["Zealot"]
            m = self.players[mp]
            if m.alive and self.players[mt].alive and self.has_strikes(m):
                if mt in votes and self.players[votes[mt]].house == COVENANT:
                    self.strike(m)
                    self.pending.append((mt, "trap"))
                    self.stats["zealot_fire"] += 1
        self.marks = {}

    def _counsel_allows(self, chosen, save, tally):
        rule = self.cfg.counsel_rule
        if rule == "no_archive_swap":
            return self.players[save].house != ARCHIVE
        if rule == "margin1":
            return tally[chosen] - tally[save] <= 1
        return True

    def day(self):
        alive = [p.pid for p in self.living()]
        votes = {v: self.rng.choice([x for x in alive if x != v]) for v in alive}
        self.execute(votes)

    def check_win(self):
        houses = [h for h in range(4) if self.living(h)]
        if not houses:
            return None, "draw"   # everyone died at the same dawn
        if len(houses) == 1:
            return houses[0], "last house"
        n = len(self.living())
        for h in houses:
            if 2 * len(self.living(h)) > n:
                return h, "majority"
        return None

    def _finish(self, winner, win_type):
        return {
            "winner": winner,
            "win_type": win_type or "draw",
            "cycles": self.cycle,
            "causes": dict(self.causes),
            "stats": dict(self.stats),
            "roles": {p.role: {"act": p.activations, "struck": p.struck} for p in self.players},
        }

    def play(self, max_cycles=60):
        for n in range(1, max_cycles + 1):
            self.cycle = n
            self.night(n, policy(self, n))
            done = self.check_win()
            if done:
                return self._finish(*done)
            self.day()
            done = self.check_win()
            if done:
                return self._finish(*done)
        return self._finish(None, "draw")


def policy(g, n):
    """Random choices for one night. Revenge targets are chosen only for Houses that Revenge applies to."""
    rng = g.rng
    alive = [p.pid for p in g.living()]
    c = {}

    def chance(key):
        return rng.random() < POLICY[key]

    c["summon"] = [p.pid for p in g.players if p.cls == "Chef" and g.ready(p) and chance("summon")]

    scans = {}
    for p in g.players:
        if p.cls == "Oeil" and g.ready(p) and chance("scan") and len(alive) >= 2:
            if p.role == "Auditor":
                scans[p.pid] = tuple(rng.sample(alive, 2))
            else:
                scans[p.pid] = rng.choice([x for x in alive if x != p.pid])
    c["scan"] = scans

    gk = g.by["Gatekeeper"]
    if g.ready(gk) and chance("gatekeeper"):
        houses = [h for h in (ARCHIVE, COVENANT, NOMADS) if g.member(h, "Lame").alive]
        if houses:
            c["gatekeeper"] = (gk.pid, rng.choice(houses))

    en = g.by["Enforcer"]
    if g.ready(en) and chance("enforcer") and alive:
        c["enforcer"] = (en.pid, rng.sample(alive, min(rng.choice([1, 2]), len(alive))))
    for key, role in (("healer", "Healer"), ("smuggler", "Smuggler")):
        p = g.by[role]
        if g.ready(p) and chance("protect"):
            c[key] = p.pid

    rev = {}
    for h in g.revenge_houses(n):
        enemies = [x for x in alive if g.players[x].house != h]
        if enemies:
            names = rng.sample(enemies, min(2, len(enemies)))
            rev[h] = rng.choice(names)
    c["revenge"] = rev

    if g.cfg.counsel_rule == "shield":
        cn = g.by["Counsel"]
        if g.ready(cn) and alive:
            c["shield"] = rng.choice(alive)

    for key, role in (("schemer", "Schemer"), ("zealot", "Zealot")):
        p = g.by[role]
        others = [x for x in alive if x != p.pid]
        if g.ready(p) and others and chance("mark"):
            c[key] = (p.pid, rng.choice(others))

    tr = g.by["Trapper"]
    targets = [x for x in alive if g.players[x].house != NOMADS]
    if g.ready(tr) and targets and chance("trap"):
        c["trap"] = (tr.pid, rng.choice(targets))
    return c


def simulate(n_games, cfg, first_seed=1):
    return [Game(random.Random(s), cfg).play() for s in range(first_seed, first_seed + n_games)]


def summarize(recs):
    n = len(recs)
    wins = Counter(r["winner"] for r in recs)
    causes, stats = Counter(), Counter()
    for r in recs:
        causes.update(r["causes"])
        stats.update(r["stats"])
    cycles = [r["cycles"] for r in recs]
    roles = {}
    for role in ROLE_ORDER:
        roles[role] = {
            "act_per_game": sum(r["roles"][role]["act"] for r in recs) / n,
            "struck_pct_games": 100 * sum(1 for r in recs if r["roles"][role]["struck"] > 0) / n,
        }
    return {
        "games": n,
        "win_pct": {HOUSES[h]: 100 * wins[h] / n for h in range(4)},
        "draw_pct": 100 * wins[None] / n,
        "win_type_pct": {k: 100 * v / n for k, v in Counter(r["win_type"] for r in recs).items()},
        "cycles_mean": statistics.mean(cycles),
        "cycles_median": statistics.median(cycles),
        "deaths_per_game": {k: v / n for k, v in causes.items()},
        "events_per_game": {k: v / n for k, v in stats.items()},
        "roles": roles,
    }


def pct(x):
    return f"{x:.1f}%"


def build_report(summ, games):
    d = summ["default"]
    names = list(summ)
    L = []
    add = L.append
    add("# Les Quatre: simulation report after the 28-11-2026 meeting")
    add("")
    add(f"Games per configuration: {games:,} (seeds 1 to {games:,}; the same seeds in every configuration).")
    add("Rules: `GamePlay/game-book.txt`. Uses and strikes: the suggestions in `GamePlay/characters-powers/` "
        "(branch `suggest-power-uses`). Simulator: `GamePlay/simulation/les_quatre_sim_2811.py`.")
    add("")
    add("**Important:** every player acts at random. These numbers show how the rules balance under random play. "
        "They do not measure skilled or human play, and the same numbers may not hold for real players.")
    add("")
    add("## 1. Win rate by House")
    add("")
    add("Target from the earlier balance work: about 25% per House (within 5 points).")
    add("")
    add("| House | " + " | ".join(names) + " |")
    add("|---|" + "---|" * len(names))
    for h in HOUSES:
        add(f"| {h} | " + " | ".join(pct(summ[k]["win_pct"][h]) for k in names) + " |")
    add("| No winner after 60 cycles | " + " | ".join(pct(summ[k]["draw_pct"]) for k in names) + " |")
    gap = max(d["win_pct"].values()) - min(d["win_pct"].values())
    add("")
    add(f"Default: highest minus lowest House = {gap:.1f} points.")
    add("")
    add(f"The `default` column uses the **old** Counsel rule (obsolete): Archive wins {d['win_pct']['Archive']:.1f}%. "
        f"The `counsel_shield` column uses the **new** rule, where Counsel shields one chosen player each night. "
        f"There the highest and lowest House are {max(summ['counsel_shield']['win_pct'].values()) - min(summ['counsel_shield']['win_pct'].values()):.1f} points apart.")
    add("")
    add("## 2. How games end")
    add("")
    add("| Measure | " + " | ".join(names) + " |")
    add("|---|" + "---|" * len(names))
    add("| Cycles, mean | " + " | ".join(f"{summ[k]['cycles_mean']:.2f}" for k in names) + " |")
    add("| Cycles, median | " + " | ".join(f"{summ[k]['cycles_median']:.0f}" for k in names) + " |")
    for t in ("majority", "last house", "draw"):
        add(f"| Won by {t} | " + " | ".join(pct(summ[k]["win_type_pct"].get(t, 0.0)) for k in names) + " |")
    add("")
    add("## 3. Deaths and events per game (default)")
    add("")
    add("| Death cause | Per game |")
    add("|---|---|")
    for cause in ("vote", "revenge", "trap"):
        add(f"| {cause} | {d['deaths_per_game'].get(cause, 0):.2f} |")
    add("")
    add("| Event | Per game |")
    add("|---|---|")
    for k in ("revenge_attack", "block:gatekeeper", "block:enforcer", "block:healer", "block:smuggler",
              "trap_kill", "counsel_save", "schemer_fire", "zealot_fire", "revote", "tie_random"):
        add(f"| {k} | {d['events_per_game'].get(k, 0):.3f} |")
    add("")
    add("## 4. Power use per game (default)")
    add("")
    add("`Activations` counts each use. `Struck in games` is the share of games in which the power "
        "took effect at least once.")
    add("")
    add("| Role | House | Activations per game | Struck in games |")
    add("|---|---|---|---|")
    for h in range(4):
        for c in CLASSES:
            role = ROLE[(h, c)]
            r = d["roles"][role]
            add(f"| {role} | {HOUSES[h]} | {r['act_per_game']:.2f} | {pct(r['struck_pct_games'])} |")
    add("")
    add("## 5. Configurations compared")
    add("")
    add("| Name | Setting |")
    add("|---|---|")
    add("| default | OBSOLETE: old Counsel rule (saves an Archive member by swapping in the next most-voted player). Revenge for every tied smallest House. Chefs can be attacked on Night 1. |")
    add("| revenge_ties_none | Revenge does not apply when Houses tie for the fewest members. |")
    add("| chef_night1_safe | Chefs cannot be attacked on Night 1. |")
    add("| counsel_1_strike | Counsel has 3 uses and 1 strike (suggested: 2). |")
    add("| counsel_off | Counsel never acts. Used to find which power drives the Archive result. |")
    add("| counsel_shield | CURRENT: Counsel names one living player each night. That player is spared from the next vote, and the next most-voted player is executed instead. 3 uses, 2 strikes. |")
    add("")
    add("## 6. Assumptions this run makes")
    add("")
    add("These are the choices the simulator makes where the book is open. Each one is a [TO CONFIRM] item "
        "in `game-book.txt`.")
    add("")
    add("- Players vote at random for a living player other than themselves. Real players vote on information, "
        "so vote-based powers (Schemer, Zealot, Counsel) fire at rates that real play would change.")
    add("- Powers activate at random: each night an Oeil acts with 40% chance, a Healer or Smuggler with 30%, "
        "a Gatekeeper or Enforcer with 30%, a Schemer or Zealot with 50%, a Trapper with 40%, a Chef's Summon with 50%.")
    add("- Players do not act on what they learn. Scans are counted (uses, strikes) but they do not change "
        "any vote or target. This run shows the cost and frequency of information powers, not their value.")
    add("- Summon has no game effect other than being a use that always strikes (it validates a Trapper trap).")
    add("- Revenge: from Night 3, every House with the fewest living members. The Chef's two names are random "
        "living enemies, and the Lame picks one at random. No Revenge if the Lame is dead. It repeats each night.")
    add("- Enforcer: the protection lasts until one protected player is attacked. The power then ends. "
        "No counter-attack on the attacker.")
    add("- Healer and Smuggler protection lasts one night. The Smuggler blocks the first attack on a Nomad. "
        "Strikes are the blocked attacks.")
    add("- Trapper: a trap kills only if the target's power struck that night. A protection that blocks the trap "
        "uses that protector's strike. The Trapper's strike is spent only when the trap kills.")
    add("- Protections do not block Schemer or Zealot deaths (those come from the vote).")
    add("- Schemer and Zealot marks are checked at the next vote, and the death comes at the following dawn.")
    add("- Ties at the vote: a re-vote among the tied players, then a random draw among those still tied.")
    add("- Counsel (current, `counsel_shield`): each night Counsel names one living player, chosen at random here. "
        "If that player is the top vote the next day, they are spared and the next most-voted player (from the first vote) "
        "is executed instead. Each night Counsel names someone uses a use; each save uses a strike. A real Counsel who "
        "chooses well would save more often than this random model.")
    add("- Counsel (old, `default`): when an Archive member is executed, the next most-voted player is executed instead. "
        "This needs Counsel to know which players are Archive members, which the book does not allow. Obsolete.")
    add("- The game is for 16 players. A game with no winner after 60 cycles counts as a draw.")
    add("")
    add("## 7. Open items from the book")
    add("")
    add("The table above shows the effect of two of these (`revenge_ties_none`, `chef_night1_safe`). The others "
        "are not yet covered: they need a decision from the team first, then a flag here.")
    add("")
    add("- Healer: 2 or 3 strikes, and does 'all attack nights' mean one night or the whole game (run as one night, 2 strikes).")
    add("- Smuggler: what 'strongest attack' means (run as first attack).")
    add("- Gatekeeper and Counsel: 2 or 3 strikes (run as 2).")
    add("- Enforcer: whether the attacker still dies (run: no).")
    add("- Auditor and Shadow: uses and strikes, and whether a scan always strikes (run as suggested in the branch).")
    add("- Whether protections block Schemer and Zealot deaths (run: no).")
    add("- Whether a trapped player's validated power still takes effect before they die (run: yes).")
    add("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--games", type=int, default=10000)
    ap.add_argument("--out", default="results")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    summ = {}
    for name, cfg in CONFIGS.items():
        summ[name] = summarize(simulate(args.games, cfg))
        d = summ[name]["win_pct"]
        print(f"{name:18s} " + "  ".join(f"{h}={d[h]:.1f}%" for h in HOUSES))
    with open(os.path.join(args.out, "results_2811.json"), "w", encoding="utf-8") as f:
        json.dump({"games": args.games, "configs": summ}, f, indent=2)
    with open(os.path.join(args.out, "report_2811.md"), "w", encoding="utf-8") as f:
        f.write(build_report(summ, args.games))
    print("wrote", args.out)


if __name__ == "__main__":
    main()
