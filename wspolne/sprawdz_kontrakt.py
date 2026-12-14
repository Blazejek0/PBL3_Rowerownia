#!/usr/bin/env python3
"""
WALIDATOR KONTRAKTU - nasłuchuje na brokerze i sprawdza każdą wiadomość
z tematów rowerownia/# z KONTRAKT.md (temat, pola JSON, typy, dozwolone wartości).

Użycie:
  python3 sprawdz_kontrakt.py                 # broker na localhost
  python3 sprawdz_kontrakt.py --host 192.168.50.1
  python3 sprawdz_kontrakt.py --test          # autotest na przykładach z kontraktu

Wynik:  OK      - wiadomość zgodna z kontraktem
        UWAGA   - zgodna, ale ma pola spoza kontraktu (nie przeszkadza, ale ustalcie je)
        BŁĄD    - niezgodna: popraw nadawcę, zanim połączycie moduły

Można też użyć w swoim kodzie:  from sprawdz_kontrakt import sprawdz
"""
import os
import argparse
import json
import re
import sys

import config

OPC = "opcjonalne"
ZAWSZE = "wymagane"

STANY_DRZWI = ("otwarte", "zamkniete")
STANY_WEZLA = ("online", "offline")


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v):
    return (isinstance(v, (int, float))) and not isinstance(v, bool)


def _czas(v):
    return _int(v) and 1_600_000_000 < v < 2_500_000_000   # sekundy Unix, nie milisekundy


def _str(v):
    return isinstance(v, str) and v != ""


def _karta(v):
    return isinstance(v, str) and re.fullmatch(r"[0-9A-F]{8,20}", v) is not None


# pole: (czy wymagane, funkcja sprawdzająca, opis dla człowieka)
POLA_WEZEL = (ZAWSZE, _str, "tekst, np. A-drzwi-01")
POLA_CZAS_W = (ZAWSZE, _czas, "liczba całkowita, sekundy Unix (int(time.time()))")
POLA_CZAS_O = (OPC, _czas, "liczba całkowita, sekundy Unix")

SCHEMATY = [
    {
        "nazwa": "rfid/odczyt",
        "wzor": r"rowerownia/(A)/rfid/odczyt",
        "pola": {"wezel": POLA_WEZEL,
                 "karta": (ZAWSZE, _karta, "UID karty, WIELKIE litery hex bez spacji, np. 04A1B2C3"),
                 "czas": POLA_CZAS_O},
    },
    {
        "nazwa": "rfid/decyzja",
        "wzor": r"rowerownia/(A)/rfid/decyzja",
        "pola": {"wezel": POLA_WEZEL,
                 "karta": (ZAWSZE, _karta, "UID karty"),
                 "decyzja": (ZAWSZE, lambda v: v in ("otworz", "odmowa"), "otworz | odmowa"),
                 "osoba": (ZAWSZE, lambda v: isinstance(v, str), "tekst, pusty przy odmowie"),
                 "czas": POLA_CZAS_W},
    },
    {
        "nazwa": "drzwi/stan",
        "wzor": r"rowerownia/([ABC])/drzwi/stan",
        "pola": {"wezel": POLA_WEZEL,
                 "stan": (ZAWSZE, lambda v: v in STANY_DRZWI, "otwarte | zamkniete (bez polskich znaków)"),
                 "czas": POLA_CZAS_O},
    },
    {
        "nazwa": "ruch",
        "wzor": r"rowerownia/(A)/ruch",
        "pola": {"wezel": POLA_WEZEL, "czas": POLA_CZAS_O,      # ESP nie zna godziny - czas opcjonalny (1.3)
                 "ruch": (ZAWSZE, lambda v: v is True, "true")},
    },
    {
        "nazwa": "miejsca",
        "wzor": r"rowerownia/([ABC])/miejsca",
        "pola": {"wezel": POLA_WEZEL, "czas": POLA_CZAS_W,
                 "liczba": (ZAWSZE, lambda v: _int(v) and 0 < v <= 64, "liczba miejsc, int > 0"),
                 "zajete": (ZAWSZE, lambda v: isinstance(v, list) and all(x in (0, 1) and _int(x) for x in v),
                            "lista 0/1 (1 = zajęte), kolejność jak w strefach"),
                 "wolne": (ZAWSZE, _int, "int")},
        "dodatkowo": lambda d: (
            ([] if len(d["zajete"]) == d["liczba"] else [f"długość 'zajete' ({len(d['zajete'])}) != 'liczba' ({d['liczba']})"])
            + ([] if d["wolne"] == d["liczba"] - sum(d["zajete"]) else ["'wolne' != liczba - suma(zajete)"])),
    },
    {
        "nazwa": "alarm",
        "wzor": r"rowerownia/([ABC])/alarm",
        "pola": {"id": (ZAWSZE, lambda v: isinstance(v, str) and re.fullmatch(r"[ABC]-\d{10}-\d{2}", v) is not None,
                        "<R>-<czas>-<nr 2 cyfry>, np. A-1764340000-01"),
                 "rowerownia": (ZAWSZE, lambda v: v in config.ROWEROWNIE, "A | B | C (zgodna z tematem)"),
                 "typ": (ZAWSZE, lambda v: v in config.TYPY_ALARMOW, " | ".join(config.TYPY_ALARMOW)),
                 "wezel": POLA_WEZEL, "czas": POLA_CZAS_W,
                 "opis": (ZAWSZE, lambda v: isinstance(v, str), "krótki tekst dla operatora")},
    },
    {
        "nazwa": "wezel/status",
        "wzor": r"rowerownia/([ABC])/wezel/([ABC]-[A-Za-z0-9-]+)/status",
        "pola": {"stan": (ZAWSZE, lambda v: v in STANY_WEZLA, "online | offline"),
                 "rssi": (OPC, _int, "dBm, int"),
                 "snr": (OPC, _num, "dB (tylko LoRa)"),
                 "czas_pracy_s": (OPC, _int, "int"),
                 "skoki": (OPC, _int, "liczba skoków w mesh, int"),
                 "bateria": (OPC, lambda v: v is None or (_int(v) and 0 <= v <= 100), "0-100 lub null"),
                 "czas": POLA_CZAS_O},
    },
    {
        "nazwa": "konfig/karty",
        "wzor": r"rowerownia/(A)/konfig/karty",
        "pola": {"czas": POLA_CZAS_W,
                 "karty": (ZAWSZE, lambda v: isinstance(v, dict) and all(_karta(k) and isinstance(o, str) for k, o in v.items()),
                           "słownik {\"UID\": \"Imię Nazwisko\"}")},
    },
    {
        "nazwa": "konfig/zdjecie",
        "wzor": r"rowerownia/(A)/konfig/zdjecie",
        "pola": {"czas": POLA_CZAS_W,
                 "nr": (ZAWSZE, lambda v: _int(v) and 1 <= v <= 16, "numer zdjęcia 1-16 (kolejność nazw w folderze)")},
    },
    {
        "nazwa": "stan",
        "wzor": r"rowerownia/([ABC])/stan",
        "pola": {"rowerownia": (ZAWSZE, lambda v: v in config.ROWEROWNIE, "A | B | C"),
                 "czas": POLA_CZAS_W,
                 "wolne": (ZAWSZE, lambda v: v is None or _int(v), "int lub null (brak danych)"),
                 "liczba": (ZAWSZE, lambda v: v is None or _int(v), "int lub null"),
                 "drzwi": (ZAWSZE, lambda v: v is None or v in STANY_DRZWI, "otwarte | zamkniete | null"),
                 "wezly": (ZAWSZE, lambda v: isinstance(v, dict) and all(s in STANY_WEZLA for s in v.values()),
                           "{\"id węzła\": \"online\"|\"offline\"}"),
                 "alarmy_24h": (ZAWSZE, _int, "int")},
    },
    {
        "nazwa": "kamera/zdjecie",
        "wzor": r"rowerownia/(A)/kamera/zdjecie/([ABC]-\d{10}-\d{2})",
        "binarny": True,
    },
]


