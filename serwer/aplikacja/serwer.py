#!/usr/bin/env python3
"""Centralny serwer rowerowni. MQTT 1.2 → SQLite → Flask i panel operatora.

API panelu:
  GET /api/stan, /api/alarmy, /api/wezly, /api/karty
  GET /zdjecie/<id>   zdjęcie alarmowe JPEG
  POST /api/karty    pełna lista jako {"UID": "Imię"}
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
from flask import Flask, abort, jsonify, request, send_file, send_from_directory
from paho.mqtt.client import MQTT_ERR_SUCCESS

import config
from mqtt_pomoc import linie_od_razu, nowy_klient, teraz, wczytaj_json, wyslij_json, zegar
from sprawdz_kontrakt import sprawdz

KATALOG = Path(__file__).resolve().parent
DANE = Path(os.environ.get("PBL3_DANE", KATALOG)).resolve()
DANE.mkdir(parents=True, exist_ok=True)
BAZA = DANE / "rowerownia.db"
ZDJECIA = DANE / "zdjecia"
ID_ALARMU = re.compile(r"[ABC]-[0-9]{10}-(?:0[1-9]|[1-9][0-9])")
UID_KARTY = re.compile(r"[0-9A-F]{8,20}")
MAKS_JPEG_B = 300_000

SCHEMAT = """
CREATE TABLE IF NOT EXISTS stan    (rowerownia TEXT PRIMARY KEY, json TEXT, czas INTEGER);
CREATE TABLE IF NOT EXISTS alarmy  (id TEXT PRIMARY KEY, rowerownia TEXT, typ TEXT, wezel TEXT,
                                    czas INTEGER, opis TEXT, zdjecie INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS wezly   (wezel TEXT PRIMARY KEY, rowerownia TEXT, stan TEXT, rssi INTEGER,
                                    snr REAL, skoki INTEGER, czas INTEGER);
CREATE TABLE IF NOT EXISTS zdarzenia (czas INTEGER, rowerownia TEXT, temat TEXT, json TEXT);
CREATE TABLE IF NOT EXISTS karty   (uid TEXT PRIMARY KEY, osoba TEXT);
CREATE TABLE IF NOT EXISTS metadane (klucz TEXT PRIMARY KEY);
CREATE INDEX IF NOT EXISTS zdarzenia_zrodlo ON zdarzenia (rowerownia, temat, czas);
CREATE INDEX IF NOT EXISTS alarmy_czas ON alarmy (czas);
"""


class Baza:
    def __init__(self):
        self.db = sqlite3.connect(BAZA, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMAT)
        self.blokada = threading.Lock()

    def wykonaj(self, sql, parametry=()):
        with self.blokada, self.db:
            self.db.execute(sql, parametry)

    def zapytaj(self, sql, parametry=()):
        with self.blokada:
            return [dict(w) for w in self.db.execute(sql, parametry)]

    def zastap_karty(self, karty):
        with self.blokada, self.db:
            self.db.execute("DELETE FROM karty")
            self.db.executemany("INSERT INTO karty VALUES (?, ?)", karty.items())
            self.db.execute("INSERT OR IGNORE INTO metadane VALUES ('karty_zapisane')")


baza = Baza()
mqtt = nowy_klient(config.ID_SERWER)
mqtt.max_queued_messages_set(32)
blokada_kart = threading.Lock()
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 256_000


def obsluz_stan(r, d):
    wolne, liczba = d["wolne"], d["liczba"]
    if (wolne is not None and wolne < 0 or liczba is not None and liczba < 0
            or wolne is not None and liczba is not None and wolne > liczba
            or d["alarmy_24h"] < 0):
        raise ValueError("niespójne liczniki stanu")
    baza.wykonaj("""
        INSERT INTO stan (rowerownia, json, czas) VALUES (?, ?, ?)
        ON CONFLICT(rowerownia) DO UPDATE SET json = excluded.json, czas = excluded.czas
        WHERE excluded.czas >= stan.czas
    """, (r, json.dumps(d, ensure_ascii=False, allow_nan=False), d["czas"]))


def obsluz_alarm(r, d):
    if not ID_ALARMU.fullmatch(d["id"]):
        raise ValueError("niepoprawny identyfikator alarmu")
    # Zdjęcie może już istnieć. Aktualizacja uzupełnia tylko rekord bez metadanych.
    baza.wykonaj("""
        INSERT INTO alarmy (id, rowerownia, typ, wezel, czas, opis)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            rowerownia = excluded.rowerownia, typ = excluded.typ, wezel = excluded.wezel,
            czas = excluded.czas, opis = excluded.opis
        WHERE alarmy.typ IS NULL
    """, (d["id"], r, d["typ"], d["wezel"], d["czas"], d["opis"]))


def obsluz_zdjecie(r, alarm_id, jpg):
    if r != "A" or not ID_ALARMU.fullmatch(alarm_id) or not alarm_id.startswith("A-"):
        raise ValueError("niepoprawny identyfikator zdjęcia")
    if len(jpg) > MAKS_JPEG_B or not jpg.startswith(b"\xff\xd8\xff") or not jpg.endswith(b"\xff\xd9"):
        raise ValueError("oczekiwano kompletnego JPEG do 300 kB")
    ZDJECIA.mkdir(exist_ok=True)
    plik = ZDJECIA / (alarm_id + ".jpg")
    with baza.blokada, baza.db:
        istniejace = baza.db.execute("SELECT zdjecie FROM alarmy WHERE id = ?", (alarm_id,)).fetchone()
        if istniejace and istniejace["zdjecie"] and plik.is_file():
            return
        tymczasowy = None
        try:
            with tempfile.NamedTemporaryFile(dir=ZDJECIA, suffix=".tmp", delete=False) as f:
                tymczasowy = Path(f.name)
                f.write(jpg)
            tymczasowy.replace(plik)
            baza.db.execute("""
                INSERT INTO alarmy (id, rowerownia, zdjecie) VALUES (?, ?, 1)
                ON CONFLICT(id) DO UPDATE SET zdjecie = 1
            """, (alarm_id, r))
        finally:
            if tymczasowy is not None:
                tymczasowy.unlink(missing_ok=True)


def obsluz_status(r, wezel, d):
    if "snr" in d and not math.isfinite(d["snr"]):
        raise ValueError("SNR musi być skończoną liczbą")
    baza.wykonaj("""
        INSERT INTO wezly (wezel, rowerownia, stan, rssi, snr, skoki, czas)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(wezel) DO UPDATE SET
            rowerownia = excluded.rowerownia, stan = excluded.stan, rssi = excluded.rssi,
            snr = excluded.snr, skoki = excluded.skoki, czas = excluded.czas
        WHERE excluded.czas >= wezly.czas
    """, (wezel, r, d["stan"], d.get("rssi"), d.get("snr"), d.get("skoki"), d.get("czas", teraz())))


def obsluz_zdarzenie(r, temat, d):
    czas = d.get("czas", teraz())
    zapis = json.dumps(d, sort_keys=True, ensure_ascii=False, allow_nan=False)
    with baza.blokada, baza.db:
        if temat in ("miejsca", "drzwi/stan"):
            ostatnie = baza.db.execute("""
                SELECT czas, json FROM zdarzenia
                WHERE rowerownia = ? AND temat = ? AND json_extract(json, '$.wezel') = ?
                ORDER BY czas DESC, rowid DESC LIMIT 1
            """, (r, temat, d["wezel"])).fetchone()
            pole = "zajete" if temat == "miejsca" else "stan"
            if ostatnie and (czas < ostatnie["czas"] or json.loads(ostatnie["json"])[pole] == d[pole]):
                return
        elif baza.db.execute("""
            SELECT 1 FROM zdarzenia WHERE rowerownia = ? AND temat = ? AND czas = ? AND json = ?
        """, (r, temat, czas, zapis)).fetchone():
            return
        baza.db.execute("INSERT INTO zdarzenia VALUES (?, ?, ?, ?)", (czas, r, temat, zapis))


def po_polaczeniu(k, u, flagi, kod, *x):
    if kod != 0:
        print(f"[{zegar()}] Broker odmówił połączenia: {kod}")
        return
    print(f"[{zegar()}] Serwer połączony z brokerem")
    k.subscribe(config.PREFIKS + "/#", qos=1)
    with blokada_kart:
        karty = odczytaj_karty()
        if karty or baza.zapytaj("SELECT 1 FROM metadane WHERE klucz = 'karty_zapisane'"):
            publikuj_karty(karty)


def wiadomosc(k, u, m):
    cz = m.topic.split("/")
    if len(cz) < 3 or cz[0] != config.PREFIKS or cz[1] not in config.ROWEROWNIE:
        return
    r = cz[1]
    if m.topic in (config.t_odczyt(), config.t_decyzja(), config.t_karty()):
        return
    try:
        # Puste retained usuwa wpis z brokera i nie jest zdarzeniem w historii.
        if not m.payload:
            return
        nazwa, bledy, _ = sprawdz(m.topic, m.payload)
        if bledy:
            raise ValueError("; ".join(bledy))
        if nazwa == "kamera/zdjecie":
            return obsluz_zdjecie(r, cz[4], m.payload)
        d = wczytaj_json(m.payload)
        if nazwa == "stan":
            obsluz_stan(r, d)
        elif nazwa == "alarm":
            obsluz_alarm(r, d)
        elif nazwa == "wezel/status":
            obsluz_status(r, cz[3], d)
        elif nazwa in ("drzwi/stan", "ruch", "miejsca"):
            obsluz_zdarzenie(r, nazwa, d)
    except (ValueError, OverflowError, OSError, sqlite3.Error) as e:
        print(f"[{zegar()}] Odrzucono {m.topic}: {e}")


def odczytaj_karty():
    return {w["uid"]: w["osoba"] for w in baza.zapytaj("SELECT uid, osoba FROM karty ORDER BY uid")}


def publikuj_karty(karty):
    if mqtt.is_connected():
        wynik = wyslij_json(mqtt, config.t_karty(), {"czas": teraz(), "karty": karty}, retain=True)
        if wynik.rc != MQTT_ERR_SUCCESS:
            print(f"[{zegar()}] Broker nie przyjął listy RFID (kod {wynik.rc})")


@app.get("/")
def strona():
    return send_from_directory(KATALOG / "templates", "index.html")


@app.get("/api/stan")
def api_stan():
    koniec = teraz()
    wiersze = baza.zapytaj("""
        SELECT stan.rowerownia, stan.json, coalesce(liczniki.n, 0) AS alarmy_24h
        FROM stan
        LEFT JOIN (
            SELECT rowerownia, count(*) AS n FROM alarmy
            WHERE typ IS NOT NULL AND czas BETWEEN ? AND ?
            GROUP BY rowerownia
        ) AS liczniki ON liczniki.rowerownia = stan.rowerownia
    """, (koniec - 86_400, koniec))
    return jsonify({w["rowerownia"]: {**json.loads(w["json"]), "alarmy_24h": w["alarmy_24h"]}
                    for w in wiersze})


@app.get("/api/alarmy")
def api_alarmy():
    return jsonify(baza.zapytaj("""
        SELECT * FROM alarmy WHERE typ IS NOT NULL ORDER BY czas DESC, id DESC LIMIT 50
    """))


@app.get("/api/wezly")
def api_wezly():
    return jsonify(baza.zapytaj("SELECT * FROM wezly ORDER BY rowerownia, wezel"))


@app.get("/zdjecie/<alarm_id>")
def zdjecie(alarm_id):
    if not ID_ALARMU.fullmatch(alarm_id):
        abort(404)
    plik = ZDJECIA / (alarm_id + ".jpg")
    if not plik.is_file() or not baza.zapytaj("SELECT 1 FROM alarmy WHERE id = ? AND zdjecie = 1", (alarm_id,)):
        abort(404)
    return send_file(plik, mimetype="image/jpeg")


@app.route("/api/karty", methods=["GET", "POST"])
def api_karty():
    if request.method == "GET":
        return jsonify(odczytaj_karty())
    nowe = request.get_json(force=True, silent=True)
    if not isinstance(nowe, dict):
        return jsonify(blad="Lista kart musi być obiektem JSON."), 400
    karty = {}
    for uid, osoba in nowe.items():
        uid = uid.upper().replace(" ", "")
        if not UID_KARTY.fullmatch(uid) or uid in karty:
            return jsonify(blad="Podaj unikalne UID składające się z 8–20 cyfr szesnastkowych."), 400
        if not isinstance(osoba, str) or not osoba.strip():
            return jsonify(blad="Wpisz nazwę osoby dla każdej karty."), 400
        karty[uid] = osoba.strip()
    with blokada_kart:
        baza.zastap_karty(karty)
        publikuj_karty(karty)
    return jsonify(karty)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="localhost", help="broker serwera")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--www", type=int, default=config.HTTP_PORT)
    ap.add_argument("--bind", default="0.0.0.0", help="adres nasłuchu HTTP")
    args = ap.parse_args()
    linie_od_razu()
    mqtt.on_connect = po_polaczeniu
    mqtt.on_message = wiadomosc
    mqtt.connect_async(args.host, args.port, 30)
    mqtt.loop_start()
    try:
        app.run(host=args.bind, port=args.www)
    finally:
        mqtt.disconnect()
        mqtt.loop_stop()
