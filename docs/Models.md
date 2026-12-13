# Models: RIYA works with whatever you have

RIYA does not depend on one model. It looks at your computer, looks at the models installed, and picks the best one for each job. A 2 billion model today, a 70 billion model on better hardware, a tiny one on an old PC. You change no code and no settings: buy a better machine, install bigger models (or run `riya models pull`), and RIYA uses them.

## The jobs

| Job | What it is for | Kept warm? |
|---|---|---|
| instant | tiny model, quick replies | yes |
| light | voice and short answers (must feel fast) | yes |
| heavy | planning and hard questions (quality over speed) | for a few minutes |
| vision | reading the screen and pictures | briefly |
| code | writing programs | briefly |
| embed | meaning search over your notes | yes, on the processor on small machines |

## How the pick works

1. The table of known models is in `src/riya/local/registry.py`: name, jobs, size, and how much graphics memory and RAM it needs. It is data. To teach RIYA a new model, add a row.
2. For each installed model RIYA works out whether it fits on your graphics card, partly on the card and partly in memory, only in memory, or not at all.
3. It estimates the speed (words per second), or uses the number you measured with `riya models benchmark`.
4. Each job has a speed floor (a voice answer must be quick, background work may be slower). RIYA takes the most capable model that meets the floor. If none does, it takes the fastest that fits.
5. If nothing installed fits, it tells you what to download, kept within a size limit for your machine class.

Models RIYA has no row for (anyone's custom tag, even a 25 million parameter one) still work: RIYA guesses their job and needs from the name and file size. They are used when no known model fits, or when you choose them.

Size classes: tiny (under 8 GB RAM, no graphics card), small (a 4 GB card or 8+ GB RAM, like this laptop), medium (8 GB card or 24 GB RAM), large (20 GB card or 64 GB RAM), xlarge (48 GB card or 192 GB RAM).

Speech-to-text size follows the same rule: `small` with a graphics card and room, `base` on the processor, `medium` or `large-v3` on a big card.

## Choosing a model by hand

- `riya models use 9b` (or `riya models use qwen3.5:9b`): hard work (heavy) uses that model wherever it is installed. `RIYA_FORCE_MODEL=9b` does the same for one run, and `heavy_model` in the config works too. `riya models use auto` goes back to the hardware pick.
- Instant and light stay small so replies stay snappy.
- On this laptop's 4 GB card, the 9 billion model runs partly from memory: about 4 words a second and a long first load (about two minutes). It is best for background work and for times when quality matters. On a medium machine (8 GB card) RIYA picks it by itself.

## Making a big computer behave like this laptop (hardware profiles)

If you build or test on a bigger machine or a VM, the router would happily pick bigger models there and the result might be too heavy when it moves back. Tell it which machine to pretend to be:

    riya models profile this-laptop        # saved
    RIYA_HW_PROFILE=low-ram-pc riya models list   # one run only

Profiles: `this-laptop` (GTX 1650 4 GB, 14 GB RAM), `low-ram-pc` (4 GB RAM, no card, 100 GB disk), `small`, `medium`, `large`, `xlarge`. `riya models profile off` returns to the real machine. While a profile is on, measured speeds from the real machine are ignored and `riya models list` says which profile it is planning for. An unknown profile name is ignored (RIYA uses the real machine) rather than failing.

## Commands

    riya models                 what is installed and what RIYA picks for each job here
    riya models profile [name|off]
    riya models recommend       what to download for the best results on this machine
    riya models pull <job>      download the recommended model for a job
    riya models use <9b|name|auto>
    riya models benchmark       time the installed models (opt-in; unloads them afterwards, keeps the quick one warm)

`benchmark` saves `~/.riya/bench.json`, tagged with this machine's size. If you change hardware the old numbers stop applying by themselves and RIYA goes back to estimating until you run it again.
