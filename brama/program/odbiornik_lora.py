#!/usr/bin/env python3
"""
ODBIORNIK LoRa NA BRAMIE - Błażej
Sprzęt: LoRa-E5 mini na USB Raspberry Pi 4 nr 1 (port zwykle /dev/ttyUSB0).

WEJŚCIE:  ramki 12 B z wiaty C (format: KONTRAKT.md rozdz. 5, kod: wspolne/lora_ramka.py)
WYJŚCIE:  tematy MQTT na brokerze bramy (KONTRAKT.md rozdz. 3-4):
  rowerownia/C/wezel/C-lora-01/status   {"stan":"online","rssi":-101,"snr":-2.5,"bateria":null}  retained
  rowerownia/C/miejsca                  {"wezel":"C-lora-01","czas":..,"liczba":8,"zajete":[..],"wolne":..} retained QoS0
  rowerownia/C/drzwi/stan               {"wezel":"C-lora-01","stan":"otwarte"}  - tylko przy ZMIANIE flagi
  rowerownia/C/alarm                    typ wiata_otwarta | sabotaz | wezel_offline | lora_zly_podpis

Działa jako WĄTEK bramy (brama.py --lora-port /dev/ttyUSB0) - tak jak w raporcie, rozdz. 13.4.
Można go też uruchomić osobno, do testów (poniżej).

Test bez sprzętu:
  terminal 1:  python3 ../../wspolne/udawaj_lora.py        -> poda port, np. /dev/pts/5
  terminal 2:  python3 ../../wspolne/sprawdz_kontrakt.py
  terminal 3:  python3 odbiornik_lora.py --port /dev/pts/5

Części GOTOWE nie trzeba zmieniać. Do napisania są funkcje oznaczone TODO.
"""
import argparse
import os
import re
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
import serial  # pyserial

import config
import lora_ramka as L
from mqtt_pomoc import linie_od_razu, nowy_klient, teraz, wyslij_json, zegar

RE_INFO = re.compile(r"\+TEST: LEN:(\d+), RSSI:(-?\d+), SNR:(-?[\d.]+)")
RE_RX = re.compile(r'\+TEST: RX "([0-9A-Fa-f]+)"')


