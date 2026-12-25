import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

import ssm_scan


class ScanTests(unittest.TestCase):
    def test_only_white_level_badges(self):
        image = Image.new("RGB", (610, 200), "#393633")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((500, 20, 552, 44), radius=5, fill="white")
        draw.rectangle((506, 25, 514, 39), fill="black")
        draw.rectangle((536, 25, 543, 39), fill="black")
        draw.text((500, 90), "Lvl 22", fill="red")
        with patch("ssm_scan.words", side_effect=[[(8, 42, 80, 32, "+ Brewing")],
                                                  [(8, 42, 18, 32, "8")],
                                                  [(8, 42, 58, 32, "0%")]]):
            self.assertEqual(ssm_scan.skills(image), [{"skill": "Brewing", "level": 8, "progress": 0}])

    def test_weekday_and_clipped_event(self):
        image = Image.new("RGB", (450, 240), "#222222")
        draw = ImageDraw.Draw(image)
        draw.rectangle((80, 54, 440, 126), fill="#443388")
        draw.rectangle((80, 134, 440, 239), fill="#443388")
        words = [(24, 40, 100, 24, "Friday"), (40, 100, 80, 24, "08:00"),
                 (40, 180, 80, 24, "09:00"), (40, 260, 80, 24, "10:00"),
                 (260, 160, 80, 34, "Study"), (260, 320, 80, 34, "Work")]
        with patch("ssm_scan.words", return_value=words):
            self.assertEqual(ssm_scan.schedule(image), [
                {"activity": "Study", "day": "Friday", "start": 8, "end": 10},
                {"activity": "Work", "day": "Friday", "start": 10, "end": None}])

    def test_missing_axis_does_not_invent_events(self):
        with patch("ssm_scan.words", return_value=[]):
            self.assertEqual(ssm_scan.schedule(Image.new("RGB", (400, 400))), [])
