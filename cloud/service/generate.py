"""Read ECCC observations for a verified UTC chart and build a lossless PNG."""
import time
import hashlib
from urllib.error import HTTPError, URLError
from http.client import IncompleteRead
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from lxml import etree
from PIL import Image
from PIL.PngImagePlugin import PngInfo
import weather as w

UTC = timezone.utc


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def get(url):
    for attempt in range(2):
        try:
            return _request(url)
        except HTTPError as error:
            if error.code not in (502, 503, 504) or attempt:
                raise
        except (TimeoutError, ConnectionError, URLError, IncompleteRead):
            if attempt:
                raise
        time.sleep(1)


def _request(url):
    req = Request(url, headers={"User-Agent": "WeatherDisplay/2.2", "Cache-Control": "no-cache"})
    with urlopen(req, timeout=6) as res:
        data = res.read(5000001)
        if len(data) > 5000000:
            raise ValueError("Unexpected response size")
        return data, res.headers.get("Last-Modified")


def swob_url(t):
    return (f"https://dd.weather.gc.ca/{t:%Y%m%d}/WXO-DD/observations/swob-ml/"
            f"{t:%Y%m%d}/CYVR/{t:%Y-%m-%d-%H%M}-CYVR-MAN-swob.xml")


def swob(raw, t):
    root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True))
    fields = {e.get("name"): e for e in root.iter("{*}element")}
    def value(name):
        return fields[name].get("value", "")
    if (value("icao_stn_id") != "CYVR" or value("clim_id") != "1108395" or
            datetime.fromisoformat(value("date_tm").replace("Z", "+00:00")) != t):
        raise ValueError("SWOB station or UTC mismatch")
    out = {}
    for key, name, unit, low, high in [
            ("temp", "air_temp", "°C", -90, 60), ("dew", "dwpt_temp", "°C", -100, 60),
            ("rh", "rel_hum", "%", 0, 100), ("slp", "mslp", "hPa", 850, 1100)]:
        e = fields.get(name)
        if e is None or e.get("uom") != unit or not e.xpath(
                './*[local-name()="qualifier" and @name="qa_summary" and @value="100"]'):
            continue
        try:
            number = float(value(name))
        except ValueError:
            continue
        if low <= number <= high:
            out[key] = number
    return out


def observations(t, log, fetch=get):
    earlier = t - timedelta(hours=3)
    with ThreadPoolExecutor(3) as pool:
        past = pool.submit(fetch, w.PAST)
        files = {u: pool.submit(fetch, swob_url(u)) for u in (t, earlier)}
        reports = w.eccc_reports(past.result()[0])
        if t not in reports:
            raise ValueError("Hourly report unavailable for this UTC cycle")
        slp = {}
        for u, future in files.items():
            row = reports.get(u, {})
            tag = "current" if u == t else "previous"
            log[tag+"_web"] = row.copy()
            try:
                values = swob(future.result()[0], u)
            except (OSError, ValueError, KeyError, etree.XMLSyntaxError) as exc:
                log[tag+"_fallback"] = str(exc)[:180]
                values = {}
            log[tag+"_swob"] = values
            if "slp" in values:
                slp[u] = values["slp"]
            use = all(k in values for k in ("temp", "dew", "rh"))
            if use:
                row.update({k: values[k] for k in ("temp", "dew", "rh")})
                reports[u] = row
            log[tag+"_source"] = "SWOB" if use else "ECCC hourly"
    obs = reports[t]
    if obs.get("temp") is None:
        raise ValueError("No matching temperature")
    if obs.get("dew") is not None:
        log["raw_spread_c"] = round(obs["temp"]-obs["dew"], 3)
        log["spread_clamped"] = log["raw_spread_c"] < 0
    log["pressure_source"] = "SWOB"
    if len(slp) < 2:
        try:
            slp = w.metar_pressures(fetch(w.METAR)[0])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            slp = {}
        log["pressure_source"] = "METAR" if t in slp and earlier in slp else "ECCC hourly"
    log["observation_utc"] = t.isoformat()
    return w.format_rows(t, obs, reports.get(earlier, {}), slp)


