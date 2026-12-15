# Changelog

Generated from the commit history by `scripts/changelog.sh`; see [AGENTS.md](AGENTS.md). Dependency bumps,
documentation, tests and translations that accompany a change are not listed.

## [Unreleased]

### Added

- **ui:** show evcc's grid price and what the home price is for (#98)
- **evcc:** read evcc's current grid price for display (#98)
- **ui:** say so when a date filter gets a date that does not exist (#99)
- **ui:** show the balance under the Trips total (#99, #100)
- **api:** balance the Trips total against the charges (#99, #100)
- **ui:** say where a trip's price comes from and how the Trips total relates to charges (#100)
- **api:** the trips list says what the charges of the same days cost (#100)
- **prices:** trips and parked loss cost what the energy in the battery cost (#100)

### Fixed

- **charges:** a charge that only touches a rise no longer hides it (#99)

## [0.6.2] - 2026-12-14

### Added

- **demo:** cheaper home times for the last three weeks (#94)
- **ui:** cheaper home times on Charge prices and the charge detail (#94)
- **api:** /api/prices/offpeak for the cheaper home times (#94)
- **prices:** cheaper home times and their history (#94)

## [0.6.1] - 2026-12-07

Maintenance and documentation only.

## [0.6.0] - 2026-12-04

### Added

- **demo:** simulate the API 1.3.0 operations
- **web:** add the maximum current control and S-PIN requirement
- **commands:** set the charging current, honour the car's requiresSpin
- **api:** map setChargingCurrent and requiresSpin (API 1.3.0)

### Fixed

- **web:** label the reported charging current

## [0.5.5] - 2026-12-03

### Added

- **mqtt:** publish "Probably asleep" to Home Assistant (#80)
- **evcc:** trust evcc's wallbox over a silent "charging" report at home (#80)
- **poller:** optionally wake a car stuck in "charging" (#80)
- **commands:** wake up the car by sending its own charge mode again (#80)
- **poller:** recognise a car that fell asleep with an active state (#80)

### Fixed

- **recorder:** count a sleeping car's repeated report once (#80)

## [0.5.4] - 2026-12-02

### Added

- **place:** a price history card on the place detail
- **places:** ask from when a changed place price applies
- **api:** place price history endpoints and price_from on save
- **places:** a changed rate is a dated point, not an overwrite
- **pricing:** price a place's rate by date, like the tariff and fuel
- **schema:** a place_price_history table for a place's dated rate

### Changed

- **dates:** move utcOfLocalDate to lib/dates.js
- **prices:** share the price point date check as checked_date()
- **chargestate:** keep the charge-state labels in one place
- **places:** one helper for a place's shown name
- **dates:** one helper for a local YYYY-MM-DD day
- **charge:** drop an unused distance helper
- **prices:** one way to pick the price of a date
- **costs:** one rule for which tariff field prices a charge
- **stats:** read every trip and charge once per Statistics or Fuel load
- **store:** one transaction helper for writes that belong together

### Fixed

- **costs:** price every charge with its place's rate of that date
- **phev:** repair readings that stored the petrol engine's level as battery SoC
- **phev:** never take the petrol engine's level as battery SoC; a missing charging part is unknown
- **trip:** call the trip's price card "Price override for this trip"
- **demo:** show a failed test in the example webhook's delivery log
- **overview:** show a quick control's new state until the car confirms
- **activity:** keep the open text list and focus across poll ticks
- **dashboard:** close dialogs when the page changes
- **battery:** open the page when session storage is blocked
- **dashboard:** refresh pages, keep cars apart and survive blocked storage
- **demo:** no login and no network requests in demo mode
- **battery:** charging efficiency and capacity from measured charges only
- **places:** keep place writes atomic and the place page linear
- **import:** write a trip import as one transaction
- **merge:** keep fuel and imported cost when trips are merged or split
- **prices:** a Prices save that keeps the fuel price records no point
- **settings:** refuse a home coordinate that is not a real position
- **mqtt:** ignore retained commands and forget a removed car
- **poller:** back off when a reading cannot be saved
- **budget:** wait for Škoda's window while its header is trusted
- **budget:** trust Škoda's quota header when it allows more than the ledger

## [0.5.3] - 2026-12-01

### Added

- **prices:** a price history page with dated changes (#73)
- **charges:** a charge can carry its own price per kWh (#73)
- **trips:** a trip can carry the price it was driven at (#73)
- **prices:** expose and edit the price timeline (#73)
- **prices:** resolve every cost at the timestamp of its event (#73)
- **costs:** price a trip and a charge with an optional manual price (#73)
- **prices:** every price change appends a point and moves the current price (#73)
- **prices:** a request-scoped book that prices each event at its own time (#73)
- **prices:** a price timeline whose points are read at an event's time (#73)

### Fixed

- **prices:** a dated change becomes the current price once its day has come (#73)
- **prices:** the seeded 1970 point can be edited while it keeps its date (#73)
- **charges:** explain a charge with the price of its date (#73)
- **prices:** a dated change starts at the beginning of its local day (#73)

## [0.5.2] - 2026-12-01

### Added

- **evcc:** price home charges by solar share, basic charge control, and energy manager pauses (#72)

### Fixed

- **charges:** saving the battery capacity recalculates charges read off the battery level (#69)
- **static:** revalidate static files so an update reaches the browser

## [0.5.1] - 2026-11-30

### Added

- Add a home-screen icon for iOS

## [0.5.0] - 2026-11-30

### Added

- **export:** a Fuel used column carries the trip's fuel amount exactly (#58)
- **fuel:** consumption, monthly table and AdBlue on the Fuel page (#58)
- **overview:** car-reported total range and capabilities from the profile (#58)
- **trip:** flag a refuel and stop converting fuel amounts to miles (#58)
- **dashboard:** capability-aware prices and settings (#58)
- **dashboard:** add the Fuel page (#58)
- **dashboard:** fuel and total range on overview, trip detail and trip list (#58)
- **dashboard:** capability navigation, route guards and Statistics tabs (#58)
- **ha:** publish Home Assistant entities by vehicle capability (#58)
- **export:** fill fuel columns and round-trip fuel used in the trip CSV (#58)
- **demo:** PHEV and diesel demo cars with DEMO_CARS=3 (#58)
- **api:** expose the profile, fuel settings and the fuel endpoint (#58)
- **stats:** fuel aggregates and a PHEV electric range projection (#58)
- **costs:** split trip cost into electricity and fuel (#58)
- **recorder:** record fuel used and an energy basis for PHEV and fuel trips (#58)
- **normalise:** keep electric range and car-reported total range apart (#58)
- **profile:** derive and cache a vehicle capability profile (#58)

### Changed

- **dashboard:** one pure capability gate with unit tests (#58)
- **analytics:** drop a check for a drivetrain that does not exist (#58)

### Fixed

- **dashboard:** fuel units follow the car and the distance setting (#58)
- **ha:** announce fuel sensors in the car's fuel unit (#58)
- **api:** battery capacity errors keep their translated messages (#58)
- **recorder:** a BEV trip without a SoC drop stays 0 kWh (#58)
- **stats:** fuel without a price makes the cost unknown, not zero (#58)
- **demo:** the weekly pre-heat no longer vanishes on Monday mornings

## [0.4.0] - 2026-11-28

### Added

- Support Škoda API 1.2.0: charging errors and vehicle-dependent heater fields (#54)
- Add Czech (cs) as a dashboard and landing-page language (#50)

### Changed

- Map: focusing an item fits the item, not the car's position (#51)

### Fixed

- **trips:** a Mate export re-imports exactly and never rewrites stored trips (#55)
- **trips:** export fuel cars in the app's PHEV layout too (#55, #11)
- **trips:** the CSV export is the MyŠkoda layout, so it imports back (#55)
- **dashboard:** a tab left open for days stays responsive and honest
- **costs:** raise price caps so higher-denomination currencies fit

## [0.3.0] - 2026-11-27

### Added

- **i18n:** offer Hungarian, Turkish and Ukrainian
- **i18n:** Hungarian, Turkish and Ukrainian catalogs
- **i18n:** offer Catalan, Spanish, French and Italian
- **i18n:** Catalan, Spanish, French and Italian catalogs
- **i18n:** offer the five new languages
- **i18n:** Danish, Swedish, Dutch, Norwegian and Finnish catalogs
- **i18n:** translator brief, assembly and lint
- **import:** accept the PHEV trip export layout (#11)
- **i18n:** choose the language from a dropdown
- **i18n:** translate status and result messages
- **i18n:** send backend refusals as templates
- **i18n:** list languages from the backend
- **i18n:** load catalogs with placeholders, plurals and context
- **webhooks:** add the Automation card and a demo webhook
- **webhooks:** add the webhook API
- **webhooks:** store, sign and deliver webhooks with retries
- **mqtt:** add place, parked loss, range, capacity and quality entities
- **mqtt:** publish one topic per value and an event topic
- **automation:** return and dispatch the events of each reading
- **insight:** add charging and driving insight, projected range and parked pagination

### Changed

- Demo: show a real Škoda render for the demo car
- Accessibility: verified contrast, level-one heading, 24 px targets (#20) (#30)
- **i18n:** rebuild pieced-together sentences
- **i18n:** translate formats and API values through t()
- **i18n:** move all German into one catalog

### Fixed

- **i18n:** repair quoted column labels and grammar in fr, es, it, ca
- **i18n:** correct quoted labels and wording in hu, tr and uk
- **i18n:** match part files without a RegExp built from the argument
- **i18n:** load catalogs on older Safari; review follow-ups
- **i18n:** remove what would be wrong in another language
- **i18n:** fall back to English throughout when a catalog fails
- **i18n:** check plural forms with the registered locale
- **i18n:** repair the German distance and statistics sentences
- **i18n:** import status words, plural and coverage gaps from review

## [0.2.0] - 2026-11-27

### Added

- **activity:** show the timeline, parked loss and the Overview parked card
- **quality:** show the data-quality card on the System page
- **quality:** report data problems, repair them safely and mark them reviewed
- **activity:** build the day timeline and measure parked loss
- edit the home place from the prices page
- show named places and clusters on the map
- show a place with its visits and charges
- add the places page
- cluster crowded maps and fall back to plain pins
- return named places and a limit from the map endpoint
- expose places over the dashboard API
- keep trip and charge place links up to date
- price charges with the rate of their place
- match trips and charges to named places
- add geofences and seed home from the saved tariff

### Fixed

- **demo:** seed a history that looks like a real car
- align the map days and the home mirror
- guard the home place against partial coordinates
- keep the map focus on the chosen item
- let the places form pick a new point
- keep the legacy map circle click-through
- show the cost basis in place detail charges
- publish the place-based last charge cost
- count a visit until the next trip starts
- **ui:** add space between the estimate note and the battery bar

## [0.1.4] - 2026-11-25

### Changed

- **settings:** one accessor for the settings table
- **api:** split the two god-functions into routers, a context and a cloud object

### Fixed

- **ui:** let the system tabs fit a phone and teach the fit check about scrollers
- **ui:** trap focus in the dialog and derive the router from one page table
- **setup:** build the setup page with h() and the shared design tokens

## [0.1.3] - 2026-11-24

### Fixed

- **charges:** handle gaps in the readings during a charge (#9)

## [0.1.2] - 2026-11-24

### Fixed

- **release:** show the release's version in the app, however it was made

## [0.1.1] - 2026-11-24

### Added

- **unraid:** add an Unraid template, Compose file and guide
- **ui:** add the system page with capabilities, API calls, diagnostics
- **ui:** add the settings page
- **ui:** add the control page for the car's remote commands
- **ui:** add battery, statistics, map and events pages
- **ui:** add charge pages and the prices page
- **ui:** add trip list, trip detail and CSV import pages
- **ui:** add the overview page with car picture and live status
- **ui:** add the dashboard shell, design system and translations
- **demo:** add a demo mode with a fictional Enyaq
- **web:** add the web app with first-run setup, sign-in and data API
- **mqtt:** publish cars to Home Assistant via MQTT Discovery
- **auth:** add the dashboard login and a CLI password reset
- **import:** import the trip history exported by the MyŠkoda app
- **capabilities:** derive what the car supports from the API
- **poller:** poll adaptively within the budget and run commands
- **stats:** compute costs and statistics from the user's tariff
- **trips:** merge trips that a short stop split apart
- **recorder:** derive trips, charges and events from snapshots
- **normalise:** turn API answers into snapshots and sections
- **storage:** add the SQLite schema, section store and secret box
- **commands:** add validated remote commands from the API contract
- **budget:** track the request budget of each car
- **client:** add a client for the official MyŠkoda Public API

### Fixed

- **security:** check e-mail addresses without a regex (CodeQL alert 1)
- **security:** resolve the open CodeQL code-scanning alerts
- **demo:** never seed history ahead of the clock
- **docker:** forward the documented environment variables to the container
- **ui:** show the configured polling interval in trip and statistics hints

[Unreleased]: https://github.com/steffenr/skoda-mate/compare/v0.6.2...HEAD
[0.6.2]: https://github.com/steffenr/skoda-mate/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/steffenr/skoda-mate/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/steffenr/skoda-mate/compare/v0.5.5...v0.6.0
[0.5.5]: https://github.com/steffenr/skoda-mate/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/steffenr/skoda-mate/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/steffenr/skoda-mate/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/steffenr/skoda-mate/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/steffenr/skoda-mate/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/steffenr/skoda-mate/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/steffenr/skoda-mate/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/steffenr/skoda-mate/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/steffenr/skoda-mate/compare/v0.1.4...v0.2.0
[0.1.4]: https://github.com/steffenr/skoda-mate/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/steffenr/skoda-mate/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/steffenr/skoda-mate/compare/0.1.1...v0.1.2
[0.1.1]: https://github.com/steffenr/skoda-mate/releases/tag/0.1.1
