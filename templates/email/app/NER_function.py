# NER-Modell laden (deutsch) zur Pseudonymisierung

try:
  nlp = spacy.load("de_core_news_lg")
except OSError:
  print("Modell 'de_core_news_lg' wird heruntergeladen...")
  subprocess.run([sys.executable, "-m", "spacy", "download", "de_core_news_lg"], check=True)
  nlp = spacy.load("de_core_news_lg")