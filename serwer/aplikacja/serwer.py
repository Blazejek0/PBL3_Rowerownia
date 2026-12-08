#!/usr/bin/env python3
"""
SERWER CENTRALNY - Kacper. Raspberry Pi nr 3 w laboratorium (docelowo VPS).
Broker Mosquitto serwera dostaje tematy z bramy przez most MQTT w tunelu WireGuard.

WEJŚCIE (KONTRAKT.md rozdz. 3-4, subskrypcja rowerownia/#):
  <R>/stan, <R>/alarm, <R>/miejsca, <R>/drzwi/stan, <R>/ruch, <R>/wezel/<id>/status,
  A/kamera/zdjecie/<id alarmu> (JPEG)
WYJŚCIE:
  rowerownia/A/konfig/karty  {"czas":..,"karty":{"UID":"Imię"}}  QoS1 retained  (z formularza na stronie)
  strona www  http://<serwer>:8080   +   API JSON poniżej (dla strony)

API (GOTOWE - strona korzysta tylko z tego):
  GET  /api/stan     -> {"A": {wiadomość stan}, "B": {...}, "C": {...}}
  GET  /api/alarmy   -> [{"id","rowerownia","typ","wezel","czas","opis","zdjecie": true/false}, ...] najnowsze 50
  GET  /api/wezly    -> [{"rowerownia","wezel","stan","rssi","snr","skoki","czas"}, ...]
  GET  /zdjecie/<id> -> JPEG
  GET  /api/karty    -> {"UID": "Imię", ...}
  POST /api/karty    body {"UID": "Imię", ...} -> zapis + publikacja konfig/karty

Test bez bramy (wszystko na jednym brokerze, lokalnie):
  python3 ../../wspolne/udawaj_wezly.py --auto
  python3 ../../wspolne/udawaj_brame.py
  python3 serwer.py          -> http://localhost:8080
Wymaga: pip install flask paho-mqtt
"""
import argparse
import json
import os
import sqlite3
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
from flask import Flask, abort, jsonify, request, send_file, send_from_directory

import config
from mqtt_pomoc import linie_od_razu, nowy_klient, teraz, wczytaj_json, wyslij_json, zegar

KATALOG = os.path.dirname(os.path.abspath(__file__))
BAZA = os.path.join(KATALOG, "rowerownia.db")
ZDJECIA = os.path.join(KATALOG, "zdjecia")

# ====================================================================== GOTOWE - baza
SCHEMAT = """
CREATE TABLE IF NOT EXISTS stan    (rowerownia TEXT PRIMARY KEY, json TEXT, czas INTEGER);
CREATE TABLE IF NOT EXISTS alarmy  (id TEXT PRIMARY KEY, rowerownia TEXT, typ TEXT, wezel TEXT,
                                    czas INTEGER, opis TEXT, zdjecie INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS wezly   (wezel TEXT PRIMARY KEY, rowerownia TEXT, stan TEXT, rssi INTEGER,
                                    snr REAL, skoki INTEGER, czas INTEGER);
CREATE TABLE IF NOT EXISTS zdarzenia (czas INTEGER, rowerownia TEXT, temat TEXT, json TEXT);
CREATE TABLE IF NOT EXISTS karty   (uid TEXT PRIMARY KEY, osoba TEXT);
"""


class Baza:
    def __init__(self):
        self.db = sqlite3.connect(BAZA, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMAT)
        self.blokada = threading.Lock()

    def wykonaj(self, sql, parametry=()):
        with self.blokada:
            self.db.execute(sql, parametry)
            self.db.commit()

    def zapytaj(self, sql, parametry=()):
        with self.blokada:
            return [dict(w) for w in self.db.execute(sql, parametry).fetchall()]


baza = Baza()
mqtt = nowy_klient(config.ID_SERWER)
app = Flask(__name__, static_folder=None)


# ====================================================================== TODO - zapis danych z MQTT
def obsluz_stan(r, d):
    """TODO: INSERT OR REPLACE INTO stan (rowerownia, json, czas) - json = json.dumps(d)"""


def obsluz_alarm(r, d):
    """TODO: INSERT OR IGNORE INTO alarmy (id, rowerownia, typ, wezel, czas, opis) z pól d.
    (zdjęcie może przyjść PRZED alarmem - wtedy wiersz już istnieje, patrz obsluz_zdjecie)"""


