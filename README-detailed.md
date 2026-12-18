# Orbital Rosetta: Design and Features

This document describes what Orbital Rosetta does, what the user gets, and what we can and cannot claim about it. It is not an implementation plan.

It describes the design. Not all of it is built. The next section says where it stands, and the sections after it mark what today's version does.

## Where it stands today

Status on 18 December 2026, the day of the Grok Build Hackathon Vienna.

**Prepared before the hackathon**
- The idea and these documents.
- The contracts between the parts of the app (`contracts/`).
- The deployment setup (`deploy/`).
- A manual test on SamSat-Ionosphere (61784) from 16 December 2026. A person worked it out by hand, not the tool. The app shows it as "Manual test" and never counts it as a result of its own.

**Built at the hackathon**
- All code in `backend/` and `frontend/`: the download, the orbit calculation, the decoding pipeline, the API and the web pages.

**What the tool found by itself today**
- SamSat-Ionosphere: it named 16 fields, among them the four battery cells, the pack voltage as their sum, two solar inputs and the battery current. The manual test found 37.
- Thybolt-2 and PRATHAM: it reported correctly that their messages are plain text. The app shows this as "Nothing to decode".
- These are three satellites. It is not a measure of how many satellites the tool can decode.

**Not built yet**
- The search for outside evidence (step 9 below).
- Repeated rounds of new hypotheses. Today's version runs its tests once.
- The repair of a decoder that fails its test. Such a decoder is removed, and the report says so.
- The tests for temperatures, the magnetic field, restart counters and the South Atlantic. Every report lists them as not run.
- Telling stored records apart from live messages.
- The reboot map and the benchmark mode.

## Purpose

Turn raw satellite telemetry that has no decoder into readable values and a reusable decoder, without any knowledge of the format. The agent treats orbital physics as ground truth: the satellite's position and lighting at every moment are known, so values that react to them can be identified.

## Scope: which satellites

- **In scope:** satellites that transmit on amateur radio frequencies. The ITU Radio Regulations (No. 25.2A) forbid encoding amateur transmissions to hide their meaning. Only the command signals sent up to the satellite are exempt.
- **Preferred:** satellites whose frequency use is IARU coordinated. The coordination form asks every team whether its telemetry formats will be public.
- **Out of scope:** commercial and government satellites on other frequencies. They are allowed to encrypt.
- **Needed:** enough recorded messages, roughly 1,000 or more, spread across sunlight and shadow, and an orbit history for the same period.

## Input and output

**Input**
- Recorded raw messages (frames) from one satellite, each with the time it was received and the station that received it
- The satellite's orbit history: orbit records for the whole period, not one snapshot

**Output**
- A list of identified fields: name, position in the message, unit, conversion formula
- A confidence level and the evidence for each field
- Decoded telemetry for all recorded messages
- Charts of the evidence, a health timeline, an orbit replay and a magnetic map
- A decoder file in Kaitai Struct format, the format SatNOGS uses, tested against all messages
- A visible log of the agent's reasoning

## How it reaches an answer

The steps of the design. Each one says what today's version does.

