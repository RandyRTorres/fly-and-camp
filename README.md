# Fly & Camp

Pick a range of dates and see the cheapest weekend flights from South Florida (Fort Lauderdale, Palm Beach, Vero Beach, Melbourne, Orlando, Sanford) to wild, quiet off-grid campsites. Every campsite page has photos, what to expect, how to get there, dangers, rules and live National Weather Service alerts.

- `site/` is the static website, served by GitHub Pages.
- `scanner/` holds the fare scan, which uses Google Flights data through the `flights` Python package.
- `.github/workflows/update.yml` rescans fares every 6 hours and republishes the site.

Fares are snapshots and seats sell out, so tap through to Google Flights for the live price. Campsite rules change, so check fire bans and closures before you go.
