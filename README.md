<div align="center">

# :artificial_satellite: Orbital Rosetta

An AI agent that figures out what an undocumented satellite is saying.

![The start page of Orbital Rosetta: a globe, the shortlist of satellites, and SamSat-Ionosphere selected with its manual test result](.github/screenshots/main.png)

</div>

## What is this?

Small satellites constantly radio down status messages: battery level, temperatures, solar panel power. Volunteer ground stations around the world record them, but they arrive as raw bytes. If no decoder exists for a satellite, that data stays unreadable.

Orbital Rosetta takes those raw bytes and works out the format on its own. It uses physics as the answer key. We can calculate where a satellite was at any moment, so we know when it was in sunlight and when it was in Earth's shadow. A value that drops to zero in every shadow is solar power. Values that add up to another value in the same message are parts and their total, such as battery cells and the pack voltage.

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

You also get two charts that show the main proofs, a timeline of the satellite's health, a replay of its orbit, and a decoder file for the identified fields in the format SatNOGS uses.

## Where it stands today

Status on 18 December 2026, the day of the hackathon.

- **Prepared before the hackathon:** the idea, these documents, the contracts between the parts of the app, the deployment setup, and a manual test on the satellite SamSat-Ionosphere from 16 December 2026. The manual test was worked out by hand. The app shows it as "Manual test".
- **Built at the hackathon:** all code in `backend/` and `frontend/`.
- **What the tool found by itself today:** on SamSat-Ionosphere it named 16 fields, among them the four battery cells, the pack voltage as their sum, two solar inputs and the battery current. The manual test found 37. For Thybolt-2 and PRATHAM it reported correctly that their messages are plain text, so there is nothing to decode.
- **Not built yet:** the search for outside evidence, repeated rounds of new hypotheses, the repair of a decoder that fails its test, and the tests for temperatures, magnetic field and restarts.

The fields are well-supported hypotheses. Only the satellite's team can confirm them.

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

This is the design. In today's version, plain code does the orbit math, the statistics and the tests, writes the decoder and tests it on every recorded message. The model makes three kinds of judgment: whether the data can be decoded at all, which bytes mark the type of a message, and what a value that passed a test is (name, unit, conversion, confidence). It cannot add a field of its own, and every judgment is written to a log that a person can read. Adapting, researching and repairing the decoder are not built yet.

## Why the name?

The Rosetta Stone carried the same text in hieroglyphs and in Greek, so the known language became the key to the unknown one. Here the satellite's bytes are the unknown script, and orbital physics is the known text.

---

Design, features, numbers and sources: [README-detailed.md](README-detailed.md)

Rules for AI coding agents working on this repo: [AGENTS.md](AGENTS.md)

Satellite data: SatNOGS, licensed CC BY-SA 4.0.

Built at the Grok Build Hackathon Vienna on 18 December 2026.
