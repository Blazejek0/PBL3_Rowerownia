# Test na sprzęcie, który mam teraz (RPi 4 + 2× LoRa-E5 mini + kontaktron)

Komendy uruchamiamy z głównego folderu repo. Kod z TODO jest napisany i sprawdzony: odbiornik i brama na symulatorach z walidatorem, tor LoRa → brama → MQTT na prawdziwych modułach (01.12, same OK w walidatorze, alarm < 1 s). Kod ESP32 (`wezel_lora_C.ino`) był sprawdzony na PC z atrapami Arduino, **na prawdziwym ESP32 jeszcze nie był kompilowany**.

## Połączenia

**Najpierw przykręć anteny**, dopiero potem podłączaj moduły do USB (nadawanie bez anteny może uszkodzić moduł).

| Co | Gdzie na RPi |
|---|---|
| LoRa-E5 nr 1 | USB (pojawi się jako `/dev/ttyUSB0`) |
| LoRa-E5 nr 2 | drugi port USB (`/dev/ttyUSB1`) albo laptop |
| kontaktron MC-38, przewód 1 | GPIO 17 = **pin fizyczny 11** |
| kontaktron MC-38, przewód 2 | GND = **pin fizyczny 9** (albo 6, 14) |

Kontaktron nie ma polaryzacji. Magnes przy kontaktronie = zamknięte, odsunięty = otwarte.

## Przygotowanie RPi (raz)
```bash
sudo apt install -y mosquitto mosquitto-clients python3-serial python3-paho-mqtt python3-gpiozero
sudo usermod -aG dialout $USER      # potem wyloguj się i zaloguj
ls /dev/ttyUSB*                     # mają być dwa porty, gdy oba moduły są podpięte
```

## Etap A - wszystko na jednym RPi (najprostsze)
Oba moduły w RPi, moduły min. ~1 m od siebie (z bliska odbiornik może być „oślepiony”, RSSI bliskie 0).
Każda komenda w osobnym terminalu (albo `tmux`), z głównego folderu repo:

```bash
# 1. samo radio, bez MQTT
python3 narzedzia/test_lora/podsluch_lora.py --port /dev/ttyUSB1 --csv krokA1.csv
python3 narzedzia/test_lora/nadajnik_lora.py --port /dev/ttyUSB0 --kontaktron 17 --odwroc
```
`--odwroc`: nasz kontaktron jest odwrotny (magnes przy czujniku = obwód rozwarty). Filtr drgań styków: `--drganie 0.3` (domyślnie).
Sprawdź: odsunięcie magnesu → ALARM + 2× „powtórka”, przysunięcie → ZMIANA, komenda `p` → „STARY NUMER - odrzucić”. Ctrl+C w podsłuchu = podsumowanie RSSI/SNR.

```bash
# 2. pełny tor: radio -> brama z wątkiem LoRa -> MQTT -> walidator   (podsłuch zatrzymaj, port jest zajęty)
python3 wspolne/sprawdz_kontrakt.py
python3 brama/program/brama.py --lora-port /dev/ttyUSB1
python3 narzedzia/test_lora/nadajnik_lora.py --port /dev/ttyUSB0 --kontaktron 17 --odwroc
```
Sprawdź w walidatorze: same **OK** dla `C/wezel/C-lora-01/status`, `C/miejsca`, `C/drzwi/stan`, `C/alarm`, `C/stan`.
Pomiar do raportu: czas od odsunięcia magnesu do `C/alarm` w walidatorze (wymaganie ≤ 3 s).

Dodatkowo test bramy bez LoRa (karty, drzwi A, offline):
```bash
python3 wspolne/udawaj_wezly.py --bez-C     # wpisuj 1..9
```

## Etap B - zasięg (laptop = brama, RPi = wiata)
RPi na powerbanku z nadajnikiem: `python3 narzedzia/test_lora/nadajnik_lora.py --port /dev/ttyUSB0 --kontaktron 17 --odwroc --status-co 10`
Laptop z drugim modułem: `python3 narzedzia/test_lora/podsluch_lora.py --port COM5 --csv zasieg_<miejsce>.csv`
Kilka miejsc (ten sam pokój, korytarz, piętro niżej, na zewnątrz), w każdym ok. 2 min. Z CSV: średnie RSSI, SNR, % zgubionych ramek.
`--status-co 10` tylko na krótkie testy (limit 1% czasu nadawania).

## Gdyby coś nie działało
- `LoRa-E5 nie odpowiedział na AT`: zły port, brak uprawnień `dialout` albo port zajęty przez inny program.
- Brak ramek: obie strony muszą mieć ten sam `RFCFG` (868,5 MHz, SF9). Obie biorą go z `config`, więc sprawdź, czy moduły nie są w trybie LoRaWAN (programy same wysyłają `AT+MODE=TEST`).
- `zły podpis` przy każdej ramce: inny `LORA_KLUCZ` po obu stronach.

## Uwagi do ustalenia na grupie (nie blokują testów)
1. `alarmy_24h` w `rowerownia/<R>/stan` liczy tylko alarmy wysłane przez samą bramę (bez alarmów z odbiornika LoRa) i sumuje wszystkie rowerownie razem. Do decyzji: liczyć per rowerownia i z alarmami LoRa.
2. W `rowerownia/A/stan` → `wezly` pojawia się też `A-lora-rx` (odbiornik LoRa). Kontrakt tego nie zabrania; Kacper może go pokazać na stronie albo pominąć.
