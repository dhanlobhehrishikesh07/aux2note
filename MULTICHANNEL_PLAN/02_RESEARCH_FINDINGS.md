# 02. Research findings (searched 21 Dec 2026)

Numbers come from web searches on the date above. Many are from secondary sources, some are old, and prices differ by seller and date. Use them as a guide, and re-check before spending money.

## 1. Terms

| Term | Meaning |
|---|---|
| Dolby | A company that licenses audio technologies. A product only carries the name if it uses their tech and is certified. |
| Dolby Digital 5.1 | Older channel-based surround: 5 speakers + sub, each with a fixed feed. No height. |
| Dolby Atmos | Object-based audio: each sound is audio plus x/y/z position data, and a renderer in the playback device places it for the speakers it has (height speakers or virtualised height, or binaural for headphones). Needs Dolby's renderer, certified hardware, licensing and Dolby-approved content mastering. |
| Immersive audio | Industry umbrella term (Atmos, DTS:X, Auro-3D, IMAX 12-channel, MPEG-H). |
| Object-based spatial audio | The technique our project uses. |
| Quadraphonic (4.0) | Our desk setup layout (channel-based, but panned with object positions). |

## 2. What we have vs Dolby Atmos

We have **not** built Dolby Atmos. We built our own object-based renderer (VBAP, binaural, XTC, Doppler, virtual room) that does the same kind of job, plus an Atmos-compatible ADM BWF export (`export_atmos_adm_bwf`). We cannot call it Atmos or Dolby. Patents were not checked. Atmos movies cannot be played by our engine because the studio soundtrack format and the Dolby processor are Dolby's.

Novelty: not a new algorithm. The distinctive part is the integration (live looper + moving 3D objects + arbitrary imperfect speaker layouts + phone-based calibration + heavily verified live renderer with no allocation in the callback). Check prior art before claiming novelty publicly.

Suggested public description: "A real-time, object-based spatial audio looper that renders moving 3D sound sources to any user-defined speaker layout, with built-in calibration for real, imperfect speakers."

## 3. Cinemas

