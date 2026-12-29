# Weather data and third-party notices

The [MIT License](LICENSE) covers the original software and documentation in this project. Weather charts, observations, external services, dependencies, fonts and trademarks have their own terms. This project makes no ownership claim over the source weather information.

## What appears in the example

[The sample display](docs/example.png) combines a historical surface analysis and observations for Vancouver International Airport (YVR / CYVR) at **12:00 UTC on 20 December 2026**. The three-hour changes use observations from 09:00 UTC. The linked weather pages update over time and may now show different reports.

| Part of the display | Source | Processing by this project |
| --- | --- | --- |
| Surface analysis | Environment and Climate Change Canada (ECCC), Canadian Meteorological Centre, [Complete Northern Hemisphere analysis](https://weather.gc.ca/analysis/index_e.html) | Read the printed date and UTC hour, crop around Vancouver, scale to grayscale, adjust contrast and mark the approximate station location. |
| Airport conditions | ECCC, [Vancouver International Airport hourly observations](https://weather.gc.ca/past_conditions/index_e.html?station=yvr) | Select the matching UTC hour, format the readings and calculate changes over three hours. |
| Sea-level pressure | CYVR METAR reports retrieved through the [NOAA Aviation Weather Center API](https://aviationweather.gov/data/api/) | Use the reported sea-level pressure in hPa and compare it with the value three hours earlier. |

The project adds the sidebar, local time label and temperature–dew point spread. It floors the displayed spread at zero when the reported dew point exceeds the temperature. The example is rotated for desktop reading. It is an independent adaptation, not an official weather chart.

Other renders can use different sources. The cloud renderer also reads [ECCC Datamart](https://dd.weather.gc.ca/) SWOB observations. It checks station identity, observation time and quality flags. If a matching pair of sea-level pressure observations is unavailable, the display can use the hourly pressure field and label it **PRESSURE**.

## Canada

**Data Source: Environment and Climate Change Canada**

Contains information licenced under the Data Server End-use Licence of Environment and Climate Change Canada.

- For ECCC data services, see the [ECCC Data Services End-use Licence](https://eccc-msc.github.io/open-data/en/licence/) and [MSC Open Data Services Usage Policy](https://eccc-msc.github.io/open-data/en/usage-policy/).
- For content obtained from Government of Canada web pages, see the [Government of Canada terms and conditions](https://www.canada.ca/en/transparency/terms.html) and any terms attached to the individual product. Check the applicable reproduction terms before commercial redistribution.
- Preserve any required credits to other contributors. The software licence does not grant permission to use government identifiers, logos or third-party material.

## United States and international observations

The NOAA Aviation Weather Center distributes reports from stations around the world. The station identifier for this project is CYVR. Receipt through a US service does not by itself determine the rights in an originating station's report.

Review the [Aviation Weather Center API guidance](https://aviationweather.gov/data/api/) and the [National Weather Service disclaimer and reuse terms](https://www.weather.gov/disclaimer). The project claims no copyright over public-domain NWS material. Identify any changes you make and avoid presenting adapted material as an official product.

## Sharing a generated image

The chart crop can omit the original attribution. If you share the PNG separately, include the applicable source credits and links with it. Identify the UTC analysis time and any modifications. Check which observations your render actually used before copying the example credit below.

> Surface analysis and hourly observations from Environment and Climate Change Canada. CYVR METAR pressure via NOAA Aviation Weather Center. Analysis valid 20 December 2026 at 12:00 UTC. Cropped, annotated and formatted for e-ink by YVR Weather for Kindle. [Source links and terms](https://github.com/skylar-x-gong/yvr-weather-display/blob/main/THIRD_PARTY_NOTICES.md).

## Software and services

The local renderer uses [Pillow](https://pillow.readthedocs.io/) and [lxml](https://lxml.de/). The optional worker has a separate [dependency list](cloud/service/requirements.txt). Review the licences and notices for the versions, fonts and base images you distribute, especially if you publish a container or a modified bundle.

Kindle, GitHub and Google Cloud are named to describe compatibility and deployment options. This independent project has no affiliation with or endorsement from the platform operators or weather agencies. Each external service remains subject to its own access rules, usage limits and pricing.
