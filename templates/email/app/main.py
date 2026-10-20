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


msg = email.message_from_bytes(
    raw_email,
    policy=policy.default
)

text = extract_body(msg)

# Verbindung zum Fh Server --> durch die Plattform nicht mehr notwendig, weil das auf der Platform bereitgestellt
from openai import OpenAI
from getpass import getpass

api_key = getpass("API-Key: ")

client = OpenAI(
    base_url="https://hub.ki.fh-swf.de/v1",
    api_key=api_key
)

ps_mail = pseudo_function(text)


msg = email.message_from_bytes(raw_email)



    #neuer Versuch für die Klassifikation der neuesten Email:
#mail_ids = messages[0].split()

#latest_mail = mail_ids[-1]

#status, data = imap.fetch(latest_mail, "(RFC822)")


