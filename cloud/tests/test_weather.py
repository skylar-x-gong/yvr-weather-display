import io
import unittest
from datetime import datetime, timedelta
from urllib.error import HTTPError
from unittest.mock import Mock, patch
from PIL import Image
from PIL.PngImagePlugin import PngInfo
import app
import generate as g
import weather as w

T = datetime(2026,12,20,12,tzinfo=g.UTC)
E = int(T.timestamp())
S = E+9600


def png():
    meta = PngInfo()
    for name in ["AnalysisUTC","ObservationUTC"]:
        meta.add_text(name,T.isoformat())
    buf = io.BytesIO()
    Image.new("L",(1072,1448)).save(buf,"PNG",pnginfo=meta)
    return buf.getvalue()


class Data(unittest.TestCase):
    def test_timestamp_zone(self):
        midnight = T.replace(hour=0)
        self.assertEqual(midnight.astimezone(w.PT).strftime("%d %H"), "19 17")
        self.assertEqual(w.chart_label(midnight), "V00Z SUN/DIM 2026/12/20")

    def test_exact_station_hour_and_quality(self):
        data = ('''<root><element name="clim_id" value="1108395"/>
        <element name="icao_stn_id" value="CYVR"/>
        <element name="date_tm" value="2026-12-20T12:00:00Z"/>
        <element name="dwpt_temp" value="1.7" uom="°C">
        <qualifier name="qa_summary" value="100"/></element></root>''').encode()
        self.assertEqual(g.swob(data,T), {"dew":1.7})
        self.assertFalse(g.swob(data.replace(b'"100"',b'"-1"'),T))
        with self.assertRaises(ValueError): g.swob(data,T-timedelta(hours=1))
        with self.assertRaises(ValueError): g.swob(data.replace(b"CYVR",b"CYYZ"),T)

    def test_rounding(self):
        row=dict(temp=2.8,dew=3.0,rh=100,pressure=100,visibility=15,wind="calm",sky="Clear",speed=0)
        with patch.object(w,"eccc_reports",return_value={T:row}):
            def f(url):
                if "swob" in url: raise OSError("offline")
                return b"[]",None
            info={}
            out=g.observations(T,info,f)
            self.assertTrue(out[3][1].endswith(" 0.0°C"))
            self.assertEqual(info["raw_spread_c"],-0.2)
            self.assertEqual(info["current_source"],"ECCC hourly")
            self.assertEqual(out[2][1],"3.0°C")
        row["dew"]=None
        self.assertTrue(w.format_rows(T,row,{}, {})[3][1].endswith("--"))

    def test_missing_hour(self):
        with patch.object(w,"eccc_reports",return_value={}):
            with self.assertRaises(ValueError):g.observations(T,{},lambda u:(b"",None))

    def test_retry(self):
        with patch.object(g,"_request",side_effect=[HTTPError("x",503,"x",{},None),(b"ok",None)]), patch.object(g.time,"sleep"):
            self.assertEqual(g.get("x"),(b"ok",None))

    def test_check_metadata(self):
        g.validate(png(),T)
        with self.assertRaises(ValueError):g.validate(png(),T+timedelta(hours=6))


class Trial(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(app.run(S-1,E,{}),"before_trial")
        self.assertEqual(app.run(S+28*21600,E,{}),"trial_complete")
        self.assertEqual(app.run(S+1,E,{},backup=True),"overlap")

    def test_already_current(self):
        with patch.object(app,"deliver"), patch.object(app,"bucket"), patch.object(app,"current",return_value=(E,1)),patch.object(app,"generate") as generate:
            self.assertEqual(app.run(S,E,{}),"current")
            generate.assert_not_called()

    def test_stale(self):
        with patch.object(app,"bucket"),patch.object(app,"current",return_value=(0,0)),patch.object(app,"generate",return_value=None),patch.object(app,"publish") as publish:
            self.assertEqual(app.run(S,E,{}),"waiting")
            publish.assert_not_called()

    def test_version_last(self):
        bucket=Mock()
        image,manifest=Mock(),Mock()
        bucket.blob.side_effect=[image,manifest]
        info={}
        self.assertEqual(app.publish(bucket,E,12,png(),info),"published")
        self.assertEqual(image.upload_from_string.call_args.kwargs["if_generation_match"],0)
        self.assertEqual(manifest.upload_from_string.call_args.kwargs["if_generation_match"],12)
        self.assertEqual(manifest.upload_from_string.call_args.args[0],f"{E} {info['sha256']}\n")
        self.assertEqual(manifest.cache_control,"no-store")

    def test_failed_upload(self):
        bucket=Mock()
        bucket.blob.return_value.upload_from_string.side_effect=OSError("write failure")
        with self.assertRaises(OSError):app.publish(bucket,E,0,png(),{})
        self.assertEqual(bucket.blob.call_count,1)

    def test_resume(self):
        bucket=Mock()
        image,stored,manifest=Mock(),Mock(),Mock()
        bucket.blob.side_effect=[image,stored,manifest]
        image.upload_from_string.side_effect=app.PreconditionFailed("existing")
        stored.download_as_bytes.return_value=png()
        info={}
        self.assertEqual(app.publish(bucket,E,0,png(),info),"published")
        self.assertTrue(info["recovered_png"])

    def test_http(self):
        with patch.dict("os.environ",FIRST=str(E)),patch.object(app,"run",return_value="waiting"):
            client=app.app.test_client()
            self.assertEqual(client.get("/tick").status_code,405)
            self.assertEqual(client.post("/tick").status_code,200)
            self.assertEqual(client.post("/invalid").status_code,404)
