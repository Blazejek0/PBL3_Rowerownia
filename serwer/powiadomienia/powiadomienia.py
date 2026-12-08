"""
POWIADOMIENIA (F8) - Błażej. Działa na serwerze obok aplikacji Kacpra.

Słucha alarmów rowerownia/+/alarm na brokerze i dla każdego wysyła:
  - e-mail do operatora (SMTP),
  - opcjonalnie powiadomienie push na telefon przez ntfy (zamiast płatnego SMS-a).
Ten sam alarm (rowerownia + typ) nie częściej niż raz na minutę, żeby nie zasypać skrzynki.

Ustawienia (zmienne środowiskowe - hasła NIE trafiają do repo):
  POWIADOMIENIA_SMTP       serwer SMTP, np. smtp.gmail.com
  POWIADOMIENIA_PORT       465 (SSL) albo 587 (STARTTLS); inny port = zwykłe SMTP (testy lokalne)
  POWIADOMIENIA_LOGIN      login skrzynki nadawcy
  POWIADOMIENIA_HASLO      hasło (w Gmailu: „hasło do aplikacji”)
  POWIADOMIENIA_DO         adres operatora (kilka adresów po przecinku)
  POWIADOMIENIA_NTFY       opcjonalnie pełny adres tematu ntfy, np. https://ntfy.sh/pbl3-rowerownia-xyz

Uruchomienie:
  python3 serwer/powiadomienia/powiadomienia.py              # broker na localhost (na serwerze)
  python3 serwer/powiadomienia/powiadomienia.py --proba      # nic nie wysyła, tylko wypisuje
"""
import argparse
import os
import smtplib
import sys
import time
import urllib.parse
import urllib.request
from email.message import EmailMessage

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "wspolne"))
import config
from mqtt_pomoc import nowy_klient, wczytaj_json, linie_od_razu

NAZWY = {
    "otwarcie_bez_karty": "Drzwi otwarte bez karty",
    "drzwi_otwarte_dlugo": "Drzwi otwarte zbyt długo",
    "wiata_otwarta": "Wiata otwarta",
    "sabotaz": "Sabotaż węzła",
    "wezel_offline": "Węzeł przestał działać",
    "lora_zly_podpis": "Podejrzana ramka LoRa",
}
PRZERWA_S = 60          # ten sam alarm (rowerownia + typ) nie częściej niż co minutę


def wyslij_email(temat, tresc):
    smtp = os.environ["POWIADOMIENIA_SMTP"]
    port = int(os.environ.get("POWIADOMIENIA_PORT", "465"))
    login = os.environ.get("POWIADOMIENIA_LOGIN", "")
    haslo = os.environ.get("POWIADOMIENIA_HASLO", "")

    wiadomosc = EmailMessage()
    wiadomosc["Subject"] = temat
    wiadomosc["From"] = login or "rowerownia@localhost"
    wiadomosc["To"] = os.environ["POWIADOMIENIA_DO"]
    wiadomosc.set_content(tresc)

    if port == 465:
        serwer = smtplib.SMTP_SSL(smtp, port, timeout=15)
    else:
        serwer = smtplib.SMTP(smtp, port, timeout=15)
        if port == 587:
            serwer.starttls()
    if login:
        serwer.login(login, haslo)
    serwer.send_message(wiadomosc)
    serwer.quit()


def wyslij_push(temat, tresc):
    # tytuł w adresie (?title=...), bo nagłówki HTTP nie przenoszą polskich znaków
    adres = os.environ["POWIADOMIENIA_NTFY"] + "?priority=high&title=" + urllib.parse.quote(temat)
    urllib.request.urlopen(urllib.request.Request(adres, data=tresc.encode("utf-8")), timeout=15)


class Powiadomienia:
    def __init__(self, a):
        self.a = a
        self.ostatnio = {}              # (rowerownia, typ) -> czas ostatniego powiadomienia
        self.k = nowy_klient("powiadomienia")
        self.k.on_connect = lambda k, *x: k.subscribe("rowerownia/+/alarm", qos=1)
        self.k.on_message = self.na_alarm

    def na_alarm(self, k, u, m):
        d = wczytaj_json(m.payload)
        if not d:
            return
        r, typ = d.get("rowerownia", "?"), d.get("typ", "?")

        # 1. nie wysyłamy tego samego alarmu częściej niż co PRZERWA_S
        if time.time() - self.ostatnio.get((r, typ), 0) < PRZERWA_S:
            print(f"pominięty (był przed chwilą): {r} {typ}")
            return
        self.ostatnio[(r, typ)] = time.time()

        # 2. treść powiadomienia
        kiedy = time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(d.get("czas", time.time())))
        temat = f"[Rowerownia {r}] {NAZWY.get(typ, typ)}"
        tresc = f"{d.get('opis', '')}\nKiedy: {kiedy}\nWęzeł: {d.get('wezel', '?')}\nId alarmu: {d.get('id', '?')}"
        print(f"{temat} | {tresc.splitlines()[0]}")
        if self.a.proba:
            return

        # 3. wysyłka - błąd jednego kanału nie blokuje drugiego
        if os.environ.get("POWIADOMIENIA_SMTP"):
            try:
                wyslij_email(temat, tresc)
                print("  e-mail wysłany")
            except Exception as e:
                print(f"  BŁĄD e-mail: {e}")
        if os.environ.get("POWIADOMIENIA_NTFY"):
            try:
                wyslij_push(temat, tresc)
                print("  push wysłany")
            except Exception as e:
                print(f"  BŁĄD push: {e}")

    def start(self):
        print(f"Powiadomienia - nasłuch alarmów na {self.a.host}:{self.a.port}"
              f"{' (tryb próbny, nic nie wysyłam)' if self.a.proba else ''}")
        self.k.connect(self.a.host, self.a.port, keepalive=30)
        self.k.loop_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=config.MQTT_PORT)
    ap.add_argument("--proba", action="store_true", help="nic nie wysyła, tylko wypisuje")
    linie_od_razu()
    Powiadomienia(ap.parse_args()).start()
