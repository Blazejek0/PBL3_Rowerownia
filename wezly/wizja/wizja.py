#!/usr/bin/env python3
"""Węzeł kamerowy A. Przechwytuje klatki, wykrywa rowery i komunikuje się przez MQTT.

Picamera2, PIR i YOLO działają na Raspberry Pi. Opcja --zdjecia czyta klatki
z folderu. Opcja --podglad zapisuje aktualny obraz z detekcji do pliku JPEG.
"""
import argparse
import json
import multiprocessing as mp
import os
from pathlib import Path
import queue
import re
import signal
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
from paho.mqtt.client import MQTT_ERR_SUCCESS

import config
from mqtt_pomoc import linie_od_razu, nowy_klient, teraz, wczytaj_json, wyslij_json, zegar

KATALOG = Path(__file__).resolve().parent
CO_ILE_DETEKCJA_S = 5
KLATKA_CO_S = 0.2
PIN_PIR = 17
MAKS_JPEG_B = 300_000
LIMIT_ZDJECIA_S = 5
ID_ALARMU_A = re.compile(r"A-[0-9]{10}-(?:0[1-9]|[1-9][0-9])")


def zaladuj_model():
    import torch
    from ultralytics import YOLO

    torch.set_num_threads(3)
    return YOLO(str(KATALOG / "yolo11n.pt"))


def wykryj_rowery(model, klatka):
    wynik = model.predict(klatka, imgsz=320, conf=0.4, classes=[1],
                          device="cpu", verbose=False)[0]
    return [tuple(round(wspolrzedna) for wspolrzedna in ramka)
            for ramka in wynik.boxes.xyxy.tolist()]


def proces_detekcji(wejscie, wyjscie):
    model = zaladuj_model()
    print(f"[{zegar()}] Proces detekcji gotowy", flush=True)
    while True:
        klatka = wejscie.get()
        if klatka is None:
            return
        start = time.perf_counter()
        ramki = wykryj_rowery(model, klatka)
        wyjscie.put_nowait((ramki, time.perf_counter() - start))


def wczytaj_strefy(plik):
    """Zwraca wielokąty w kolejności miejsc 1..N i rozdzielczość klatki."""
    with open(plik, encoding="utf-8") as f:
        dane = json.load(f)
    rozdzielczosc = tuple(dane["rozdzielczosc"])
    if len(rozdzielczosc) != 2 or any(type(n) is not int or n <= 0 for n in rozdzielczosc):
        raise ValueError("rozdzielczość musi zawierać dodatnią szerokość i wysokość")
    szerokosc, wysokosc = rozdzielczosc
    miejsca = sorted(dane["miejsca"], key=lambda miejsce: miejsce["nr"])
    if not 4 <= len(miejsca) <= 64 or [m["nr"] for m in miejsca] != list(range(1, len(miejsca) + 1)):
        raise ValueError("wymagane są 4–64 kolejno ponumerowane miejsca")
    strefy = []
    for miejsce in miejsca:
        strefa = [tuple(punkt) for punkt in miejsce["wielokat"]]
        if len(set(strefa)) < 3 or any(
            len(punkt) != 2 or any(type(n) is not int for n in punkt)
            or not (0 <= punkt[0] < szerokosc and 0 <= punkt[1] < wysokosc)
            for punkt in strefa
        ):
            raise ValueError(f"niepoprawny wielokąt miejsca {miejsce['nr']}")
        strefy.append(strefa)
    return strefy, rozdzielczosc


def punkt_w_wielokacie(x, y, wielokat):
    """Test promienia uwzględniający punkty na krawędzi."""
    wewnatrz = False
    for i, (x1, y1) in enumerate(wielokat):
        x2, y2 = wielokat[(i + 1) % len(wielokat)]
        if (x - x1) * (y2 - y1) == (y - y1) * (x2 - x1):
            if min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2):
                return True
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            wewnatrz = not wewnatrz
    return wewnatrz


def punkt_odniesienia(ramka):
    x1, _, x2, y2 = ramka
    return (x1 + x2) / 2, y2


