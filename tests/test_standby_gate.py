import os, threading, unittest
from unittest import mock

import intel  # noqa: F401
from piquet import core


class StandbyGate(unittest.TestCase):
    def test_background_request_held_on_standby(self):
        with mock.patch.object(core, "standby", return_value=True):
            self.assertTrue(core.standby_refuses("https://api.gdeltproject.org/x"))
            self.assertEqual(core.standby_refuses("http://127.0.0.1:11434/api"), "")
            self.assertEqual(core.standby_refuses("http://192.168.1.5/ntfy"), "")
            inner = mock.Mock()
            op = core.LoggedOpener(inner)
            with self.assertRaises(core.PullStopped):
                op.open("https://example.com/")
            inner.open.assert_not_called()

    def test_page_request_thread_allowed(self):
        out = {}
        def run():
            with mock.patch.object(core, "standby", return_value=True):
                out["why"] = core.standby_refuses("https://example.com/")
        t = threading.Thread(target=run, name="Thread-9 (process_request_thread)")
        t.start(); t.join()
        self.assertEqual(out["why"], "")

    def test_not_on_standby(self):
        with mock.patch.object(core, "standby", return_value=False):
            self.assertEqual(core.standby_refuses("https://example.com/"), "")

    def test_setup_check_sends_nothing_on_standby(self):
        from piquet import settings
        # host_view reads the disk under ROOT, which another suite may have removed by now: what it says is not tested here.
        with mock.patch.object(settings, "standby", return_value=True), \
             mock.patch.object(settings, "dossiers", return_value=[]), \
             mock.patch.object(settings, "reach", side_effect=AssertionError("sent on standby")), \
             mock.patch.object(settings, "host_view", return_value={"disk_free": 1e12, "disk_total": 2e12, "mem_free": 1e9, "mem_total": 2e9, "temp_c": None,
                                                                   "limits": {"min_disk_mb": 1000, "min_mem_mb": 100, "max_temp_c": 80}}):
            ids = [x["id"] for x in settings.setup_check(net=True)["items"]]
        self.assertFalse(any(i.startswith("net_") for i in ids))


if __name__ == "__main__":
    unittest.main()