1. **Check that decoding is possible.** Data that looks like random noise is reported as encrypted or scrambled. Plain text is reported as already readable. In both cases the agent stops instead of guessing. *Today: built. Clear cases are decided by fixed limits, the others by the model, which sees only the measured numbers. Fewer than 1,000 messages also count as not decodable.*
2. **Clean the data.** Remove duplicates and messages produced by ground software. Check each station's timestamps against the orbit: the satellite must have been above that station's horizon when the message arrived. Timestamps that fail are corrected or left out. *Today: duplicates are marked and left out of the tests. Timestamps are checked. A station clock that is off by whole hours is corrected, other failing timestamps are left out. Messages from ground software are not recognised.*
3. **Sort the messages.** Separate different message types and remove the standard radio header. Some satellites replay stored records, which carry their own clock, next to live messages. These are separated and dated. *Today: message types and the radio header are built. Stored records are not told apart from live messages.*
4. **Add orbit context.** For every message: was the satellite in sunlight or shadow, and where above Earth was it? The orbit record closest in time is used. *Today: built.*
5. **Find candidate values.** Work out where values start and end, how large they are and how they are encoded. *Today: built. Every position is read in several ways, and nothing is decided at this step.*
6. **Match against physics.** Compare how each candidate behaves over time with the patterns below. *Today: three tests, see the table below.*
7. **Name and calibrate.** Assign a name, a unit and a conversion that gives physically sensible numbers. *Today: built. The model names a value only after it passed a test. A value without a usable name is kept with its meaning marked as unknown.*
8. **Cross-check.** Fields have to agree with each other. Battery cells have to add up to the pack voltage. If solar power drops to zero, battery voltage should start falling. *Today: the test for values that add up. No other cross-check.*
9. **Save the blind result, then look for outside evidence.** Mission website, papers, and the team's posts on X. Whatever is found is recorded separately, so it stays clear which fields came from the data alone. *Today: not built. Every result is blind, and says so.*
10. **Produce and verify the decoder.** Compile it, run it against every recorded message, compare the output with the decoded values, and repair what fails. *Today: built, except the repair. A decoder that fails its test is removed. Without the Kaitai Struct compiler on the machine, the report says that the decoder was not tested.*

In the design, steps 5 to 8 repeat until no new fields are found. Today's version runs them once, and the tests of step 6 stop at a time limit of 10 minutes.

## Physics patterns

| Behaviour in the data | Conclusion | Tested today |
|---|---|---|
| Counts up at a steady rate | Clock or uptime | yes |
| Never changes | Satellite ID or fixed header | no |
| Rarely steps up by 1, and uptime resets with it | Reboot counter | no |
| High in sunlight, near zero in shadow | Solar panel current or power | yes |
| Falls in shadow, recovers in sunlight | Battery voltage | yes, as a difference between sunlight and shadow |
| Slow swing once per orbit | Temperature | no |
| Several values add up to another value in the same message | Parts and their total, such as battery cells and pack voltage | yes |
| Follows Earth's magnetic field along the orbit | Magnetometer | no |
| Spikes over the South Atlantic radiation hotspot | Radiation or error counter | no |
| Matches the computed position | GPS latitude, longitude, altitude | no |
| Looks like noise | Checksum, or not a real field | no |

A value that shows in none of today's three tests stays unidentified.

## Features built on the decoded data

### Health timeline

Every decoded value over time for one satellite, for example battery voltages and solar inputs, including its last period before it went silent or left orbit. This is the view a team needs to find out how a satellite aged and why it failed. Which values it shows depends on what was identified.

### Orbit replay

A world map that shows where the satellite was at the moment each message was received. A slider and a Play button go through the messages in the order they arrived. Beside the map are the decoded values of the chosen message and the speed of the replay. A switch shows the same on a globe that can be turned by dragging. The view opens with the flat map, which is also what a browser gets that cannot draw the globe.

- The positions are calculated from the orbit history, with the orbit record closest in time for each message. They are not measured.
- The messages of the current pass are coloured by the satellite's lighting: sunlight, half shadow or Earth's shadow. A pass ends where the next message is more than 3 minutes away, or further away than the satellite can have flown in that time. On the flat map these are the messages of the 30 minutes before the chosen moment.
- While it plays, the satellite is moved along the arc between two messages of a pass, 10 to 120 times faster than it flew, as chosen. This is drawn, not calculated from the orbit again. Between two passes nothing is flown: the satellite fades out, the new date and time are shown large, and it fades in where the next pass starts.
- "One pass" plays a single pass in a loop, at first the one with the most messages.
- Messages whose calculated height is below 150 km or above 2,000 km are left out, and the view says how many.
- The night side of the Earth is shaded for the chosen moment. This is night on the ground. It is not the satellite's shadow: at its height the satellite is still in sunlight some way into the night side.
- Messages whose receive time does not fit the orbit are left out, and the view says how many.
- Below the map, one decoded value is plotted record after record. There the stretches are shaded in which the satellite itself was in Earth's shadow, as calculated from its orbit.

### Magnetic map

