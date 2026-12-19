# St. Louis Park Trash for Home Assistant

Trash, recycling, organics, and yard waste pickups for St. Louis Park, MN
city collection, with holiday delays checked against the city. Also tracks
whether garbage/recycling were actually picked up, marked by an external
watcher (for example a driveway-camera vision automation).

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

`slp_trash.reset_pickups` clears stored marks (optional `waste_type` to
clear only one).

### Helper mirroring (for watchers that cannot call the service)

If the watcher can only toggle `input_boolean` helpers — for example a
service bridge whose allowlist includes `input_boolean` but not
`slp_trash` — create two helpers (e.g. `input_boolean.garbage_picked_up`
and `input_boolean.recycling_picked_up`) and select them in Configure.
Then:

- Turning a helper on (collection day) marks that type picked up, with
  `source: helper`; turning it off records not-picked-up.
- `slp_trash.mark_picked_up` / `reset_pickups` also turn the helper
  on/off, so both paths stay in sync.
- The integration turns helpers off at midnight, and a helper left on
  from a previous day does not count as today's pickup.
- The binary sensor follows the helper in addition to service-marked
  state, but only on a collection day for that type.

## Install (HACS custom repository)

1. HACS -> three dots -> Custom repositories -> add this repo, type
   Integration.
2. Download "St. Louis Park Trash", restart Home Assistant.
3. Settings -> Devices & services -> Add Integration ->
   "St. Louis Park Trash". Pick your collection day and one date when
   recycling is collected. Optionally pick the cart camera and pickup
   check times; both can also be set later via Configure.
