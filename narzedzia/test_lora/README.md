# Test LoRa bez ESP32 (2× LoRa-E5 mini, RPi, laptop, kontaktron)

RPi z kontaktronem udaje wiatę C (ma GPIO), laptop udaje bramę. Ramki są dokładnie takie jak z przyszłego `wezel_lora_C.ino`.

```
 [RPi + LoRa-E5 nr 1 + kontaktron GPIO17-GND]  ~~ LoRa 868,5 MHz SF9 ~~>  [laptop + LoRa-E5 nr 2]
        nadajnik_lora.py                                                   podsluch_lora.py
                                                                           -> później odbiornik_lora.py + MQTT
```

**Instalacja:** `pip install pyserial paho-mqtt`. Na RPi dodatkowo `gpiozero`, który zwykle już jest. Anteny przykręć **przed** podłączeniem USB.

**Port modułu:**
- Linux / RPi: `ls /dev/ttyUSB*`, zwykle `/dev/ttyUSB0`. Jeśli brak uprawnień: `sudo usermod -aG dialout $USER` i wyloguj się.
- Windows: Menedżer urządzeń → Porty (COM i LPT), np. `COM5`.

## Krok 1 - czy radio działa (bez MQTT)
```bash
# laptop:
python3 podsluch_lora.py --port COM5 --csv krok1.csv
# RPi:
python3 nadajnik_lora.py --port /dev/ttyUSB0 --kontaktron 17
```
Odsuń magnes od kontaktronu: na laptopie ma się pojawić ALARM, a jego dwie powtórki są oznaczone jako „powtórka”. Przysuń magnes: ma się pojawić ZMIANA. Komendy `s m t p` w nadajniku, gdzie `p` ma dać „STARY NUMER - odrzucić”. Ctrl+C w podsłuchu wypisze podsumowanie (RSSI/SNR, zgubione ramki), które nadaje się do raportu.

Kontaktron można pominąć (bez `--kontaktron`) i sterować komendami `o` / `z`. Nadajnik może też działać na laptopie, a podsłuch na RPi, bo kod jest ten sam.

## Krok 2 - odbiornik z MQTT (Twoje TODO w `brama/odbiornik_lora.py`)
Na laptopie: broker (`../../wspolne/START.md`) + `python3 ../../wspolne/sprawdz_kontrakt.py` + `python3 ../brama/odbiornik_lora.py --port COM5`.
Ten sam scenariusz co w kroku 1 ma dać w walidatorze same OK: `C/wezel/C-lora-01/status`, `C/miejsca`, `C/drzwi/stan`, `C/alarm`.
Bez anteny i modułów TODO przetestujesz na `../../wspolne/udawaj_lora.py`.

## Krok 3 - zasięg (do raportu)
Nadajnik na powerbanku, `--status-co 10`, podsłuch z `--csv` w kilku miejscach. Z pliku CSV policzysz RSSI, SNR i odsetek zgubionych ramek.

> Ograniczenie 1% czasu nadawania: ramka przy SF9 trwa ok. 144 ms, więc `--status-co 10` jest OK tylko na krótkie testy.