class Wizja:
    def __init__(self, a):
        import cv2

        self.cv2 = cv2
        self.a = a
        self.strefy, self.rozdzielczosc = wczytaj_strefy(KATALOG / a.strefy)
        self.zajete = self.opublikowane = self.kandydat = None
        self.zgodnych = 0
        self.ostatnio_miejsca = self.ostatni_ruch = float("-inf")
        self.ponow_miejsca = threading.Event()
        self.start_czas = time.monotonic()
        self.ostatnia_klatka = None
        self.zatrzymanie_zadane = False
        self.koniec = threading.Event()
        self.klatka_gotowa = threading.Lock()
        self.alarmy = queue.Queue(maxsize=16)
        self.podglad = queue.Queue(maxsize=1)
        self.kamera = self.czujnik = None
        self.pliki = []
        self.numer_pliku = 0
        self.wybrane_zdjecie = None          # 1.4: numer zdjęcia wybrany w panelu (None = po kolei)
        if a.zdjecia:
            self.pliki = sorted(p for p in Path(a.zdjecia).iterdir()
                                if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png"))
            if not self.pliki:
                raise ValueError("folder testowy musi zawierać zdjęcie JPG, JPEG lub PNG")
        self.k = nowy_klient(config.ID_WIZJA_A)
        self.k.will_set(config.t_status("A", config.ID_WIZJA_A),
                        '{"stan":"offline"}', qos=1, retain=True)
        self.k.on_connect = self.po_polaczeniu
        self.k.on_message = self.wiadomosc
        self.k.max_queued_messages_set(32)

    def po_polaczeniu(self, k, u, flagi, kod, *x):
        if kod != 0:
            print(f"[{zegar()}] Broker odmówił połączenia: {kod}")
            return
        print(f"[{zegar()}] Połączono z {self.a.host}, strefy: {len(self.strefy)}")
        k.subscribe(config.t_alarm("A"), qos=1)
        if self.pliki:
            k.subscribe(config.t_pokaz_zdjecie("A"), qos=1)     # pokaz bez kamery: panel wybiera zdjęcie
        self.wyslij_status()
        self.ponow_miejsca.set()

    def wyslij_status(self, stan="online"):
        dane = {"stan": stan}
        if stan == "online":
            dane["czas_pracy_s"] = int(time.monotonic() - self.start_czas)
        return wyslij_json(self.k, config.t_status("A", config.ID_WIZJA_A), dane, retain=True)

    def publikuj_miejsca(self, zajete):
        if zajete is None or not self.k.is_connected():
            return
        uplynelo = time.monotonic() - self.ostatnio_miejsca
        wymus = self.ponow_miejsca.is_set()
        if zajete == self.opublikowane and uplynelo < config.MIEJSCA_CO_S and not wymus:
            return
        self.ponow_miejsca.clear()
        wynik = wyslij_json(self.k, config.t_miejsca("A"), {
            "wezel": config.ID_WIZJA_A, "czas": teraz(), "liczba": len(zajete),
            "zajete": zajete, "wolne": len(zajete) - sum(zajete),
        }, qos=0, retain=True)
        if wynik.rc != MQTT_ERR_SUCCESS:
            self.ponow_miejsca.set()
            return
        if zajete != self.opublikowane:
            print(f"[{zegar()}] miejsca: {zajete}, wolne: {len(zajete) - sum(zajete)}")
        self.opublikowane, self.ostatnio_miejsca = zajete, time.monotonic()

    def publikuj_ruch(self):
        moment = time.monotonic()
        if self.koniec.is_set() or not self.k.is_connected():
            return
        if moment - self.ostatni_ruch < config.RUCH_MIN_ODSTEP_S:
            return
        self.ostatni_ruch = moment
        wyslij_json(self.k, config.t_ruch("A"),
                    {"wezel": config.ID_WIZJA_A, "czas": teraz(), "ruch": True})
        print(f"[{zegar()}] ruch")

    def wiadomosc(self, k, u, m):
        if m.topic == config.t_pokaz_zdjecie("A"):
            nr = (wczytaj_json(m.payload) or {}).get("nr")
            if isinstance(nr, int) and 1 <= nr <= len(self.pliki):
                self.wybrane_zdjecie = nr - 1
                print(f"[{zegar()}] Panel wybrał zdjęcie {nr}: {self.pliki[nr - 1].name}")
            return
        if m.topic != config.t_alarm("A") or m.retain:
            return
        d = wczytaj_json(m.payload) or {}
        alarm_id = d.get("id")
        if d.get("rowerownia") != "A" or not isinstance(alarm_id, str) or not ID_ALARMU_A.fullmatch(alarm_id):
            return
        odebrano = time.monotonic()
        with self.klatka_gotowa:
            klatka = self.ostatnia_klatka
        try:
            self.alarmy.put_nowait((alarm_id, odebrano, klatka))
        except queue.Full:
            print(f"[{zegar()}] Pominięto zdjęcie {alarm_id}: pełna kolejka alarmów")

    def wyslij_zdjecie(self, alarm_id, odebrano, klatka):
        limit = odebrano + LIMIT_ZDJECIA_S
        if time.monotonic() >= limit or not self.k.is_connected():
            return False
        jpg = self.zdjecie_jpeg(klatka)
        pozostalo = limit - time.monotonic()
        if pozostalo <= 0:
            return False
        wynik = self.k.publish(config.t_zdjecie("A", alarm_id), jpg, qos=1)
        if wynik.rc != MQTT_ERR_SUCCESS:
            return False
        wynik.wait_for_publish(timeout=pozostalo)
        if not wynik.is_published():
            return False
        print(f"[{zegar()}] zdjęcie {alarm_id}: {len(jpg)} B, MQTT ACK po "
              f"{time.monotonic() - odebrano:.3f} s")
        return True

    def obsluga_zdjec(self):
        wyslane = {}
        while not self.koniec.is_set():
            try:
                alarm_id, odebrano, klatka = self.alarmy.get(timeout=0.2)
            except queue.Empty:
                continue
            if alarm_id in wyslane:
                continue
            try:
                if self.wyslij_zdjecie(alarm_id, odebrano, klatka):
                    wyslane[alarm_id] = None
                    if len(wyslane) > 256:
                        del wyslane[next(iter(wyslane))]
                else:
                    print(f"[{zegar()}] Brak potwierdzenia zdjęcia {alarm_id} w 5 s")
            except (RuntimeError, ValueError, self.cv2.error) as e:
                print(f"[{zegar()}] Błąd zdjęcia {alarm_id}: {e}")

    def pobierz_klatke(self):
        if self.pliki:
            # Zmieniamy zdjęcie po przekazaniu go do detekcji dwa razy.
            if self.wybrane_zdjecie is not None:          # wybrane w panelu (kontrakt 1.4)
                plik = self.pliki[self.wybrane_zdjecie]
            else:
                plik = self.pliki[(self.numer_pliku // 2) % len(self.pliki)]
            klatka = self.cv2.imdecode(self._bajty_obrazu(plik), self.cv2.IMREAD_COLOR)
            if klatka is None:
                raise ValueError(f"nie można odczytać zdjęcia {plik}")
            if klatka.shape[1::-1] != self.rozdzielczosc:
                klatka = self.cv2.resize(klatka, self.rozdzielczosc)
            return klatka
        if self.kamera is None:
            from picamera2 import Picamera2

            self.kamera = Picamera2()
            # Picamera2 RGB888 przekazuje piksele w kolejności BGR używanej przez OpenCV.
            ustawienia = self.kamera.create_preview_configuration(
                main={"size": self.rozdzielczosc, "format": "RGB888"},
                controls={"FrameRate": 10},
            )
            self.kamera.configure(ustawienia)
            self.kamera.start()
        return self.kamera.capture_array("main")

    @staticmethod
    def _bajty_obrazu(plik):
        import numpy as np

        return np.frombuffer(plik.read_bytes(), np.uint8)

    def przypisz_do_miejsc(self, ramki):
        biezace = [0] * len(self.strefy)
        for ramka in ramki:
            x, y = punkt_odniesienia(ramka)
            for i, strefa in enumerate(self.strefy):
                if punkt_w_wielokacie(x, y, strefa):
                    biezace[i] = 1
                    break
        if biezace == self.kandydat:
            self.zgodnych = min(self.zgodnych + 1, 2)
        else:
            self.kandydat, self.zgodnych = biezace, 1
        if self.zgodnych == 2:
            self.zajete = biezace
        return self.zajete

    def zdjecie_jpeg(self, klatka=None):
        if klatka is None:
            with self.klatka_gotowa:
                klatka = self.ostatnia_klatka
        if klatka is None:
            raise ValueError("kamera jeszcze nie dostarczyła klatki")
        if klatka.shape[1::-1] != (640, 480):
            klatka = self.cv2.resize(klatka, (640, 480))
        for jakosc in (80, 65, 50, 35, 20):
            ok, obraz = self.cv2.imencode(".jpg", klatka, [self.cv2.IMWRITE_JPEG_QUALITY, jakosc])
            if ok and obraz.nbytes <= MAKS_JPEG_B:
                return obraz.tobytes()
        raise ValueError("nie udało się zakodować JPEG do 300 kB")

    def obsluga_podgladu(self):
        import numpy as np

        plik = self.a.podglad
        tymczasowy = plik.with_name(plik.name + ".tmp")
        while not self.koniec.is_set():
            try:
                klatka, ramki, mapa = self.podglad.get(timeout=0.2)
            except queue.Empty:
                continue
            obraz = klatka.copy()
            for i, strefa in enumerate(self.strefy, 1):
                zajete = None if mapa is None else mapa[i - 1]
                kolor = (145, 145, 145) if zajete is None else ((40, 100, 255) if zajete else (55, 215, 120))
                etykieta = "?" if zajete is None else ("zajete" if zajete else "wolne")
                self.cv2.polylines(obraz, [np.array(strefa, np.int32)], True, kolor, 2)
                self.cv2.putText(obraz, f"{i}: {etykieta}", strefa[0],
                                 self.cv2.FONT_HERSHEY_SIMPLEX, 0.45, kolor, 1, self.cv2.LINE_AA)
            for x1, y1, x2, y2 in ramki:
                self.cv2.rectangle(obraz, (x1, y1), (x2, y2), (255, 215, 65), 2)
            try:
                tymczasowy.write_bytes(self.zdjecie_jpeg(obraz))
                tymczasowy.replace(plik)
            except (OSError, ValueError, self.cv2.error) as e:
                print(f"[{zegar()}] Błąd podglądu: {e}")

    def uruchom_pir(self):
        tryb = self.a.ruch or ("brak" if self.pliki else "pir")
        if tryb == "enter":
            def przycisk():
                print("Naciśnij Enter, żeby zgłosić ruch.")
                for _ in sys.stdin:
                    if self.koniec.is_set():
                        return
                    self.publikuj_ruch()

            threading.Thread(target=przycisk, daemon=True).start()
        elif tryb in ("pir", "gpio"):
            from gpiozero import Button, MotionSensor

            if tryb == "pir":
                self.czujnik = MotionSensor(self.a.pin)
                self.czujnik.when_motion = self.publikuj_ruch
            else:
                self.czujnik = Button(self.a.pin, pull_up=True, bounce_time=0.05)
                self.czujnik.when_pressed = self.publikuj_ruch

    def petla(self, proces, wejscie, wyjscie):
        wyslana_klatka = None
        nastepna_detekcja = 0
        nastepny_status = time.monotonic() + config.STATUS_CO_S
        while not self.zatrzymanie_zadane and not self.koniec.is_set():
            if not proces.is_alive():
                raise RuntimeError(f"proces detekcji zakończył się (kod {proces.exitcode})")
            chwila = time.monotonic()
            klatka = self.pobierz_klatke()
            with self.klatka_gotowa:
                self.ostatnia_klatka = klatka
            try:
                ramki, czas_s = wyjscie.get_nowait()
            except queue.Empty:
                pass
            else:
                mapa = self.przypisz_do_miejsc(ramki)
                print(f"[{zegar()}] detekcja {czas_s:.3f} s, rowery: {len(ramki)}, miejsca: {mapa}")
                if self.a.podglad:
                    try:
                        self.podglad.put_nowait((wyslana_klatka, ramki, mapa))
                    except queue.Full:
                        pass
                wyslana_klatka = None
            if wyslana_klatka is None and chwila >= nastepna_detekcja:
                try:
                    wejscie.put_nowait(klatka)
                except queue.Full:
                    pass
                else:
                    wyslana_klatka = klatka
                    nastepna_detekcja = chwila + CO_ILE_DETEKCJA_S
                    self.numer_pliku += 1
            self.publikuj_miejsca(self.zajete)
            if chwila >= nastepny_status:
                if self.k.is_connected():
                    self.wyslij_status()
                nastepny_status = chwila + config.STATUS_CO_S
            self.koniec.wait(max(0, KLATKA_CO_S - (time.monotonic() - chwila)))

    def zadaj_zatrzymanie(self, *_):
        # Obsługa sygnału może przerwać wątek wewnątrz Event.wait().
        self.zatrzymanie_zadane = True

    def start(self):
        ctx = mp.get_context("spawn")
        wejscie, wyjscie = ctx.Queue(maxsize=1), ctx.Queue(maxsize=1)
        proces = ctx.Process(target=proces_detekcji, args=(wejscie, wyjscie), daemon=True)
        proces.start()
        watki = []
        mqtt_uruchomiony = False
        try:
            self.ostatnia_klatka = self.pobierz_klatke()
            self.uruchom_pir()
            for cel in (self.obsluga_zdjec, self.obsluga_podgladu if self.a.podglad else None):
                if cel:
                    watek = threading.Thread(target=cel, daemon=True)
                    watek.start()
                    watki.append(watek)
            self.k.connect_async(self.a.host, self.a.port, 30)
            self.k.loop_start()
            mqtt_uruchomiony = True
            self.petla(proces, wejscie, wyjscie)
        finally:
            self.koniec.set()
            if self.czujnik is not None:
                self.czujnik.close()
            if self.kamera is not None:
                self.kamera.close()
            for watek in watki:
                watek.join(timeout=LIMIT_ZDJECIA_S)
            if mqtt_uruchomiony:
                if self.k.is_connected():
                    try:
                        self.wyslij_status("offline").wait_for_publish(timeout=2)
                    except (RuntimeError, ValueError):
                        pass
                self.k.disconnect()
                self.k.loop_stop()
            try:
                wejscie.put_nowait(None)
            except queue.Full:
                pass
            proces.join(timeout=2)
            if proces.is_alive():
                proces.terminate()
                proces.join(timeout=2)
            for kolejka in (wejscie, wyjscie):
                kolejka.cancel_join_thread()
                kolejka.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--strefy", default="strefy.json", type=Path)
    ap.add_argument("--zdjecia", type=Path, help="folder zdjęć testowych zamiast kamery")
    ap.add_argument("--podglad", type=Path, help="zapisuj klatkę z ramkami i strefami do pliku JPEG")
    ap.add_argument("--ruch", choices=("pir", "gpio", "enter", "brak"),
                    help="źródło ruchu (domyślnie PIR z kamerą, brak przy zdjęciach)")
    ap.add_argument("--pin", type=int, default=PIN_PIR, help="numer BCM dla PIR lub przycisku GPIO")
    linie_od_razu()
    try:
        wizja = Wizja(ap.parse_args())
        signal.signal(signal.SIGTERM, wizja.zadaj_zatrzymanie)
        wizja.start()
    except KeyboardInterrupt:
        print("\nKoniec.")
    except (OSError, RuntimeError, ValueError, ImportError) as e:
        ap.exit(1, f"Błąd węzła: {e}\n")
