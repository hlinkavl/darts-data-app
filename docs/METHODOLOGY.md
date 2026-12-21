# Methodology

One model gives three answers:

1. **How strong is a player?** The Performance Index (PI), 0–10.
2. **Who wins a match?** The head-to-head chance from two PIs (during a tournament also the form at that event),
   adjusted to the match length.
3. **Who wins a tournament?** 10,000 simulations of the draw.

All numbers are recomputed on every refit and stored in Databricks; the app's Methodology page shows them live.
This page describes model `v2026-12-01`.

**Contents:** [1. Performance Index](#1-performance-index) · [2. Head to head](#2-head-to-head) ·
[3. Tournaments](#3-tournament-predictions) · [Limitations](#limitations)

---

## 1. Performance Index

> **PI = 10 × the chance to beat an average top-32 player in a typical match on a major** (first to 6 legs).

5.0 is an average top-32 player, 7.0 wins 70 % of matches against one, 3.0 wins 30 %. The "average top-32 player" is
the average profile of the 32 strongest players on that day.

### Two parts: the player, and the player at this tournament

| Part | Input | Weight in the model | In 3-dart-average points |
|---|---|---|---|
| **The player (the PI)** | **Order of Merit**: the official PDC ranking, two years of prize money, the long-term record | 20 % | halving the rank number (#20 → #10) = 0.9 points |
| | **3-dart average**: the last 20 major matches, the current level | 46 % | 1 point = 1 point |
| | **Major Run Points**: how far the player got at the majors of the last 12 months (quarter-final 1, semi-final 2, final 3, title 4) | 10 % | 1 point = 0.27 points |
| **The player at this tournament** | **Form at this event**: the average in this tournament's matches so far against the player's usual level | 24 % | 1 point above the usual level = 0.86 points |

The PI is the first part. Major Run Points count only in matches on a major (that is where they predict); since all
the app's predictions are about majors, the PI is the strength on a major.

The second part exists only while a tournament is running. A player who has thrown 3 points above their usual
level in the first rounds gets better chances in the next ones; one below par gets worse ones. It never changes the
PI. In a player's first match of a tournament it is 0, and it counts more with every match played
(1 match: a third, 2 matches: half, 4 matches: two thirds).

**Example: Luke Littler at the World Championship** (the numbers of 1 Dec 2026)

| | 3-dart average (the usual level) | Form at this event | Chances as if the PI were |
|---|---|---|---|
| **Round 1** | 104.1 (the last 20 major matches) | 0 (no match played yet) | 8.18 (the PI) |
| **Round 2**, after winning round 1 with a 110.1 average | about 104.4 (round 1 is now one of the 20) | (110.1 − 104.4) × 1/3 = **+1.9** | about 8.45 |
| **Round 2**, after winning round 1 with a 98.1 average | about 103.8 | (98.1 − 103.8) × 1/3 = **−1.9** | about 7.88 |
| **Round 3**, after 110.1 and 108.1 | about 104.6 | (109.1 − 104.6) × 2/4 = **+2.25** | about 8.5 |

- **The usual level** is the 3-dart average of the player's last 20 major matches (all darts thrown in them together). It is
  part of the PI and is updated every night, so a played round becomes one of the 20 matches.
- **The form at this event** is the average of all the player's matches at this tournament so far (all darts thrown in them
  together, earlier rounds of the same day included) minus that level. It is shrunk because one match says little:
  × 1/3 after one match, × 2/4 after two, × 3/5 after three (n / (n + 2)).
- **Why a third (tested on 1 Dec 2026):** a model that learns its own weight for 1, 2 and 3+ earlier matches gives
  one match about half the weight of three or more (0.47) and two matches 0.61, close to what n / (n + 2) does.
  In the match-by-match test on majors, counting one match fully (no shrinking) predicts clearly worse (log loss
  0.6335 vs 0.6324, better in 98 % of resamples); shrinking by 3 or 5 instead of 2 makes no measurable difference.
- **+1.9 points of form** are worth about 1.6 points of 3-dart average (0.86 each), so for the next round Littler plays
  like a player with a PI of 8.45 instead of 8.18. The PI itself stays 8.18 plus the small change of the usual level.

The World Grand Prix is left out of the averages (it is double-in, which lowers everyone's average). A player needs
5 major matches to get a PI, so about 110 of the 150 tracked players have one.

**Effective Average** puts the whole strength into one familiar number: the average top-32 player's 3-dart average
plus each input's advantage converted into average points. The PI breakdown in a player's profile shows these steps as a waterfall.

### What the model learns from

| | What it is | Data |
|---|---|---|
| **The weights** | How much each input matters | **All matches** between two tracked players since March 2021, at any PDC event: about **16,000 matches**, 15 % of them on majors |
| **A player's numbers** | The inputs the weights are applied to | **Major matches** (3-dart averages, results) and the official **Order of Merit** |

Since November 2026 new results come only from the majors, so every input is computed from data that keeps coming:
results and 3-dart averages of major matches (Wikipedia) and the Order of Merit. The ranking itself counts prize
money from all PDC events, so floor results still count through it.

Sources: Darts Orakel (all matches, 2021 – 28 Oct 2026), Mastercaller (until 9 Nov 2026), then Wikipedia (majors).
"Tracked" means the 150 best players in the Order of Merit.

### How the model was built (1 December 2026)

The model was rebuilt from the bottom up: start with the official ranking and add an input only if it clearly
improves the predictions on majors. "Clearly" means in the walk-forward test (every match predicted by a model fitted
on earlier matches only, refitted every quarter since July 2023, 1,729 major matches), and in both halves of it
(July 2023 – June 2025 and July 2025 – November 2026).

| Step | Input added | Log loss on majors (lower is better) |
|---|---|---|
| 0 | Order of Merit rank only | 0.652 |
| 1 | + 3-dart average (last 20 major matches) | 0.641 |
| 2 | + form at this event | 0.637 |
| 3 | + Major Run Points | 0.633 |

Tested and left out, because they added nothing on top of these (or only in one half of the test):

| Candidate | Why it is out |
|---|---|
| Order of Merit momentum (rank change in 12 months), recent form (last 3 major matches) | in the previous model; no gain next to the form at this event |
| Prize money (log), or prize money instead of the rank | the same information as the rank (correlation 0.85) |
| 3-dart average weighted by time (half-life 6 or 12 months) | the same as the last 20 matches (correlation 0.95) |
| Average at the same major in earlier years | promising, but not yet clear on majors; worth a second look with more data |
| Titles at the same major | too few in the data since 2021 |
| Elo on majors only | measures almost the same as Major Run Points, a little weaker |
| Prize-money momentum | helped only in the first half of the test |
| Checkout % (long-term, on majors, at this event) | no clear gain; Wikipedia does not publish it, so it could not stay up to date |
| PI change over 3 months (also its parts: average, rank, Major Run Points) | weight about zero and slightly worse predictions (tested 4 Dec 2026): once the current level is known, how fast a player got there adds nothing |
| Order of Merit rank on another scale (plain rank, square root, plain rank capped at #64) instead of the log scale | predictions on majors within noise of the log scale, slightly worse on all matches (tested 4 Dec 2026); the log scale stays |

Every input still passes the three automatic rules of the method (no duplicate above correlation 0.8; significant,
positive and better on the 2025 validation period; significant in at least 80 % of 500 resampled datasets), with one
documented exception:

**Major Run Points, an approved exception (1 Dec 2026).** Significant (p < 0.001) but stable in 79.6 % of the
resampled datasets, just under 80 %. They act only in major matches, about 15 % of the training data, which makes
them harder to confirm there. On the majors themselves the walk-forward test is clear: +0.0045 in log loss over the
model without them (p < 0.001), in both halves, and they put the model ahead of the Order of Merit on the 2026
majors again. They were added by a documented decision.

<details>
<summary>Earlier models</summary>

**22 Nov – 1 Dec 2026:** Order of Merit rank (30 %), its momentum (8 %), the 3-dart average on majors (48 %) and the
recent form over the last 3 major matches (14 %, an approved exception). In the 2026 majors it was only level with
the Order of Merit, which started this rebuild.

**Until 14 Nov 2026:** 19 inputs computed from all events were tested; kept were the 3-dart average over the last 30
matches, Elo, form and the Order of Merit rank. Its inputs would have gone stale once only major results came in.
</details>

### Does it work?

The key test: does the PI predict winners better than the official PDC Order of Merit? Both are refitted every
quarter since July 2023 on earlier matches only and predict the next quarter.

| Test | Matches | PI | Order of Merit | Result |
|---|---|---|---|---|
| **Majors** | 1,729 | log loss 0.632 | 0.652 | **PI significantly better** (p < 0.001) |
| All matches | 12,861 | 0.653 | 0.668 | PI significantly better (p < 0.001) |
| 2026 majors only (weights from before 2026) | 475 | 0.629 | 0.637 | same direction, too few matches to be sure |

Log loss: lower is better. The probabilities are also honest: on 2026 matches never used for fitting, matches
predicted at 60 % are won about 60 % of the time, and so on.

### Model updates

The model is refitted every 28 days. A new fit replaces the active one only if it selects the same inputs, does not
predict worse, and no input's weight moves by more than 15 points. Otherwise the old model stays, so the PI does
not jump because of noise.

---

## 2. Head to head

Each PI is a strength, s = ln(PI / (10 − PI)), and the chance that A beats B in a typical match is
1 / (1 + e^−(s_A − s_B)). Two players with the same PI have 50 %. During a tournament each strength also gets the
player's form at that event (weight × points above or below the usual level).

Longer matches favour the stronger player, because luck evens out. The app converts the chance through the chance
to win a single leg. A player with PI 7.0 against one with 5.0:

| Format | First to 6 legs | First to 11 legs | First to 18 legs | First to 4 sets | First to 7 sets |
|---|---|---|---|---|---|
| Chance to win | 70 % | 76 % | 82 % | 79 % | 86 % |

---

## 3. Tournament predictions

**The draw** comes from the event's Wikipedia page, with each round's format. Every player gets a strength: tracked
players from their PI, others estimated from their Elo, and players without any data a low default.

**Players without a PI** (outside the top 150, or fewer than 5 major matches: most qualifiers) get a strength
estimated from their **Elo rating**: a rating from results only (everyone starts at 1,500; a win takes points from
the loser, more for beating a stronger player). For tracked players both numbers are known, so a straight-line fit
from Elo to strength carries over to the others. The app shows it on the PI scale as *est. PI*. A player without any
match at a PDC event in our data gets the strength of the bottom 5 % of tracked players. At the World Championship
2027 about a third of the field had an estimate instead of a PI. An estimate rests on fewer matches, so it is less
certain than a PI.

**Only PDC events count** for this Elo: the tour, the qualifiers and Q-School, the majors, the Challenge and
Development Tours. Other circuits (the Women's Series and other women's events, WDF events, MODUS, the Seniors,
regional tours) are left out since 21 Dec 2026. Their players mostly play each other, so a rating earned there is on
another scale: Lisa Ashton, with 470 wins in the Women's Series, was rated like a top-50 player and made the favourite
against Dave Chisnall (61 %) at the World Championship 2027. Rated on PDC events only, her estimate equals her last
PI. In the test (2025 – Oct 2026, untracked against tracked players) this predicts better on the majors (log loss
0.574 vs 0.589) and clearly better for players who play mostly elsewhere (0.523 vs 0.534, better in 98 % of
resamples); for tour regulars on floor events the other circuits helped slightly, but the estimate is only used on
the majors. Since November 2026 new results come only from the majors, so a qualifier's Elo rests on PDC matches up
to the end of October 2026 plus any majors since.

The fix changed the favourite in few matches, and the result is mixed. At the World Championship 2027 it changed
the favourite in 5 played matches and was right in 3 (all three against women: Ashton, Sherrock, Hayter); the
favourite there won 70.8 % instead of 69.4 % (log loss 0.551 instead of 0.562). In the backtests below it changed the
favourite in 6 matches, all at the World Championship 2026 and mostly against regional qualifiers (Motomu Sakai, Adam
Sevada, Jonny Tata), and was right in 2: these players were stronger than their PDC results alone showed. The
backtests' favourite rate went from 69.8 % to 69.4 %. Both changes are within noise; the World Championship 2027 played
matches were recomputed with the fix (strength at the start plus the form at the event, round by round).

**The simulation** plays the whole draw 10,000 times with each match's chance in its round's format. How often a
player reaches each round gives the chances shown in the app. During an event, played matches are fixed and only
the rest is simulated again, with every player's form at this event added to their strength. The app updates once a
night, and a played match keeps the chance it had before it was played. When a match was set up and played on the same
day (several rounds a day, as at the Players Championship Finals), its chance is worked out afterwards the same way:
the strength from that morning plus the form from all the player's earlier matches at the event, earlier rounds of
that day included, never the match itself.

**Covered:** knockout draws (World Championship from 2026, World Matchplay, World Grand Prix, European
Championship, World Series Finals, Grand Slam knockout stage, Players Championship Finals). **Not covered:** group
stages, the Premier League (a league), the UK Open draw and the 96-player World Championships up to 2025.

### Backtests

Every finished major is predicted again as if before its first dart: strengths and weights from earlier matches
only. Thirteen majors of 2025–2026, 529 matches:

- the pre-match favourite won **69.4 %** of matches; the higher-ranked player in the Order of Merit won 66.7 %;
- the two picked different favourites in only 46 matches; there the model was right 30 times, the Order of
  Merit 16 times (the whole gap of 2.6 percentage points comes from these);
- adjusting to each round's format makes the chances more accurate (log loss 0.602 → 0.598);
- the title favourite won **6 of the 13** events.

**Replayed round by round** (computed on 1 Dec 2026, before the Elo fix below). The same 529 matches, each predicted as the live mode would have done it: the strength
before the event plus the form at the event from the earlier rounds, with the form's weight fitted on earlier matches
only. The favourite then won **70.5 %** (72.0 % from the second round on, 66.5 % for the Order of Merit) and the log
loss fell from 0.596 to 0.591. The form changed the favourite in 28 matches and was right in 16 of them. The gain
points the same way as the match-by-match test above, but on 13 events it is not yet certain, and it varies by event
(World Matchplay 2025: 68 % → 77 %; Grand Slam 2026: 67 % → 60 %). The app keeps the pre-event predictions for
finished majors, because the Order of Merit cannot update during an event either.

<details>
<summary>Every event</summary>

| Event | Matches | Favourite won | Champion | Champion's chance before the event (rank) |
|---|---|---|---|---|
| Players Championship Finals 2026 | 63 | 59 % | Martin Schindler | 0.9 % (16) |
| Grand Slam 2026 (knockout stage) | 15 | 67 % | Gerwyn Price | 10.3 % (3) |
| European Championship 2026 | 31 | 58 % | Ross Smith | 2.2 % (7) |
| World Series Finals 2026 | 31 | 74 % | Ross Smith | 0.7 % (13) |
| World Grand Prix 2026 | 31 | 77 % | Luke Humphries | 14.7 % (2) |
| World Matchplay 2026 | 30 | 83 % | Luke Littler | 53.2 % (1) |
| World Championship 2026 | 126 | 73 % | Luke Littler | 67.2 % (1) |
| Players Championship Finals 2025 | 63 | 70 % | Luke Littler | 39.6 % (1) |
| Grand Slam 2025 (knockout stage) | 15 | 73 % | Luke Littler | 53.4 % (1) |
| European Championship 2025 | 31 | 61 % | Gian van Veen | 3.0 % (7) |
| World Series Finals 2025 | 31 | 71 % | Michael van Gerwen | 2.1 % (10) |
| World Grand Prix 2025 | 31 | 68 % | Luke Littler | 41.0 % (1) |
| World Matchplay 2025 | 31 | 68 % | Luke Littler | 35.0 % (1) |
</details>

---

## Limitations

- **Majors-only inputs** react to form only on the big stage; a player's floor results count only through the
  Order of Merit.
- **The backtests above use the strengths before the first match** for every round; they do not include the form
  at the event, which the live predictions add after each round. They slightly understate the live model (see
  "Replayed round by round").
- **Long formats:** treating legs as independent slightly overrates heavy favourites over many legs, because players
  have good and bad days.
- **Thirteen backtested events** are too few to judge title chances; every finished major adds one.
- **Single events swing a lot.** From September to November 2026 the model's favourite won 65.5 % of 171 matches,
  the Order of Merit's 67.8 % (before that: 71.8 % against 66.2 %). Checked on 1 Dec 2026: the averages behind it
  are complete and consistent; the gap comes from eight upsets of favourites above 80 %, all of them also the Order
  of Merit's favourite (four of them Luke Littler), and from 14 matches where the two disagreed, mostly close to
  50:50.
- **Only the top 150** are tracked; other players are rated only from their matches against them.
- Throwing first and "two clear legs" are ignored.
