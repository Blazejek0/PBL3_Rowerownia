#!/usr/bin/env python3
"""
NADAJNIK TESTOWY "WIATA C" - Błażej. Zastępuje ESP32 na czas testów LoRa.
Sprzęt: LoRa-E5 mini na USB (RPi albo laptop). Na RPi opcjonalnie kontaktron: GPIO 17 - GND.

Wysyła DOKŁADNIE te same ramki 12 B co wezel_lora_C.ino (KONTRAKT.md rozdz. 5, lora_ramka.zbuduj):
  - STATUS co --status-co s (domyślnie 30 s do testów, docelowo 300)
  - kontaktron otwarty -> ALARM (flaga otwarte) 3x co 2 s z tym samym numerem
  - kontaktron zamknięty -> ZMIANA
Numer ramki zapisywany w pliku nr_ramki.txt (jak NVS w ESP32) - po restarcie odbiornik go nie odrzuci.

Użycie:
  RPi:     python3 nadajnik_lora.py --port /dev/ttyUSB0 --kontaktron 17
  laptop:  python3 nadajnik_lora.py --port COM5            (Windows)  /  /dev/ttyUSB0 (Linux)
Komendy (wpisz i Enter):
  s  STATUS              a  ALARM otwarcia (3x)     o / z  ręcznie: drzwi otwarte / zamknięte
  m  zmiana miejsca      t  ALARM sabotażu          p  stara ramka (test odrzucania)
  q  koniec
"""
import argparse
import os
import random
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
import serial

import config
import lora_ramka as L

PLIK_NR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nr_ramki.txt")
RFCFG = (f"AT+TEST=RFCFG,{config.LORA_CZESTOTLIWOSC_MHZ},SF{config.LORA_SF},{config.LORA_BW_KHZ},"
         f"12,15,{config.LORA_MOC_DBM},ON,OFF,OFF")


