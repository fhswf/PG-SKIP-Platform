def process_email(msg):

    text = extract_body(msg)

    anonymized_text = pseudo_function(text)

    prediction = classify_email(anonymized_text)

    print(f"Klassifizierung: {prediction}")

    return prediction