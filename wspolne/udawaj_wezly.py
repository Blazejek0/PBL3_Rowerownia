#!/usr/bin/env python3
"""
SYMULATOR WĘZŁÓW - udaje wszystkie węzły czujnikowe (A-drzwi = root mesh, A-wizja, B przez mesh, wiatę C)
dokładnie w formacie z KONTRAKT.md. Dla: Błażeja (brama) i Kacpra (serwer).

Tryb interaktywny (domyślny) - wpisz numer i Enter:
  1  karta uprawniona + otwarcie i zamknięcie drzwi A (bez alarmu)
  2  karta nieznana
  3  drzwi A otwarte BEZ karty (brama powinna dać alarm)
  4  zmiana zajętości miejsc A (kamera)
  5  ruch w A (PIR)
  6  drzwi B otwarte/zamknięte (przez mesh)
  7  wiata C: alarm otwarcia (tak, jak opublikuje go odbiornik LoRa bramy)
  8  węzeł A-drzwi-01 offline (jak Last Will)
  9  wszystkie węzły online
Tryb automatyczny:  python3 udawaj_wezly.py --auto     (scenariusz co 20 s w kółko)
Bez wiaty C (gdy działa prawdziwy odbiornik LoRa):  --bez-C
Bez kamery A (gdy działa prawdziwy wizja.py):        --bez-kamery

Wiadomości kontrolne (status) wszystkich węzłów idą co 60 s same.
"""
import argparse
import random
import threading
import time

import config
from mqtt_pomoc import linie_od_razu, nowy_klient, teraz, wyslij_json, zegar

KARTA_OK, KARTA_ZLA = "04A1B2C3", "11223344"


class Wezly:
    def __init__(self, a):
        self.a = a
        self.k = nowy_klient("udawane-wezly")
        self.miejsca_A = [1, 0, 0, 1, 1, 0]
        self.miejsca_C = [0] * config.LICZBA_MIEJSC_C
        self.nr_alarmu_C = 0

    def log(self, txt):
        print(f"[{zegar()}] {txt}")

    def statusy(self, stan="online"):
        w = [("A", config.ID_DRZWI_A, {"rssi": random.randint(-70, -50), "skoki": 0, "czas_pracy_s": int(time.monotonic())}),
             *([] if self.a.bez_kamery else [("A", config.ID_WIZJA_A, {})]),
             ("B", config.ID_WEZEL_B, {"rssi": random.randint(-85, -70), "skoki": 1})]
        if not self.a.bez_C:
            w.append(("C", config.ID_LORA_C, {"rssi": random.randint(-110, -95), "snr": round(random.uniform(-3, 6), 1),
                                               "bateria": None}))
        for r, idw, extra in w:
            wyslij_json(self.k, config.t_status(r, idw), {"stan": stan, **(extra if stan == "online" else {})}, retain=True)

    def drzwi(self, r, wezel, stan):
        wyslij_json(self.k, config.t_drzwi(r), {"wezel": wezel, "stan": stan})
        self.log(f"drzwi {r}: {stan}")

    def karta(self, uid):
        wyslij_json(self.k, config.t_odczyt("A"), {"wezel": config.ID_DRZWI_A, "karta": uid})
        self.log(f"karta {uid} przyłożona w A")

    def miejsca(self, r, zajete, wezel):
        wyslij_json(self.k, config.t_miejsca(r), {"wezel": wezel, "czas": teraz(), "liczba": len(zajete),
                                                  "zajete": zajete, "wolne": len(zajete) - sum(zajete)}, qos=0, retain=True)
        self.log(f"miejsca {r}: {zajete}")

    def akcja(self, n):
        if n == "1":
            self.karta(KARTA_OK); time.sleep(1.5)
            self.drzwi("A", config.ID_DRZWI_A, "otwarte"); time.sleep(3)
            self.drzwi("A", config.ID_DRZWI_A, "zamkniete")
        elif n == "2":
            self.karta(KARTA_ZLA)
        elif n == "3":
            self.drzwi("A", config.ID_DRZWI_A, "otwarte"); time.sleep(3)
            self.drzwi("A", config.ID_DRZWI_A, "zamkniete")
        elif n in ("4", "5") and self.a.bez_kamery:
            self.log("--bez-kamery: miejsca i ruch wysyła prawdziwa kamera")
        elif n == "4":
            i = random.randrange(len(self.miejsca_A))
            self.miejsca_A[i] ^= 1
            self.miejsca("A", self.miejsca_A, config.ID_WIZJA_A)
        elif n == "5":
            wyslij_json(self.k, config.t_ruch("A"), {"wezel": config.ID_WIZJA_A, "czas": teraz(), "ruch": True})
            self.log("ruch w A")
        elif n == "6":
            self.drzwi("B", config.ID_WEZEL_B, "otwarte"); time.sleep(2)
            self.drzwi("B", config.ID_WEZEL_B, "zamkniete")
        elif n == "7" and not self.a.bez_C:
            self.nr_alarmu_C = (self.nr_alarmu_C % 99) + 1
            wyslij_json(self.k, config.t_drzwi("C"), {"wezel": config.ID_LORA_C, "stan": "otwarte"})
            wyslij_json(self.k, config.t_alarm("C"), {"id": f"C-{teraz()}-{self.nr_alarmu_C:02d}", "rowerownia": "C",
                                                      "typ": "wiata_otwarta", "wezel": config.ID_LORA_C,
                                                      "czas": teraz(), "opis": "Otwarcie wiaty C (LoRa)"})
            self.miejsca("C", self.miejsca_C, config.ID_LORA_C)
            self.log("wiata C: alarm otwarcia")
        elif n == "8":
            wyslij_json(self.k, config.t_status("A", config.ID_DRZWI_A), {"stan": "offline"}, retain=True)
            self.log("A-drzwi-01 offline")
        elif n == "9":
            self.statusy("online")
            self.log("wszystkie węzły online")
        elif n:
            print(__doc__)

    def cyklicznie(self):
        while True:
            self.statusy()
            if not self.a.bez_kamery:
                self.miejsca("A", self.miejsca_A, config.ID_WIZJA_A)
            time.sleep(config.STATUS_CO_S)

    def start(self):
        self.k.connect(self.a.host, self.a.port, 30)
        self.k.loop_start()
        time.sleep(0.5)
        threading.Thread(target=self.cyklicznie, daemon=True).start()
        if self.a.auto:
            scen = ["1", "4", "2", "5", "6", "3", "4", "7"]
            i = 0
            while True:
                time.sleep(20)
                self.akcja(scen[i % len(scen)]); i += 1
        print(__doc__.split("Tryb automatyczny")[0])
        while True:
            self.akcja(input("> ").strip())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--bez-C", dest="bez_C", action="store_true")
    ap.add_argument("--bez-kamery", dest="bez_kamery", action="store_true")
    linie_od_razu()
    try:
        Wezly(ap.parse_args()).start()
    except (KeyboardInterrupt, EOFError):
        print("\nKoniec.")
