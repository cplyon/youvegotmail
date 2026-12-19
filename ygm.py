#! /usr/bin/env python3

import json
import logging
import os
import signal
import smtplib
import ssl
import time

from datetime import datetime
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import COMMASPACE, formatdate
from pathlib import Path
from typing import Optional, TextIO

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
MIN_OPEN_DURATION_SECONDS = 1.0
SMTP_TIMEOUT_SECONDS = 30

PERMANENT_SMTP_ERRORS = (
    smtplib.SMTPAuthenticationError,
    smtplib.SMTPRecipientsRefused,
    smtplib.SMTPSenderRefused,
)


class YouveGotMail:
    def __init__(self):
        self.config = {}
        self.switch = None
        logging.info("Starting up")

    def setup_gpio(self) -> None:
        logging.info("Setting up GPIO")
        self.switch = Button(self.config["switch_pin"], pull_up=True, bounce_time=0.2)

    def wait_for_switch_open(self) -> float:
        self.switch.wait_for_release()
        logging.info("Door opened")
        return time.monotonic()

    def wait_for_switch_close(self, timeout=None) -> Optional[float]:
        if not self.switch.wait_for_press(timeout=timeout):
            return None
        logging.info("Door closed")
        return time.monotonic()

    def send_error_email(self, subject: str, body: str) -> None:
        mime = self.compose_email(
            self.config["from"],
            self.config["to"],
            subject,
            body,
        )
        self.send_with_retry(mime.as_string())

    def send_with_retry(self, msg: str) -> bool:
        for attempt in range(MAX_RETRIES + 1):
            try:
                self.send_email(msg)
                return True
            except PERMANENT_SMTP_ERRORS:
                logging.exception("Permanent SMTP failure; not retrying")
                return False
            except OSError:
                logging.exception(
                    "Send attempt %d/%d failed", attempt + 1, MAX_RETRIES + 1
                )
                if attempt < MAX_RETRIES:
                    time.sleep(MAIL_SEND_SLEEP_SECONDS)
        logging.error("Giving up sending mail")
        return False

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
            camera.configure(camera.create_still_configuration())
            camera.set_controls({"Brightness": self.config["brightness"]})
            camera.start()
            time.sleep(CAMERA_SETUP_SECONDS)
            camera.capture_file(image_path)
        return image_path

    @staticmethod
    def compose_email(
        sender: str, recipient: list[str], subject: str, body: str
    ) -> MIMEMultipart:
        msg = MIMEMultipart()
        msg["From"] = sender
        msg["To"] = COMMASPACE.join(recipient)
        msg["Date"] = formatdate(localtime=True)
        msg["Subject"] = subject
        msg.attach(MIMEText(body))
        return msg

    @staticmethod
    def attach_image(mime: MIMEMultipart, image_path: str) -> MIMEMultipart:
        with open(image_path, "rb") as image_file:
            img = MIMEImage(image_file.read(), "jpeg")
            img.add_header("Content-ID", "<image>")
            img.add_header("Content-Disposition", "inline", filename="image.jpg")
            mime.attach(img)
            return mime

    def send_email(self, msg: str) -> None:
        logging.info("Sending email")
        with smtplib.SMTP(
            self.config["server"], self.config["port"], timeout=SMTP_TIMEOUT_SECONDS
        ) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(self.config["account"], self.config["password"])
            refused = server.sendmail(self.config["from"], self.config["to"], msg)
            if refused:
                logging.warning("Recipients refused: %s", refused)

    def read_config(self, file_stream: TextIO) -> None:
        logging.info("Reading config")
        self.config = json.load(file_stream)

    @staticmethod
    def on_sigterm(signum, frame):
        raise KeyboardInterrupt


def main():
    signal.signal(signal.SIGTERM, YouveGotMail.on_sigterm)

    ygm = YouveGotMail()
    with open(CONFIG_PATH, "r", encoding="utf8") as conf:
        ygm.read_config(conf)
    ygm.setup_gpio()

    try:
        while True:
            open_time = ygm.wait_for_switch_open()
            close_time = ygm.wait_for_switch_close(DOOR_OPEN_TIMEOUT_SECONDS)
            if close_time is None:
                error_message = (
                    f"Door left open more than {DOOR_OPEN_TIMEOUT_SECONDS} seconds!"
                )
                logging.warning(error_message)
                ygm.send_error_email(error_message, "Go check on it!")
                close_time = ygm.wait_for_switch_close()
            open_duration = close_time - open_time

            if open_duration < MIN_OPEN_DURATION_SECONDS:
                logging.info("Sub-second trigger detected")
                # sub-second triggers are considered false positives
                continue

            logging.info("Door was open for %.2f seconds", open_duration)

            time.sleep(DOOR_SLEEP_SECONDS)
            image_path = ygm.take_photo()
            mime = ygm.compose_email(
                ygm.config["from"],
                ygm.config["to"],
                ygm.config["subject"],
                ygm.config["message"],
            )
            mime = ygm.attach_image(mime, image_path)
            ygm.send_with_retry(mime.as_string())
    except KeyboardInterrupt:
        logging.info("Keyboard-triggered abort.")
    finally:
        if ygm.switch:
            ygm.switch.close()


if __name__ == "__main__":
    logging.basicConfig(
        filename=LOG_FILE_NAME,
        filemode="a",
        format="%(asctime)s %(levelname)s %(message)s",
        level=logging.INFO,
    )

    main()
