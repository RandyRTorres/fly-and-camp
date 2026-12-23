# Fly & Camp

Pick a range of dates and see the cheapest weekend flights from South Florida (Fort Lauderdale, Palm Beach, Vero Beach, Melbourne, Orlando, Sanford) to wild, quiet off-grid campsites. Every campsite page has photos, what to expect, how to get there, dangers, rules and live National Weather Service alerts.

- `site/` is the static website, served by GitHub Pages.
- `scanner/` holds the fare scan, which uses Google Flights data through the `flights` Python package.
- Fares are rescanned three times a day by a scheduled job outside GitHub, which pushes `site/data/fares.json`. `.github/workflows/update.yml` republishes the site on every push and sends cheap-weekend alerts when the fares change.

Fares are snapshots and seats sell out, so tap through to Google Flights for the live price. Campsite rules change, so check fire bans and closures before you go.
