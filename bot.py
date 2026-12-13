import json
import os
from datetime import datetime, timezone

import yfinance as yf
import pandas as pd

# TRADING-BOT 5.0 CLOUD EDITION
# Ausschliesslich virtuelles Trading

STARTKAPITAL = 500.0
GEBUEHR = 0.005
MAX_POSITION = 0.20
MAX_INVESTIERT = 0.60
RISIKO = 0.005
VERLUSTLIMIT = 0.10
DATEI = "portfolio.json"

ANLAGEN = {
    "Apple": "APC.F",
    "Microsoft": "MSF.F",
    "Nvidia": "NVD.F",
    "Bitcoin": "BTC-EUR",
    "Ethereum": "ETH-EUR"
}

if os.path.exists(DATEI):
    with open(DATEI, "r") as f:
        konto = json.load(f)
else:
    konto = {
        "cash": STARTKAPITAL,
        "positionen": {},
        "transaktionen": [],
        "verlauf": [],
        "kurse": {},
        "stopp": False,
        "hoch": STARTKAPITAL
    }

jetzt = datetime.now(timezone.utc)
zeit = jetzt.isoformat()
markt = {}
signale = {}

def vermoegen():
    return konto["cash"] + sum(
        p["menge"] * konto["kurse"][n]
        for n, p in konto["positionen"].items()
    )

def verkaufen(name, kurs, grund):
    p = konto["positionen"].pop(name)
    erloes = p["menge"] * kurs * (1 - GEBUEHR)
    konto["cash"] += erloes
    konto["transaktionen"].append({
        "zeit": zeit,
        "anlage": name,
        "aktion": "VERKAUF",
        "kurs": kurs,
        "betrag": round(erloes, 2),
        "grund": grund
    })

for name, ticker in ANLAGEN.items():
    try:
        df = yf.Ticker(ticker).history(
            period="5d",
            interval="15m",
            auto_adjust=True
        ).dropna()

        if len(df) < 52:
            signale[name] = "Zu wenig Daten"
            continue

        # Nur abgeschlossene Kerzen
        index = pd.to_datetime(df.index, utc=True)
        df = df[index + pd.Timedelta(minutes=15)
                <= pd.Timestamp(jetzt)]

        if len(df) < 51:
            continue

        alter = (
            pd.Timestamp(jetzt)
            - pd.Timestamp(df.index[-1])
        ).total_seconds()

        if alter > 2700 or alter < 0:
            signale[name] = "Markt geschlossen / Daten alt"
            continue

        close = df["Close"]
        kurs = float(close.iloc[-1])

        if kurs <= 0:
            continue

        ema20 = float(close.ewm(
            span=20, adjust=False
        ).mean().iloc[-1])

        ema50 = float(close.ewm(
            span=50, adjust=False
        ).mean().iloc[-1])

        tr = pd.concat([
            df["High"] - df["Low"],
            (df["High"] - close.shift()).abs(),
            (df["Low"] - close.shift()).abs()
        ], axis=1).max(axis=1)

        atr = float(tr.rolling(14).mean().iloc[-1])

        if not pd.notna(atr) or atr <= 0:
            continue

        konto["kurse"][name] = kurs
        markt[name] = {
            "kurs": kurs,
            "atr": atr,
            "kauf": kurs > ema20 > ema50,
            "verkauf": ema20 < ema50
        }

        signale[name] = (
            "Aufwaertstrend"
            if markt[name]["kauf"]
            else "Beobachten - Trendfilter"
        )

    except Exception as e:
        signale[name] = "Datenfehler"
        print(name, str(e))

# Portfolio-Sicherheitsstopp
wert = vermoegen()
konto["hoch"] = max(konto["hoch"], wert)

if wert <= STARTKAPITAL * (1 - VERLUSTLIMIT):
    konto["stopp"] = True

if wert <= konto["hoch"] * (1 - VERLUSTLIMIT):
    konto["stopp"] = True

# Bestehende Positionen pruefen
verkauft = set()