Two world maps side by side. The first shows the strength of Earth's magnetic field that the IGRF model gives for the place of every message. The second shows a decoded value of your choice at the same places.

- The first map is a model value, not a measurement.
- A reading of the field's strength shows the same pattern as the model. The two maps have separate colour scales, because a raw reading is not in nanotesla.
- The second map uses live records with a checked receive time only. A stored record was measured somewhere else than where it was received.

### Reboot map (planned, not built yet)

A world map with one dot for every restart of the satellite's onboard computer, placed where the satellite was at that moment.

- The restart time comes from the uptime counter: time of reception minus uptime.
- Not every satellite sends an uptime counter.
- The South Atlantic Anomaly is outlined on the map. Dots that cluster there point to radiation. Dots spread evenly point to power or software problems, or to scheduled restarts.
- A map alone is not proof. The share of restarts inside the anomaly has to be compared with the share expected by chance.
- With many restarts, the dots can become a heat map. It has to show restarts per time spent over a region, otherwise busy regions look bad for no reason.

Limits: a satellite without an uptime counter gets no reliable map. Only the latest restart before each received message can be located. Not every restart is caused by radiation.

## Role of the agent

Deterministic parts: orbit calculation, data cleaning and statistics.

Agent parts in the design:
- choosing which hypotheses to test next
- judging ambiguous results (current vs. voltage, which sensor, which unit)
- handling satellite-specific quirks without new hand-written rules
- finding and using outside evidence
- writing, testing and repairing the decoder

In today's version the model judges and plain code does everything else, including the tests, the decoder file and its test. The model is asked three things:
- whether the data can be decoded at all, when the measured numbers are not a clear case
- which bytes mark the type of a message
- what a value that passed a test is: name, unit, conversion and confidence

The model cannot add a field of its own. The evidence text of a field is built from the measured numbers, and the model's reason is added to it. Every judgment is written to the agent log.

The model is Grok or Claude. `config.json` says which one a run uses. The log and the report of every run name the provider, the model and the effort level.

## What the user sees

The page of a satellite tells one story from top to bottom. Always visible:

1. **Progress:** while a satellite is being decoded, the current step.
2. **Which result:** when the pipeline has a result and a manual test exists too, a switch between "Pipeline run" and "Manual test" with its date. Both stay reachable at all times.
3. **Summary:** how many fields were found, and how many of them have a known meaning. A field has none when its confidence is "none" or its name says that the meaning is unknown.
4. **Two proof charts,** each with one sentence on what it proves: values that add up to another value in the same record, and a value in sunlight against the same value in Earth's shadow. A chart warns when the pipeline marks the evidence of a field as not fully independent. The first chart is shown when the parts add up in at least 90 % of the records. The second is shown when a value changes clearly with the sunlight: of 100 pairs of one record in sunlight and one in shadow, the one in sunlight is the higher in at least 85, or the lower in at least 85. A missing reading counts as lower than every value.
5. **Orbit replay:** where the satellite was for each message, on a globe with day and night. Below the globe, one decoded value record after record, with the stretches shaded in which the satellite was in Earth's shadow, and a line at the moment the replay shows. It starts with the best-supported value that changes with the sunlight: highest confidence first, then independent evidence, then the clearest change. Only records that were received live are plotted, because for a stored record the lighting at the time of measurement is not known. The gaps between two passes are left out.

Closed under "Details" until the reader opens it:

6. **Field table:** name, position in the message, unit, formula, confidence and the evidence for the label, marked as independent or not.
7. **Health timeline:** every decoded value over time, coloured by the satellite's lighting.
8. **Magnetic map:** the model of Earth's magnetic field, and next to it a decoded value when one was received live.
9. **One message, decoded:** a message as hex, exactly as it was received, next to the values read from it. The bytes of a field are not highlighted yet. The table says where each field stands.
10. **Report and agent log:** what was found, what stayed unknown, which tests were run and which were not, and what the model decided and why.
11. **Decoder download:** a Kaitai Struct file, the format SatNOGS uses.

