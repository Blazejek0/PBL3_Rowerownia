#!/usr/bin/env python3
"""
SYMULATOR MODUŁU LoRa-E5 (odbiornik na USB) - dla Błażeja, do testu odbiornik_lora.py
bez anteny i bez drugiego modułu. Tworzy wirtualny port szeregowy i odpowiada na nim
tak jak LoRa-E5 w trybie TEST (komendy AT), a co 20 s "odbiera" ramkę STATUS z wiaty C.

Użycie:
  python3 udawaj_lora.py          # wypisze np. "Port: /dev/pts/5"
  python3 odbiornik_lora.py --port /dev/pts/5

Komendy (wpisz i Enter):
  s  ramka STATUS        a  ramka ALARM (otwarcie, 3 powtórki)    m  zmiana miejsc (ZMIANA)
  z  ramka ze złym podpisem                p  stara ramka (odtworzenie) - ma być odrzucona
  c  cisza: przestań nadawać STATUS (po 15 min odbiornik powinien zgłosić offline)
"""
import os
import pty
import random
import threading
import time
import tty

import config
import lora_ramka as L


class ModulLoRa:
    def __init__(self):
        self.master, slave = pty.openpty()
        tty.setraw(slave)
        self.port = os.ttyname(slave)
        self.nr = random.randrange(256)
        self.miejsca = 0b00000101
        self.cisza = False
        self.ostatnia = None

    def pisz(self, linia):
        os.write(self.master, (linia + "\r\n").encode())

    def odbierz(self, ramka, rssi=None, snr=None):
        rssi = rssi if rssi is not None else random.randint(-112, -95)
        snr = snr if snr is not None else round(random.uniform(-6, 5), 1)
        self.pisz(f"+TEST: LEN:{len(ramka)}, RSSI:{rssi}, SNR:{snr}")
        self.pisz(f'+TEST: RX "{ramka.hex().upper()}"')
        print(f"  -> ramka {ramka.hex().upper()} RSSI {rssi} SNR {snr}")

    def ramka(self, typ, flagi=0):
        self.nr = (self.nr + 1) % 256
        r = L.zbuduj(config.LORA_KLUCZ, config.LORA_ID_C, typ, self.nr, self.miejsca, flagi, 255)
        self.ostatnia = r
        return r

    def komendy_at(self):
        """Odpowiada na komendy AT tak jak LoRa-E5 (uproszczenie)."""
        bufor = b""
        while True:
            bufor += os.read(self.master, 256)
            while b"\n" in bufor:
                linia, bufor = bufor.split(b"\n", 1)
                cmd = linia.decode(errors="replace").strip()
                if not cmd:
                    continue
                print(f"  <- {cmd}")
                if cmd == "AT":
                    self.pisz("+AT: OK")
                elif cmd.startswith("AT+MODE=TEST"):
                    self.pisz("+MODE: TEST")
                elif cmd.startswith("AT+TEST=RFCFG"):
                    self.pisz("+TEST: RFCFG F:868500000, SF9, BW125K, TXPR:12, RXPR:15, POW:14dBm, CRC:ON, IQ:OFF, NET:OFF")
                elif cmd.startswith("AT+TEST=RXLRPKT"):
                    self.pisz("+TEST: RXLRPKT")
                else:
                    self.pisz(f"+{cmd[3:].split('=')[0]}: ERROR(-1)" if cmd.startswith("AT+") else "+AT: ERROR(-1)")

    def statusy(self):
        while True:
            time.sleep(20)
            if not self.cisza:
                self.odbierz(self.ramka(L.TYP_STATUS))

    def start(self):
        print(f"Port: {self.port}\n(uruchom: python3 odbiornik_lora.py --port {self.port})")
        print(__doc__.split("Komendy")[1])
        threading.Thread(target=self.komendy_at, daemon=True).start()
        threading.Thread(target=self.statusy, daemon=True).start()
        while True:
            c = input("> ").strip()
            if c == "s":
                self.odbierz(self.ramka(L.TYP_STATUS))
            elif c == "a":
                r = self.ramka(L.TYP_ALARM, L.FLAGA_OTWARTE)
                for _ in range(3):
                    self.odbierz(r); time.sleep(2)
            elif c == "m":
                self.miejsca ^= 1 << random.randrange(config.LICZBA_MIEJSC_C)
                self.odbierz(self.ramka(L.TYP_ZMIANA))
            elif c == "z":
                r = bytearray(self.ramka(L.TYP_ALARM, L.FLAGA_OTWARTE)); r[-1] ^= 0x55
                self.odbierz(bytes(r))
            elif c == "p":
                stara = L.zbuduj(config.LORA_KLUCZ, config.LORA_ID_C, L.TYP_ALARM, (self.nr - 20) % 256,
                                 self.miejsca, L.FLAGA_OTWARTE, 255)
                self.odbierz(stara)
            elif c == "c":
                self.cisza = not self.cisza
                print("cisza" if self.cisza else "znowu nadaję STATUS")


if __name__ == "__main__":
    try:
        ModulLoRa().start()
    except (KeyboardInterrupt, EOFError):
        print("\nKoniec.")
