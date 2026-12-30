# Balance change log

Changes made on 2026-12-28 to things that were **already in the game**, when sharks, alligators, dolphins, stingrays, whales and
jellyfish were added. Each one can be undone on its own by putting the old value back. The version before all of them is commit `59e54ae`.

One minute of the game is 3,600 ticks.

## Changes to entities that already existed

| # | What | Where | Before | Now |
|---|------|-------|--------|-----|
| 1 | Fish stop having young when crowded | `CROWDED_COUNT`, `CROWDED_DISTANCE` in `entities/fish.py` | No limit | No young while 7 other schools are within 7 tiles |
| 2 | Shellfish live, grow and spread faster | `SHELL_AGE_CHANCE` in `entities/sessile_ocean_life.py` | 0.001 | 0.003 |
| 3 | Sponges live, grow and spread faster | `SPONGE_AGE_CHANCE` in `entities/sessile_ocean_life.py` | 0.001 | 0.002 |
| 4 | Fish have more young at a time | `YOUNG_COUNT` in `entities/fish.py` | 1 | 2 |
| 5 | New worlds start with more fish | `SCHOOLS_PER_1000` in `entities/fish.py` | 4 | 45, was 8 for a while |
| 6 | Fish eat more kinds of food | `prey`, `likes_carcasses`, `SPONGE_CHANCE` in `entities/fish.py` | Only algae | Algae, jellyfish, sometimes sponges, and dead whales first |
| 7 | Shellfish and sponges have two young at a time | `young` in `SPECIES` in `entities/sessile_ocean_life.py` | 1 | 2 |
| 8 | How far shellfish and sponges spread is up to a gene | `has_spread_gene` in `SPECIES`, and `CLOSE_GENE` to `CLOSE_AGAIN_CHANCE` | Up to 7 tiles, black mussels 5 | Up to 2 to 4 tiles, sometimes 5 to 14 |
| 9 | Fish prefer some tiles while they aren't hungry | `KINDS` in `entities/fish.py` | Random tiles | See below |
| 10 | Shellfish live 25% longer | `lifetime` in `SPECIES` in `entities/sessile_ocean_life.py` | 100, oysters 120 | 125, oysters 150 |
| 11 | Everything that moves waits until its sprite has arrived before it moves again | `plan_move` and `start_move` in `entities/moving_entity.py` | Sometimes left early | Always waits |
| 12 | Arrival times count ticks instead of using the clock | `glide` in `entities/moving_entity.py` | Clock | Ticks |
| 13 | New worlds start with more algae | `CLUMPS_PER_1000` in `entities/algae.py` | 7 | 11.5 |

**1. Fish crowding.** Nothing limited fish. They kept growing at the same pace even with 20 times as many as a new world started with, so they
would have ended by eating all the algae and crashing. The hunters can't stop that, because their own numbers are limited too. Forests and
algae already work this way. How many schools the rule
allows for each tile decides how many fish there are in the end, and with a smaller distance they increase more slowly.

It was 10 schools within 10 tiles at first, and was changed to 7 within 7 as asked. In worlds that started with too many fish, they settled at about
1,280 instead of 970. After 44 minutes from a normal start there were 21% more. Hunters ate about as many as before. *To go back:* set both to 10.

*Undo:* set `CROWDED_COUNT = 1000`. *Then expect:* fish that grow without end.

**2. Shellfish.** Dolphins and stingrays ate them faster than they grew back: they lost about 30% in an hour, and stingrays died out in
some worlds. The three species now go through their whole life 3 times as fast. How many there are where nothing eats them didn't change until they
had two young (change 7).
*Undo:* set `SHELL_AGE_CHANCE = 0.001`. *Then expect:* fewer shellfish and stingrays.

**3. Sponges.** Fish eat them now and then, so they grow back faster. Where nothing eats them, there were as many as before
until they had two young (change 7).
*Undo:* set `SPONGE_AGE_CHANCE = 0.001`. *Then expect:* fewer sponges.

**4. Two young.** With two instead of one, fish settled about 11% higher and got there much faster, and the hunters ate about 12% more of them.
*Undo:* set `YOUNG_COUNT = 1`.

**5. More fish at the start.** New worlds started far below the number that fish settle at, and took over an hour to get there, so the hunters
had little to eat until then. 45 was asked for: it is about how many they settle at, which was 1,345 in the last test.
*Undo:* set `SCHOOLS_PER_1000 = 4`.

