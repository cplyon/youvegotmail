#!/usr/bin/env python3

import sys
import unittest

from io import StringIO
from json import JSONDecodeError
from unittest.mock import MagicMock

sys.modules["picamera2"] = MagicMock()
sys.modules["gpiozero"] = MagicMock()

from ygm import YouveGotMail

ACCOUNT = "chris@example.com"
PASSWORD = "p@ssw0rd!"
PORT = 1919
SERVER = "smpt.example.com"
TO = "['matt@example.com', 'steve@example.com']"
FROM = "chris@example.com"
SUBJECT = "Hi there!"
MESSAGE = "Call me tomorrow."
BRIGHTNESS = 0.6
SWITCH_PIN = 1
IMAGE_LOCATION = "/home/chris/"

class YGMTest(unittest.TestCase):

    def test_read_config_positive(self) -> None:

        ygm = YouveGotMail()
        with StringIO() as config:
            config.write('{\n')
            config.write(f'"account": "{ACCOUNT}",\n')
            config.write(f'"password": "{PASSWORD}",\n')
            config.write(f'"port": {PORT},\n')
            config.write(f'"server": "{SERVER}",\n')
            config.write(f'"to_addresses": "{TO}",\n')
            config.write(f'"from_address": "{FROM}",\n')
            config.write(f'"subject": "{SUBJECT}",\n')
            config.write(f'"message": "{MESSAGE}",\n')
            config.write(f'"switch_pin": {SWITCH_PIN},\n')
            config.write(f'"brightness": {BRIGHTNESS},\n')
            config.write(f'"image_location": "{IMAGE_LOCATION}"\n')
            config.write('}\n')
            config.seek(0)            
            ygm.read_config(config)

        self.assertEqual(ygm.config["account"], ACCOUNT)
        self.assertEqual(ygm.config["password"], PASSWORD)
        self.assertEqual(ygm.config["port"], PORT)
        self.assertEqual(ygm.config["server"], SERVER)
        self.assertEqual(ygm.config["to_addresses"], TO)
        self.assertEqual(ygm.config["from_address"], FROM)
        self.assertEqual(ygm.config["subject"], SUBJECT)
        self.assertEqual(ygm.config["message"], MESSAGE)
        self.assertEqual(ygm.config["switch_pin"], SWITCH_PIN)
        self.assertEqual(ygm.config["brightness"], BRIGHTNESS)
        self.assertEqual(ygm.config["image_location"], IMAGE_LOCATION)

    def test_read_config_negative(self) -> None:
        config = StringIO()
        config.write('{\n')
        config.write('}\n')
        ygm = YouveGotMail()
        with self.assertRaises(JSONDecodeError):
            ygm.read_config(config)
