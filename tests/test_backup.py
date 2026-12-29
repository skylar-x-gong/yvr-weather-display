import hashlib
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from datetime import datetime, timezone, timedelta
from PIL import Image
import fallback as f
import weather as w

T = datetime(2026,12,27,18,tzinfo=timezone.utc)
E = int(T.timestamp())
NOW = E+11280


class Backup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(self.tmp.name)
        for obj, attr, value in [
            (w,"OUTPUT",Path(f.PNG)),(w,"get",b""),(w,"chart_links",{"18":"url"}),
            (w,"fetch_chart",(T,Image.new("L",(1789,1530)))),
            (w,"eccc_reports",{T:dict(temp=2.8,dew=3.0,rh=100,pressure=100,visibility=15,wind="calm",sky="Clear",speed=0)}),
            (w,"metar_pressures",{}),(f.time,"time",NOW)]:
            mock = patch.object(obj,attr,value) if attr=="OUTPUT" else patch.object(obj,attr,return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def test_fallback(self):
        with patch.object(f,"primary",return_value="unavailable"):
            self.assertTrue(f.gate(NOW))
            self.assertTrue(f.render())
            self.assertFalse(f.gate(NOW))
        self.assertIn("0.0°C",w.weather(T)[3][1])
        self.assertEqual(f.check(lambda n:Path(n).read_bytes(),E,NOW),"ready")

    def test_eccc_late(self):
        with patch.object(w,"fetch_chart",return_value=(T-timedelta(days=1),None)):
            self.assertFalse(f.render())
        self.assertFalse(Path(f.PNG).exists())

    def test_cloud_recovers(self):
        with patch.object(f,"primary",side_effect=["late","ready"]):
            self.assertFalse(f.render())

    def test_normal(self):
        with patch.object(f,"primary",return_value="ready"):
            self.assertFalse(f.gate(NOW))
            self.assertFalse(f.render())
        w.fetch_chart.assert_called_once()

    def test_corrupt(self):
        for stamp in (E,E+21600,E-21600,E-1):
            data={f.MANIFEST:f"{stamp} {'0'*64}\n".encode(), f.PNG:b"invalid"}
            self.assertNotEqual(f.check(data.get,E,NOW),"ready")

    def test_timeout(self):
        with patch.object(f,"fetch",side_effect=TimeoutError),patch.object(f.time,"sleep"):
            self.assertTrue(f.gate(NOW))

    def test_no_downgrade(self):
        Path(f.MANIFEST).write_text(str(E+21600))
        with self.assertRaises(ValueError):
            f.render()
