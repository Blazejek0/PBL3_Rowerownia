#!/usr/bin/env python3
"""Wyznaczanie stref miejsc na zdjęciu 640×480.

Lewy przycisk myszy dodaje punkt, n kończy strefę, u cofa punkt,
s zapisuje strefy i kończy, q zamyka okno bez zapisu.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def zapisz_strefy(plik, rozdzielczosc, strefy):
    if not 4 <= len(strefy) <= 64 or any(len(set(map(tuple, s))) < 3 for s in strefy):
        raise ValueError("potrzeba 4–64 stref, każda z co najmniej trzema różnymi punktami")
    dane = {
        "rozdzielczosc": rozdzielczosc,
        "miejsca": [{"nr": i, "wielokat": s} for i, s in enumerate(strefy, 1)],
    }
    plik.write_text(json.dumps(dane, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zdjecie", type=Path)
    parser.add_argument("--wyjscie", type=Path, default=Path("strefy.json"))
    args = parser.parse_args()
    try:
        obraz = cv2.imdecode(np.frombuffer(args.zdjecie.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    except (OSError, cv2.error) as e:
        parser.error(str(e))
    if obraz is None or obraz.shape[1::-1] != (640, 480):
        parser.error("podaj czytelne zdjęcie o rozdzielczości 640×480")
    strefy, biezaca = [], []

    def klik(zd, x, y, *_):
        if zd == cv2.EVENT_LBUTTONDOWN:
            biezaca.append((x, y))

    nazwa = "strefy"
    cv2.namedWindow(nazwa)
    try:
        cv2.setMouseCallback(nazwa, klik)
        while True:
            widok = obraz.copy()
            for i, strefa in enumerate(strefy, 1):
                cv2.polylines(widok, [np.array(strefa, np.int32)], True, (0, 255, 0), 2)
                cv2.putText(widok, str(i), strefa[0], cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            for punkt in biezaca:
                cv2.circle(widok, punkt, 4, (0, 0, 255), -1)
            cv2.imshow(nazwa, widok)
            klawisz = cv2.waitKey(30) & 0xFF
            if klawisz == ord("q") or cv2.getWindowProperty(nazwa, cv2.WND_PROP_VISIBLE) < 1:
                return
            if klawisz == ord("n") and len(set(biezaca)) >= 3:
                strefy.append(biezaca)
                biezaca = []
            elif klawisz == ord("u") and biezaca:
                biezaca.pop()
            elif klawisz == ord("s"):
                try:
                    gotowe = [*strefy, biezaca] if biezaca else strefy
                    zapisz_strefy(args.wyjscie, (640, 480), gotowe)
                except (OSError, ValueError) as e:
                    print(f"Nie zapisano stref: {e}")
                    continue
                print(f"Zapisano {len(gotowe)} stref do {args.wyjscie}")
                return
    finally:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