class Odbiornik:
    def __init__(self, a):
        self.a = a
        self.k = nowy_klient(config.ID_ODBIORNIK_LORA)
        self.k.will_set(config.t_status("A", config.ID_ODBIORNIK_LORA), '{"stan":"offline"}', qos=1, retain=True)
        self.port = serial.Serial(a.port, 9600, timeout=1)
        # stan pamiętany między ramkami
        self.ostatni_nr = None          # numer ostatniej przyjętej ramki
        self.ostatnio_odebrano = None   # time.time() ostatniej poprawnej ramki
        self.otwarte = None             # ostatni znany stan flagi otwarcia
        self.offline_zgloszony = False
        self.nr_alarmu = 0

    # ------------------------------------------------------------------ GOTOWE
    def at(self, komenda, oczekiwane, czas_s=2.0):
        """Wysyła komendę AT i czeka na linię zawierającą `oczekiwane`.
        Próbuje 3 razy, bo moduł po trybie odbioru potrafi zgubić znaki pierwszej odpowiedzi."""
        for proba in range(3):
            self.port.reset_input_buffer()
            self.port.write((komenda + "\r\n").encode())
            koniec = time.time() + czas_s
            while time.time() < koniec:
                linia = self.port.readline().decode(errors="replace").strip()
                if linia:
                    print(f"  {komenda[:20]:20} <- {linia}")
                if oczekiwane in linia:
                    return True
        raise RuntimeError(f"LoRa-E5 nie odpowiedział na {komenda}")

    def ustaw_modul(self):
        self.at("AT", "+AT: OK")
        self.at("AT+MODE=TEST", "+MODE: TEST")
        self.at("AT+TEST=RFCFG,868.5,SF9,125,12,15,14,ON,OFF,OFF", "+TEST: RFCFG")
        self.at("AT+TEST=RXLRPKT", "+TEST: RXLRPKT")      # ciągły odbiór

    def petla_odbioru(self):
        """Czyta linie z modułu. Para linii LEN/RSSI/SNR + RX "hex" -> obsluz_ramke()."""
        rssi = snr = None
        while True:
            linia = self.port.readline().decode(errors="replace").strip()
            if not linia:
                continue
            m = RE_INFO.search(linia)
            if m:
                rssi, snr = int(m.group(2)), float(m.group(3))
                continue
            m = RE_RX.search(linia)
            if m:
                self.obsluz_ramke(bytes.fromhex(m.group(1)), rssi, snr)

    def alarm(self, typ, opis):
        self.nr_alarmu = (self.nr_alarmu % 99) + 1
        dane = {"id": f"C-{teraz()}-{self.nr_alarmu:02d}", "rowerownia": "C", "typ": typ,
                "wezel": config.ID_LORA_C, "czas": teraz(), "opis": opis}
        wyslij_json(self.k, config.t_alarm("C"), dane)
        print(f"[{zegar()}] ALARM {typ}: {opis}")

    def publikuj_status(self, stan, rssi=None, snr=None, bateria=None):
        d = {"stan": stan}
        if stan == "online":
            d.update({"rssi": rssi, "snr": snr, "bateria": bateria})
        wyslij_json(self.k, config.t_status("C", config.ID_LORA_C), d, retain=True)

    def publikuj_miejsca(self, bity):
        zajete = L.bity_na_liste(bity, config.LICZBA_MIEJSC_C)
        wyslij_json(self.k, config.t_miejsca("C"), {"wezel": config.ID_LORA_C, "czas": teraz(),
                                                    "liczba": len(zajete), "zajete": zajete,
                                                    "wolne": len(zajete) - sum(zajete)}, qos=0, retain=True)

    def publikuj_drzwi(self, otwarte):
        wyslij_json(self.k, config.t_drzwi("C"), {"wezel": config.ID_LORA_C,
                                                  "stan": "otwarte" if otwarte else "zamkniete"})

    def start(self):
        self.k.connect(self.a.host, self.a.mqtt_port, 30)
        self.k.loop_start()
        wyslij_json(self.k, config.t_status("A", config.ID_ODBIORNIK_LORA), {"stan": "online"}, retain=True)
        self.ustaw_modul()
        print(f"[{zegar()}] Odbiornik LoRa gotowy na {self.a.port}")
        threading.Thread(target=self.pilnuj_ciszy, daemon=True).start()
        self.petla_odbioru()

    # ------------------------------------------------------------------ TODO
    def obsluz_ramke(self, ramka, rssi, snr):
        """Zamienia ramkę z wiaty C na wiadomości MQTT (KONTRAKT rozdz. 5)."""
        # 1. sprawdzamy długość i podpis
        try:
            r = L.rozbierz(config.LORA_KLUCZ, ramka)
        except L.BladRamki as e:
            self.alarm("lora_zly_podpis", f"Ramka odrzucona: {e}")
            return

        # 2. ramka z innego węzła - nie nasza
        if r["id"] != config.LORA_ID_C:
            return

        # 3. ten sam numer = powtórka alarmu, starszy numer = ktoś odtwarza starą ramkę
        if r["nr"] == self.ostatni_nr:
            print(f"[{zegar()}]   nr {r['nr']} powtórka - pominięta")
            return
        if not L.nowszy_numer(r["nr"], self.ostatni_nr):
            self.alarm("lora_zly_podpis", f"Stara ramka nr {r['nr']} (ostatnia {self.ostatni_nr})")
            return

        # 4. ramka przyjęta
        self.ostatni_nr = r["nr"]
        self.ostatnio_odebrano = time.time()
        self.offline_zgloszony = False
        print(f"[{zegar()}] nr {r['nr']} {r['typ']}  RSSI {rssi} dBm  SNR {snr} dB  otwarte={r['otwarte']}")

        # 5. każda ramka: status węzła i miejsca
        self.publikuj_status("online", rssi, snr, r["bateria"])
        self.publikuj_miejsca(r["miejsca_bity"])

        # 6. drzwi - tylko gdy stan się zmienił
        if r["otwarte"] != self.otwarte:
            self.publikuj_drzwi(r["otwarte"])
            self.otwarte = r["otwarte"]

        # 7. alarmy
        if r["typ"] == "ALARM":
            if r["sabotaz"]:
                self.alarm("sabotaz", "Sabotaż węzła w wiacie C")
            if r["otwarte"]:
                self.alarm("wiata_otwarta", "Wiata C otwarta")

    def pilnuj_ciszy(self):
        """Co 30 s: jeśli z wiaty nic nie przyszło przez 15 min, zgłaszamy offline (tylko raz)."""
        start = time.time()
        while True:
            time.sleep(30)
            ostatnio = self.ostatnio_odebrano or start      # nic jeszcze nie przyszło -> liczymy od startu
            if time.time() - ostatnio > config.LORA_OFFLINE_PO_S and not self.offline_zgloszony:
                self.offline_zgloszony = True
                self.publikuj_status("offline")
                self.alarm("wezel_offline", f"Brak ramek z {config.ID_LORA_C} od 15 min")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyUSB0")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--mqtt-port", type=int, default=config.MQTT_PORT)
    linie_od_razu()
    try:
        Odbiornik(ap.parse_args()).start()
    except KeyboardInterrupt:
        print("\nKoniec.")
