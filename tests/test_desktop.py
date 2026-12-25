"""What wallhelper asks hyprpaper for. hyprctl is stood in for, so nothing
reaches the desktop."""

import unittest
from pathlib import Path
from unittest import mock

from tests import guard
from wallhelper import desktop


def setUpModule():
    guard()


class Push(unittest.TestCase):
    def pushed(self, path: str) -> list[tuple[str, ...]]:
        """Every hyprctl call one push makes, with two monitors on."""
        with mock.patch.object(
                desktop, "hyprctl",
                return_value='[{"name": "eDP-1"}, {"name": "DP-1"}]') as ask:
            desktop.push_wallpaper(Path(path))
        return [call.args for call in ask.call_args_list]

    def test_one_push_to_every_monitor_and_none_by_name(self):
        # hyprpaper keeps a named setting after its monitor leaves, and
        # then prefers it to the wildcard when the monitor returns (#27).
        self.assertEqual(self.pushed("/photos/a.jpg"),
                         [("hyprpaper", "wallpaper", ",/photos/a.jpg")])

    def test_a_comma_in_the_path_is_escaped(self):
        self.assertEqual(
            self.pushed("/photos/Porto, dusk.jpg"),
            [("hyprpaper", "wallpaper", ",/photos/Porto\\, dusk.jpg")])
