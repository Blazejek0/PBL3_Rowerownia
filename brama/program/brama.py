#!/usr/bin/env python3
"""
BRAMA v2 - Błażej. Raspberry Pi 4 nr 1, obok brokera Mosquitto.
(rozwinięcie brama.py z etapu 1 - decyzje kart zostają, dochodzą alarmy, stan, karty z serwera)

WEJŚCIE (subskrypcje):                       WYJŚCIE (KONTRAKT.md rozdz. 4):
  rowerownia/A/rfid/odczyt                     rowerownia/A/rfid/decyzja       (≤ 2 s po odczycie)
  rowerownia/+/drzwi/stan                      rowerownia/<R>/alarm            (otwarcie_bez_karty, wezel_offline)
  rowerownia/+/miejsca                         rowerownia/<R>/stan             retained, przy zmianie i co 30 s
  rowerownia/+/wezel/+/status
  rowerownia/A/konfig/karty  (z serwera przez most)

Alarmy wiaty C (wiata_otwarta, sabotaz, lora_zly_podpis, offline LoRa) wysyła odbiornik LoRa - nie dubluj ich.

Budowa zgodna z raportem (rozdz. 13.4) - osobne wątki:
  - komunikacja MQTT (paho)               -> wkłada wiadomości do kolejki
  - kontrola dostępu i alarmy             -> petla_logiki() bierze z kolejki
  - odbiór LoRa z portu szeregowego       -> odbiornik_lora.Odbiornik (gdy podano --lora-port)
  - monitorowanie węzłów                  -> pilnuj_wezlow()
  - stan rowerowni                        -> co_30_s()
  - przekazywanie na serwer z buforem     -> most Mosquitto (konfiguracja/mosquitto_brama.conf), kolejka QoS1
Wspólne dane chroni self.blokada.

Uruchomienie docelowe:  python3 brama.py --lora-port /dev/ttyUSB0

Test: python3 ../../wspolne/udawaj_wezly.py --bez-C   +   python3 ../../wspolne/sprawdz_kontrakt.py
"""
import argparse
import csv
import json
import os
import queue
import sys
import threading
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
import config
from mqtt_pomoc import linie_od_razu, nowy_klient, teraz, wczytaj_json, wyslij_json, zegar

KATALOG = os.path.dirname(os.path.abspath(__file__))
PLIK_KART = os.path.join(KATALOG, "karty.json")
PLIK_HISTORII = os.path.join(KATALOG, "historia.csv")


