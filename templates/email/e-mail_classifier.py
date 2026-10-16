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
import re
from openai import OpenAI
from getpass import getpass

# 1. Zugriff auf Gmail ein

imap = imaplib.IMAP4_SSL("imap.gmail.com")

#epost = input("Gmail-Adresse: ")
email = os.getenv("EMAIL")
#password = input("Passwort/App-Passwort: ")
password = os.getenv("EMAIL_PASSWORD")

imap = imaplib.IMAP4_SSL("imap.gmail.com")
imap.login(epost, password)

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

######

msg = email.message_from_bytes(raw_email)

######

from bs4 import BeautifulSoup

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


    #####



msg = email.message_from_bytes(
    raw_email,
    policy=policy.default
)

text = extract_body(msg)


######

def send_warning_mail():
    msg = EmailMessage()

    msg["Subject"] = "Phishing-Mail erkannt"
    msg["From"] = epost
    msg["To"] = epost

    msg.set_content(
        "Achtung: Es wurde eine potenzielle Phishing-Mail erkannt."
    )

    smtp.send_message(msg)

    print("Warnmail versendet")

#####

# Verbindung zum Fh Server --> durch die Plattform nicht mehr notwendig, weil das auf der Platform bereitgestellt


#api_key = getpass("API-Key: ")

api_key = os.getenv("API_KEY")
base_url = os.getenv("BASE_URL")

#client = OpenAI(
 #   base_url="https://hub.ki.fh-swf.de/v1",
  #  api_key=api_key
#)

# NER-Modell laden (deutsch) zur Pseudonymisierung

try:
  nlp = spacy.load("de_core_news_lg")
except OSError:
  print("Modell 'de_core_news_lg' wird heruntergeladen...")
  subprocess.run([sys.executable, "-m", "spacy", "download", "de_core_news_lg"], check=True)
  nlp = spacy.load("de_core_news_lg")


  ###

 

def pseudo_function(text):
    doc = nlp(text)
    pseudonymized = text

    for ent in reversed(doc.ents):

        if ent.label_ == "PER":
            replacement = "[PER]"

        elif ent.label_ == "LOC":
            replacement = "[LOC]"

        elif ent.label_ == "ORG":
            replacement = "[ORG]"

        else:
            continue

        pseudonymized = (
            pseudonymized[:ent.start_char]
            + replacement
            + pseudonymized[ent.end_char:]
        )

        text = re.sub(
        r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
        "[EMAIL]",                    # alle E-Mail-Adressen werden durch diese ersetzt
        text
        )

        # Telefonnummern
        text = re.sub(
            r"\+?\d[\d\s\/()-]{6,}",
            "[PHONE]",
            text
        )

        # URLs
        text = re.sub(
            r"https?://\S+|www\.\S+",
            "[URL]",             # Achtung! Beim Modell nachher sagen, dass diese Informationen ignoriert werden müssen, weil sie verändert wurden.
            text
        )
    return pseudonymized

ps_mail = pseudo_function(text)


### einfaches RAG einbinden

def load_knowledge():

    with open(
        "/content/sample_data/knowledge.txt",
        "r",
        encoding="utf-8"
    ) as f:

        return f.read()


# klassifizieren mit RAG-Datei

def classify_email_rag(email_content):

  knowledge = load_knowledge()

  response = client.chat.completions.create(
  model="gpt-5-mini",
  messages=[
  {
  "role": "system",
  "content": f"""
  Du bist ein System zur Klassifizierung von E-Mails.

  Nutze folgende Wissensbasis:

  {knowledge}

  Kategorien:

  - Rechnung
  - Support
  - Newsletter
  - Privat
  - Spam
  - Phishing

  Antworte nur mit einer Kategorie.
  """
  },
  {
  "role": "user",
  "content": email_content
  }
  ]
  )
  return response.choices[0].message.content.strip()


# klassifizieren ohne RAG

def classify_email(email_content):

    if not email_content or str(email_content).strip() == "":
        return "Ungültig"

    try:
        response = client.chat.completions.create(
            model="openai/gpt-5-mini",
            messages=[
                {
                    "role": "system",
                    "content": """
Du bist ein System zur Klassifizierung von E-Mails.

Ordne jede E-Mail genau einer der folgenden Kategorien zu:

- Rechnung
- Support
- Newsletter
- Privat
- Spam
- Phishing

Definitionen:

Rechnung:
Rechnungen, Mahnungen, Zahlungsaufforderungen,
Bestellbestätigungen oder andere finanzielle Dokumente.

Support:
Supportanfragen, Tickets, technische Probleme,
Fehlermeldungen oder Kundendienstanliegen.

Newsletter:
Regelmäßige Informationsschreiben,
Marketing-E-Mails, Firmennews oder abonnierte Inhalte.

Privat:
Persönliche Kommunikation zwischen Einzelpersonen,
Freunden, Familie oder Kollegen.

Spam:
Unerwünschte Werbung, Massenmailings oder
irrelevante Werbenachrichten.

Phishing:
Versuche zur Erlangung von Passwörtern,
Zugangsdaten oder sensiblen Informationen.
Enthält oft verdächtige Links, Druck zur schnellen Handlung,
gefälschte Absender oder Login-Aufforderungen.

WICHTIG:
Antworte ausschließlich mit GENAU EINEM der folgenden Wörter:

Rechnung
Support
Newsletter
Privat
Spam
Phishing

Keine Erklärungen.
Keine Satzzeichen.
Keine zusätzlichen Wörter.
"""
                },
                {
                    "role": "user",
                    "content": email_content
                }
            ],
            #temperature=0.0 (funktioniert nicht mit jedem LLM)
        )

        result = response.choices[0].message.content.strip()

        valid_labels = {
            "Rechnung",
            "Support",
            "Newsletter",
            "Privat",
            "Spam",
            "Phishing"
        }

        if result not in valid_labels:
            return "Unbekannt"
        if result.lower() == "phishing":
            send_warning_mail()
        return result

    except Exception as e:
        print(f"Fehler bei der API-Abfrage: {e}")
        return "Fehler"

# Pipeline


def process_email(msg):

    text = extract_body(msg)

    anonymized_text = pseudo_function(text)

    prediction = classify_email(anonymized_text)

    print(f"Klassifizierung: {prediction}")

    return prediction


#

msg = email.message_from_bytes(raw_email)

#ALLE Emails klassifizieren:

mail_ids = messages[0].split()

for mail_id in mail_ids:

    status, data = imap.fetch(mail_id, "(RFC822)")

    raw_email = data[0][1]

    msg = email.message_from_bytes(raw_email)

    prediction = process_email(msg)

    #print("Absender:", msg.get("From"))
    print("Betreff :", msg.get("Subject"))
    print("Kategorie:", prediction)
    print()
    print("-" * 50)


    #neuer Versuch für die Klassifikation der neuesten Email:
#mail_ids = messages[0].split()

#latest_mail = mail_ids[-1]

#status, data = imap.fetch(latest_mail, "(RFC822)")


