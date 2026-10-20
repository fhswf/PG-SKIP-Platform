

#ALLE ungelesenen Emails klassifizieren:

def ausgabe_ergebnisse(imap):
#Start 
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