A part that has nothing to show is left out. The page does not fill it with "No data". The reboot map is not built yet.

A satellite for which the pipeline has no decoded result can show a result that was made by hand before the build. The page says that it is a manual test and when it was made. When a run of the app is going on, has failed or found nothing to decode, the status of that run stands at the top, with the run's own agent log, and the manual test stays below it. Once a run has ended as decoded, the page shows the pipeline's result first, and the switch leads back to the manual test. The start page marks the manual test too and does not count it as decoded by Orbital Rosetta. For SamSat-Ionosphere (61784) this is a manual test from 16 December 2026.

When the feasibility check finds nothing to decode, that is shown as a result and not as a failure: the headline "Nothing to decode", the reason the pipeline gave, and three of the satellite's messages read as text (one character per byte, a dot for a byte that is not printable).

The charts draw the bulk of the values. A few values far outside are counted and named in the text of the chart, but not drawn, so that they do not squeeze everything else into one line.

## Trust and validation

- **Evidence per field.** Every label comes with the pattern that supports it.
- **Independent evidence only.** A signal that was used to calibrate something cannot also count as proof for it. Each piece of evidence is marked as independent or not.
- **Unknown stays unknown.** Bytes the agent cannot explain are marked as unidentified, not guessed.
- **Blind first.** The result from data alone is saved before any published information is looked at. Today's version looks at no published information at all, so every result is blind.
- **Tested decoder.** A decoder file that compiles is not yet a working decoder. It counts only when it reproduces the decoded values for all messages.
- **Benchmark mode (planned, not built yet).** Run the agent on a satellite whose format is already known, with that knowledge hidden. The result is a score: how many fields were found and labelled correctly. A natural test set exists: 184 satellites have a published format in gr-satellites but no decoded data in SatNOGS.

## How big is the gap

| Group | Satellites |
|---|---|
| Have recorded messages in SatNOGS | 1,764 |
| Have decoded data in SatNOGS | 210 (12%) |
| Have no decoded data in SatNOGS | 1,554 (88%) |
| of those: fewer than 1,000 messages | 953 |
| of those: enough data, format already published in gr-satellites | 184 |
| of those: enough data, no decoder in either project | 417 |
| Estimated realistic targets (amateur frequencies) | about 130, range 83 to 189 |
| Estimated strict targets (IARU coordinated) | about 50, range 24 to 103 |

How these numbers were made:
- Counted from the public SatNOGS statistics table on 15 December 2026 and the gr-satellites repository as of 11 December 2026.
- The last two rows are estimates. 48 of the 417 satellites were drawn at random: 15 transmit on amateur frequencies, 6 of them IARU coordinated. The ranges are 95% intervals.
- The contents of the messages were not inspected. The method is untested. These are candidates, not results.

For comparison: the 210 decoded satellites are the result of volunteers writing decoders by hand since at least 2019.

## What we claim and what we don't

**We claim**
- Orbital Rosetta can help teams and researchers understand how a small satellite behaved in orbit and why it failed, by making health data readable that had no decoder.
- Where a satellite reports its uptime, the planned reboot map can show where restarts happened. It is not built yet.
- It is a tool for science, not a scientific result.

**Why this kind of data matters**
- The PicSat and LightCube teams used telemetry received by radio amateurs and SatNOGS stations to analyse how their satellites failed.
- In one CubeSat failure database, 18% were dead on arrival and a third of all failures had no known cause.
- Memory errors logged by the UoSAT-2 satellite fell overwhelmingly inside the South Atlantic Anomaly. ESA still uses that map to illustrate the anomaly.
- In 2024 an ESA and Airbus team published ten years of radiation-caused memory errors from the three Swarm satellites.
- AMSAT reports that its Fox satellites restart every few days or weeks, most often over the South Atlantic Anomaly.

