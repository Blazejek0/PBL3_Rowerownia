# Test integracji - krok po kroku

Zasada: **dokładamy jeden element na raz**. Przy bramie cały czas działa walidator. Każdy krok kończy się dopiero wtedy,
gdy jego wiadomości są w walidatorze na zielono (OK). Gdy coś nie działa - wracamy do ostatniego dołożonego elementu,
a nie szukamy w całości.

## Dane sieci (wpisujemy tylko lokalnie, nie do repo)

| Co | Wartość |
|---|---|
| Wi-Fi | `PBL3-IoT`, kanał 6 (2,4 GHz), hasło - podaje Błażej (nie wpisujemy do repo) |
| Broker na bramie | `192.168.50.1:1883`, bez hasła |
| Brama w tunelu / serwer w tunelu | `10.8.0.2` / `10.8.0.1` (WireGuard, UDP 51820) |
| Kamera (RPi Kacpra) | stały adres `192.168.50.20` |
| Kontrakt | wersja **1.2** (`git pull`!) |

## 0. Przygotowanie (każdy u siebie, zanim cokolwiek łączymy)

**Wszyscy:** `git pull` (kontrakt 1.2). Kto ma kod w trakcie - commit i push swoich folderów.

**Igor:**
- w `wezly/drzwi_A/main/config.h` i `wezly/B/main/config.h` (lokalnie, bez commita): `WIFI_HASLO` = hasło PBL3-IoT
- płytki wgrane, moduł przeszedł test z `udawaj_brame.py` u siebie
- spisane UID kart RFID (wypisuje je węzeł przy odczycie)

**Kacper:**
- RPi kamery: Wi-Fi `PBL3-IoT`, stały adres `192.168.50.20`, w `config.py` (lokalnie) `WIFI_HASLO`
- serwer (laptop albo RPi): Python, Mosquitto, WireGuard zainstalowane; kod przeszedł test z `udawaj_wezly.py` / `udawaj_brame.py`

**Błażej (brama):**
```bash
sudo nmcli con up PBL3-IoT                                     # RPi jako punkt dostępowy (Connect się rozłączy - dalej SSH z laptopa)
sudo systemctl stop mosquitto && sudo rm -f /var/lib/mosquitto/mosquitto.db && sudo systemctl start mosquitto   # czysty broker
tmux new -s brama
cd ~/PBL3_Rowerownia && python3 brama/program/brama.py --lora-port /dev/ttyUSB0
```
W drugim oknie SSH (najlepiej na dużym ekranie, żeby wszyscy widzieli):
```bash
cd ~/PBL3_Rowerownia && python3 wspolne/sprawdz_kontrakt.py
```

## Kolejność testów

