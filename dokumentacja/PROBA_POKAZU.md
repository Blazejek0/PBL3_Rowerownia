# Próba pokazu – lista kontrolna krok po kroku

Robimy dokładnie to, co pokażemy na prezentacji, w tej samej kolejności.
Przy każdym punkcie: **kto**, **co robi**, **co ma być widać** i **co sprawdzić, jeśli nie działa**.
Odhaczamy `[x]`. Na prezentacji powtarzamy tylko część 2.

Ekrany podczas pokazu:
- **projektor**: panel Kacpra `http://192.168.50.20:8080` (dane idą przez tunel VPN, czyli widać cały system),
- **laptop Błażeja**: SSH na bramę, tmux: okno 0 = brama, okno 1 = komendy, okno 2 = walidator.

---

## Część 0. Przygotowanie (raz, przed próbą)

### 0.1 Błażej – aktualizacja bramy (RPi nr 1 ma jeszcze stary kod 5573d7f)

- [ ] Zaloguj się na bramę i wejdź do tmux: `ssh pi4-36@192.168.50.1`, potem `tmux attach -t brama`.
- [ ] **Jeśli brama ma kabel Ethernet z internetem**, w oknie 1:
      `cd ~/PBL3_Rowerownia && git checkout brama/program/karty.json && git pull`
- [ ] **Jeśli nie ma kabla**: włącz hotspot w telefonie i w oknie 1 wklej jedną linię
      (PBL3-IoT zniknie na ok. 1 min – uprzedź chłopaków):
      `sudo nmcli con down PBL3-IoT; sleep 40; cd ~/PBL3_Rowerownia && git checkout brama/program/karty.json && git pull; sudo nmcli con up PBL3-IoT`
- [ ] Zaloguj się ponownie (`ssh pi4-36@192.168.50.1`, `tmux attach -t brama`) i sprawdź:
      `cd ~/PBL3_Rowerownia && git log --oneline -1` → **12661aa** albo nowszy.
- [ ] Okno 0: zatrzymaj bramę (Ctrl+C) i uruchom ponownie:
      `python3 brama/program/brama.py --lora-port /dev/ttyUSB0`
      → `Brama połączona z brokerem localhost, karty: 3` i `Odbiornik LoRa gotowy`.
- [ ] Okno 2: `pkill -f sprawdz_kontrakt; cd ~/PBL3_Rowerownia && python3 wspolne/sprawdz_kontrakt.py`

### 0.2 Kacper – serwer i kamera

- [ ] Na Pi serwera: `git pull` (na chwilę internet) i restart usługi serwera.
- [ ] `http://192.168.50.20:8080/rezerwacje` się otwiera (nowa strona).
- [ ] W panelu **lista kart**: jest `B330D334` (Karta Igora), **nie ma** `73FA2135`. Zapisz.
- [ ] Wyczyść stare alarmy z bazy (żeby panel był czysty na start) – po swojemu, np. kopia bazy i usunięcie wpisów z tabeli alarmów.
- [ ] Węzeł wizyjny A-wizja-01 w PBL3-IoT, broker **192.168.50.1:1883**, strefy narysowane na prawdziwych miejscach.

### 0.3 Igor – węzły

- [ ] Wgrany firmware z `main` (commit 5c1a7e4 lub nowszy) na A, B i przekaźnik.
- [ ] Kontaktrony podpięte: A i B – GPIO 4 ↔ GND (magnes przy czujniku = zamknięte).
- [ ] Węzeł A: **buzzer** (moduł low-trigger) S → GPIO 7, VCC → 3V3, GND; **HC-SR04** VCC → 5 V, GND,
      Trig → GPIO 14, Echo → **dzielnik 1 kΩ / 2 kΩ** → GPIO 15 (kontrakt 1.3).
- [ ] **Na pokaz** w `main.c` węzła A: `BUZZER_DRZWI_ALARM 1` (pisk przy drzwiach otwartych > 60 s) – na testach jest 0.
- [ ] B nie ma kamery: przed pokazem na bramie jedna komenda z mapą miejsc B (sekcja „Miejsca B na pokaz” na końcu).
- [ ] Kacper uruchamia wizję z `--ruch brak` (ruch daje teraz HC-SR04 w węźle A – jedno źródło).

### 0.4 Kolejność włączania (do zapamiętania na prezentację)

1. **Brama** – na razie ręcznie: `sudo nmcli con up PBL3-IoT`, `sudo wg-quick up wg0`, tmux z `brama.py`
   (dopóki nie ma autostartu – szczegóły w `TEST_INTEGRACJI.md`).