class Nadajnik:
    def __init__(self, a):
        self.a = a
        self.port = serial.Serial(a.port, 9600, timeout=0.5)
        self.blokada = threading.Lock()
        self.nr = int(open(PLIK_NR).read()) if os.path.exists(PLIK_NR) else random.randrange(256)
        self.miejsca = 0
        self.otwarte = False
        self.sabotaz = False
        self.wyslano = 0

    def at(self, komenda, oczekiwane, czas_s=3.0):
        self.port.reset_input_buffer()
        self.port.write((komenda + "\r\n").encode())
        koniec = time.time() + czas_s
        while time.time() < koniec:
            linia = self.port.readline().decode(errors="replace").strip()
            if linia:
                print(f"    LoRa-E5: {linia}")
            if oczekiwane in linia:
                return True
        print(f"    BRAK '{oczekiwane}' po {komenda}")
        return False

    def ustaw(self):
        ok = self.at("AT", "+AT: OK") and self.at("AT+MODE=TEST", "+MODE: TEST") and self.at(RFCFG, "+TEST: RFCFG")
        if not ok:
            sys.exit("Moduł nie odpowiada - sprawdź port, kabel USB (z danymi) i prędkość 9600.")

    def nowy_numer(self):
        self.nr = (self.nr + 1) % 256
        with open(PLIK_NR, "w") as f:
            f.write(str(self.nr))
        return self.nr

    def nadaj(self, ramka, opis):
        with self.blokada:
            print(f"[{time.strftime('%H:%M:%S')}] {opis}: {ramka.hex().upper()}")
            if self.at(f'AT+TEST=TXLRPKT,"{ramka.hex().upper()}"', "TX DONE", 5):
                self.wyslano += 1

    def flagi(self):
        return (L.FLAGA_OTWARTE if self.otwarte else 0) | (L.FLAGA_SABOTAZ if self.sabotaz else 0)

    def wyslij(self, typ, opis):
        r = L.zbuduj(config.LORA_KLUCZ, config.LORA_ID_C, typ, self.nowy_numer(), self.miejsca, self.flagi(), 255)
        powtorzen = 3 if typ == L.TYP_ALARM else 1
        for i in range(powtorzen):
            self.nadaj(r, f"{opis} nr {self.nr}" + (f" ({i + 1}/3)" if powtorzen > 1 else ""))
            if i < powtorzen - 1:
                time.sleep(2)

    def drzwi(self, otwarte):
        if otwarte == self.otwarte:
            return
        self.otwarte = otwarte
        if otwarte:
            self.wyslij(L.TYP_ALARM, "ALARM otwarcie")
        else:
            self.wyslij(L.TYP_ZMIANA, "ZMIANA zamknięte")

    def statusy(self):
        while True:
            time.sleep(self.a.status_co)
            self.wyslij(L.TYP_STATUS, "STATUS")

    def kontaktron(self):
        from gpiozero import Button            # tylko na RPi
        k = Button(self.a.kontaktron, pull_up=True, bounce_time=self.a.drganie)
        # MC-38 (zwykły): magnes przy czujniku = zwarty = wciśnięty = zamknięte.
        # Kontaktron odwrotny (magnes = rozwarty): uruchom z --odwroc.
        odw = self.a.odwroc
        k.when_released = lambda: threading.Thread(target=self.drzwi, args=(not odw,), daemon=True).start()
        k.when_pressed = lambda: threading.Thread(target=self.drzwi, args=(odw,), daemon=True).start()
        self.otwarte = (not k.is_pressed) != odw
        print(f"Kontaktron na GPIO {self.a.kontaktron}: {'otwarte' if self.otwarte else 'zamknięte'}")
        return k

    def start(self):
        print(f"Nadajnik wiaty C, kontrakt v{config.KONTRAKT_WERSJA}, port {self.a.port}, ostatni nr {self.nr}")
        self.ustaw()
        k = self.kontaktron() if self.a.kontaktron is not None else None
        self.wyslij(L.TYP_STATUS, "STATUS (start)")
        threading.Thread(target=self.statusy, daemon=True).start()
        print(__doc__.split("Komendy")[1])
        while True:
            c = input("> ").strip()
            if c == "s":
                self.wyslij(L.TYP_STATUS, "STATUS")
            elif c == "a":
                self.otwarte = True
                self.wyslij(L.TYP_ALARM, "ALARM otwarcie")
            elif c in ("o", "z"):
                self.drzwi(c == "o")
            elif c == "m":
                self.miejsca ^= 1 << random.randrange(config.LICZBA_MIEJSC_C)
                self.wyslij(L.TYP_ZMIANA, f"ZMIANA miejsca {L.bity_na_liste(self.miejsca, config.LICZBA_MIEJSC_C)}")
            elif c == "t":
                self.sabotaz = True
                self.wyslij(L.TYP_ALARM, "ALARM sabotaż")
                self.sabotaz = False
            elif c == "p":
                stara = L.zbuduj(config.LORA_KLUCZ, config.LORA_ID_C, L.TYP_ALARM, (self.nr - 20) % 256,
                                 self.miejsca, L.FLAGA_OTWARTE, 255)
                self.nadaj(stara, "STARA ramka (odbiornik ma ją odrzucić)")
            elif c == "q":
                break
        print(f"Wysłano ramek: {self.wyslano}")
        del k


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    ap.add_argument("--kontaktron", type=int, help="GPIO (BCM) kontaktronu, np. 17 - tylko RPi")
    ap.add_argument("--odwroc", action="store_true", help="kontaktron odwrotny: magnes przy czujniku = obwód rozwarty")
    ap.add_argument("--drganie", type=float, default=0.3, help="filtr drgań styków w s (domyślnie 0.3)")
    ap.add_argument("--status-co", type=int, default=30, help="co ile s STATUS (docelowo 300)")
    try:
        Nadajnik(ap.parse_args()).start()
    except (KeyboardInterrupt, EOFError):
        print("\nKoniec.")