- World: about 220,000 screens (219,954 in 2025). Dolby reports more than 8,700 Atmos screens installed or committed by fiscal 2026 (secondary sources quoting Dolby's filing), roughly 4%. Earlier: more than 4,800 in 2019 (Dolby), more than 4,000 at an earlier milestone. Atmos is in over 90 countries.
- India: 10,033 screens at end of 2025 (FICCI-EY 2026), about 6.8 per million people. Single-screen properties fell from about 9,500 to about 6,500. Only about 50 screens are premium large format.
- India Atmos: Dolby India's milestone release (undated, probably a few years old) reports more than 500 Atmos screens in 143 cities including 16 all-Atmos multiplexes. That is about 5% of screens; the real figure today is probably higher. PVR INOX (about 1,800 screens) advertises Atmos and DTS:X in new cinemas.
- Dolby Cinema (the full premium format) reached India recently with six exhibitors announced; screens need at least 64 speaker fields; the largest Indian screen uses 72 speakers.

### Why only about 5% of Indian screens
- Cost (installs of a 32 to 64 speaker channel system, processor, amplifiers).
- Content: not every film is mixed in Atmos (an old 2015 note said audiences had not heard it yet).
- Screen economics: many old single screens with low ticket prices.
- Premium formats are a niche (inference).

### Cost data found (old and partial)
- Delite Cinema, Delhi, 2014: spent over 70 lakh on the upgrade (processor plus JBL speakers).
- PVR, early rollout: about Rs 40 crore for a 50-screen, two-year Dolby tie-up (about 80 lakh per screen on average).
- Dolby later added cheaper routes: a 16-channel option reusing existing equipment, and a licence upgrade from 5.1 / 7.1 to full Atmos.
- Typical installs in India: 32-channel (ABR Cinemas, CP850 processor, JBL, Crown amplifiers), 54-channel (Melody Cinema, Vizag).
- No current Indian installation price was found.

## 4. Home market

- Soundbars dominate and grow (Futuresource: soundbar sales in India growing over 15% a year). Euromonitor: soundbars keep replacing hi-fi systems.
- A full AV receiver + discrete speakers is a hobby route: roughly Rs 80,000 to Rs 1,00,000 for audio alone at entry level (guide aimed at Indian buyers).
- No reliable figure was found for how many homes have discrete 5.1.2 or 7.1.4. Evidence suggests very few.
- Why people choose soundbars (reasoning, not sourced statistics): simple (one cable), cheaper, small flats and shared living rooms, most TV and music is stereo or 5.1, discrete speakers need wiring and placement.

### Sony India examples (approximate, varies by seller)

| Product | Type | Price (Rs) |
|---|---|---|
| HT-S20R | Real 5.1 Dolby Digital soundbar, sub, rear speakers, no Atmos | about 14,800 to 17,990 |
| Bravia Theatre Bar 5 (HT-B500) | 3.1, Atmos / DTS:X compatible | about 27,989 |
| Bravia Theatre Bar 6 (HT-B600) | 3.1.2 with two up-firing speakers, Atmos | about 36,990 to 39,990 |
| Bravia Theatre System 6 (HT-S60) | Real 5.1, Atmos / DTS:X, wireless rear speakers | about 47,989 to 52,990 |
| Bar 7 (HT-A7100) | 5.0.2, Atmos, "360 Spatial Sound Mapping" | about 64,989 |
| Bravia Theatre Bar 9 | Flagship bar | about 1,39,990 alone; about 2,05,969 with sub and rears |
| Bravia Theatre Quad (HT-A9M2) | Four separate wireless speakers | about 1,99,990 |

### AV receivers (discrete route)

| Product | Notes | Price (Rs) |
|---|---|---|
| Yamaha RX-V6A | 7.2 channel, Atmos | launch 64,490; later listings 74,999 to 87,490 MRP |
| Denon AVR-X1800H | 7.2 channel, Atmos (5.2.2) | authorised dealer about 1,04,900; other listings 55,000 and 1,40,000 (conflict: confirm) |
| Denon AVR-X250BT | 5.1, no Atmos | about 26,000 to 28,000 |

Speakers are extra. Rough estimate (not researched): Rs 50,000 to well over Rs 2 lakh for a decent 5.1.2 or 7.1.4 set plus sub, so a complete system of Rs 1.5 to 4 lakh is plausible.

### Quality ladder (worst to best for the real effect)
1. TV speakers or basic bar
2. Bar + sub + rear + up-firing drivers (simulated height)
3. Multi-speaker wireless system (Quad, Bar 9 with rears)
4. Receiver with discrete 5.1.2 speakers (first tier where height is real)
5. 7.1.4 or larger in a dedicated, calibrated, treated room (best at home)
6. A real cinema: dozens of speakers in arrays; home 7.1.4 approaches it for one listener but does not match it

Headphones are a different tool: binaural can give convincing height but depends on how well the HRTF fits the listener.

## 5. If we enter the market

Cinemas are the hardest: need a content pipeline from studios, cinema-grade certified hardware, exhibitor trust. Not realistic for a Python app on Windows.

Possible first niches (ideas to validate, not researched markets):
1. Live and installation work: clubs, theatres, planetariums, museums, art spaces.
2. Music production in India: lower-cost spatial mixing, ADM export to established workflows.
3. Education and research (documented, tested maths).
4. Headphone and laptop 3D for creators (no extra hardware).
5. Home enthusiasts and gaming rooms with discrete speakers.

Legal: do not use "Dolby" or "Atmos" names; check patents and any open immersive formats before committing.

## Sources (search results, Dec 2026)
- Dolby screen counts: boxofficepro.com "Dolby Surpasses 4,000 Dolby Atmos Screens"; news.dolby.com CinemaCon 2019; ZipDo / GitNux cinema sound statistics (global 219,954 screens, 8,700+ Atmos)
- India Atmos: prnewswire.com/in "more than 500 Dolby Atmos screens installed"; mediainfoline.com
- India screens: FICCI-EY 2026 via bollywoodhungama.com, forbesindia.com, indiantelevision.com; sacnilk.com
- PVR INOX screen counts: NSE filings (nsearchives.nseindia.com)
- Install costs: businessinsider.in (Delite 2014), entrepreneur.com (PVR Rs 40 crore), pro.harman.com (ABR Cinemas), issuu TheatreWorld 2017 (Melody, 16-channel option), filmexpos.com (licence upgrade), 91mobiles.com (Dolby Cinema India)
- Sony and receivers: smartprix.com, reliancedigital.in, digit.in (Yamaha launch), avstore.in, prohifi.in, indiamart.com
- Home market: studiomatrx.org (soundbar vs AVR guide), mysmartprice.com (Futuresource), euromonitor.com
