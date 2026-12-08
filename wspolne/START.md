# Start - jak testować swój moduł w pojedynkę

## Instalacja (raz)
Linux / Raspberry Pi OS:
```bash
sudo apt install mosquitto mosquitto-clients python3-pip
pip install paho-mqtt pyserial --break-system-packages
```
Windows: zainstaluj Mosquitto ze strony mosquitto.org, a potem `pip install paho-mqtt pyserial`. Programy z `wspolne/` działają też na Windowsie, oprócz `udawaj_lora.py`.

Lokalny broker do testów (w Mosquitto 2.x trzeba jawnie dopuścić połączenia z sieci):
```bash
printf "listener 1883\nallow_anonymous true\n" > test.conf
mosquitto -c test.conf -v
```
Przed pierwszym testem na prawdziwej sieci wpisujemy razem w `config.py` i `config.h` (i kopiach `config.h`) wartości `<wstaw_wlasne>`. Od tygodnia 1 testujemy na brokerze bramy (`192.168.50.1`). Wtedy do każdego programu dodajemy `--host 192.168.50.1`.

## Co uruchomić (każde w osobnym terminalu, z folderu `wspolne/`)

| Kto | Testuje | Uruchom obok |
|---|---|---|
| Igor | `wezel_A_root`, `wezel_B` | `python3 udawaj_brame.py` + `python3 sprawdz_kontrakt.py` |
| Kacper - kamera | `wizja.py` | `python3 udawaj_brame.py` + `python3 udawaj_wezly.py --bez-kamery`, opcja 3 (alarm → zdjęcie) |
| Kacper - serwer | `serwer.py` | `python3 udawaj_wezly.py --auto` + `python3 udawaj_brame.py` |
| Błażej - LoRa | `odbiornik_lora.py` | `python3 udawaj_lora.py` (wirtualny port) + `sprawdz_kontrakt.py` |
| Błażej - brama | `brama.py` | `python3 udawaj_wezly.py --bez-C` + `sprawdz_kontrakt.py` |

Programy w Pythonie z folderów osobistych importują `config.py`, `mqtt_pomoc.py` i resztę z `wspolne/`. Folder `wspolne/` musi więc leżeć obok Twojego folderu, tak jak w paczce.

## Pliki w `wspolne/`
| Plik | Do czego |
|---|---|
| `KONTRAKT.md` | tematy, formaty, ramka LoRa - **jedno źródło prawdy** |
| `PODZIAL.md` | kto co robi, terminy, kiedy zadanie jest zrobione |
| `config.py`, `config.h` | wspólne stałe (adresy, ID, tematy, czasy) |
| `sprawdz_kontrakt.py` | walidator: OK / UWAGA / BŁĄD dla każdej wiadomości |
| `udawaj_brame.py` | udaje bramę (decyzje, alarmy, stan) |
| `udawaj_wezly.py` | udaje wszystkie węzły (karty, drzwi, kamera, mesh, LoRa) |
| `udawaj_lora.py` | udaje moduł LoRa-E5 na wirtualnym porcie szeregowym |
| `lora_ramka.py` | budowa i sprawdzanie ramki LoRa 12 B |
| `mqtt_pomoc.py` | drobne funkcje MQTT dla Pythona |
