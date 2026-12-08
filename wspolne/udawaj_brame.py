#!/usr/bin/env python3
"""
SYMULATOR BRAMY - udaje Raspberry Pi nr 1 tak, jak opisuje to KONTRAKT.md.
Dla: Igora (węzeł drzwiowy, mesh) i Kacpra (kamera, serwer), żeby mogli
testować bez prawdziwej bramy Błażeja.

Co robi:
- odpowiada na rowerownia/A/rfid/odczyt decyzją (karty z pliku --karty lub domyślne)
- drzwi A otwarte bez uprawnionej karty w ciągu 15 s -> alarm otwarcie_bez_karty
- status "offline" dowolnego węzła -> alarm wezel_offline
- co 30 s publikuje rowerownia/<R>/stan (retained) z tego, co do niej dotarło
- każdą wiadomość sprawdza walidatorem kontraktu i wypisuje OK / BŁĄD

Użycie:
  python3 udawaj_brame.py                  # broker na localhost
  python3 udawaj_brame.py --host 192.168.50.1 --wszystkie   # każda karta = otwórz
"""
import argparse
import json
import threading
import time

import config
from mqtt_pomoc import linie_od_razu, nowy_klient, teraz, wczytaj_json, wyslij_json, zegar
from sprawdz_kontrakt import wypisz

KARTY_DOMYSLNE = {"04A1B2C3": "Jan Kowalski", "DEADBEEF": "Karta testowa"}


class Brama:
    def __init__(self, a):
        self.a = a
        self.karty = KARTY_DOMYSLNE
        if a.karty:
            with open(a.karty, encoding="utf-8") as f:
                self.karty = {k.upper(): v for k, v in json.load(f).items()}
        self.ostatnia_karta = 0.0
        self.nr_alarmu = 0
        self.alarmy = []
        self.stan = {r: {"wolne": None, "liczba": None, "drzwi": None, "wezly": {}} for r in config.ROWEROWNIE}
        self.blokada = threading.Lock()
        self.k = nowy_klient("udawana-brama")
        self.k.on_connect = self.po_polaczeniu
        self.k.on_message = self.wiadomosc

    def po_polaczeniu(self, k, *x):
        print(f"[{zegar()}] Udawana brama połączona z {self.a.host} (kontrakt v{config.KONTRAKT_WERSJA})")
        k.subscribe("rowerownia/#", qos=1)

    def alarm(self, r, typ, wezel, opis):
        self.nr_alarmu = (self.nr_alarmu % 99) + 1
        a = {"id": f"{r}-{teraz()}-{self.nr_alarmu:02d}", "rowerownia": r, "typ": typ,
             "wezel": wezel, "czas": teraz(), "opis": opis}
        self.alarmy.append(time.time())
        print(f"[{zegar()}] \033[41m ALARM \033[0m {typ}: {opis}")
        wyslij_json(self.k, config.t_alarm(r), a)

    def wiadomosc(self, k, u, m):
        if m.topic.endswith("/stan") and m.topic.count("/") == 2:
            return                                   # własny stan - nie wypisujemy
        wypisz(m.topic, m.payload, m.retain, m.qos)
        czesci = m.topic.split("/")
        r = czesci[1]
        d = wczytaj_json(m.payload)
        if d is None:
            return
        with self.blokada:
            if m.topic == config.t_odczyt("A"):
                karta = str(d.get("karta", "")).upper()
                osoba = self.karty.get(karta, "Gość" if self.a.wszystkie else None)
                decyzja = "otworz" if osoba is not None else "odmowa"
                if decyzja == "otworz":
                    self.ostatnia_karta = time.time()
                wyslij_json(k, config.t_decyzja("A"), {"wezel": d.get("wezel", config.ID_DRZWI_A), "karta": karta,
                                                       "decyzja": decyzja, "osoba": osoba or "", "czas": teraz()})
                print(f"[{zegar()}] karta {karta} -> {decyzja.upper()}")
            elif len(czesci) == 4 and czesci[2:] == ["drzwi", "stan"]:
                self.stan[r]["drzwi"] = d.get("stan")
                if r == "A" and d.get("stan") == "otwarte" and time.time() - self.ostatnia_karta > config.OKNO_KARTY_S:
                    self.alarm("A", "otwarcie_bez_karty", d.get("wezel", "?"), "Drzwi otwarte bez uprawnionej karty")
            elif len(czesci) == 3 and czesci[2] == "miejsca":
                self.stan[r]["wolne"], self.stan[r]["liczba"] = d.get("wolne"), d.get("liczba")
            elif len(czesci) == 5 and czesci[2] == "wezel":
                wezel, stan = czesci[3], d.get("stan")
                poprzedni = self.stan[r]["wezly"].get(wezel)
                self.stan[r]["wezly"][wezel] = stan
                if stan == "offline" and poprzedni == "online":
                    self.alarm(r, "wezel_offline", wezel, f"Węzeł {wezel} nie odpowiada")

    def publikuj_stan(self):
        while True:
            time.sleep(config.STAN_CO_S)
            with self.blokada:
                doba = sum(1 for t in self.alarmy if time.time() - t < 86400)
                for r, s in self.stan.items():
                    if not s["wezly"] and s["wolne"] is None:
                        continue
                    wyslij_json(self.k, config.t_stan(r), {"rowerownia": r, "czas": teraz(), **s, "alarmy_24h": doba},
                                retain=True)

    def start(self):
        self.k.connect(self.a.host, self.a.port, 30)
        threading.Thread(target=self.publikuj_stan, daemon=True).start()
        self.k.loop_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--karty", help="plik JSON {\"UID\": \"Imię\"}")
    ap.add_argument("--wszystkie", action="store_true", help="każda karta dostaje 'otworz'")
    linie_od_razu()
    try:
        Brama(ap.parse_args()).start()
    except KeyboardInterrupt:
        print("\nKoniec.")