2. **Pi Kacpra** (serwer) – startuje sam.
3. **ESP wiaty C** – **włącz od nowa tuż przed pokazem** (licznik przycisku miejsca zaczyna od miejsca 1).
4. **ESP A**, potem **przekaźnik**, potem **B**.
5. **Kamera**.

---

## Część 1. Sprawdzenie przed pokazem (2 min)

| [ ] | Co | Gdzie patrzeć | Ma być |
|---|---|---|---|
| [ ] | tunel | okno 1: `sudo wg show` | `latest handshake` < 2 min |
| [ ] | most | okno 1: `timeout 5 mosquitto_sub -h 10.8.0.1 -t 'rowerownia/+/stan' -v` | stany A, B, C |
| [ ] | węzły | panel → Urządzenia | A-drzwi-01, B-wezel-01 (**skoki 2**), C-lora-01, A-wizja-01 – online |
| [ ] | drzwi | panel → kafelki | A, B, C: „Drzwi zamknięte” |
| [ ] | miejsca | panel → kafelek C | 8 / 8 |
| [ ] | alarmy | panel → Alarmy | pusto |
| [ ] | walidator | okno 2 | same OK |

**Jeśli coś nie działa:**
- węzeł offline → sprawdź zasilanie; A/B: czy widać PBL3-IoT; C: okno 0, czy przychodzą `nr … STATUS`.
- nic w panelu, a w walidatorze są dane → tunel albo most: `sudo wg-quick down wg0; sudo wg-quick up wg0`,
  log mostu: `sudo grep -i bridge /var/log/mosquitto/mosquitto.log | tail -3`.

---

## Część 2. Pokaz – 10 scen

> Scena 10 trwa ok. 1–3 min, dlatego A odłączamy na początku sceny 8, a wynik pokazujemy na końcu.

### Scena 1. Wszystko działa (Błażej)
- [ ] Pokaż panel: trzy rowerownie, tabela „Urządzenia”.
- **Ma być:** A i B przez Wi-Fi/mesh (`skoki` 0 / 2), C przez LoRa (RSSI, SNR), kamera online.
- **Mówimy:** trzy różne drogi komunikacji, wszystko schodzi do bramy, a dalej szyfrowanym tunelem do serwera.

### Scena 2. Wejście z kartą (Igor)
- [ ] Przyłóż **B330D334**, w ciągu 15 s otwórz drzwi A, potem zamknij.
- **Ma być:** zielona dioda 5 s + **1 pisk**; okno 0: `karta B330D334: otworz (Karta Igora)`;
  panel: kafelek A „Drzwi otwarte” → „zamknięte”; **żadnego alarmu**.
- **Jeśli nie:** brak diody → A offline albo karta nie czytana (okno 2: jest `rfid/odczyt`?);
  `odmowa` → lista kart z panelu nie ma B330D334.

### Scena 3. Obca karta (Igor)
- [ ] Przyłóż **73FA2135**.
- **Ma być:** czerwona dioda 3 s + **3 piski**; okno 0: `odmowa`.

### Scena 4. Włamanie (Igor)
- [ ] Otwórz drzwi A **bez karty**, zamknij.
- **Ma być:** panel → Alarmy: „Otwarcie bez karty”, **ze zdjęciem z kamery** (≤ 5 s).
- **Jeśli brak zdjęcia:** kamera offline albo nie widzi alarmu – sam alarm i tak musi być.

### Scena 5. Miejsca z kamery i ruch (Kacper + Igor)
- [ ] Bez działającej kamery: wizja chodzi z `--zdjecia <folder z 2 zdjęciami>` (1 = 6 rowerów, 2 = 4 rowery,
      kolejność alfabetyczna nazw). W panelu, sekcja **„Pokaz: zdjęcie dla kamery A”**: klik „Zdjęcie 2” →
      po kilku sekundach kafelek A zmienia liczbę wolnych; „Zdjęcie 1” → wraca. (Zapas: `zmien_zdjecie.py`.)
- [ ] Igor staje / kładzie rękę bliżej niż 1 m od czujnika HC-SR04.
- **Ma być:** okno 2 (walidator): `OK rowerownia/A/ruch {"wezel":"A-drzwi-01","ruch":true}`; zdarzenie ruchu u Kacpra w bazie.
  Kolejny ruch najwcześniej po 10 s.
