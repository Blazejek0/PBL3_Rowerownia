#!/usr/bin/env python3
"""
WĘZEŁ WIZYJNY - Kacper. Raspberry Pi 4 nr 2 + Camera Module 2 + PIR, Wi-Fi PBL3-IoT (192.168.50.20).

WYJŚCIE (KONTRAKT.md rozdz. 4) - formaty są już zrobione w funkcjach GOTOWE:
  rowerownia/A/miejsca                 {"wezel":"A-wizja-01","czas":..,"liczba":6,"zajete":[1,0,0,1,1,0],"wolne":3}
                                       QoS0 retained, przy ZMIANIE i co 60 s
  rowerownia/A/ruch                    {"wezel":"A-wizja-01","czas":..,"ruch":true}  QoS1, nie częściej niż co 10 s
  rowerownia/A/kamera/zdjecie/<id>     surowy JPEG ≤ 300 kB (640x480, jakość 80), w ≤ 5 s po alarmie
  rowerownia/A/wezel/A-wizja-01/status {"stan":"online"} co 60 s, Last Will {"stan":"offline"}
WEJŚCIE:
  rowerownia/A/alarm                   -> zrób zdjęcie i wyślij z id alarmu

Budowa zgodna z raportem (rozdz. 13.4): przechwytywanie obrazu, detekcja i MQTT działają niezależnie,
a detekcja (najcięższa) w OSOBNYM PROCESIE, żeby nie blokowała odpowiedzi na komunikaty (np. zdjęcie po alarmie).
  proces główny : pobierz_klatke() -> kolejka -> [proces detekcji: zaladuj_model(), wykryj_rowery()] -> wyniki
                  -> przypisz_do_miejsc() -> publikuj_miejsca();  wątek paho: alarm -> zdjęcie

TWOJA CZĘŚĆ (TODO): zaladuj_model() i wykryj_rowery() - tu wklejasz swój YOLO, pobierz_klatke(),
przypisz_do_miejsc(), zdjecie_jpeg(), czujnik PIR. Reszty nie zmieniaj - to styk z bramą i serwerem.

Test na laptopie bez kamery i bez bramy:
  python3 ../../wspolne/udawaj_brame.py        (alarm po opcji 3 w udawaj_wezly.py)
  python3 ../../wspolne/sprawdz_kontrakt.py
  python3 wizja.py --zdjecia folder_z_jpg      (zamiast kamery czyta kolejne pliki z folderu)
Na RPi: python3 wizja.py --host 192.168.50.1
"""
import argparse
import glob
import json
import multiprocessing as mp
import os
import queue
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
import config
from mqtt_pomoc import linie_od_razu, nowy_klient, teraz, wczytaj_json, wyslij_json, zegar

KATALOG = os.path.dirname(os.path.abspath(__file__))
CO_ILE_DETEKCJA_S = 5          # YOLO na RPi 4 jest wolne - wystarczy co kilka sekund
PIN_PIR = 17                   # GPIO czujnika PIR


# ====================================================================== TODO - detekcja (osobny proces)
def zaladuj_model():
    """TU TWÓJ YOLO: wczytaj model raz, np. ultralytics.YOLO("yolov8n.pt"). Zwróć obiekt modelu.
    Działa w procesie detekcji - nie używaj tu kamery ani MQTT."""
    raise NotImplementedError


def wykryj_rowery(model, klatka):
    """TU TWÓJ YOLO. Zwraca listę ramek [(x1, y1, x2, y2), ...] w pikselach klatki,
    tylko klasa rower (COCO: 'bicycle', id 1), pewność np. > 0.4."""
    raise NotImplementedError


def proces_detekcji(wejscie, wyjscie):
    """GOTOWE: pętla procesu detekcji - klatka z kolejki -> lista ramek do kolejki wyników."""
    model = zaladuj_model()
    print(f"[{zegar()}] Proces detekcji gotowy")
    while True:
        klatka = wejscie.get()
        t0 = time.time()
        ramki = wykryj_rowery(model, klatka)
        wyjscie.put((ramki, time.time() - t0))


