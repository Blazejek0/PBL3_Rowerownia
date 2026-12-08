# Błażej - LoRa, brama, sieć

> Ścieżki w tym pliku pochodzą z paczki startowej. Gdzie co jest w repo: tabela „Struktura” w głównym README.md.

Najpierw przeczytaj `../wspolne/KONTRAKT.md`, potem `../wspolne/START.md`.

> **Stan w repo (8.12.2026):** są tu tylko pliki sprawdzone na sprzęcie: `brama/`, `test_lora/`,
> `konfiguracja/mosquitto_brama.conf`, `siec_iot.sh`, `nftables_brama.conf`.
> Węzeł wiaty C (`wezel_lora_C/`), VPN (`wg0_*.conf`, `nftables_serwer.conf`), most (`mosquitto_most.conf`)
> i autostart (`brama.service`) dojdą po testach z ESP32 i z serwerem.

## Twoje moduły (w tej kolejności)

| # | Co | Pliki | Termin |
|---|---|---|---|
| 0 | **Broker + Wi-Fi `PBL3-IoT`** na RPi 1. Od tej chwili wszyscy testują na nim, więc to pierwsza rzecz do zrobienia | `konfiguracja/siec_iot.sh`, `konfiguracja/mosquitto_brama.conf` | tydzień 0 |
| 1 | Odbiornik LoRa (Python, USB). W bramie działa jako wątek, do testów można go uruchomić osobno. Test na prawdziwych modułach bez ESP32: `test_lora/README.md` | `brama/odbiornik_lora.py`, `test_lora/` | tydzień 1 |
| 2 | Węzeł LoRa wiaty C (ESP32 + LoRa-E5) | `wezel_lora_C/wezel_lora_C.ino` | tydzień 1 |
| 3 | Brama v2 (odbiornik LoRa działa w niej jako wątek: `--lora-port`) | `brama/brama.py`, `brama/karty.json` | tydzień 2 |
| 4 | VPN + most + zapora + autostart | `konfiguracja/*` | tydzień 3 |

W plikach części **GOTOWE** (połączenia, formaty wiadomości, ramka, podpis) są już napisane zgodnie z kontraktem. Ty piszesz funkcje **TODO**. Każda ma w komentarzu dokładną listę kroków.

## Krok 0 - broker i sieć (RPi 1)
```bash
sudo apt install mosquitto mosquitto-clients python3-serial python3-paho-mqtt wireguard nftables
sudo cp konfiguracja/mosquitto_brama.conf /etc/mosquitto/conf.d/pbl3.conf
sudo systemctl restart mosquitto
bash konfiguracja/siec_iot.sh <haslo>       # to samo hasło trafi przy wspólnych testach do WIFI_HASLO
```
Sprawdzenie: Igor lub Kacper łączy się z `PBL3-IoT` i uruchamia `sprawdz_kontrakt.py --host 192.168.50.1`.
Na czas testów sieć nie startuje sama po restarcie RPi (restart = powrót do zwykłego Wi-Fi), patrz komentarz w `siec_iot.sh`.

## Krok 1 - odbiornik LoRa bez sprzętu
```bash
python3 ../wspolne/udawaj_lora.py                 # poda port, np. /dev/pts/5
python3 ../wspolne/sprawdz_kontrakt.py
python3 brama/odbiornik_lora.py --port /dev/pts/5
```
W `udawaj_lora.py` sprawdź komendy `s a m z p c`. Każda musi dać to, co opisuje `PODZIAL.md`.

## Krok 2 - węzeł C
- Biblioteki: tylko wbudowane w pakiet ESP32 (Preferences, mbedtls).
- Piny UART dopasuj do płytki. LoRa-E5 domyślnie pracuje z prędkością 9600 bd.
- **Sprawdzenie ramki:** ramkę hex z monitora portu szeregowego wklej do Pythona: `lora_ramka.rozbierz(config.LORA_KLUCZ, bytes.fromhex("..."))`. Ma przejść bez błędu podpisu.

## Krok 4 - VPN
1. Klucze na obu RPi: `wg genkey | tee x.key | wg pubkey > x.pub`.
2. Wpisz je do `wg0_brama.conf` / `wg0_serwer.conf` i skopiuj pliki do `/etc/wireguard/wg0.conf`.
3. `sudo systemctl enable --now wg-quick@wg0` na obu.
4. `ping 10.8.0.1` z bramy, potem wgraj most: `sudo cp mosquitto_most.conf /etc/mosquitto/conf.d/most.conf && sudo systemctl restart mosquitto`.
5. Test bufora: `sudo wg-quick down wg0` na 1 min, wywołaj alarm, potem `up`. Alarm musi dojść na serwer.
6. Wireshark na eth0 bramy: między bramą a serwerem widać tylko UDP 51820 (zrzut do raportu).
7. Zapora: `sudo cp nftables_brama.conf /etc/nftables.conf && sudo systemctl enable --now nftables`.
8. Autostart: `brama.service` → `/etc/systemd/system/` (uruchamia bramę razem z wątkiem LoRa).

## Do raportu (zbieraj na bieżąco)
- RSSI/SNR odbieranych ramek z wiaty C (odbiornik je wypisuje)
- czas od przycisku w C do alarmu na brokerze
- `wg show`, zrzut Wiresharka, reguły zapory
