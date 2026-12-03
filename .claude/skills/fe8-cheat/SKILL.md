---
name: fe8-cheat
description: Write and verify GBA Fire Emblem 8 (Sacred Stones) RAM cheats (EXP lock / one-key level-up, stat edits) for the ROMs in this repo, and export them as RetroArch .cht files. Use when asked to make, port, or test an FE8 cheat code.
---

# FE8 cheat workflow

Repo layout: `FE8.gba` (Japanese, game code `BE8J`), `FE8U.gba` (US, `BE8E`), cheat files in `cheats/<ROM name>.cht`.
Always check the game code first: addresses differ per region and a wrong-region code silently does nothing.

```python
d = open(rom, 'rb').read(0xC0); print(d[0xAC:0xB0])   # b'BE8J' / b'BE8E'
```

## RAM facts (verified by running the ROMs headless)

Player units are an array in EWRAM, `0x48` bytes per unit, party order.

| Region | Slot 1 base | Slot 2 base |
|---|---|---|
| JP `BE8J` | `0x0202BE48` | `0x0202BE90` |
| US `BE8E` | `0x0202BE4C` | `0x0202BE94` |

Unit struct offsets: `+0x00` char-data ptr, `+0x04` class ptr, `+0x08` level, `+0x09` EXP,
`+0x12` max HP, `+0x13` HP, `+0x14` STR, `+0x15` SKL, `+0x16` SPD.
Do not write the level byte directly: stats will not grow. A level-up fires at EXP >= 100.

"Slot 1" is party order, not a fixed character. In the prologue slot 1 is Seth and slot 2 is Eirika.
Empty slots read as level 0. The constant EXP write also hits empty slots; no side effect was observed in test runs, but this was not exhaustively checked.

## Code format

Constant 8-bit write, Action Replay v3 style: `AAAAAAAA 000000VV`.

- One-key level-up (EXP lock 99): JP `0202BE51 00000063`, US `0202BE55 00000063`.
  Next EXP gain triggers a normal level-up (verified: Lv1->2, HP 30->31).
- The code is a constant lock, not button-triggered. A true key trigger or an instant level-up
  (calling the game's level-up function) needs a joker code / a THUMB patch and is not done yet.

## RetroArch .cht format

```
cheats = 1

cheat0_desc = "description"
cheat0_code = "0202BE51 00000063"
cheat0_enable = false
```

File name must match the ROM name (`FE8.cht` for `FE8.gba`). In RetroArch: start the game, Quick Menu
-> Cheats -> Load Cheat File. **Use the mGBA core** (`Nintendo - Game Boy Advance (mGBA)`).
VBA Next / VBA-M were NOT tested: they may parse 16-hex-digit codes as encrypted GameShark codes.

## How to test headless (no GUI needed)

```bash
apt-get install -y libmgba-dev libretro-mgba gcc
```

Approach that worked:

1. Load the ROM and run frames while mashing A/START (e.g. 4 frames on / 4 off, START every 3rd 120 frames).
   Prologue battles then happen on their own; ~7k frames (US) to ~20k+ frames (libretro harness).
2. Locate units by scanning EWRAM `0x0202B000..0x0202D000` (4-byte aligned) for two `0x08xxxxxx`
   pointers followed by level 1..20; consecutive hits 0x48 apart are the party.
3. Compare a run without the cheat against a run with it; the level/max HP of slot 1 must change.

Pitfalls hit so far:

- With libmgba directly, `core->cheatDevice(core)->createSet` is not initialised in the Ubuntu build
  and segfaults. Emulate a constant-write code with `busWrite8` every frame instead.
- To test the real cheat parser, dlopen `mgba_libretro.so`, call `retro_cheat_set(0, true, code)`.
  It does not expose SYSTEM_RAM; answer environment command `0x10024`
  (`SET_MEMORY_MAPS`) and read the descriptor whose `start == 0x02000000`. Answer cmd 10
  (pixel format) with true, everything else false.
- Apt has no VBA-M / VBA Next libretro cores, so those cannot be tested in a container.

## Not verified

- RetroArch / Android UI menu names (written from memory).
- mGBA Android: there is no official build; third-party ports exist but were not inspected.