class Brama:
    def __init__(self, a):
        self.a = a
        self.kolejka = queue.Queue()
        self.blokada = threading.Lock()
        self.karty = self.wczytaj_karty()
        self.ostatnia_uprawniona = {"A": 0.0}       # czas ostatniej decyzji "otworz"
        self.otwarte_od = {}                         # R -> (kiedy drzwi się otworzyły, węzeł) - F2: otwarte za długo
        self.ostatni_odczyt = {}                     # (węzeł, karta) -> czas ostatniego odczytu - filtr kopii QoS 1
        # stan rowerowni - z tego powstaje temat rowerownia/<R>/stan
        self.stan = {r: {"wolne": None, "liczba": None, "drzwi": None, "wezly": {}} for r in config.ROWEROWNIE}
        self.ostatni_status = {}                     # (R, id_wezla) -> time.time() ostatniego statusu
        self.czasy_alarmow = []                      # do alarmy_24h
        self.nr_alarmu = 0
        self.k = nowy_klient("brama-A")
        self.k.will_set(config.t_status("A", config.ID_BRAMA_A), '{"stan":"offline"}', qos=1, retain=True)
        self.k.on_connect = self.po_polaczeniu
        self.k.on_message = lambda k, u, m: self.kolejka.put((m.topic, m.payload))

    # ------------------------------------------------------------------ GOTOWE
    def po_polaczeniu(self, k, *x):
        print(f"[{zegar()}] Brama połączona z brokerem {self.a.host}, karty: {len(self.karty)}")
        for t in (config.t_odczyt("A"), "rowerownia/+/drzwi/stan", "rowerownia/+/miejsca",
                  "rowerownia/+/wezel/+/status", config.t_karty("A")):
            k.subscribe(t, qos=1)
        wyslij_json(k, config.t_status("A", config.ID_BRAMA_A), {"stan": "online"}, retain=True)

    def wczytaj_karty(self):
        try:
            with open(PLIK_KART, encoding="utf-8") as f:
                return {k.upper(): v for k, v in json.load(f).items()}
        except FileNotFoundError:
            return {}

    def zapisz_karty(self, karty):
        with open(PLIK_KART, "w", encoding="utf-8") as f:
            json.dump(karty, f, ensure_ascii=False, indent=2)
        self.karty = {k.upper(): v for k, v in karty.items()}

    def historia(self, zdarzenie, szczegoly):
        nowy = not os.path.exists(PLIK_HISTORII)
        with open(PLIK_HISTORII, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if nowy:
                w.writerow(["czas", "zdarzenie", "szczegoly"])
            w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), zdarzenie, szczegoly])

    def wyslij_decyzje(self, wezel, karta, decyzja, osoba):
        wyslij_json(self.k, config.t_decyzja("A"), {"wezel": wezel, "karta": karta, "decyzja": decyzja,
                                                    "osoba": osoba, "czas": teraz()})

    def wyslij_alarm(self, r, typ, wezel, opis):
        self.nr_alarmu = (self.nr_alarmu % 99) + 1
        a = {"id": f"{r}-{teraz()}-{self.nr_alarmu:02d}", "rowerownia": r, "typ": typ,
             "wezel": wezel, "czas": teraz(), "opis": opis}
        wyslij_json(self.k, config.t_alarm(r), a)
        self.czasy_alarmow.append(time.time())
        self.historia("alarm", f"{r} {typ} {wezel}")
        print(f"[{zegar()}] !!! ALARM {r} {typ}: {opis}")

    def wyslij_stan(self, r):
        s = self.stan[r]
        doba = sum(1 for t in self.czasy_alarmow if time.time() - t < 86400)
        wyslij_json(self.k, config.t_stan(r), {"rowerownia": r, "czas": teraz(), "wolne": s["wolne"],
                                               "liczba": s["liczba"], "drzwi": s["drzwi"],
                                               "wezly": dict(s["wezly"]), "alarmy_24h": doba}, retain=True)

    def petla_logiki(self):
        """Rozdziela wiadomości z kolejki do funkcji obsluz_*."""
        while True:
            temat, payload = self.kolejka.get()
            d = wczytaj_json(payload)
            if d is None:
                print(f"[{zegar()}] Niepoprawny JSON w {temat}")
                continue
            cz = temat.split("/")
            try:
                with self.blokada:
                    if temat == config.t_odczyt("A"):
                        self.obsluz_odczyt(d)
                    elif temat == config.t_karty("A"):
                        self.obsluz_karty(d)
                    elif cz[2:] == ["drzwi", "stan"]:
                        self.obsluz_drzwi(cz[1], d)
                    elif cz[2:] == ["miejsca"]:
                        self.obsluz_miejsca(cz[1], d)
                    elif len(cz) == 5 and cz[2] == "wezel":
                        self.obsluz_status(cz[1], cz[3], d)
            except Exception as e:                       # błąd w jednej wiadomości nie zatrzymuje bramy
                print(f"[{zegar()}] Błąd przy {temat}: {e!r}")

    def start(self):
        self.k.connect(self.a.host, self.a.port, 30)
        for f in (self.petla_logiki, self.pilnuj_wezlow, self.co_30_s):
            threading.Thread(target=f, daemon=True).start()
        if self.a.lora_port:                         # wątek odbioru LoRa (raport 13.4)
            import odbiornik_lora
            odb = odbiornik_lora.Odbiornik(argparse.Namespace(port=self.a.lora_port, host=self.a.host,
                                                              mqtt_port=self.a.port))
            threading.Thread(target=odb.start, daemon=True).start()
        self.k.loop_forever()

    # ------------------------------------------------------------------ logika bramy
    def obsluz_odczyt(self, d):
        """Karta przyłożona w A -> odpowiadamy otworz albo odmowa."""
        karta = d["karta"].upper()
        wezel = d["wezel"]
        # QoS 1 = "co najmniej raz": po zerwaniu łącza ESP może wysłać ten sam odczyt kilka razy.
        # Ta sama karta z tego samego węzła w ciągu 2 s to kopia - nie odpowiadamy drugi raz.
        teraz_s = time.time()
        if teraz_s - self.ostatni_odczyt.get((wezel, karta), 0) < config.KARTA_POWTORKA_S:
            print(f"[{zegar()}] karta {karta}: kopia odczytu, pomijam")
            return
        self.ostatni_odczyt[(wezel, karta)] = teraz_s
        if karta in self.karty:
            osoba = self.karty[karta]
            self.wyslij_decyzje(wezel, karta, "otworz", osoba)
            self.ostatnia_uprawniona["A"] = time.time()
            print(f"[{zegar()}] karta {karta}: otworz ({osoba})")
            self.historia("karta", f"{karta} otworz {osoba}")
        else:
            self.wyslij_decyzje(wezel, karta, "odmowa", "")
            print(f"[{zegar()}] karta {karta}: odmowa")
            self.historia("karta", f"{karta} odmowa")

    def obsluz_drzwi(self, r, d):
        """Zmiana stanu drzwi. W A otwarcie bez karty w ostatnich 15 s = alarm."""
        stan = d["stan"]
        poprzedni = self.stan[r]["drzwi"]
        self.stan[r]["drzwi"] = stan
        print(f"[{zegar()}] drzwi {r}: {stan}")
        self.historia("drzwi", f"{r} {stan}")

        # zapamiętujemy, od kiedy drzwi są otwarte - sprawdza to pilnuj_wezlow()
        if stan == "otwarte" and poprzedni != "otwarte":
            self.otwarte_od[r] = (time.time(), d["wezel"])
        if stan == "zamkniete":
            self.otwarte_od.pop(r, None)

        if r == "A" and stan == "otwarte" and poprzedni != "otwarte":
            if time.time() - self.ostatnia_uprawniona["A"] > config.OKNO_KARTY_S:
                self.wyslij_alarm("A", "otwarcie_bez_karty", d["wezel"], "Drzwi otwarte bez uprawnionej karty")

        if stan != poprzedni:
            self.wyslij_stan(r)

    def obsluz_miejsca(self, r, d):
        """Nowa mapa miejsc -> zapamiętujemy wolne/liczba, publikujemy stan tylko przy zmianie."""
        s = self.stan[r]
        if s["wolne"] != d["wolne"] or s["liczba"] != d["liczba"]:
            s["wolne"] = d["wolne"]
            s["liczba"] = d["liczba"]
            print(f"[{zegar()}] miejsca {r}: wolne {d['wolne']}/{d['liczba']}")
            self.wyslij_stan(r)

    def obsluz_status(self, r, wezel, d):
        """Status węzła. Przejście online -> offline (Last Will) = alarm."""
        if wezel == config.ID_BRAMA_A:          # własnego statusu brama nie śledzi
            return
        stan = d["stan"]
        poprzedni = self.stan[r]["wezly"].get(wezel)
        self.stan[r]["wezly"][wezel] = stan
        self.ostatni_status[(r, wezel)] = time.time()
        if stan == poprzedni:
            return

        print(f"[{zegar()}] węzeł {wezel}: {stan}")
        self.historia("wezel", f"{wezel} {stan}")
        # offline wiaty C zgłasza odbiornik LoRa, więc tu go pomijamy
        if poprzedni == "online" and stan == "offline" and wezel != config.ID_LORA_C:
            self.wyslij_alarm(r, "wezel_offline", wezel, f"Węzeł {wezel} przestał działać")
        self.wyslij_stan(r)

    def obsluz_karty(self, d):
        """Nowa lista kart z serwera -> zapis do karty.json, działa od razu."""
        self.zapisz_karty(d["karty"])
        print(f"[{zegar()}] nowa lista kart z serwera: {len(self.karty)} kart")
        self.historia("karty", f"{len(self.karty)} kart z serwera")

    def pilnuj_wezlow(self):
        """Co 15 s: węzeł online, który nie przysłał statusu od 3 min -> offline + alarm.
        Przy okazji: drzwi otwarte dłużej niż DRZWI_OTWARTE_MAX_S -> alarm drzwi_otwarte_dlugo (raz na otwarcie)."""
        # tych nie pilnujemy po czasie: odbiornik LoRa wysyła status tylko raz przy starcie,
        # a wiatę C pilnuje sam odbiornik (u niej limit to 15 min)
        pomijane = (config.ID_ODBIORNIK_LORA, config.ID_LORA_C)
        while True:
            time.sleep(15)
            with self.blokada:
                for (r, wezel), kiedy in self.ostatni_status.items():
                    if wezel in pomijane or self.stan[r]["wezly"][wezel] != "online":
                        continue
                    if time.time() - kiedy > config.OFFLINE_PO_S:
                        self.stan[r]["wezly"][wezel] = "offline"
                        self.wyslij_alarm(r, "wezel_offline", wezel, f"Brak statusu węzła {wezel} od 3 min")
                        self.wyslij_stan(r)

                for r, (od_kiedy, wezel) in list(self.otwarte_od.items()):
                    if time.time() - od_kiedy > config.DRZWI_OTWARTE_MAX_S:
                        self.wyslij_alarm(r, "drzwi_otwarte_dlugo", wezel,
                                          f"Drzwi otwarte od {int(time.time() - od_kiedy)} s")
                        del self.otwarte_od[r]      # jeden alarm na jedno otwarcie

    def co_30_s(self):
        """GOTOWE: co config.STAN_CO_S publikuje stan każdej rowerowni, o której coś wiadomo."""
        while True:
            time.sleep(config.STAN_CO_S)
            with self.blokada:
                for r, s in self.stan.items():
                    if s["wezly"] or s["wolne"] is not None:
                        self.wyslij_stan(r)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--lora-port", help="port odbiornika LoRa-E5, np. /dev/ttyUSB0 (bez tego: brama bez LoRa)")
    linie_od_razu()
    try:
        Brama(ap.parse_args()).start()
    except KeyboardInterrupt:
        print("\nZatrzymano bramę.")
