import email
import os
from email import policy
from bs4 import BeautifulSoup
import imaplib
import smtplib
from email.message import EmailMessage
import subprocess
import sys
import spacy
import re#


def extract_body(mail):

    if mail.is_multipart():

        for part in mail.walk():

            content_type = part.get_content_type()
            disposition = str(
                part.get("Content-Disposition", "")
            )

            if (
                content_type == "text/plain"
                and "attachment" not in disposition
            ):

                payload = part.get_payload(
                    decode=True
                )

                if payload:
                    return payload.decode(
                        errors="ignore"
                    )

        for part in mail.walk():

            content_type = part.get_content_type()
            disposition = str(
                part.get("Content-Disposition", "")
            )

            if (
                content_type == "text/html"
                and "attachment" not in disposition
            ):

                payload = part.get_payload(
                    decode=True
                )

                if payload:

                    html = payload.decode(
                        errors="ignore"
                    )

                    return BeautifulSoup(
                        html,
                        "lxml"
                    ).get_text(
                        separator=" ",
                        strip=True
                    )

        return ""

    payload = mail.get_payload(decode=True)

    if not payload:
        return ""

    text = payload.decode(errors="ignore")

    if mail.get_content_type() == "text/html":

        return BeautifulSoup(
            text,
            "lxml"
        ).get_text(
            separator=" ",
            strip=True
        )

    return text