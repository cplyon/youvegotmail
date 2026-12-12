#! /usr/bin/env python3

import json
import logging
import os
import smtplib
import ssl
import time

from datetime import datetime
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import COMMASPACE, formatdate
from pathlib import Path
from socket import gaierror
from typing import TextIO

from gpiozero import Button
from picamera2 import Picamera2

BASE_DIR = Path(__file__).resolve().parent
CAMERA_SETUP_SECONDS = 2
CONFIG_PATH = BASE_DIR / "config.json"
DOOR_OPEN_TIMEOUT_SECONDS = 60
DOOR_SLEEP_SECONDS = 10
LOG_FILE_NAME = BASE_DIR / "ygm.log"
MAIL_SEND_SLEEP_SECONDS = 60
MAX_RETRIES = 2
MIN_OPEN_DURATION_SECONDS = 0.5  # Ignore triggers shorter than 500ms
SMTP_TIMEOUT_SECONDS = 30


class YouveGotMail:
    def __init__(self):
        self.config = {}
        self.switch = None
        logging.info("Starting up")

    def setup_gpio(self):
        logging.info("Setting up GPIO")
        self.switch = Button(self.config["switch_pin"], pull_up=True, bounce_time=0.2)

    def wait_for_switch_open(self) -> float:
        self.switch.wait_for_release()
        logging.info("Door opened")
        return time.monotonic()

    def wait_for_switch_close(self) -> float:
        door_closed = self.switch.wait_for_press(timeout=DOOR_OPEN_TIMEOUT_SECONDS)
        if not door_closed:
            logging.warning(
                "Door left open more than %s seconds!, DOOR_OPEN_TIMEOUT_SECONDS"
            )
            self.switch.wait_for_press()  # wait for door to be closed without timeout
        logging.info("Door closed")
        return time.monotonic()

    def take_photo(self) -> str:
        image_directory = self.config["image_location"]
        os.makedirs(image_directory, exist_ok=True)
        image_path = os.path.join(
            image_directory,
            f"image_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg",
        )
        logging.info("Taking photo")
        with Picamera2() as camera:
            logging.info("Saving photo to %s", image_path)
            camera.set_controls({"Brightness": self.config["brightness"]})
            camera.start()
            time.sleep(CAMERA_SETUP_SECONDS)
            camera.capture_file(image_path)
        return image_path

    def compose_email(self, attachment_path: str) -> str:
        msg = MIMEMultipart()
        msg["From"] = self.config["from"]
        msg["To"] = COMMASPACE.join(self.config["to"])
        msg["Date"] = formatdate(localtime=True)
        msg["Subject"] = self.config["subject"]
        msg.attach(MIMEText(self.config["message"]))

        with open(attachment_path, "rb") as image_file:
            img = MIMEImage(image_file.read(), "jpeg")
        img.add_header("Content-ID", "<image>")
        img.add_header("Content-Disposition", "inline", filename="image.jpg")
        msg.attach(img)

        return msg.as_string()

    def send_email(self, msg: str):
        logging.info("Sending email")
        with smtplib.SMTP(
            self.config["server"], self.config["port"], timeout=SMTP_TIMEOUT_SECONDS
        ) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(self.config["account"], self.config["password"])
            server.sendmail(self.config["from"], self.config["to"], msg)

    def read_config(self, file_stream: TextIO):
        logging.info("Reading config")
        self.config = json.load(file_stream)


def main():
    ygm = YouveGotMail()
    with open(CONFIG_PATH, "r", encoding="utf8") as conf:
        ygm.read_config(conf)
    ygm.setup_gpio()

    try:
        while True:
            open_time = ygm.wait_for_switch_open()
            close_time = ygm.wait_for_switch_close()
            open_duration = close_time - open_time

            if open_duration < MIN_OPEN_DURATION_SECONDS:
                logging.info("Sub-second trigger detected")
                # sub-second triggers are considered false positives
                continue

            logging.info("Door opened for %s seconds", open_duration)

            time.sleep(DOOR_SLEEP_SECONDS)
            image = ygm.take_photo()
            message = ygm.compose_email(image)

            retry_counter = 0
            mail_sent = False
            while not mail_sent:
                try:
                    ygm.send_email(message)
                except (gaierror, smtplib.SMTPServerDisconnected, OSError) as error:
                    logging.error(error)
                    if retry_counter >= MAX_RETRIES:
                        logging.error(
                            "%s retries reached, abort sending mail", MAX_RETRIES
                        )
                        break
                    logging.warning(
                        "Mail failed to send, retrying in %s seconds",
                        MAIL_SEND_SLEEP_SECONDS,
                    )
                    time.sleep(MAIL_SEND_SLEEP_SECONDS)
                    retry_counter += 1
                else:
                    mail_sent = True
    except KeyboardInterrupt:
        logging.info("Keyboard-triggered abort.")
    finally:
        if ygm.switch:
            ygm.switch.close()


if __name__ == "__main__":
    logging.basicConfig(
        filename=LOG_FILE_NAME,
        filemode="a",
        format="%(asctime)s,%(msecs)d %(name)s %(levelname)s %(message)s",
        level=logging.INFO,
    )

    main()
