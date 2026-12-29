import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError
from pathlib import Path
import io
from PIL import Image
import generate as g
from test_weather import T

class Direct(unittest.TestCase):
    def setUp(self):
        data=io.BytesIO()
        Image.new("L",(1789,1530)).save(data,"GIF")
        self.gif=(data.getvalue(),None)
        mock=patch.object(g.w,"chart_time",return_value=T)
        self.stamp=mock.start()
        self.addCleanup(mock.stop)

    def test_direct(self):
        get=Mock(return_value=self.gif)
        self.assertTrue(g.chart(T,{},get))
        get.assert_called_once_with("https://weather.gc.ca/data/analysis/935_100.gif")

    def test_truncated(self):
        get=Mock(side_effect=[(self.gif[0][:-1],None),self.gif])
        self.assertTrue(g.chart(T,{},get))
        self.assertEqual(get.call_count,2)

    def test_remap(self):
        get=Mock(side_effect=[URLError("timeout"),(b"index",None),self.gif])
        with patch.object(g.w,"chart_links",return_value={"12":"https://weather.gc.ca/new.gif"}):
            self.assertTrue(g.chart(T,{},get))
        self.assertEqual(get.call_args.args[0],"https://weather.gc.ca/new.gif")

    def test_retry(self):
        with patch.object(g,"_request",side_effect=[URLError("timed out"),self.gif]),patch.object(g.time,"sleep"):
            self.assertEqual(g.get("test"),self.gif)

    def test_late(self):
        self.stamp.return_value=T-g.timedelta(days=1)
        with patch.object(g.time,"time",return_value=T.timestamp()+9660):
            get=Mock(return_value=self.gif)
            self.assertIsNone(g.generate(T,{},get))
            self.assertEqual(get.call_count,1)