**We do not claim**
- Any benefit for astronomy, climate research, light pollution or collision avoidance.
- That it decodes most satellites without a decoder.
- That it works on commercial or encrypted satellites.
- That restarts are caused by radiation.
- That the reboot map measures the radiation belt. It shows where restarts happened.
- That the magnetic map measures Earth's magnetic field. Its first map shows a model value.
- That the shading on the globe or the map of the orbit replay is the satellite's shadow. It is night on the ground. Only the plot below the map shades the stretches in which the satellite itself was in Earth's shadow, as calculated from its orbit.
- That the fields it identifies are confirmed. Only the satellite's team can confirm them.

## Limits

- Starts from already received and demodulated messages. No radio signal processing.
- Values with no physical signature, such as software flags or settings, cannot be identified from physics alone. Most satellites will be decoded in part, not in full.
- Today's version runs three tests. On SamSat-Ionosphere it named 16 fields, where the manual test found 37.
- The tool does not yet recognise filler values. Where a part gives no reading, as a solar input in shadow, the raw number is shown as if it were a measurement.
- Low satellites change their orbit quickly, so the orbit history has to be dense enough for the whole period.
- Often one or a few stations supply most messages. Live data then covers only parts of the orbit.
- Timestamps come from volunteer stations and can be wrong.
- A rule against encryption does not guarantee that every team follows it.
- Read-only. It never transmits anything to a satellite.
- Results are well-supported hypotheses until the satellite's team confirms them.

## Beyond satellites

The same idea might apply to other devices that send undocumented data while their physical situation is known, such as factory machines or vehicles. This is untested.

## Sources

Satellite data comes from SatNOGS and is licensed CC BY-SA 4.0.

- [SatNOGS DB statistics](https://db.satnogs.org/stats/)
- [IAU SatChecker: orbit history](https://satchecker.readthedocs.io/en/latest/tools_tle.html)
- [gr-satellites](https://github.com/daniestevez/gr-satellites)
- [ITU Radio Regulations, Article 25 (extract)](https://ancom.ro/uploads/links_files/form_ram_extras_din_reglementari_internationale_UIT_regulamentul_radiocomunicatiilor_art_25.pdf)
- [IARU amateur satellite coordination request form](https://www.iaru.org/wp-content/uploads/2019/12/iaru_amateur_satellite_coordination_request_v39.doc)
- [ESA: Spacecraft faults more common over the South Atlantic (UoSAT-2)](https://www.esa.int/ESA_Multimedia/Images/2005/01/Spacecraft_faults_more_common_over_the_South_Atlantic)
- [ESA: Swarm vs. space radiation, the first 10 years](https://www.esa.int/Enabling_Support/Space_Engineering_Technology/Swarm_vs._space_radiation_the_first_10_years)
- [AMSAT news, April 2024 (Fox satellite resets)](https://www.amsat.org/2024/04/)
- [PicSat: short life and abrupt death of a 3U CubeSat](https://arxiv.org/pdf/1901.02677)
- [LightCube demodulation and telemetry analysis](https://arxiv.org/pdf/2309.08595)
- [The Space Review: CubeSat failure statistics](https://thespacereview.com/article/3047/1)

## Glossary

- **Telemetry:** status data a satellite sends about itself.
- **Frame:** one received message.
- **Live record / stored record:** a value sent at the moment it was measured, or one saved on board and sent later.
- **Decoder:** a description of which bytes in a frame mean what.
- **Eclipse:** the part of an orbit spent in Earth's shadow.
- **Orbit record (TLE):** a short public data set that describes a satellite's orbit at one point in time.
- **Uptime:** the time since the onboard computer last started.
- **Reboot:** a restart of the onboard computer. The satellite usually keeps working afterwards.
- **South Atlantic Anomaly:** a region over South America and the South Atlantic where radiation in low orbit is stronger than elsewhere.
- **IGRF:** the standard international model of Earth's magnetic field.
- **Amateur frequencies:** radio bands reserved for non-commercial use, which many student and research satellites use.
- **IARU:** the International Amateur Radio Union, which coordinates satellite use of those frequencies.
- **SatNOGS:** an open, volunteer-run network of ground stations and its public database of received frames.
- **gr-satellites:** an open-source collection of satellite decoders, separate from SatNOGS.
- **Kaitai Struct:** a file format for describing binary data layouts. SatNOGS decoders are written in it.
