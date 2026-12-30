"""App requests may only prepare a search in the existing trusted picker."""
import unittest
from unittest.mock import Mock

from test_troll_home import LIB, module


class AppRequests(unittest.TestCase):
    def test_app_search_requires_a_separate_launch(self):
        home = module(LIB / "troll-home.py")
        window = object.__new__(home.with_apps(object, None))
        window._apps_find = Mock()
        window._show_apps = Mock()
        window._open_app = Mock()
        for words, query in (("Open Settings", "Settings"), ("Hey Trollie, pull up my files", "Files"),
                             ("Open Box World", "Troll OS Sandbox"), ("Launch the sandbox", "Troll OS Sandbox"),
                             ("Open Troll OS Sandbox", "Troll OS Sandbox"), ("Start HAUNT", "HAUNT Companion"),
                             ("Could you open the web browser please?", "Firefox"), ("Open apps", "")):
            self.assertTrue(window._app_review(words, "keyboard"))
            window._open_first()  # repeated key press before release
            window._apps_find.set_text.assert_called_with(query)
        for words in ("Don't open Settings", "Open the PDF", "Open Settings and Files", "Launch ./test",
                      "Open HAUNT and host a party", "Open Sandbox; run something else"):
            self.assertFalse(window._app_review(words, "pointer"))
        self.assertEqual(window._show_apps.call_count, 8)
        window._open_app.assert_not_called()
        self.assertTrue(window._app_review("Hey, open settings", "pointer"))
        self.assertFalse(window._apps_wait_release)

    def test_practice_is_search_only(self):
        home = module(LIB / "troll-home.py")
        for words in ("Open Gesture Lab", "Hey, Trollie, test my hand signs", "Practice gestures with my camera"):
            self.assertEqual(home.app_query(words), "Gesture Lab")
        for words in ("Don't open Gesture Lab", "Open Gesture Lab and start recording"):
            self.assertIsNone(home.app_query(words))
