# mcatt

Terminal panel and CLI for Mini-Circuits programmable attenuators over Ethernet.

```
 mcatt · RC8DAT-8G-95 · SN 12345678901 · 192.168.1.50             ● online

   CH      dB    0                                                    95
    1   73.75    ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━············
  * 2   30.50    ━━━━━━━━━━━━━━━━━····································
 ▸* 3   30.50    ━━━━━━━━━━━━━━━━━····································
    4   95.00    ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

 channel 3       24  25  26  27  28  29  30  31  32  33  34  35  36
                 │╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│╵╵╵│
                                           ▲
```

**No dependencies.** It needs Python 3.11+ and nothing else: no packages to
install, no build step.

## Run

```sh
git clone https://github.com/rynskyi/mcatt.git
cd mcatt
python -m mcatt -H 192.168.1.50
```

`-H` is the attenuator's address. Set `MCATT_HOST` to leave it out.
`pip install .` adds a real `mcatt` command; until then read `mcatt` below as
`python -m mcatt`.

## Commands

```sh
mcatt                  # interactive panel
mcatt info             # model, serial, firmware, channels, limits
mcatt get              # every channel
mcatt get 3            # one channel, prints a bare number: 30.00
mcatt set 1 30         # channel 1 to 30 dB
mcatt set 1-4 30       # a range
mcatt set 1,3,5 20     # a list
mcatt set all 95       # every channel
mcatt probe            # draft a models.toml entry for this device
```

`set` reads the channels back and exits non-zero unless they hold the
requested value. A value outside the range or off the step grid is refused,
not rounded.

## Panel

Each line is one channel; a full line is maximum attenuation. The dial below
zooms in on the highlighted channel, one cell per step. Changes apply at once,
and the panel re-reads the device every second.

| Key | Action |
|---|---|
| `↑` `↓` (`k` `j`) | choose a channel |
| `←` `→` (`h` `l`) | one step down / up |
| `[` `]` | 1 dB down / up |
| `{` `}` | 10 dB down / up |
| digits, `Enter` | set an exact value; `Esc` cancels |
| `Space` | mark the channel; marked channels change together |
| `a` | mark all / none |
| `m` | every channel to maximum attenuation |
| `q` | quit |

There is no single key for 0 dB: full power takes a typed value.

## Supported models

| Model | Channels | Range | Step |
|---|---|---|---|
| RC8DAT-8G-95 | 8 | 0–95 dB | 0.25 dB |

**Pull requests with other models are welcome**, as long as you have tried the
model on real hardware.

A device reports its model and channel count, but not its maximum or step, so
those live in [`mcatt/models.toml`](mcatt/models.toml). To add a model:

1. Run `mcatt probe`. It prints an entry with the channel count and the
   maximum, found by briefly driving channel 1 to full attenuation.
2. Fill in `step` from the datasheet.
3. Add the entry to `models.toml` and check that `set` and the panel work on
   your device.
4. Open a pull request.

An unlisted model reads fine and writes once you pass both limits:
`mcatt --max 90 --step 0.25 set 1 30`.

## Device notes

Seen on an RC8DAT-8G-95, firmware J5-ID91.

- Any query ending in `ATT?` returns the attenuation of all channels, so
  `:MAXATT?` looks like it works and is not a limit.
- Reading back returns the requested value to 0.01 dB, even off the 0.25 dB
  grid. The step cannot be discovered from the device.
- Setting a channel the device does not have answers `1` (done) and changes
  nothing. A value above the maximum answers `2` and sets the maximum.
- Single-channel models take `:SETATT=<dB>`, multi-channel ones
  `:CHAN:<n>:<n>:SETATT:<dB>`. The single-channel form follows the programming
  manual and has not met hardware.
- UDP discovery (`MCLDAT?` to port 4950, answer on 4951) is not implemented.

## Tests

```sh
python -m unittest discover -s tests
```

They run against an in-process fake device; no hardware needed.

## License

MIT
