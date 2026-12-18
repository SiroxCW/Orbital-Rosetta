<div align="center">

# :artificial_satellite: Orbital Rosetta

An AI agent that figures out what an undocumented satellite is saying.

</div>

## What is this?

Small satellites constantly radio down status messages: battery level, temperatures, solar panel power. Volunteer ground stations around the world record them, but they arrive as raw bytes. If no decoder exists for a satellite, that data stays unreadable.

Orbital Rosetta takes those raw bytes and works out the format on its own. It uses physics as the answer key. We can calculate where a satellite was at any moment, so we know when it was in sunlight and when it was in Earth's shadow. A value that drops to zero in every shadow is solar power. A value that warms and cools once per orbit is a temperature.

It targets satellites on amateur radio frequencies. The international radio rules forbid encrypting this data there, so it is meant to be readable by anyone.

**Before** (illustrative bytes)

```
8E 4F 21 00 0B 7C 1D 9A 03 E2 ...
```

**After** (illustrative values)

| Field | Value |
|---|---|
| Battery pack voltage | 16.0 V |
| Battery state of charge | 100% |
| Battery temperature | 7 °C |
| Battery charge cycles so far | 340 |

You also get charts that show the proof for each field, a timeline of the satellite's health, and a decoder file that makes the satellite readable for everyone from then on.

## Why would you need this?

Today people do this by hand. A volunteer with the right expertise studies hex dumps for days or weeks per satellite, guesses which bytes mean what, and writes the decoder manually. Many satellites never get that attention.

In the [SatNOGS](https://satnogs.org) network, 1,764 satellites have recorded messages, but only 210 have decoded data (our count, December 2026). Most of the rest have too little data or are commercial satellites outside our scope. We estimate that roughly 80 to 190 are realistic targets: satellites on amateur frequencies with enough data and no known decoder. That may seem small next to 1,764, but decoding all of them, even in part, would raise the number of satellites with decoded data by roughly 40 to 90%.

Readable health data helps teams and researchers find out how a small satellite behaved in orbit and why it failed. Orbital Rosetta is a tool for that kind of research, not a scientific result in itself.

## Why does it require an agent?

A normal program can only format data when the format is known. Here the format is the unknown, and finding it takes judgment:

- **Interpreting:** "this value drops in shadow" could be solar current, solar voltage or charging current. Deciding which, and which unit makes sense, takes reasoning about physics.
- **Adapting:** every satellite is built differently. When a guess fails, the agent forms a new one and tests it.
- **Researching:** it looks for hints on the mission website, in papers and in the team's posts on X.
- **Writing the decoder:** it writes the decoder, runs it on all recorded data, and fixes what breaks.

Plain code does the orbit math and statistics. The agent decides what to test, judges the results and changes its mind when something doesn't fit.

## Why the name?

The Rosetta Stone carried the same text in hieroglyphs and in Greek, so the known language became the key to the unknown one. Here the satellite's bytes are the unknown script, and orbital physics is the known text.

---

Design, features, numbers and sources: [README-detailed.md](README-detailed.md)

Rules for AI coding agents working on this repo: [AGENTS.md](AGENTS.md)

Satellite data: SatNOGS, licensed CC BY-SA 4.0.

Built at the Grok Build Hackathon Vienna, December 2026.