- [ ] Postaw rower (model) na miejscu w strefie kamery, potem zabierz.
- **Ma być:** kafelek A: liczba wolnych spada i wraca (do ~60 s, zwykle szybciej przy zmianie).

### Scena 6. Rezerwacja (Kacper + Błażej)
- [ ] Kacper otwiera `http://192.168.50.20:8080/rezerwacje`, klika **miejsce 1 w C**, wpisuje e-mail, „Zarezerwuj”.
- **Ma być:** miejsce 1 pomarańczowe; potwierdzenie z godziną; panel → kafelek C: 7 / 8 i „Zarezerwowane: 1”;
  jeśli serwer ma internet i skrzynkę – mail z potwierdzeniem.
- [ ] Błażej **raz** zwiera GPIO 6 ↔ GND na ESP wiaty C (rower stanął na miejscu 1).
- **Ma być:** po ~3 s miejsce 1 szare (zajęte), „Zarezerwowane” znika – rezerwacja wykorzystana.
- **Uwaga:** przycisk miejsca przełącza kolejne miejsca 1, 2, 3… od włączenia ESP. Dlatego ESP C włączamy
  od nowa przed pokazem i rezerwujemy miejsce 1.

### Scena 7. Zarządzanie kartami (Kacper + Igor)
- [ ] Kacper usuwa w panelu **B330D334** i zapisuje listę.
- **Ma być:** okno 0: `nowa lista kart z serwera` (karty: 2).
- [ ] Igor przykłada **B330D334** → **czerwona / odmowa**.
- [ ] Kacper dodaje kartę z powrotem, zapisuje → znów `otworz`.

### Scena 8. Wiata na LoRa (Błażej) – **na początku: Igor odłącza zasilanie A (scena 10)**
- [ ] Otwórz wiatę C (kontaktron).
- **Ma być:** okno 0: `drzwi C: otwarte`; panel: kafelek C „Drzwi otwarte”. Zamknij.
- [ ] Zewrzyj GPIO 5 ↔ GND (sabotaż).
- **Ma być:** okno 0: `!!! ALARM C sabotaz`; panel → Alarmy: „Sabotaż”.
- **Mówimy:** wiata nie ma Wi-Fi ani prądu sieciowego – LoRa, ramki podpisane HMAC, nie da się ich podrobić.

### Scena 9. Awaria łącza do serwera (Błażej)
- [ ] Okno 1: `sudo wg-quick down wg0`
- [ ] Otwórz i zamknij wiatę C (2 razy).
- **Ma być:** panel tego **nie** pokazuje (serwer odcięty), okno 0 – pokazuje.
- [ ] Po ~30 s: `sudo wg-quick up wg0`
- **Ma być:** po kilku-kilkunastu sekundach zdarzenia z przerwy pojawiają się w panelu – brama nic nie zgubiła.

### Scena 10. Awaria węzła (Igor) – A odłączone od sceny 8
- **Ma być:** panel → Alarmy: „Urządzenie offline” dla **A-drzwi-01** (po ok. 45 s) i **B-wezel-01** (po ok. 3 min, bo B idzie przez A).
- [ ] Podłącz A z powrotem.
- **Ma być:** A i B same wracają „online” (do ~1 min).

---

## Część 3. Po próbie

- [ ] Zapisz czasy każdej sceny – całość ma się zmieścić w ~12 min.
- [ ] Screeny/nagranie każdej sceny (plan B na prezentację).
- [ ] Co nie zadziałało → wpis do `TEST_INTEGRACJI.md` i poprawka przed prezentacją.
- [ ] Zostało: autostart bramy (żeby punkt 0.4.1 robił się sam).

---

## Miejsca B na pokaz

Rowerownia B nie ma kamery ani czujników miejsc. Żeby kafelek B i strona rezerwacji pokazywały miejsca,
na bramie (okno komend tmux) publikujemy raz zapamiętaną (retained) mapę – brama i serwer przyjmują ją
jak każdą inną, przez most trafia do panelu. Zmienić: ta sama komenda z inną listą `zajete` i `wolne`.

```
mosquitto_pub -h localhost -q 1 -r -t rowerownia/B/miejsca -m "{\"wezel\":\"B-wezel-01\",\"czas\":$(date +%s),\"liczba\":6,\"zajete\":[1,0,1,0,0,0],\"wolne\":4}"
```
W sprawozdaniu: miejsca B są symulowane (w prototypie tylko A ma kamerę, C ma czujniki przez LoRa).
