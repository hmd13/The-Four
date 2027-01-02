# Les Quatre: simulation report after the 28-11-2026 meeting

Games per configuration: 10,000 (seeds 1 to 10,000; the same seeds in every configuration).
Rules: `GamePlay/game-book.txt`. Uses and strikes: the suggestions in `GamePlay/characters-powers/` (branch `suggest-power-uses`). Simulator: `GamePlay/simulation/les_quatre_sim_2811.py`.

**Important:** every player acts at random. These numbers show how the rules balance under random play. They do not measure skilled or human play, and the same numbers may not hold for real players.

## 1. Win rate by House

Target from the earlier balance work: about 25% per House (within 5 points).

| House | default | revenge_ties_none | chef_night1_safe | counsel_1_strike | counsel_off | counsel_shield |
|---|---|---|---|---|---|---|
| Archive | 42.3% | 48.0% | 42.4% | 33.1% | 24.5% | 23.9% |
| Covenant | 20.1% | 17.8% | 20.1% | 23.6% | 25.9% | 25.2% |
| Citadel | 18.0% | 16.7% | 17.9% | 20.9% | 23.8% | 24.6% |
| Nomads | 18.4% | 17.5% | 18.4% | 21.0% | 24.3% | 24.7% |
| No winner after 60 cycles | 1.2% | 0.0% | 1.2% | 1.5% | 1.5% | 1.6% |

Default: highest minus lowest House = 24.3 points.

The `default` column uses the **old** Counsel rule (obsolete): Archive wins 42.3%. The `counsel_shield` column uses the **new** rule, where Counsel shields one chosen player each night. There the highest and lowest House are 1.3 points apart.

## 2. How games end

| Measure | default | revenge_ties_none | chef_night1_safe | counsel_1_strike | counsel_off | counsel_shield |
|---|---|---|---|---|---|---|
| Cycles, mean | 8.79 | 10.58 | 8.82 | 8.98 | 9.07 | 9.10 |
| Cycles, median | 9 | 11 | 9 | 9 | 9 | 9 |
| Won by majority | 58.1% | 67.3% | 58.1% | 53.2% | 51.3% | 51.8% |
| Won by last house | 40.7% | 32.7% | 40.6% | 45.3% | 47.2% | 46.6% |
| Won by draw | 1.2% | 0.0% | 1.2% | 1.5% | 1.5% | 1.6% |

## 3. Deaths and events per game (default)

| Death cause | Per game |
|---|---|
| vote | 8.52 |
| revenge | 3.62 |
| trap | 0.89 |

| Event | Per game |
|---|---|
| revenge_attack | 4.187 |
| block:gatekeeper | 0.061 |
| block:enforcer | 0.256 |
| block:healer | 0.075 |
| block:smuggler | 0.056 |
| trap_kill | 0.234 |
| counsel_save | 1.399 |
| schemer_fire | 0.347 |
| zealot_fire | 0.328 |
| revote | 3.776 |
| tie_random | 0.978 |

## 4. Power use per game (default)

`Activations` counts each use. `Struck in games` is the share of games in which the power took effect at least once.

| Role | House | Activations per game | Struck in games |
|---|---|---|---|
| Grandmaster | Archive | 3.14 | 96.0% |
| Cryptographer | Archive | 1.63 | 92.3% |
| Counsel | Archive | 1.40 | 84.1% |
| Schemer | Archive | 1.97 | 34.7% |
| Prophet | Covenant | 2.69 | 91.0% |
| Visionary | Covenant | 1.45 | 85.2% |
| Healer | Covenant | 0.78 | 6.9% |
| Zealot | Covenant | 1.66 | 32.8% |
| Marshal | Citadel | 2.61 | 90.6% |
| Auditor | Citadel | 1.58 | 30.4% |
| Gatekeeper | Citadel | 1.21 | 5.9% |
| Enforcer | Citadel | 1.42 | 25.6% |
| Captain | Nomads | 2.72 | 91.0% |
| Shadow | Nomads | 1.48 | 39.2% |
| Smuggler | Nomads | 0.77 | 5.6% |
| Trapper | Nomads | 1.34 | 23.4% |

## 5. Configurations compared

| Name | Setting |
|---|---|
| default | OBSOLETE: old Counsel rule (saves an Archive member by swapping in the next most-voted player). Revenge for every tied smallest House. Chefs can be attacked on Night 1. |
| revenge_ties_none | Revenge does not apply when Houses tie for the fewest members. |
| chef_night1_safe | Chefs cannot be attacked on Night 1. |
| counsel_1_strike | Counsel has 3 uses and 1 strike (suggested: 2). |
| counsel_off | Counsel never acts. Used to find which power drives the Archive result. |
| counsel_shield | CURRENT: Counsel names one living player each night. That player is spared from the next vote, and the next most-voted player is executed instead. 3 uses, 2 strikes. |

## 6. Assumptions this run makes

These are the choices the simulator makes where the book is open. Each one is a [TO CONFIRM] item in `game-book.txt`.

- Players vote at random for a living player other than themselves. Real players vote on information, so vote-based powers (Schemer, Zealot, Counsel) fire at rates that real play would change.
- Powers activate at random: each night an Oeil acts with 40% chance, a Healer or Smuggler with 30%, a Gatekeeper or Enforcer with 30%, a Schemer or Zealot with 50%, a Trapper with 40%, a Chef's Summon with 50%.
- Players do not act on what they learn. Scans are counted (uses, strikes) but they do not change any vote or target. This run shows the cost and frequency of information powers, not their value.
- Summon has no game effect other than being a use that always strikes (it validates a Trapper trap).
- Revenge: from Night 3, every House with the fewest living members. The Chef's two names are random living enemies, and the Lame picks one at random. No Revenge if the Lame is dead. It repeats each night.
- Enforcer: the protection lasts until one protected player is attacked. The power then ends. No counter-attack on the attacker.
- Healer and Smuggler protection lasts one night. The Smuggler blocks the first attack on a Nomad. Strikes are the blocked attacks.
- Trapper: a trap kills only if the target's power struck that night. A protection that blocks the trap uses that protector's strike. The Trapper's strike is spent only when the trap kills.
- Protections do not block Schemer or Zealot deaths (those come from the vote).
- Schemer and Zealot marks are checked at the next vote, and the death comes at the following dawn.
- Ties at the vote: a re-vote among the tied players, then a random draw among those still tied.
- Counsel (current, `counsel_shield`): each night Counsel names one living player, chosen at random here. If that player is the top vote the next day, they are spared and the next most-voted player (from the first vote) is executed instead. Each night Counsel names someone uses a use; each save uses a strike. A real Counsel who chooses well would save more often than this random model.
- Counsel (old, `default`): when an Archive member is executed, the next most-voted player is executed instead. This needs Counsel to know which players are Archive members, which the book does not allow. Obsolete.
- The game is for 16 players. A game with no winner after 60 cycles counts as a draw.

## 7. Open items from the book

The table above shows the effect of two of these (`revenge_ties_none`, `chef_night1_safe`). The others are not yet covered: they need a decision from the team first, then a flag here.

- Healer: 2 or 3 strikes, and does 'all attack nights' mean one night or the whole game (run as one night, 2 strikes).
- Smuggler: what 'strongest attack' means (run as first attack).
- Gatekeeper and Counsel: 2 or 3 strikes (run as 2).
- Enforcer: whether the attacker still dies (run: no).
- Auditor and Shadow: uses and strikes, and whether a scan always strikes (run as suggested in the branch).
- Whether protections block Schemer and Zealot deaths (run: no).
- Whether a trapped player's validated power still takes effect before they die (run: yes).
