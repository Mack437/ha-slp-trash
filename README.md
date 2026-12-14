# St. Louis Park Trash for Home Assistant

Trash, recycling, organics, and yard waste pickups for St. Louis Park, MN
city collection, with holiday delays checked against the city.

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

- `sensor.next_garbage`, `sensor.next_recycling`, `sensor.next_organics`,
  `sensor.next_yard_waste` — next pickup date, with `days_until`,
  `regular_day`, `holiday_delay`, and `schedule_source` attributes.
- `calendar.trash_collection` — upcoming pickups (7 a.m. set-out).

## Install (HACS custom repository)

1. HACS -> three dots -> Custom repositories -> add this repo, type
   Integration.
2. Download "St. Louis Park Trash", restart Home Assistant.
3. Settings -> Devices & services -> Add Integration ->
   "St. Louis Park Trash". Pick your collection day and one date when
   recycling is collected.
