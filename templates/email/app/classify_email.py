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
        if prediction == "Phishing":
            send_warning_mail()
        return result

    except Exception as e:
        print(f"Fehler bei der API-Abfrage: {e}")
        return "Fehler"
