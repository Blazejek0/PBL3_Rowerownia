#!/usr/bin/env python3
"""
PODSŁUCH LoRa - pierwszy test radia, BEZ MQTT i bez brokera. Błażej.
Sprzęt: LoRa-E5 mini na USB. Ustawia moduł w odbiór i wypisuje każdą ramkę:
numer, typ, pola, RSSI, SNR, czy podpis się zgadza, czy numer jest nowszy.
Na końcu (Ctrl+C) podsumowanie: ile ramek, ile odrzuconych, średnie RSSI/SNR, zgubione numery.
Wyniki można od razu wkleić do raportu. Zapis do pliku: --csv wyniki.csv

Użycie:  python3 podsluch_lora.py --port /dev/ttyUSB0      (Windows: --port COM6)
"""
import argparse
import csv
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
import serial

import config
import lora_ramka as L

RE_INFO = re.compile(r"\+TEST: LEN:(\d+), RSSI:(-?\d+), SNR:(-?[\d.]+)")
RE_RX = re.compile(r'\+TEST: RX "([0-9A-Fa-f]+)"')
RFCFG = (f"AT+TEST=RFCFG,{config.LORA_CZESTOTLIWOSC_MHZ},SF{config.LORA_SF},{config.LORA_BW_KHZ},"
         f"12,15,{config.LORA_MOC_DBM},ON,OFF,OFF")


def at(port, komenda, oczekiwane):
    port.write((komenda + "\r\n").encode())
    koniec = time.time() + 3
    while time.time() < koniec:
        linia = port.readline().decode(errors="replace").strip()
        if linia:
            print(f"  {linia}")
        if oczekiwane in linia:
            return True
    sys.exit(f"Moduł nie odpowiada na {komenda} - sprawdź port i kabel USB.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    ap.add_argument("--csv", help="zapis każdej ramki do pliku CSV")
    a = ap.parse_args()
    port = serial.Serial(a.port, 9600, timeout=1)
    for k, o in (("AT", "+AT: OK"), ("AT+MODE=TEST", "+MODE: TEST"), (RFCFG, "+TEST: RFCFG"),
                 ("AT+TEST=RXLRPKT", "+TEST: RXLRPKT")):
        at(port, k, o)
    print(f"Nasłuch {config.LORA_CZESTOTLIWOSC_MHZ} MHz SF{config.LORA_SF} - Ctrl+C kończy\n")
    plik = open(a.csv, "w", newline="") if a.csv else None
    zapis = csv.writer(plik) if plik else None
    if zapis:
        zapis.writerow(["czas", "hex", "nr", "typ", "rssi", "snr", "wynik"])
    ok, zle, rssi_l, snr_l, numery = 0, 0, [], [], []
    ostatni, rssi, snr = None, None, None
    try:
        while True:
            linia = port.readline().decode(errors="replace").strip()
            m = RE_INFO.search(linia)
            if m:
                rssi, snr = int(m.group(2)), float(m.group(3))
                continue
            m = RE_RX.search(linia)
            if not m:
                continue
            hx = m.group(1).upper()
            czas = time.strftime("%H:%M:%S")
            try:
                r = L.rozbierz(config.LORA_KLUCZ, bytes.fromhex(hx))
                if r["nr"] == ostatni:
                    wynik = "powtórka (ignorować)"
                elif not L.nowszy_numer(r["nr"], ostatni):
                    wynik = "STARY NUMER - odrzucić"
                    zle += 1
                else:
                    wynik = "OK"
                    ok += 1
                    ostatni = r["nr"]
                    numery.append(r["nr"])
                    rssi_l.append(rssi)
                    snr_l.append(snr)
                print(f"[{czas}] nr {r['nr']:3} {r['typ']:7} RSSI {rssi:4} dBm SNR {snr:5} dB  "
                      f"otwarte={int(r['otwarte'])} sabotaż={int(r['sabotaz'])} "
                      f"miejsca={L.bity_na_liste(r['miejsca_bity'], config.LICZBA_MIEJSC_C)}  -> {wynik}")
                nr, typ = r["nr"], r["typ"]
            except L.BladRamki as e:
                zle += 1
                wynik, nr, typ = f"ODRZUCONA: {e}", "", ""
                print(f"[{czas}] {hx}  RSSI {rssi} SNR {snr}  -> {wynik}")
            if zapis:
                zapis.writerow([czas, hx, nr, typ, rssi, snr, wynik])
                plik.flush()
    except KeyboardInterrupt:
        pass
    zgubione = sum((b - a_) % 256 - 1 for a_, b in zip(numery, numery[1:]))
    print(f"\nPrzyjęte: {ok}, odrzucone: {zle}, zgubione (luki w numerach): {zgubione}")
    if rssi_l:
        print(f"RSSI średnio {sum(rssi_l) / len(rssi_l):.1f} dBm (min {min(rssi_l)}, max {max(rssi_l)}), "
              f"SNR średnio {sum(snr_l) / len(snr_l):.1f} dB")


if __name__ == "__main__":
    main()