def sprawdz(temat, payload):
    """Zwraca (nazwa_schematu, lista_bledow, lista_uwag)."""
    for s in SCHEMATY:
        m = re.fullmatch(s["wzor"], temat)
        if not m:
            continue
        r = m.group(1)
        if s.get("binarny"):
            bledy = []
            if not payload.startswith(b"\xff\xd8"):
                bledy.append("to nie jest JPEG (brak FF D8 na początku)")
            if len(payload) > 300_000:
                bledy.append(f"za duże zdjęcie: {len(payload)} B (max 300 kB, użyj 640x480, jakość 80)")
            return s["nazwa"], bledy, []
        try:
            d = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as e:
            return s["nazwa"], [f"to nie jest poprawny JSON: {e}"], []
        if not isinstance(d, dict):
            return s["nazwa"], ["JSON musi być obiektem {...}"], []
        bledy, uwagi = [], []
        for pole, (wym, fn, opis) in s["pola"].items():
            if pole not in d:
                if wym == ZAWSZE:
                    bledy.append(f"brak pola '{pole}' ({opis})")
                continue
            if not fn(d[pole]):
                bledy.append(f"pole '{pole}' = {d[pole]!r} - oczekiwano: {opis}")
        for pole in d:
            if pole not in s["pola"]:
                uwagi.append(f"pole spoza kontraktu: '{pole}'")
        if not bledy:
            if "wezel" in d and not str(d["wezel"]).startswith(r + "-"):
                bledy.append(f"węzeł '{d['wezel']}' nie pasuje do rowerowni {r} z tematu")
            if "rowerownia" in d and d["rowerownia"] != r:
                bledy.append(f"pole 'rowerownia'={d['rowerownia']} a temat mówi {r}")
            if s["nazwa"] == "wezel/status" and not m.group(2).startswith(r + "-"):
                bledy.append(f"węzeł '{m.group(2)}' w temacie nie pasuje do rowerowni {r}")
            if s["nazwa"] == "alarm" and not d["id"].startswith(r + "-"):
                bledy.append("id alarmu musi zaczynać się literą rowerowni")
            if "dodatkowo" in s:
                bledy += s["dodatkowo"](d)
        return s["nazwa"], bledy, uwagi
    return None, [f"temat spoza kontraktu: {temat}"], []