**6. Fish food.** This was asked for. A fish would eat sponges in 1 of 5 hunts, and they are about 5% of its meals.
*Undo:* set `SPONGE_CHANCE = 0` for no sponges, `prey = (Algae,)` for no jellyfish, and `likes_carcasses = False` for no dead whales.

**7. Two young for shellfish and sponges.** This was asked for. Both now stay at higher numbers, and stingrays do better.
*Undo:* remove `young=2` from the three shellfish and the three sponges.

**8. The spread gene.** This was asked for, to help them spread to new places. Each young one inherits its parent's gene, which is how far away it
takes root. 10% of the time a close gene changes to a far one, and it takes root at least 5 tiles away. A far gene changes back half of the time.
Without that, nearly all of them would have a far gene in the end. About 15% have one at a time. The gene isn't shown in the diagnostic window.
As before, 2% of the young of every species drift to a random place instead.
*Undo:* remove `has_spread_gene=True` from the same six, and add `spread_distance=5` to the black mussel.

**9. Tile preferences.** This was asked for. Clownfish like anemones most and then coral, blue tang like coral and grasses, angelfish like coral
and shallow water, groupers like grasses and shallow water, and tuna like empty tiles. Because they gather there, they are crowded more often, and
there were about 10% fewer fish after 44 minutes (tested with the first crowding rule).
*Undo:* remove everything after the third value of each `FishKind` in `KINDS`.

**10. Shellfish lifespan.** This was asked for, together with less space between stingray groups, which gives them more to feed.
*Undo:* remove `lifetime=125` from clams and mussels, and set it to 120 for oysters.

**11. Waiting to arrive.** This was asked for. Fish and sharks were drawn 1 or 2 tiles behind on average when they moved on, and up to 10. They
now move a little less often after a long swim.
*Undo:* remove `self.arrives_at` from `plan_move`, and the first `if` from `start_move`.

**12. Arrival times.** This is a bug fix. When something moved again before it had finished gliding, the time that was left came from the
computer's clock, so the simulation went differently depending on how fast the game ran. In fast tests without a window, animals arrived far too late.
*Undo:* not recommended, since every number here was tested with it.

**13. More algae at the start.** This was asked for. New worlds start with about 53 algae for every 1,000 tiles of sea, which is how many they settle at.
Before, they started with 33.
*Undo:* set `CLUMPS_PER_1000 = 7`.

The numbers for hunger, bites, movement and growing levels of fish and algae are the same as before.

## Limits on the new animals that weren't asked for

These also keep the numbers steady. Without them, each meal would add another hunter until the prey ran out.

| What | Where | Value |
|------|-------|-------|
| A level 3 shark or alligator only has young while no other of its kind is near | `territory` in `entities/shark.py` | 20 tiles, was 35 |
| Groups have a highest size | `GROUP_SIZE` in `entities/dolphin.py` | 8 |
| A full group can split in two, if no other group is near | `territory` in `entities/dolphin.py` | 45 tiles, was 70 and then 35 |
| How many of levels 2, 3 and 4 a group needs | `WANTED_AT_LEVEL` in `entities/dolphin.py` | 3, 2 and 1 |
| Stingrays notice food from farther away than dolphins, because shellfish only live in some places | `sight` of `Stingray` | 14 tiles, dolphins 9 |
| Stingray groups start above shellfish, because some that started far away starved | `starting_tiles` in `entities/dolphin.py` | |
| Dead whales can't be eaten once they are on land, so that they always last there | `is_beached` in `entities/hunter.py` | 200 to 260 seconds |
| Sharks eat dolphins and stingrays instead of fish, and alligators eat fish and stingrays instead of only fish. This was asked for | `prey` in `entities/shark.py` | |
| Dolphins, stingrays and sharks stay full for 12 minutes instead of 6, and alligators for 18, as asked. Sharks had 24 before | `full` in `entities/dolphin.py`, and of `Shark` and `Alligator` | 2160, 2160 and 3240, were 1080 |
| Sharks notice prey from 16 tiles away instead of 8, and lose a level every 12 minutes while hungry instead of 4, because they were dying out | `sight` and `starving` of `Shark` | 16 and -2160. Remove both to undo |
| Dolphins prefer fish, which was asked for. They only eat shellfish after they couldn't find any fish for a minute | `floor_patience` of `Dolphin` | 0.25, or 0 to undo |
| Stingrays can go hungry for longer than dolphins, because one test world was running out of them | `starving` of `Stingray` | 8 minutes for each level, dolphins 4 |
| Stingrays prefer shallow water, which was asked for | `shallow_appeal` of `Stingray` | 8 |
| Whales look for a new tile right after they arrive. Before, they moved on every 2 to 5 seconds, and were drawn about 50 tiles behind | `plan_move` and `pause` in `entities/whale.py` | 0.5 to 1.5 seconds after arriving |
| Whales only have young while fewer than 2 others are near. Otherwise they stay level 5 | `crowded_count`, `crowded_distance` in `entities/whale.py` | 45 tiles |
| Jellyfish groups have a highest size, and new groups only start away from others | `GROUP_SIZE`, `SETTLE_ROOM` in `entities/jellyfish.py` | 9, and 28 tiles |
| An animal that starves for long takes other food over a dead whale in sight, in case it can't get there | `CARCASS_PATIENCE` in `entities/hunter.py` | 60% of the way to losing a level |

