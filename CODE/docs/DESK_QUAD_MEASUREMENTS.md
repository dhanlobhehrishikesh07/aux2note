# Desk Quad: measurement sheet (OPTIONAL)

The plan (section 11) already gives calculated placement distances from manufacturer data and typical desk geometry, so nothing here is required. Measure only to refine the result.

Fill this in with a tape measure, then paste it (or the JSON copy in `presets/desk_quad_measurements.template.json`) into the next chat. Units: centimetres, degrees, deg C.

Origin = midpoint between your ears, seated normally. Forward (Y) = toward the screen, sideways (X) = to your right (use a minus sign for left), height = above the floor.

| ID | Measure | Value | Done |
|---|---|---|---|
| M1 | Ear height above floor (cm) | | |
| M2 | Altec LEFT satellite: forward (Y) / sideways (X, negative) / grille height (cm) | | |
| M3 | Altec RIGHT satellite: forward (Y) / sideways (X) / grille height (cm) | | |
| M4 | Casio speaker spacing, grille centre to grille centre (cm) | | |
| M5 | Casio distance behind your head to the line joining its two grilles (cm) | | |
| M6 | Casio grille height above floor (cm) | | |
| M7 | Casio orientation (circle one): KEYS toward you / BACK PANEL toward you (still open; can be changed later in the app) | | |
| M8 | Room temperature (deg C) | | |
| M9 | Distance of each speaker to the nearest wall (cm): FL / FR / RL / RR | | |
| M10 | Subwoofer position (note) | | |
| M11 | Altec cable length, satellite to sub (cm) | | |
| M12 | Level sliders you settled on after T4 / T10 (dB): Common / Altec / CTK. Start: 0 / -4.8 / 0 | | |

## How to measure

1. Sit the way you normally sit and mark the point between your ears on the floor (plumb line or just hold the tape at ear level).
2. Stretch a string between the two speakers of a pair. Its midpoint must be on your centre line; measure from your head to the string for the distance, and half the string length for the spacing.
3. Measure to the middle of the grille, not the box edge.
4. Level the Casio so both grilles are the same distance from you (within 1 cm).
5. Write every number down before moving anything.

## After measuring

- Rear azimuth = 180 - atan( (M4/2) / M5 ) degrees. Example: M4 = 60, M5 = 70 gives 157 degrees.
- Front half-angle = atan( (front spacing/2) / front distance ).
- Rectangle preset: set the Altec spacing equal to M4 and the Altec distance equal to M5.