GIF = dict(zip(("00","06","12","18"), ("947","951","935","941")))


def chart(t, log, fetch):
    cycle = t.strftime("%H")
    direct = "https://weather.gc.ca/data/analysis/" + GIF[cycle] + "_100.gif"

    def read(url):
        if urlparse(url).hostname != "weather.gc.ca" or urlparse(url).scheme != "https":
            raise ValueError("Unexpected chart host")
        log["url"] = url
        raw, modified = fetch(url)
        if not raw.endswith(b";"):
            raise OSError("Missing GIF trailer")
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            stamp = w.chart_time(im, cycle)
            log["printed_utc"] = stamp.isoformat()
            if stamp < t:
                return None
            if stamp != t:
                raise ValueError("Unexpected later chart")
            log["detected"] = now()
            return raw, modified, w.crop_map(im.convert("L"))

    log["route"] = "direct"
    try:
        pair = read(direct)
    except (OSError, ValueError, IncompleteRead, SyntaxError) as exc:
        log["direct_error"] = str(exc)[:160]
        # A damaged download is recoverable even when the index is offline.
        if not isinstance(exc, (URLError, TimeoutError, ConnectionError)):
            try:
                pair = read(direct)
            except (OSError, ValueError, IncompleteRead, SyntaxError):
                pass
            else:
                if pair is not None:
                    return pair
    else:
        if pair is not None:
            return pair
        # Check for changed links at five-minute intervals and on late checks.
        age = int(time.time() - t.timestamp())
        if age < 13200 and age // 60 % 5:
            return None
        try:
            link = w.chart_links(fetch(w.INDEX)[0])[cycle]
        except (OSError, ValueError, KeyError, IncompleteRead) as exc:
            log["index_error"] = str(exc)[:160]
            return None
        if link == direct:
            return None
        log["route"] = "remapped"
        return read(link)
    log["route"] = "index"
    link = w.chart_links(fetch(w.INDEX)[0])[cycle]
    return read(link)


def generate(t, log, fetch=get):
    def timed(url):
        start = time.monotonic()
        event = {"url":url}
        try:
            return fetch(url)
        except Exception as exc:
            event["error"] = type(exc).__name__
            raise
        finally:
            event["ms"] = round((time.monotonic()-start)*1000)
            log.setdefault("requests", []).append(event)

    log["stage"] = "chart"
    pair = chart(t, log, timed)
    if pair is None:
        return None
    raw, modified, tile = pair
    log["chart_sha256"] = hashlib.sha256(raw).hexdigest()
    log["last_modified"] = None
    if modified:
        try:
            m = parsedate_to_datetime(modified).astimezone(UTC)
            if t <= m <= datetime.now(UTC):
                log["last_modified"] = m.isoformat()
        except (ValueError, TypeError, OverflowError):
            pass
    log["stage"] = "observations"
    rows = observations(t, log, timed)
    log["stage"] = "render"
    log["weather_ready"] = now()
    meta = PngInfo()
    for key, value in {"RenderVersion": w.RENDER_VERSION, "AnalysisUTC": t.isoformat(),
                       "ObservationUTC": t.isoformat(), "DewSource": log["current_source"]}.items():
        meta.add_text(key, value)
    buf = io.BytesIO()
    w.render(tile, t, rows).save(buf, "PNG", pnginfo=meta)
    data = buf.getvalue()
    validate(data, t)
    log["rendered"] = now()
    log["stage"] = "storage"
    return data


def validate(data, t):
    with Image.open(io.BytesIO(data)) as im:
        if (im.format != "PNG" or im.size != (1072, 1448) or im.mode != "L" or
                any(im.info.get(k) != t.isoformat() for k in ("AnalysisUTC", "ObservationUTC"))):
            raise ValueError("Invalid Kindle image or timestamp")
        im.verify()
