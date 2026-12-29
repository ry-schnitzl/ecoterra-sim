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
| 5 | New worlds start with more fish | `SCHOOLS_PER_1000` in `entities/fish.py` | 4 | 8 |
| 6 | Fish eat more kinds of food | `prey`, `likes_carcasses`, `SPONGE_CHANCE` in `entities/fish.py` | Only algae | Algae, jellyfish, sometimes sponges, and dead whales first |
| 7 | Shellfish and sponges have two young at a time | `young` in `SPECIES` in `entities/sessile_ocean_life.py` | 1 | 2 |
| 8 | How far shellfish and sponges spread is up to a gene | `has_spread_gene` in `SPECIES`, and `CLOSE_GENE` to `CLOSE_AGAIN_CHANCE` | Up to 7 tiles, black mussels 5 | Up to 2 to 4 tiles, sometimes 5 to 14 |
| 9 | Fish prefer some tiles while they aren't hungry | `KINDS` in `entities/fish.py` | Random tiles | See below |
| 10 | Arrival times count ticks instead of using the clock | `glide` in `entities/moving_entity.py` | Clock | Ticks |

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
had little to eat until then.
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

**10. Arrival times.** This is a bug fix. When something moved again before it had finished gliding, the time that was left came from the
computer's clock, so the simulation went differently depending on how fast the game ran. In fast tests without a window, animals arrived far too late.
*Undo:* not recommended, since every number here was tested with it.

The numbers for hunger, bites, movement and growing levels of fish and algae are the same as before.

## Limits on the new animals that weren't asked for

These also keep the numbers steady. Without them, each meal would add another hunter until the prey ran out.

| What | Where | Value |
|------|-------|-------|
| A level 3 shark or alligator only has young while no other of its kind is near | `territory` in `entities/shark.py` | 35 tiles |
| Groups have a highest size | `GROUP_SIZE` in `entities/dolphin.py` | 8 |
| A full group can split in two, if no other group is near | `territory` in `entities/dolphin.py` | 70 tiles |
| How many of levels 2, 3 and 4 a group needs | `WANTED_AT_LEVEL` in `entities/dolphin.py` | 3, 2 and 1 |
| Stingrays notice food from farther away than dolphins, because shellfish only live in some places | `sight` of `Stingray` | 14 tiles, dolphins 9 |
| Stingray groups start above shellfish, because some that started far away starved | `starting_tiles` in `entities/dolphin.py` | |
| Dead whales can't be eaten once they are on land, so that they always last there | `is_beached` in `entities/hunter.py` | 200 to 260 seconds |
| Stingrays can go hungry for longer than dolphins, because one test world was running out of them | `starving` of `Stingray` | 8 minutes for each level, dolphins 4 |
| Stingrays prefer shallow water, which was asked for | `shallow_appeal` of `Stingray` | 8 |
| Whales only have young while fewer than 2 others are near. Otherwise they stay level 5 | `crowded_count`, `crowded_distance` in `entities/whale.py` | 45 tiles |
| Jellyfish groups have a highest size, and new groups only start away from others | `GROUP_SIZE`, `SETTLE_ROOM` in `entities/jellyfish.py` | 9, and 28 tiles |
| An animal that starves for long takes other food over a dead whale in sight, in case it can't get there | `CARCASS_PATIENCE` in `entities/hunter.py` | 60% of the way to losing a level |

## How it was tested

8 worlds of 200 by 200 tiles without forests, for 160,000 ticks each, which is 44 minutes of the game. This is a quarter of the size of a normal
map, so expect about 4 times as many there. Small populations die out more easily, so this is also the stricter test.

| | Start (average) | End (average) | End (lowest to highest) |
|---|---|---|---|
| Algae | 986 | 1,608 | 1,503 to 1,730 |
| Fish | 231 | 964 | 868 to 1,073 |
| Jellyfish | 108 | 255 | 238 to 271 |
| Sharks | 10 | 24 | 22 to 26 |
| Alligators | 10 | 24 | 21 to 27 |
| Dolphins | 21 | 50 | 48 to 56 |
| Stingrays | 19 | 38 | 27 to 48 |
| Whales | 6 | 7 | 4 to 10 |
| Shellfish | 579 | 521 | 304 to 724 |
| Sponges | 673 | 611 | 458 to 736 |

- Nothing died out in any of them. Fish were still increasing at the end.
- Shellfish and sponges were still going down slowly at the end, by about 1 to 2% every 20,000 ticks.
- **Watch the whales.** There are few of them, and the lowest world ended with 4.
- Before changes 7 and 8, shellfish ended at 406 and sponges at 508. Before stingrays could go hungry for longer, the lowest world ended with 12.
- Nothing was tested for longer than about an hour of the game.
