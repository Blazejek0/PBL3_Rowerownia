#!/usr/bin/env python3
"""Pokaz bez kamery: podmiana zdjęcia, które YOLO analizuje w wizja.py.

wizja.py --zdjecia <folder> czyta zdjęcie z folderu przy każdej detekcji. Ten skrypt
wpisuje wybrane zdjęcie do folderu jako jeden plik "aktualne.jpg" (640x480), więc
po jego uruchomieniu YOLO od następnej detekcji widzi nowy obraz i liczba wolnych
miejsc w rowerowni A się zmienia. Kamera i reszta systemu działają bez zmian.

Przygotowanie (raz):
    python3 zmien_zdjecie.py zdjecia/6_rowerow.jpg
    python3 rysuj_strefy.py pokaz/aktualne.jpg          # strefy miejsc na tym zdjęciu
    python3 wizja.py --zdjecia pokaz --host 192.168.50.1 --ruch brak

Na pokazie (w drugim terminalu):
    python3 zmien_zdjecie.py zdjecia/4_rowery.jpg       # -> po kilku sekundach inna liczba wolnych
    python3 zmien_zdjecie.py zdjecia/6_rowerow.jpg      # -> i z powrotem

Oba zdjęcia muszą być zrobione z tego samego miejsca i pod tym samym kątem,
bo strefy miejsc są narysowane raz.
"""
import argparse
import os
from pathlib import Path

import cv2
import numpy as np

ROZMIAR = (640, 480)          # tyle oczekują rysuj_strefy.py i strefy.json


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zdjecie", type=Path, help="zdjęcie do pokazania (JPG/PNG)")
    ap.add_argument("--folder", type=Path, default=Path("pokaz"),
                    help="folder podany w wizja.py --zdjecia (domyślnie: pokaz)")
    a = ap.parse_args()

    obraz = cv2.imdecode(np.frombuffer(a.zdjecie.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if obraz is None:
        ap.error(f"nie można odczytać zdjęcia {a.zdjecie}")
    if obraz.shape[1::-1] != ROZMIAR:
        obraz = cv2.resize(obraz, ROZMIAR)

    a.folder.mkdir(exist_ok=True)
    cel = a.folder / "aktualne.jpg"
    tymczasowy = a.folder / ".nowe.jpg.tmp"       # inna końcówka: wizja.py tego pliku nie czyta
    ok, dane = cv2.imencode(".jpg", obraz)
    if not ok:
        ap.error("nie udało się zapisać JPG")
    tymczasowy.write_bytes(dane.tobytes())
    os.replace(tymczasowy, cel)                    # podmiana w jednym kroku - YOLO nigdy nie czyta pół pliku
    print(f"YOLO analizuje teraz: {a.zdjecie.name}  ({cel})")


if __name__ == "__main__":
    main()
