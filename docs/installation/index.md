# Installation

## Voraussetzungen

- ansible


## Schritt 1: Repo clonen

```bash
git clone git@github.com:fhswf/PG-SKIP-Platform.git
```


## Schritt 2: Konfiguration anpassen

`inventory.ini` erstellen:

```bash
cp inventory.example.ini inventory.ini
```

Parameter einsetzen:

- IP/Host des Zielservers in `inventory.ini` anpassen

## Schritt 3: Installation

```bash
ansible-playbook -i ansible/inventory.ini ansible/site.yml
```