# ====================================================================== GOTOWE - strefy
def wczytaj_strefy(plik):
    """strefy.json -> lista wielokątów [[(x,y),...], ...] w kolejności miejsc 1..N"""
    with open(plik, encoding="utf-8") as f:
        d = json.load(f)
    miejsca = sorted(d["miejsca"], key=lambda m: m["nr"])
    return [[tuple(p) for p in m["wielokat"]] for m in miejsca], tuple(d["rozdzielczosc"])


def punkt_w_wielokacie(x, y, wielokat):
    """Czy punkt (x, y) leży w wielokącie (metoda promienia)."""
    wewnatrz = False
    n = len(wielokat)
    for i in range(n):
        x1, y1 = wielokat[i]
        x2, y2 = wielokat[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            wewnatrz = not wewnatrz
    return wewnatrz


def punkt_odniesienia(ramka):
    """Środek DOLNEJ krawędzi ramki (koła stoją na ziemi, więc to pewniejsze niż środek ramki)."""
    x1, y1, x2, y2 = ramka
    return (x1 + x2) / 2, y2


class Wizja:
    def __init__(self, a):
        self.a = a
        self.strefy, self.rozdzielczosc = wczytaj_strefy(os.path.join(KATALOG, a.strefy))
        self.zajete = None                  # ostatnio wysłana mapa
        self.kandydat, self.zgodnych = None, 0
        self.ostatnio_miejsca = 0.0
        self.ostatni_ruch = 0.0
        self.ostatnia_klatka = None
        self.ostatni_czas_detekcji = None
        self.blokada = threading.Lock()
        self.pliki = sorted(glob.glob(os.path.join(a.zdjecia, "*.jpg"))) if a.zdjecia else []
        self.k = nowy_klient(config.ID_WIZJA_A)
        self.k.will_set(config.t_status("A", config.ID_WIZJA_A), '{"stan":"offline"}', qos=1, retain=True)
        self.k.on_connect = self.po_polaczeniu
        self.k.on_message = self.wiadomosc

    # ================================================================== GOTOWE - MQTT
    def po_polaczeniu(self, k, *x):
        print(f"[{zegar()}] Połączono z {self.a.host}, strefy: {len(self.strefy)}")
        k.subscribe(config.t_alarm("A"), qos=1)
        self.wyslij_status()

    def wyslij_status(self):
        wyslij_json(self.k, config.t_status("A", config.ID_WIZJA_A),
                    {"stan": "online", "czas_pracy_s": int(time.monotonic())}, retain=True)

    def publikuj_miejsca(self, zajete):
        """Wysyła mapę przy zmianie albo gdy minęło MIEJSCA_CO_S. zajete = [0/1, ...] dla miejsc 1..N"""
        assert len(zajete) == len(self.strefy) and all(z in (0, 1) for z in zajete), "zła mapa miejsc"
        if zajete == self.zajete and time.time() - self.ostatnio_miejsca < config.MIEJSCA_CO_S:
            return
        wyslij_json(self.k, config.t_miejsca("A"), {"wezel": config.ID_WIZJA_A, "czas": teraz(),
                                                    "liczba": len(zajete), "zajete": list(zajete),
                                                    "wolne": len(zajete) - sum(zajete)}, qos=0, retain=True)
        if zajete != self.zajete:
            print(f"[{zegar()}] miejsca: {zajete}  wolne {len(zajete) - sum(zajete)}")
        self.zajete, self.ostatnio_miejsca = list(zajete), time.time()

    def publikuj_ruch(self):
        """Wywołuj przy każdym wykryciu ruchu - limit RUCH_MIN_ODSTEP_S jest tutaj."""
        if time.time() - self.ostatni_ruch < config.RUCH_MIN_ODSTEP_S:
            return
        self.ostatni_ruch = time.time()
        wyslij_json(self.k, config.t_ruch("A"), {"wezel": config.ID_WIZJA_A, "czas": teraz(), "ruch": True})
        print(f"[{zegar()}] ruch")

    def wiadomosc(self, k, u, m):
        d = wczytaj_json(m.payload)
        if m.topic == config.t_alarm("A") and d and "id" in d:
            threading.Thread(target=self.wyslij_zdjecie, args=(d["id"],), daemon=True).start()

    def wyslij_zdjecie(self, alarm_id):
        jpg = self.zdjecie_jpeg()
        if not jpg.startswith(b"\xff\xd8") or len(jpg) > 300_000:
            print(f"[{zegar()}] BŁĄD: zdjęcie nie jest JPEG albo ma > 300 kB ({len(jpg)} B)")
            return
        self.k.publish(config.t_zdjecie("A", alarm_id), jpg, qos=1)
        print(f"[{zegar()}] zdjęcie do alarmu {alarm_id}: {len(jpg) // 1024} kB")

    def statusy(self):
        while True:
            time.sleep(config.STATUS_CO_S)
            self.wyslij_status()

    def start(self):
        self.k.connect(self.a.host, self.a.port, 30)
        self.k.loop_start()
        threading.Thread(target=self.statusy, daemon=True).start()
        self.uruchom_pir()
        wejscie, wyjscie = mp.Queue(maxsize=1), mp.Queue()
        mp.Process(target=proces_detekcji, args=(wejscie, wyjscie), daemon=True).start()   # PRZED otwarciem kamery
        while True:
            klatka = self.pobierz_klatke()
            with self.blokada:
                self.ostatnia_klatka = klatka
            if wejscie.empty():                      # detekcja wolna -> dostaje najnowszą klatkę
                wejscie.put(klatka)
            try:
                ramki, czas_s = wyjscie.get_nowait()
                self.ostatni_czas_detekcji = czas_s  # do raportu: czas detekcji jednej klatki
                self.publikuj_miejsca(self.przypisz_do_miejsc(ramki))
            except queue.Empty:
                pass
            time.sleep(CO_ILE_DETEKCJA_S)

    # ================================================================== TODO - Kacper
    def pobierz_klatke(self):
        """Zwraca klatkę (np. tablica numpy BGR) w rozdzielczości self.rozdzielczosc.
        Tryb testowy (--zdjecia): kolejne pliki z folderu w kółko - np. cv2.imread(self.pliki[i]).
        Kamera: Picamera2 (picamera2.Picamera2(), configure(... size=self.rozdzielczosc), capture_array()).
        Kamerę otwórz przy pierwszym wywołaniu (proces detekcji jest już wtedy uruchomiony)."""
        raise NotImplementedError

    def przypisz_do_miejsc(self, ramki):
        """Zwraca [0/1, ...] o długości len(self.strefy). Miejsce i zajęte, gdy
        punkt_odniesienia(ramka) leży w self.strefy[i] (punkt_w_wielokacie).
        Odporność na migotanie: nową mapę zwracaj dopiero, gdy ta sama wyszła 2 razy z rzędu
        (self.kandydat / self.zgodnych); do tego czasu zwracaj poprzednią (self.zajete) - przy
        pierwszym wywołaniu po prostu bieżącą."""
        raise NotImplementedError

    def zdjecie_jpeg(self):
        """Zwraca bytes JPEG z self.ostatnia_klatka (pod self.blokada) albo świeżej klatki:
        640x480, jakość 80 - np. cv2.imencode(".jpg", klatka, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes().
        Opcjonalnie: dorysuj strefy i ramki - na stronie będzie widać, co wykrył YOLO."""
        raise NotImplementedError

    def uruchom_pir(self):
        """PIR na GPIO PIN_PIR -> self.publikuj_ruch(). Np. gpiozero.MotionSensor(PIN_PIR).when_motion = self.publikuj_ruch
        W trybie testowym (--zdjecia) nic nie rób (brak GPIO na laptopie)."""
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--strefy", default="strefy.json")
    ap.add_argument("--zdjecia", help="folder z plikami .jpg zamiast kamery (test)")
    linie_od_razu()
    try:
        Wizja(ap.parse_args()).start()
    except KeyboardInterrupt:
        print("\nKoniec.")
