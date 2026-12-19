# St. Louis Park Trash for Home Assistant

Trash, recycling, organics, and yard waste pickups for St. Louis Park, MN
city collection, with holiday delays checked against the city. Also tracks
whether garbage/recycling carts were put out and actually picked up,
marked by an external watcher (for example a driveway-camera vision
automation).

## How it works

- Polls the city's [Collection Schedule](https://www.stlouisparkmn.gov/Services/Garbage-and-Recycling/Collection-Schedule)
  page every 12 hours and parses the official holiday table.
- Applies the city rule: if one of the six major holidays (New Year's Day,
  Memorial Day, Independence Day, Labor Day, Thanksgiving, Christmas Day)
  falls on a weekday, collection on/after it that week is delayed one day.
  Weekend holidays cause no delay.
- If the city page can't be fetched or parsed, falls back to computing
  those six holidays, so sensors keep working.
- Garbage and organics weekly, recycling every other week, yard waste
  weekly April-November, all on your collection day.

## Entities

Entity IDs below are what Home Assistant generates from the device name
("St. Louis Park Trash") plus the entity name; rename them freely.

- `sensor.st_louis_park_trash_next_garbage`,
  `sensor.st_louis_park_trash_next_recycling`,
  `sensor.st_louis_park_trash_next_organics`,
  `sensor.st_louis_park_trash_next_yard_waste` — next pickup date, with
  `days_until`, `regular_day`, `holiday_delay`, and `schedule_source`
  attributes.
- `binary_sensor.st_louis_park_trash_garbage_picked_up`,
  `binary_sensor.st_louis_park_trash_recycling_picked_up` — on only on
  the collection day a pickup was marked for; auto-reset the next day.
  Attributes: `collection_date`, `detected_at`, `last_detected_at`,
  `last_collection_date`, `marked_picked_up`, `source`, `camera_entity`,
  `check_time`, `garbage_check_time`, `recycling_check_time`.
- `binary_sensor.st_louis_park_trash_garbage_cart_out`,
  `binary_sensor.st_louis_park_trash_recycling_cart_out` — on when the
  cart was verified at the curb for the upcoming/current collection
  (night-before or morning-of check); auto-reset after that collection
  date passes. Attributes: `collection_date`, `detected_at`,
  `last_detected_at`, `last_collection_date`, `verified_out`
  (`true` = verified at curb, `false` = verified NOT out, `null` =
  not checked yet for this collection), `source`, `camera_entity`,
  `helper_entity`, `carts_out_night_check_time`,
  `carts_out_morning_check_time`.
- `calendar.st_louis_park_trash_trash_collection` — upcoming pickups
  (7 a.m. set-out).

## Pickup detection

The integration does not run vision itself. Point it at the camera that
sees your carts and set the times pickup should be confirmed by
(Settings -> Devices & services -> St. Louis Park Trash -> Configure;
default: 18:00, an end-of-day missed-pickup check; detection itself runs all day). A watcher — an automation, a
camera snapshot checked by a vision model, a person tapping a dashboard
button — then calls:

```yaml
action: slp_trash.mark_picked_up
data:
  waste_type: recycling   # or garbage
  picked_up: true         # optional, default true; false = checked, not collected
  detected_at: "2026-12-18T12:02:00-06:00"  # optional, default now
  source: camera          # optional, default "service"
```

The mark belongs to the collection date of `detected_at` (today if today
is a pickup day for that type, otherwise the most recent past pickup
within one collection interval). The binary sensor reads on for that
collection day only and turns off the next day; the mark is persisted
across restarts and `last_detected_at` is kept. A typical automation:
on collection day at the check time, if the picked-up sensor is still
off, notify that the cart may have been missed.

`slp_trash.reset_pickups` clears stored pickup marks (optional
`waste_type` to clear only one; carts-out state is kept).

## Carts-out detection

Same watcher, earlier question: were the carts put out in the first
place? Set the check times in Configure (defaults: night before
21:00, morning of 06:30). At each check the watcher looks at the cart
camera and calls:

```yaml
action: slp_trash.mark_cart_out
data:
  waste_type: garbage    # or recycling
  out: true              # optional, default true; false = verified NOT out
  detected_at: "2026-12-17T21:00:00-06:00"  # optional, default now
  source: camera         # optional, default "service"
```

Collection-date semantics: an evening check the day before a pickup
belongs to tomorrow's collection, a morning-of check belongs to
today's, and an earlier check belongs to the next pickup within one
collection interval. The cart-out sensor reads on from verification
until that collection date passes, then auto-resets; the mark is
persisted across restarts. A typical automation: at the night-before
check time, if a cart due tomorrow has `verified_out` false/null,
notify to put it out; same at the morning check as a last chance.

### Helper mirroring (for watchers that cannot call the service)

If the watcher can only toggle `input_boolean` helpers — for example a
service bridge whose allowlist includes `input_boolean` but not
`slp_trash` — create helpers (e.g. `input_boolean.garbage_picked_up`,
`input_boolean.recycling_picked_up`, `input_boolean.garbage_cart_out`,
`input_boolean.recycling_cart_out`) and select them in Configure. Then:

- Turning a picked-up helper on (collection day) marks that type
  picked up, with `source: helper`; turning it off records
  not-picked-up.
- Turning a cart-out helper on marks that cart verified out (an
  evening toggle belongs to tomorrow's collection, a morning toggle
  to today's); turning it off the same day records verified not-out.
- `slp_trash.mark_picked_up` / `mark_cart_out` / `reset_pickups` also
  turn the matching helper on/off, so both paths stay in sync.
- The integration turns all helpers off at midnight. A picked-up
  helper left on from a previous day does not count as today's
  pickup, and a cart-out helper left on from before last night does
  not count as verified out; the stored record carries cart-out
  state past the midnight helper reset into collection morning.
- The binary sensors follow their helpers in addition to
  service-marked state.

## Install (HACS custom repository)

1. HACS -> three dots -> Custom repositories -> add this repo, type
   Integration.
2. Download "St. Louis Park Trash", restart Home Assistant.
3. Settings -> Devices & services -> Add Integration ->
   "St. Louis Park Trash". Pick your collection day and one date when
   recycling is collected. Optionally pick the cart camera, pickup
   check times, and carts-out check times; all can also be set later
   via Configure.