def wypisz(temat, payload, retain=False, qos=None):
    nazwa, bledy, uwagi = sprawdz(temat, payload)
    tresc = f"<{len(payload)} B binarnie>" if nazwa == "kamera/zdjecie" else payload.decode("utf-8", "replace")[:160]
    znaczniki = (" [retained]" if retain else "") + (f" [QoS{qos}]" if qos is not None else "")
    if bledy:
        print(f"\033[31mBŁĄD \033[0m {temat}{znaczniki}\n       {tresc}")
        for b in bledy:
            print(f"       - {b}")
    elif uwagi:
        print(f"\033[33mUWAGA\033[0m {temat}{znaczniki}  {tresc}")
        for u in uwagi:
            print(f"       - {u}")
    else:
        print(f"\033[32mOK   \033[0m {temat}{znaczniki}  {tresc}")
    return not bledy


PRZYKLADY = [
    ("rowerownia/A/rfid/odczyt", {"wezel": "A-drzwi-01", "karta": "04A1B2C3"}, True),
    ("rowerownia/A/rfid/decyzja", {"wezel": "A-drzwi-01", "karta": "04A1B2C3", "decyzja": "otworz",
                                   "osoba": "Jan Kowalski", "czas": 1764340000}, True),
    ("rowerownia/A/drzwi/stan", {"wezel": "A-drzwi-01", "stan": "otwarte"}, True),
    ("rowerownia/B/drzwi/stan", {"wezel": "B-wezel-01", "stan": "zamkniete"}, True),
    ("rowerownia/A/ruch", {"wezel": "A-wizja-01", "czas": 1764340000, "ruch": True}, True),
    ("rowerownia/A/miejsca", {"wezel": "A-wizja-01", "czas": 1764340000, "liczba": 6,
                              "zajete": [1, 0, 0, 1, 1, 0], "wolne": 3}, True),
    ("rowerownia/A/alarm", {"id": "A-1764340000-01", "rowerownia": "A", "typ": "otwarcie_bez_karty",
                            "wezel": "A-drzwi-01", "czas": 1764340000, "opis": "Drzwi otwarte bez karty"}, True),
    ("rowerownia/C/wezel/C-lora-01/status", {"stan": "online", "rssi": -97, "snr": 4.5, "bateria": None}, True),
    ("rowerownia/A/konfig/karty", {"czas": 1764340000, "karty": {"04A1B2C3": "Jan Kowalski"}}, True),
    ("rowerownia/A/konfig/zdjecie", {"czas": 1764340000, "nr": 2}, True),
    ("rowerownia/A/konfig/zdjecie", {"czas": 1764340000, "nr": 0}, False),
    ("rowerownia/A/stan", {"rowerownia": "A", "czas": 1764340000, "wolne": 3, "liczba": 6, "drzwi": "zamkniete",
                           "wezly": {"A-drzwi-01": "online", "A-wizja-01": "online"}, "alarmy_24h": 1}, True),
    # celowo złe:
    ("rowerownia/A/drzwi/stan", {"wezel": "A-drzwi-01", "stan": "otwarte!"}, False),
    ("rowerownia/A/miejsca", {"wezel": "A-wizja-01", "czas": 1764340000123, "liczba": 6,
                              "zajete": [1, 0, 0, 1, 1, 0], "wolne": 3}, False),
    ("rowerownia/A/rfid/odczyt", {"wezel": "A-drzwi-01", "karta": "04 a1 b2 c3"}, False),
    ("rowerownia/A/drzwi", {"stan": "otwarte"}, False),
]


def autotest():
    ok = True
    for t, d, oczekiwane in PRZYKLADY:
        _, bledy, _ = sprawdz(t, json.dumps(d).encode())
        if (not bledy) != oczekiwane:
            ok = False
            print("AUTOTEST ZAWIÓDŁ:", t, d, bledy)
    _, b, _ = sprawdz("rowerownia/A/kamera/zdjecie/A-1764340000-01", b"\xff\xd8\xff\xe0abc")
    ok = ok and not b
    print("Autotest walidatora:", "OK" if ok else "BŁĄD")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        sys.exit(0 if autotest() else 1)

    import paho.mqtt.client as mqtt
    sys.stdout.reconfigure(line_buffering=True)
    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sprawdz-kontrakt-{os.getpid()}")
    except AttributeError:
        c = mqtt.Client(client_id=f"sprawdz-kontrakt-{os.getpid()}")
    c.on_connect = lambda cl, *x: (print(f"Walidator kontraktu v{config.KONTRAKT_WERSJA} - nasłuch {a.host}:{a.port}"),
                                   cl.subscribe("rowerownia/#", qos=1))
    c.on_message = lambda cl, u, m: wypisz(m.topic, m.payload, m.retain, m.qos)
    c.connect(a.host, a.port, 30)
    try:
        c.loop_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