for name in list(konto["positionen"]):
    if name not in markt:
        continue

    m = markt[name]
    kurs = m["kurs"]
    p = konto["positionen"][name]

    p["stop"] = max(
        p["stop"],
        kurs - 3 * m["atr"]
    )

    grund = None

    if konto["stopp"]:
        grund = "Sicherheitsstopp"
    elif kurs <= p["stop"]:
        grund = "Dynamischer Stop-Loss"
    elif m["verkauf"]:
        grund = "Trendwechsel"

    if grund:
        verkaufen(name, kurs, grund)
        verkauft.add(name)
        signale[name] = grund

# Neue virtuelle Positionen
# Keine Kaeufe bei fehlenden Positionskursen
daten_ok = all(
    n in markt for n in konto["positionen"]
)

if not konto["stopp"] and daten_ok:
    for name, m in markt.items():
        if name in konto["positionen"]:
            continue
        if name in verkauft or not m["kauf"]:
            continue

        wert = vermoegen()
        investiert = wert - konto["cash"]
        kurs = m["kurs"]

        abstand = max(
            3 * m["atr"],
            kurs * 0.02
        )

        budget = min(
            wert * MAX_POSITION,
            wert * MAX_INVESTIERT - investiert,
            konto["cash"] / (1 + GEBUEHR),
            wert * RISIKO * kurs / abstand
        )

        if budget < 10:
            continue

        menge = budget / kurs
        konto["cash"] -= budget * (1 + GEBUEHR)

        konto["positionen"][name] = {
            "menge": menge,
            "einstieg": kurs,
            "stop": kurs - abstand
        }

        konto["transaktionen"].append({
            "zeit": zeit,
            "anlage": name,
            "aktion": "KAUF",
            "kurs": kurs,
            "betrag": round(budget, 2),
            "grund": "Aufwaertstrend"
        })

        signale[name] = "Virtuell gekauft"

wert = vermoegen()
gewinn = wert - STARTKAPITAL
rendite = gewinn / STARTKAPITAL * 100

konto["verlauf"].append({
    "zeit": zeit,
    "wert": round(wert, 2)
})

konto["aktualisiert"] = zeit
konto["signale"] = signale

with open(DATEI + ".tmp", "w") as f:
    json.dump(konto, f, indent=2)

os.replace(DATEI + ".tmp", DATEI)

# Dashboard in README.md
zeilen = [
    "# TRADING-BOT 5.0",
    "",
    "**PAPER-TRADING - KEIN ECHTGELD**",
    "",
    f"## Gesamtvermoegen: {wert:.2f} EUR",
    f"Gewinn / Verlust: {gewinn:+.2f} EUR",
    "",
    f"Rendite: {rendite:+.2f} %",
    "",
    f"Guthaben: {konto['cash']:.2f} EUR",
    "",
    f"Positionen: {len(konto['positionen'])}",
    "",
    f"Transaktionen: {len(konto['transaktionen'])}",
    "",
    f"Sicherheitsstopp: {konto['stopp']}",
    "",
    f"Aktualisiert: {zeit}",
    "",
    "## Marktuebersicht",
    "",
    "| Anlage | Letzter Kurs EUR | Status |",
    "|---|---:|---|"
]

for name in ANLAGEN:
    kurs = konto["kurse"].get(name)
    preis = f"{kurs:.2f}" if kurs else "-"
    status = signale.get(name, "Keine Daten")
    zeilen.append(f"| {name} | {preis} | {status} |")

zeilen += ["", "## Letzte Transaktionen", ""]

for t in reversed(konto["transaktionen"][-10:]):
    zeilen.append(
        f"- {t['zeit']} - {t['aktion']} "
        f"{t['anlage']} - {t['betrag']} EUR"
    )

zeilen += [
    "",
    "Kurse koennen verzoegert oder veraltet sein.",
    "Keine Verbindung zu Bitpanda.",
    "Keine echten Transaktionen."
]

with open("README.md", "w") as f:
    f.write("\n".join(zeilen))

print("TRADING-BOT 5.0")
print(f"Kapital: {wert:.2f} EUR")
print(f"Rendite: {rendite:+.2f} %")
print("Paper-Trading-Pruefung abgeschlossen.")
