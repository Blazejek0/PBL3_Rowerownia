#!/usr/bin/env python3
"""
Narzędzie: wyznaczanie stref miejsc na zdjęciu ze stanowiska -> strefy.json
Użycie: python3 rysuj_strefy.py zdjecie.jpg
  lewy klik  - kolejny wierzchołek bieżącej strefy
  n          - zakończ strefę (min. 3 punkty), następna
  u          - cofnij ostatni punkt
  s          - zapisz strefy.json i wyjdź        q - wyjdź bez zapisu
Zdjęcie musi mieć tę samą rozdzielczość co klatki z kamery (640x480).
"""
import json
import sys

import cv2
import numpy as np

obraz = cv2.imread(sys.argv[1])
h, w = obraz.shape[:2]
strefy, biezaca = [], []


def klik(zd, x, y, *_):
    if zd == cv2.EVENT_LBUTTONDOWN:
        biezaca.append([x, y])


cv2.namedWindow("strefy")
cv2.setMouseCallback("strefy", klik)
while True:
    v = obraz.copy()
    for i, s in enumerate(strefy):
        cv2.polylines(v, [np.array(s, np.int32)], True, (0, 255, 0), 2)
        cv2.putText(v, str(i + 1), tuple(s[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    for p in biezaca:
        cv2.circle(v, tuple(p), 4, (0, 0, 255), -1)
    cv2.imshow("strefy", v)
    k = cv2.waitKey(30) & 0xFF
    if k == ord("n") and len(biezaca) >= 3:
        strefy.append(biezaca); biezaca = []
    elif k == ord("u") and biezaca:
        biezaca.pop()
    elif k == ord("s"):
        if len(biezaca) >= 3:
            strefy.append(biezaca)
        with open("strefy.json", "w", encoding="utf-8") as f:
            json.dump({"rozdzielczosc": [w, h],
                       "miejsca": [{"nr": i + 1, "wielokat": s} for i, s in enumerate(strefy)]}, f, indent=2)
        print(f"Zapisano {len(strefy)} stref do strefy.json")
        break
    elif k == ord("q"):
        break
cv2.destroyAllWindows()
