# YVR Weather for Kindle

A 1072 × 1448 grayscale weather display for Vancouver International Airport. I wanted to see how a front over the northeast Pacific related to conditions at YVR. Pairing the most recent airport report with an older map can tell a misleading story, so this project matches the two by the UTC hour printed on the chart.

![Historical example showing a surface chart of the northeast Pacific and the matching YVR observations](docs/example.png)

*Historical example · 20 December 2026 at 12:00 UTC. Surface analysis and hourly observations from Environment and Climate Change Canada (ECCC). CYVR METAR pressure via the NOAA Aviation Weather Center. The project cropped the chart, marked YVR, added the sidebar and rotated the image for reading. [Data sources and reuse terms](THIRD_PARTY_NOTICES.md).*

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

## Reading the display safely

The timestamp under YVR is the chart's valid time. Publication, download and screen refresh can occur hours later. If a download fails, the Kindle can keep showing an older image. Check the UTC date and hour before interpreting the display.

This personal project is intended for weather observation and learning. For flight planning, navigation, emergency response or severe weather decisions, consult current official forecasts, warnings and operational services. A change to the source layout can prevent the renderer from reading a new chart.

## License and data sources

Copyright © 2026 Skylar Gong.

The original code and documentation are available under the [MIT License](LICENSE). You may use, modify, distribute and sell the software. Include the copyright and permission notices in copies or substantial portions of the software. The software is provided without warranty.

The weather chart and station observations in [the sample image](docs/example.png) retain their own source terms. See [Third-party notices](THIRD_PARTY_NOTICES.md) for attribution, modifications and guidance on sharing a rendered image.

| Provider | Material used |
| --- | --- |
| Environment and Climate Change Canada | [Surface analyses](https://weather.gc.ca/analysis/index_e.html), [hourly airport observations](https://weather.gc.ca/past_conditions/index_e.html?station=yvr) and [Datamart station observations](https://dd.weather.gc.ca/) |
| NOAA Aviation Weather Center | [CYVR METAR reports](https://aviationweather.gov/data/api/) for sea-level pressure |

## Running your own installation

The local renderer writes files on your computer. It requires no paid cloud account. The optional cloud and device components are reference implementations. This repository supplies no hosted weather feed, cloud credentials or access to the author's infrastructure.

If you deploy the service, use your own accounts and credentials. You control the schedules, access permissions and storage retention, and you are responsible for any charges. Keep tokens, device files, logs and signed download links out of public repositories. See [Implementation notes](docs/implementation.md) for the configuration details.
