# YVR Weather for Kindle

A 1072 × 1448 grayscale weather display for Vancouver International Airport. I wanted to see how a front over the northeast Pacific related to conditions at YVR. Pairing the most recent airport report with an older map can tell a misleading story, so this project matches the two by the UTC hour printed on the chart.

![Historical example showing a surface chart of the northeast Pacific and the matching YVR observations](docs/example.png)

*20 December 2026, 12 UTC. This static example was rendered from archived public data and rotated for reading. The original chart comes from Environment and Climate Change Canada (ECCC). The crop, station marker and sidebar were added by this project.*

## Make a display image

Use Python 3.12 and an internet connection. DejaVu Sans is recommended for a consistent layout. Run these commands in the repository root, preferably in a virtual environment.

```sh
python -m pip install -r requirements.txt
python weather.py
```

On Windows, use `py` in place of `python` if needed. The local renderer reads public weather records and writes two files beside the script. It needs no cloud account, access token or Kindle.

| Output | Purpose |
| --- | --- |
| `kindle_yvr_weather.png` | Portrait file for a landscape screen. Rotate it 90° counterclockwise for desktop viewing. |
| `version.txt` | Analysis time in Unix seconds and the SHA-256 digest of the PNG. A reader can check this small file before downloading a new image. |

## Matching the data

1. Find the four Complete Northern Hemisphere surface analyses and read the printed UTC hour and date from each GIF. A chart marked 00Z can be newer than one marked 18Z.
2. Select the latest verified analysis. Crop around YVR with extra space over the Pacific to show approaching weather systems.
3. Match the station report to the same UTC hour and calculate changes against the report three hours earlier. If a matching temperature is unavailable, keep the previous output.
4. Render the chart and observations on one screen. The UTC timestamp identifies the analysis. The local display uses the project's fixed UTC−7 offset and custom PST label.

The sample illustrates an edge case. ECCC reported 2.8°C for temperature and 3°C for dew point at different precisions. The display retains both readings and limits the displayed temperature minus dew point to a minimum of 0.0°C.

## How the desk display runs

The public repository contains source code and a static example. There are no active workflows or deployment credentials here.

```mermaid
flowchart LR
    W[Public weather data] --> C[Cloud Run renderer]
    C --> S[Private image and manifest]
    W --> B[Backup renderer]
    S -->|Primary check| K[Kindle]
    B --> G[Private GitHub backup]
    G -->|If needed| K
    K -->|Verified image| D[E-ink display]
```

The cloud renderer prefers quality-checked SWOB station data. The independent Python renderer uses ECCC hourly observations and METAR pressure when available. The Kindle checks the manifest first and keeps the last verified image on a failed transfer. Its timer starts checks 3 hours and 15 minutes after each analysis and backs off after a missed update.

During an earlier seven-day trial, the Kindle displayed all 28 cycles. The primary supplied 26 images and the backup supplied two. The first scheduled check succeeded for 18 cycles. The other ten explain why both publication timing and battery use matter. These results describe the earlier dual-publisher trial.

## Explore the code

| Area | Entry point |
| --- | --- |
| Standalone renderer | [weather.py](weather.py) |
| Cloud rendering, validation and publication | [cloud/service](cloud/service) |
| Backup decision and generation | [fallback.py](fallback.py) |
| Inactive workflow template | [examples/weather.yml.example](examples/weather.yml.example) |
| Device sleep, wake, download and caching | [kindle/weather.sh](kindle/weather.sh) |
| Private configuration and testing | [Implementation notes](docs/implementation.md) |

## Data sources

- [ECCC surface analysis](https://weather.gc.ca/analysis/index_e.html)
- [ECCC hourly observations at YVR](https://weather.gc.ca/past_conditions/index_e.html?station=yvr)
- [ECCC Datamart](https://dd.weather.gc.ca/)
- [NOAA Aviation Weather Center](https://aviationweather.gov/data/api/)

This is an independent project. The timestamp reader depends on the current chart layout. If ECCC changes the footer or the image dimensions, the renderer can stop until the layout checks are updated.
