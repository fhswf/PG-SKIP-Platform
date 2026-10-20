import spacy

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