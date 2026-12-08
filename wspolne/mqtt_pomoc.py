"""Drobne funkcje wspólne dla programów w Pythonie (nie trzeba ich zmieniać)."""
import json
import sys
import time

import paho.mqtt.client as mqtt


def nowy_klient(client_id):
    """Klient MQTT działający z paho-mqtt 1.x i 2.x."""
    try:
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    except AttributeError:
        return mqtt.Client(client_id=client_id)


def teraz():
    """Czas w kontrakcie: sekundy Unix jako int."""
    return int(time.time())


def zegar():
    return time.strftime("%H:%M:%S")


def wyslij_json(klient, temat, dane, qos=1, retain=False):
    """Publikuje słownik jako JSON (UTF-8, polskie znaki bez \\u)."""
    return klient.publish(temat, json.dumps(dane, ensure_ascii=False, separators=(",", ":")), qos=qos, retain=retain)


def wczytaj_json(payload):
    """bytes -> dict albo None, jeśli to nie JSON."""
    try:
        d = json.loads(payload.decode("utf-8"))
        return d if isinstance(d, dict) else None
    except (ValueError, UnicodeDecodeError):
        return None


def linie_od_razu():
    sys.stdout.reconfigure(line_buffering=True)
