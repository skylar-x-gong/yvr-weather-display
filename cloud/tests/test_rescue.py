import os
import unittest
from unittest.mock import patch
import rescue
import app
from test_dual import Store
from test_weather import E, S


class Rescue(unittest.TestCase):
    def setUp(self):
        self.store = Store("private")
        mock = patch.object(rescue, "github")
        self.send = mock.start()
        self.addCleanup(mock.stop)

    def observe(self, delay, failed=True, epoch=E):
        return rescue.observe(self.store,epoch,S+delay,failed)

    def test_double_error(self):
        self.assertEqual(self.observe(0),"deferred")
        self.assertEqual(self.observe(10),"duplicate")
        self.assertEqual(self.observe(60),"requested")
        self.assertEqual(self.observe(960),"already_requested")
        self.send.assert_called_once_with(True)

    def test_reset(self):
        self.observe(0)
        self.assertEqual(self.observe(60,False),"reset")
        self.assertEqual(self.observe(120),"deferred")
        self.send.assert_not_called()

    def test_next_cycle(self):
        self.observe(0)
        self.observe(60)
        self.assertEqual(self.observe(21600,True,E+21600),"deferred")
        self.assertEqual(self.observe(21700),"obsolete")

    def test_waiting(self):
        self.assertEqual(self.observe(0,False),"idle")
        self.assertFalse(self.store.writes)
        self.send.assert_not_called()

    def test_bound_retries(self):
        self.send.side_effect=OSError("offline")
        self.observe(0)
        for delay in [60,960,1860]:
            with self.assertRaises(OSError):
                self.observe(delay)
            self.assertEqual(self.observe(delay+60),"deferred")
        self.assertEqual(self.observe(3600),"deferred")
        self.assertEqual(self.send.call_count,3)

    def test_no_request_for_trial_or_preview(self):
        with patch.dict(os.environ, FIRST=str(E), CONTINUE_AFTER_TRIAL="yes",YVR_GH_TOKEN="dummy"), patch.object(app.time,"time",return_value=S), patch.object(app,"bucket",return_value=self.store),patch.object(app,"generate",side_effect=ValueError("test")):
            for route in ["preview","tick"]:
                self.assertEqual(app.app.test_client().post("/"+route).status_code,503)
        self.assertFalse(self.store.writes)

    def test_real_route(self):
        with patch.dict(os.environ, FIRST=str(E-28*21600), CONTINUE_AFTER_TRIAL="yes",YVR_GH_TOKEN="dummy"), patch.object(app,"bucket",return_value=self.store), patch.object(app.display,"destination",return_value=Store()),patch.object(app,"generate",side_effect=ValueError("test")):
            for ts in [S,S+60]:
                with patch.object(app.time,"time",return_value=ts):
                    r=app.app.test_client().post("/tick")
        self.assertEqual(r.json["dispatch"],"requested")
        self.send.assert_called_once_with(True)