def obsluz_zdjecie(r, alarm_id, jpg):
    """TODO: zapisz plik ZDJECIA/<alarm_id>.jpg; w tabeli alarmy ustaw zdjecie = 1
    (jeśli alarmu jeszcze nie ma - INSERT OR IGNORE z samym id i rowerownia, potem UPDATE)."""


def obsluz_status(r, wezel, d):
    """TODO: INSERT OR REPLACE INTO wezly (wezel, rowerownia, stan, rssi, snr, skoki, czas=teraz())
    - rssi/snr/skoki mogą nie istnieć -> d.get(...) da None."""


def obsluz_zdarzenie(r, temat, d):
    """TODO: drzwi/stan, ruch, miejsca -> INSERT INTO zdarzenia (historia do wykresów w raporcie).
    miejsca przychodzą co 60 s - zapisuj je tylko przy zmianie 'zajete', żeby baza nie puchła."""


# ====================================================================== GOTOWE - MQTT
def po_polaczeniu(k, *x):
    print(f"[{zegar()}] Serwer połączony z brokerem {ARGS.host}")
    k.subscribe("rowerownia/#", qos=1)


def wiadomosc(k, u, m):
    cz = m.topic.split("/")
    if len(cz) < 3:
        return
    r = cz[1]
    try:
        if cz[2:4] == ["kamera", "zdjecie"] and len(cz) == 5:
            return obsluz_zdjecie(r, cz[4], m.payload)
        d = wczytaj_json(m.payload)
        if d is None:
            return
        if cz[2:] == ["stan"]:
            obsluz_stan(r, d)
        elif cz[2:] == ["alarm"]:
            obsluz_alarm(r, d)
        elif len(cz) == 5 and cz[2] == "wezel":
            obsluz_status(r, cz[3], d)
        elif cz[2:] in (["drzwi", "stan"], ["ruch"], ["miejsca"]):
            obsluz_zdarzenie(r, "/".join(cz[2:]), d)
    except Exception as e:
        print(f"[{zegar()}] Błąd przy {m.topic}: {e!r}")


def publikuj_karty():
    karty = {w["uid"]: w["osoba"] for w in baza.zapytaj("SELECT uid, osoba FROM karty")}
    wyslij_json(mqtt, config.t_karty("A"), {"czas": teraz(), "karty": karty}, retain=True)
    return karty


# ====================================================================== GOTOWE - API
@app.get("/")
def strona():
    return send_from_directory(os.path.join(KATALOG, "templates"), "index.html")


@app.get("/api/stan")
def api_stan():
    return jsonify({w["rowerownia"]: json.loads(w["json"]) for w in baza.zapytaj("SELECT * FROM stan")})


@app.get("/api/alarmy")
def api_alarmy():
    return jsonify(baza.zapytaj("SELECT * FROM alarmy ORDER BY czas DESC LIMIT 50"))


@app.get("/api/wezly")
def api_wezly():
    return jsonify(baza.zapytaj("SELECT * FROM wezly ORDER BY rowerownia, wezel"))


@app.get("/zdjecie/<alarm_id>")
def zdjecie(alarm_id):
    plik = os.path.join(ZDJECIA, os.path.basename(alarm_id) + ".jpg")
    if not os.path.exists(plik):
        abort(404)
    return send_file(plik, mimetype="image/jpeg")


@app.route("/api/karty", methods=["GET", "POST"])
def api_karty():
    if request.method == "POST":
        nowe = request.get_json(force=True)
        if not isinstance(nowe, dict):
            abort(400)
        baza.wykonaj("DELETE FROM karty")
        for uid, osoba in nowe.items():
            baza.wykonaj("INSERT INTO karty VALUES (?, ?)", (str(uid).upper().replace(" ", ""), str(osoba)))
        return jsonify(publikuj_karty())
    return jsonify({w["uid"]: w["osoba"] for w in baza.zapytaj("SELECT uid, osoba FROM karty")})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="localhost", help="broker serwera")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--www", type=int, default=config.HTTP_PORT)
    ARGS = ap.parse_args()
    linie_od_razu()
    os.makedirs(ZDJECIA, exist_ok=True)
    mqtt.on_connect = po_polaczeniu
    mqtt.on_message = wiadomosc
    mqtt.connect(ARGS.host, ARGS.port, 30)
    mqtt.loop_start()
    app.run(host="0.0.0.0", port=ARGS.www)
