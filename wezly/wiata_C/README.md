# Węzeł LoRa wiaty C - Błażej

ESP32-S3 + LoRa-E5 mini (komendy AT, tryb TEST). Wysyła ramkę 12 B z `wspolne/KONTRAKT.md` rozdz. 5:
STATUS co 5 min, ZMIANA po zamknięciu drzwi lub zmianie miejsc, ALARM (3× ten sam numer) po otwarciu lub sabotażu.
Odbiera ją `brama/program/odbiornik_lora.py`.

## Podłączenie

| Z | Do pinu ESP32-S3 |
|---|---|
| LoRa-E5 **TX** (bez cyfry, nie TX1) | GPIO 18 |
| LoRa-E5 **RX** (bez cyfry, nie RX1) | GPIO 17 |
| LoRa-E5 3V3 / GND | 3V3 / GND |
| kontaktron | GPIO 4 i GND |
| przycisk sabotażu (opcjonalnie) | GPIO 5 i GND |
| przycisk „rower na miejscu” (opcjonalnie) | GPIO 6 i GND |

Kontaktron w zestawie jest odwrotny (magnes = obwód rozwarty), stąd `KONTAKTRON_ODWROCONY = true`.

## Wgranie (Arduino IDE 2)

- pakiet płytek: **esp32 by Espressif Systems**, płytka **ESP32S3 Dev Module**
- kabel w gnieździe **COM/UART** płytki i **USB CDC On Boot: Disabled** (inaczej Serial Monitor jest pusty)
- Serial Monitor 115200

`config.h` to kopia `wspolne/config.h` - Arduino wymaga, żeby leżał obok szkicu. Po zmianie `wspolne/config.h` skopiuj go tu ponownie.

## Sprawdzone (8.12.2026)

ESP32 → LoRa → brama (RPi PI4-36) → MQTT: STATUS, ZMIANA, ALARM z pominięciem powtórek, walidator kontraktu same OK, RSSI ok. -21 dBm przy module obok.
