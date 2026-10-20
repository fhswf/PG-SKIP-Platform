import email
from itertools import count
import os
from email import policy
import imaplib
from pyexpat.errors import messages
import smtplib
from email.message import EmailMessage
import subprocess
import sys



# 1. Zugriff auf Gmail ein
def import_mail():
    imap = imaplib.IMAP4_SSL("imap.gmail.com")

    epost = os.environ["EMAIL"]
    password = os.environ["EMAIL_PASSWORD"]

# IMAP
    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(epost, password)

# SMTP
    smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465)
    smtp.login(epost, password)

    print("Login erfolgreich")

# Posteingangsordner
    status, count = imap.select("INBOX")

    print(f"Öffnen des Ordners hat funktioniert: {status}")
    print(f"Anzahl der enthaltenen E-Mails: {count}")

# neue E-Mails auswählen
    status, messages = imap.search(None, "UNSEEN") # messages = IDs der gefundenen E-Mails

    mail_ids = messages[0].split()
    latest_mail = mail_ids[-1]

    status, data = imap.fetch(latest_mail, "(RFC822)") #Mit der Mail-ID auf die neueste E-Mail zugreifen

    raw_email = data[0][1]


    msg = email.message_from_bytes(raw_email)

    return msg