## How it was tested

These worlds started with 8 schools of fish and 7 clumps of algae for every 1,000 tiles of sea, before those were changed to 45 and 11.5. With the new
numbers, the same worlds went from 1,256 fish up to 1,720 after about an hour, because there were few hunters yet, and back down to 1,553 after 3 hours. They
were still going down slowly. Algae went from 1,605 to 1,760. The hunters ended up about the same.

6 worlds of 200 by 200 tiles without forests, for 640,000 ticks each, which is about 3 hours of the game. This is a quarter of the size of a normal
map, so expect about 4 times as many there. Small populations die out more easily, so this is also the stricter test.

| | Start (average) | End (average) | End (lowest to highest) |
|---|---|---|---|
| Algae | 980 | 1,587 | 1,491 to 1,686 |
| Fish | 229 | 1,345 | 1,245 to 1,440 |
| Jellyfish | 111 | 248 | 214 to 268 |
| Sharks | 10 | 58 | 50 to 66 |
| Alligators | 10 | 71 | 68 to 74 |
| Dolphins | 19 | 129 | 120 to 145 |
| Stingrays | 18 | 74 | 50 to 97 |
| Whales | 6 | 15 | 14 to 16 |
| Shellfish | 587 | 551 | 363 to 780 |
| Sponges | 676 | 528 | 414 to 675 |

- Nothing died out in any of them. Fish, shellfish and sponges were level at the end, but sharks and alligators were still increasing.
- **Watch the stingrays and dolphins.** Sharks eat them, and there were still more sharks each time they were counted. Stingrays went down from 81 to 74 in
  the last 45 minutes, and dolphins from 132 to 129 in the last 22.
- **Sharks 20 tiles apart eat too many stingrays and dolphins in the long run.** The same worlds were also run for 1,280,000 ticks, about 6 hours, with 20 and
  28 tiles between sharks (`territory`). Nothing died out, but with 20 tiles, stingrays and dolphins were still going down at the end:

  | After 6 hours | 20 tiles | 28 tiles |
  |---|---|---|
  | Sharks | 74 (71 to 77) | 42 (40 to 44) |
  | Stingrays | 36 (7 to 89), going down | 77 (41 to 117), level |
  | Dolphins | 101 (64 to 131), going down | 142 (138 to 146), level |
  | Alligators | 84 | 83 |
  | Fish | 1,379 | 1,303 |

- Sharks that stayed full for 24 minutes ended at 42 (39 to 45), with 85 stingrays and 143 dolphins, and those were level.
- There were never fewer than 9 sharks in any world when they were counted.
- Sharks that only died of old age, after about 2.5 hours like whales, were tried while they stayed full for 24 minutes, and taken out again. There were 14 of them at the end (6 to 22), and one
  world went down to 3. Everything else was about the same.
- Before sharks noticed prey from farther away and starved more slowly, they went down to 3 on average after 89 minutes, and died out in 1 of 8 worlds.

## What didn't work

With 35 tiles between groups of dolphins and of stingrays, and hunters that got hungry after 6 minutes, hunters ate more fish than were born. Averages
of 8 worlds after 89 minutes. The first column has the first spacing, with 35 tiles between sharks and 70 between groups:

| | First spacing and prey | Closer spacing | Closer spacing and new prey |
|---|---|---|---|
| Fish | 1,213, rising | 255, falling fast | 540, falling |
| Shellfish | 535 | 397, falling | 437, falling |
| Dolphins | 56 | 189 | 210 |
| Stingrays | 38 | 130 | 123 |
| Alligators | 28 | 52 | 70 |
| Sharks | 27 | 53 | 13, and about 4 from minute 20 to 45 |
