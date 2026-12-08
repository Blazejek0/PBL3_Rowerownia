# Kacper - kamera i serwer

> Ścieżki w tym pliku pochodzą z paczki startowej. Gdzie co jest w repo: tabela „Struktura” w głównym README.md.

Najpierw przeczytaj `../wspolne/KONTRAKT.md` (rozdz. 3-4), potem `../wspolne/START.md`.

## Twoje moduły

| # | Co | Pliki | Termin |
|---|---|---|---|
| 1 | Węzeł wizyjny: YOLO, strefy, PIR, zdjęcie przy alarmie | `wizja/wizja.py`, `wizja/strefy.json`, `wizja/rysuj_strefy.py` | tydzień 1 |
| 2 | Serwer: broker, baza, API, strona | `serwer/serwer.py`, `serwer/templates/index.html`, `serwer/mosquitto_serwer.conf` | tydzień 2-3 |

## Twój YOLO, który już działa
Nie musisz go przerabiać. W `wizja.py` wczytanie modelu wklej do **`zaladuj_model()`**, a samą detekcję do **`wykryj_rowery(model, klatka)`**. Funkcja ma zwracać listę ramek `[(x1, y1, x2, y2), ...]` w pikselach, tylko dla klasy rower. Obie działają w osobnym procesie detekcji (raport, rozdz. 13.4), więc YOLO nie blokuje MQTT ani zdjęcia po alarmie. Resztę, czyli przypisanie do miejsc, wysyłanie, zdjęcie i status, robi szkielet albo pozostałe TODO.

Jeśli Twój kod jest zbudowany inaczej (np. sam ma pętlę kamery), też jest OK. Warunek jest jeden: na zewnątrz ma wychodzić **dokładnie** to, co robią funkcje `publikuj_miejsca()`, `publikuj_ruch()` i `wyslij_zdjecie()`. Najprościej po prostu je wywoływać.

## Kolejność
1. Zdjęcie stanowiska 640×480 → `python3 wizja/rysuj_strefy.py zdjecie.jpg` → `strefy.json` (≥ 4 miejsca).
2. TODO w `wizja.py`. Test na laptopie: `--zdjecia folder` z kilkoma zdjęciami stanowiska (z rowerami i bez).
3. Obok: `udawaj_brame.py`, `udawaj_wezly.py --bez-kamery` (opcja 3 = alarm, wtedy wizja ma wysłać zdjęcie) i `sprawdz_kontrakt.py`. Same **OK**.
4. Na RPi 2: Wi-Fi `PBL3-IoT`, stały adres `192.168.50.20`, `python3 wizja.py --host 192.168.50.1`.
5. Serwer: najpierw lokalnie na laptopie (`udawaj_wezly.py --auto` + `udawaj_brame.py` + `serwer.py`), potem na RPi 3. Tunel VPN i most stawia Błażej. Twój serwer nie musi o nich nic wiedzieć, bo dane po prostu pojawiają się na jego brokerze.

## Biblioteki
- RPi 2: `picamera2` (jest w Raspberry Pi OS), `opencv-python`, Twoja biblioteka YOLO (np. `ultralytics`), `gpiozero`, `paho-mqtt`
- serwer: `flask`, `paho-mqtt`

## Na co uważać
- `miejsca` publikuj przy zmianie i co 60 s, nie po każdej klatce (to robi już `publikuj_miejsca`).
- Czas w wiadomościach to **sekundy** Unix (`int(time.time())`), nie milisekundy.
- Zdjęcie maks. 300 kB. Przy 640×480 i jakości 80 wychodzi ok. 40-80 kB.
- Strona bierze dane **tylko z API**. Do bazy nie zaglądaj z JavaScriptu i nie łącz się z MQTT z przeglądarki (to wersja docelowa z WebSocket).

## Do raportu (zbieraj na bieżąco)
- skuteczność detekcji: na N zdjęciach ile miejsc dobrze / źle (tabela)
- czas detekcji jednej klatki na RPi 4
- czas alarm → zdjęcie na stronie
- zrzut ekranu strony z alarmem i zdjęciem
