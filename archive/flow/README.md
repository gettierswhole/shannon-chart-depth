# Shannon flow archive

The site's own record of OPW river flows (discharge) on the Shannon and the rivers that join it between Lough Key and Lough Derg. It is kept by a GitHub Action (`.github/workflows/flows.yml`, script `tools/archive_flows.py`) with no AI in the loop. It is separate from the level archive one folder up and never changes it.

Flows are in cubic metres per second, exactly as OPW publish them. Nothing is computed, filled in or smoothed. Where OPW leave a daily mean blank (normal for recent provisional days), it is blank here too.

## Files

| File | What it holds | Updated |
|---|---|---|
| `log/YYYY-MM.csv` | Every 15-minute flow, logged as first seen, with the time it was logged. Never rewritten. | Daily |
| `flows_daily.csv` | One row per day, one column per station: OPW's daily mean. | Sundays |
| `flows_daily_long.csv` | One row per station per day: OPW's daily min, max and mean, each with its quality code. | Sundays |
| `stations.csv` | Each station: river, where it joins, whether OPW publish a flow there, whether it is on OPW's flow-station list, first and last day, days with a mean. | Sundays |

## Stations

Jamestown 26085 (Shannon), Mullagh 26019 (Camlin), Ballymahon 26021 (Inny), Athlone 26027 (Shannon), Derrycahill 26005, Bellagill 26007 and Ballinasloe Town 26354 (Suck), Ferbane 25006 (Brosna), Banagher 25017 (Shannon), Croghan 25021 (Little Brosna), Clarianna 25029 (Nenagh), Scarriff 25030 (Graney). A station where OPW publish no flow is listed in `stations.csv` with `has_flow = no` and has no data.

Banagher and Jamestown are often blank in summer: OPW cannot rate the flow while the sluices are partly shut. Carrick 26324 and Shannonbridge 26028 have no published flow and are not listed.

## Checks

A value below zero or above 2,000 m³/s, or with a negative OPW quality code, is not stored. If any station cannot be read during the Sunday rebuild, the daily files are left as they were, so no history is lost.

Source: OPW Hydro-Data, [waterlevel.ie/hydro-data](https://waterlevel.ie/hydro-data/), licensed CC BY 4.0. Contains Office of Public Works data.