| Krok | Dokładamy | Co robimy | Co ma się pojawić w walidatorze / bramie |
|---|---|---|---|
| 1 | nic - stan bazowy | magnes przy wiacie C | `C/drzwi/stan`, `C/alarm wiata_otwarta` - OK |
| 2 | ESP32 nr 1 (A-drzwi-01) | włączenie | `A/wezel/A-drzwi-01/status online` |
| 3 | | karta nieznana | `A/rfid/odczyt` → `A/rfid/decyzja odmowa`, czerwona dioda |
| 4 | | UID karty Igora dopisany do `brama/program/karty.json`, restart bramy, karta | `decyzja otworz`, zielona dioda, potem przycisk drzwi: `A/drzwi/stan`, **bez** alarmu |
| 5 | | przycisk drzwi bez karty | `A/alarm otwarcie_bez_karty` |
| 6 | | odłączenie zasilania ESP32 nr 1, ponowne włączenie | `status offline` (Last Will) i `A/alarm wezel_offline`, potem znowu online |
| 7 | ESP32 nr 2 (B-wezel-01, mesh) | włączenie | `B/wezel/B-wezel-01/status online`, `skoki: 1` |
| 8 | | przycisk drzwi B | `B/drzwi/stan` |
| 9 | (opcja) przekaźnik mesh | węzeł B w innym pomieszczeniu | `skoki: 2` |
| 10 | RPi kamery (A-wizja-01) | włączenie | `A/wezel/A-wizja-01/status online`, co 60 s `A/miejsca` |
| 11 | | rower / przedmiot w strefie | `A/miejsca` z nową liczbą wolnych, brama: `miejsca A: wolne …` |
| 12 | | ruch przed PIR | `A/ruch` |
| 13 | | drzwi A bez karty (jak krok 5) | alarm, a po chwili `A/kamera/zdjecie/<id>` |
| 14 | serwer + VPN | wymiana kluczy, `sudo wg-quick up wg0` na bramie (`brama/konfiguracja/VPN.md`) | `sudo wg show`: handshake; na serwerze `mosquitto_sub -t 'rowerownia/#' -v` pokazuje wiadomości z bramy |
| 15 | | strona serwera | wolne miejsca A i C, drzwi, węzły, alarmy ze zdjęciem |
| 16 | | zmiana kart na stronie | brama: `nowa lista kart z serwera`, nowa karta otwiera drzwi |
| 17 | powiadomienia e-mail | `serwer/powiadomienia` na serwerze | e-mail przy alarmie |
| 18 | całość | scenariusz demo z `wspolne/PODZIAL.md` (punkty 1-7), nagranie | |

## Gdy coś nie działa

- **Brak wiadomości w walidatorze** - urządzenie nie jest w sieci albo nie łączy się z brokerem: sprawdzić Wi-Fi (`PBL3-IoT`, kanał 6, hasło), adres brokera `192.168.50.1`.
- **BŁĄD w walidatorze** - zły temat albo JSON: porównać z `wspolne/KONTRAKT.md`, poprawia autor modułu.
- **Wiadomość jest w walidatorze, ale brama nie reaguje** - zobaczyć dziennik bramy (okno tmux: `tmux attach -t brama`).
- **Serwer nic nie dostaje** - `sudo wg show` na bramie (handshake?), `sudo journalctl -u mosquitto -n 20` (most połączony?).
- **Kamera nie łączy się** - adres `.20` może być zajęty przez kogoś z DHCP: sprawdzić `ip -br a` na RPi kamery.
- Moduł można zawsze sprawdzić osobno symulatorem (`udawaj_brame.py`, `udawaj_wezly.py`), żeby oddzielić błąd modułu od błędu sieci.

Do raportu: po każdym kroku zrzut walidatora / dziennika bramy.

## Wyniki - 13.12.2026

| Co | Wynik |
|---|---|
| Sieć PBL3-IoT | kanał 6, 2,4 GHz; zmieniona na samo WPA2/CCMP, bo ESP32 nie łączyło się przy WPA1/TKIP |
| A-drzwi-01 (root mesh) | online, RSSI -67 dBm, skoki 0, walidator OK |
| B-wezel-01 przez ESP-WIFI-MESH | online, RSSI -66 dBm, skoki 1, walidator OK |
| C-lora-01 przez LoRa | online, RSSI -28 dBm, SNR 11 dB, walidator OK |
| Karta B330D334 | zielona dioda, decyzja `otworz` (Karta Igora) |
| Karta 73FA2135 | czerwona dioda, decyzja `odmowa` |
| Opóźnienie karta -> decyzja | 148-265 ms, raz 834 ms (wymaganie: do 2 s) |
| Tunel WireGuard brama 10.8.0.2 <-> serwer 10.8.0.1 | handshake OK, ping 3/3 (5-25 ms), transfer 53 KiB / 323 KiB |
| Most MQTT brama -> serwer | log: Connecting bridge most-serwer (10.8.0.1:1883); mosquitto_sub na 10.8.0.1 pokazuje statusy i stan A, B, C |
| Braki | wg-quick@wg0 i brama.py uruchamiane ręcznie (brak autostartu); kierunek serwer -> brama (konfig/karty) jeszcze nie sprawdzony |
