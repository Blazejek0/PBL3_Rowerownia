# PBL3 · Inteligentna rowerownia · Etap 2

**Zakres Kacpra Grębosza** — węzeł wizyjny A-wizja-01, backend Flask/SQLite i panel operatorski. Interfejsy komunikacyjne są zgodne z kontraktem 1.2.

## Przepływ danych

~~~mermaid
flowchart LR
    K["Kamera IMX219"] --> W["Węzeł wizyjny na Raspberry Pi 4"]
    W -->|Klatki 640×480| D["Osobny proces YOLO11n"]
    D -->|Ramki rowerów| W
    P["PIR lub przycisk testowy"] --> W
    W -->|Miejsca, status, ruch, JPEG| M["Broker MQTT"]
    B["Brama"] -->|Alarm i stan zbiorczy| M
    M -->|Alarm A| W
    M -->|Dane z kontraktu 1.2| S["Flask + SQLite + pliki JPEG"]
    S -->|Lista RFID, QoS 1 i retained| M
    M -->|Aktualizacja RFID| B
    S <-->|REST i JPEG| U["Panel operatorski"]
~~~

W pierwszym przebiegu testowym jeden Mosquitto na Windowsie obsługiwał obie strony komunikacji. Raspberry Pi korzystało z odwrotnego tunelu SSH. W instalacji docelowej Pi wysyła na broker bramy, a serwer odbiera wiadomości przez istniejący most MQTT.

## Węzeł wizyjny

Picamera2 dostarcza klatki 640×480. Proces roboczy wczytuje YOLO11n raz i zwraca ramki klasy COCO 1 przy progu ufności 0,40, rozmiarze inferencji 320 i trzech wątkach Torch na CPU. Klatki i wyniki przechodzą przez kolejki o pojemności jeden. Węzeł kieruje do detekcji bieżącą klatkę bez budowania zaległości.

Punkt odniesienia to środek dolnej krawędzi ramki. Miejsce uznaje się za zajęte, gdy punkt leży w jego wielokącie. Przy nakładających się strefach obowiązuje kolejność numerów miejsc. Węzeł czeka na dwie takie same mapy przed pierwszą publikacją i każdą zmianą, następnie wysyła mapę przy zmianie, po ponownym połączeniu i co 60 s. Retained zachowuje ostatnią mapę i stan online/offline.

Osobny wątek obsługuje alarmy. Pobiera ostatnią dostępną klatkę w chwili odebrania alarmu, koduje JPEG 640×480 od jakości 80 i w razie potrzeby obniża jakość do limitu 300 000 B. Publikuje zdjęcie z QoS 1 i mierzy czas do potwierdzenia MQTT. Podgląd zapisuje osobny wątek. Na obrazie są wielokąty stref, stan z ustabilizowanej mapy i ramki odpowiadające wyświetlanej klatce. W trybie zdjęć katalog jest odczytywany cyklicznie, po dwóch przekazaniach danej klatki do detekcji.

PIR można podłączyć do BCM 17. Opcja `--ruch gpio` uruchamia przycisk GPIO, `--ruch enter` uruchamia przycisk w terminalu, a `--ruch brak` wyłącza wejście ruchu. Minimalny odstęp między publikacjami ruchu to 10 s.

## Backend i panel

Flask odbiera dane przez Paho. Backend waliduje je wspólnym walidatorem kontraktu. Stan zbiorczy pochodzi z MQTT `/stan`, a szczegóły węzłów z `/wezel/<ID>/status`. Aplikacja liczy unikatowe alarmy z ostatnich 24 h osobno dla każdej rowerowni, na podstawie zapisanych wiadomości alarmowych. SQLite przechowuje bieżący stan, alarmy, węzły, karty i historię drzwi, ruchu oraz zmian zajętości. Powtarzające się mapy zajętości nie dopisują nowych wierszy. Pełny alarm jest unikatowy po ID. Zdjęcie odebrane wcześniej tworzy wiersz z tym ID, a po nadejściu alarmu backend uzupełnia metadane. Powtórzenie nie nadpisuje już zapisanego alarmu ani kompletnego pliku JPEG.

Lista RFID jest dostępna przez istniejące `GET /api/karty` i `POST /api/karty`. Zapis wymienia listę w jednej transakcji SQLite. Backend publikuje zapisany stan z QoS 1 i retained oraz ponawia publikację po połączeniu z brokerem. Flask używa domyślnie katalogu skryptu. Zmienna `PBL3_DANE` pozwala uruchomić testy z osobną bazą i zdjęciami.

Panel odświeża REST co 2 s. Pokazuje karty A–C, tabelę alarmów, zdjęcia w oknie podglądu, kondycję węzłów z RSSI, SNR i skokami mesh oraz formularz RFID. Stan połączenia dotyczy HTTP między przeglądarką a Flaskiem. Dane z MQTT są wstawiane do DOM jako tekst. Panel pokazuje brak danych, gdy brama przesyła `null` lub jeszcze nie opublikowała stanu.

## Odtworzenie testu

### Windows

W katalogu repozytorium utwórz środowisko serwera.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install flask paho-mqtt
~~~

Uruchom Mosquitto z konfiguracją testową. [Pakiety Eclipse Mosquitto](https://mosquitto.org/download/). Poniższe dwa wiersze zapisz poza repozytorium jako `mosquitto-test.conf`.

~~~text
listener 18884 127.0.0.1
allow_anonymous true
~~~

W osobnych terminalach uruchom broker, tunel, walidator, symulatory i serwer. Adres `Pi4-KapiLab.local` obowiązuje w sieci stanowiska.

~~~powershell
mosquitto -c mosquitto-test.conf
ssh -N -o ExitOnForwardFailure=yes -R 127.0.0.1:18894:127.0.0.1:18884 pi@Pi4-KapiLab.local
.\.venv\Scripts\python.exe wspolne/sprawdz_kontrakt.py --host 127.0.0.1 --port 18884
.\.venv\Scripts\python.exe wspolne/udawaj_brame.py --host 127.0.0.1 --port 18884
.\.venv\Scripts\python.exe wspolne/udawaj_wezly.py --host 127.0.0.1 --port 18884 --bez-kamery
$env:PBL3_DANE = Join-Path (Get-Location) '.venv\pbl3-dane-test'
.\.venv\Scripts\python.exe serwer/aplikacja/serwer.py --host 127.0.0.1 --port 18884 --bind 127.0.0.1
~~~

Otwórz `http://127.0.0.1:8080/`. W symulatorze węzłów użyj opcji 3 do alarmu w A, 6 do drzwi B, 7 do zdarzenia z wiaty C, 8 do stanu offline i 9 do powrotu online. Brama symulowana publikuje stan zbiorczy co 30 s. Jej kod nie stosuje aktualizacji RFID, więc przy sprawdzaniu decyzji karty użyj właściwego kodu bramy z kopią pliku kart na osobnym stanowisku testowym.

### Raspberry Pi

Użyj istniejącego środowiska z Picamera2, OpenCV, GPIO Zero, Torch, Ultralytics i Paho oraz pliku `wezly/wizja/yolo11n.pt`.

~~~bash
cd ~/PBL3_Rowerownia
mkdir -p ~/pbl3-etap2-test
source ~/pbl3-test.VYoLZW/rowerownia-pbl3/.venv/bin/activate
python wezly/wizja/wizja.py --host 127.0.0.1 --port 18894 --ruch enter \
  --podglad ~/pbl3-etap2-test/podglad.jpg
~~~

Zatrzymaj poprzedni proces korzystający z kamery, jeśli działa. W sieci docelowej użyj adresu brokera bramy z kontraktu, wybierz wejście ruchu zgodnie z osprzętem i uruchom `wezly/wizja/rysuj_strefy.py` na klatce 640×480 ze stanowiska.

~~~bash
python wezly/wizja/rysuj_strefy.py klatka.jpg --wyjscie wezly/wizja/strefy.json
~~~

Klikaj wierzchołki stref, zatwierdzaj każdą klawiszem n, zapisz klawiszem s i skalibruj co najmniej cztery miejsca.

## Pomiary

Pomiar 12.12.2026 na Raspberry Pi 4 (2 GB RAM, Raspberry Pi Camera Module 2 z IMX219). Główny przebieg trwał 80,7 s. Broker Eclipse Mosquitto 2.1.4 i Flask działały na Windowsie. Kamera pozostawała aktywna podczas testu alarmów i ponownego łączenia.

| Wielkość | Zmierzona wartość | Metoda |
|---|---:|---|
| Pierwsza inferencja YOLO | 4,364 s | Czas wywołania modelu w osobnym procesie |
| 13 kolejnych inferencji | min. 0,230 s · śr. 0,255 s · maks. 0,308 s | Ten sam pomiar od drugiego wywołania modelu |
| RAM systemu przed uruchomieniem węzła | 479,1 MiB | MemTotal minus MemAvailable |
| RAM systemu, sekundy 20–70 | min. 792,2 MiB · śr. 801,4 MiB · maks. 837,9 MiB | 48 próbek co około 1 s |
| RSS drzewa procesów wizji, sekundy 20–70 | min. 517,0 MiB · śr. 522,1 MiB · maks. 523,6 MiB | Suma RSS procesu wizji i dzieci, obejmuje współdzielone strony |
| CPU drzewa procesów wizji, sekundy 20–70 | min. 1,89% · śr. 17,82% · maks. 83,84% | Przyrost czasu CPU, 100% odpowiada jednemu rdzeniowi |
| Temperatura Pi, cały przebieg | min. 52,6°C · śr. 54,1°C · maks. 56,0°C | Czujnik systemowy SoC |
| Swap, cały przebieg | maks. 0 MiB | SwapTotal minus SwapFree |
| Alarm z bramy → JPEG widoczny przez MQTT | 0,098 s | Różnica chwil odbioru obu tematów przez tego samego klienta na Windowsie |
| Alarm z bramy → widoczna i wczytana miniatura w panelu | 2,050 s | Obserwacja przez Chrome z odświeżaniem panelu co 2 s |
| Rozmiary zdjęć alarmowych | 13 565 B, 14 152 B i 15 111 B | Trzy JPEG z Pi, 640×480 |
| Okres publikacji mapy | 60,052 s | Różnica chwil odbioru dwóch map |
| Walidator kontraktu 1.2 | 63 OK, 0 uwag, 0 błędów | Osobny subskrybent podczas pełnego przebiegu, obejmuje ponownie otrzymane wiadomości |
| Skuteczność wykrywania zajętości na stanowisku | Do zmierzenia | W kontrolowanym teście logiki stref wykrycie wejścia i wyjścia zasymulowano ramkami o znanych współrzędnych |

Czasy z tej tabeli dotyczą pierwszego stanowiska testowego z Windows z 12.12.2026. Plik `zasoby.csv` zawiera przebieg próbkowania. `wizja-integracja.log` zawiera czasy detekcji i potwierdzeń MQTT dla zdjęć. W raporcie policzono CPU i RAM w przedziale 20–70 s, obejmującym pracę po rozgrzaniu modelu i przed zamknięciem procesu.

## Wdrożenie i integracja na dwóch Raspberry Pi

13.12.2026 uruchomiono backend i panel na Raspberry Pi 4 pełniącym rolę serwera centralnego. Urządzenie pracuje pod Debianem 13 ARM64 z Pythonem 3.13.5. Mosquitto 2.0.21 pochodzi z pakietu Debiana, Flask 3.1.3 i Paho MQTT 2.2.0 są w środowisku użytkownika. Na serwerze włączono autostart usług `pbl3-mosquitto.service` i `pbl3-serwer.service` przez systemd użytkownika. Dane SQLite i zdjęcia są w `~/.local/share/pbl3-serwer/dane`, a dane brokera w `~/.local/share/pbl3-mosquitto/dane`.

Broker nasłuchuje na `127.0.0.1:1883`, a panel na `127.0.0.1:8080`. Aby otworzyć panel z komputera operatora, utrzymaj połączenie SSH i otwórz `http://127.0.0.1:28080/`. W poleceniu podstaw adres urządzenia pełniącego rolę serwera.

~~~powershell
ssh -N -L 127.0.0.1:28080:127.0.0.1:8080 pi@ADRES_SERWERA
~~~

Sprawdź stan usług na serwerze.

~~~bash
systemctl --user is-active pbl3-mosquitto.service pbl3-serwer.service
systemctl --user is-enabled pbl3-mosquitto.service pbl3-serwer.service
~~~

Sprawdzono stronę oraz wszystkie odczyty API w aktywnym wdrożeniu. Test alarmowy uruchomiono z osobną instancją brokera i bazy, żeby zachować osobne dane testowe. Fizyczna kamera IMX219 na Pi wizyjnym odpowiedziała na alarm symulatora bramy. Serwer zapisał zdjęcie i metadane alarmu, a Chrome wczytał i otworzył zdjęcie 640×480. Między urządzeniami wykorzystano przekierowania SSH. Docelowy most komunikacyjny grupy przez WireGuard pozostaje do podłączenia na tym stanowisku.

| Sprawdzenie na dwóch Pi | Wynik |
|---|---:|
| Alarm odebrany przez subskrybenta MQTT → JPEG odebrany przez tego subskrybenta | 0,083 s |
| Rozmiar zdjęcia z IMX219 | 35 628 B |
| Walidator kontraktu 1.2 | 12 OK, 0 uwag, 0 błędów |

### Przygotowanie mostu MQTT przez WireGuard

Na Pi pełniącym rolę serwera przygotowano klucze WireGuard, szablon `wg0.conf.template` oraz wariant konfiguracji `broker-wg0.conf`. Pliki robocze zapisano w `~/.local/share/pbl3-wireguard`. Klucz publiczny do konfiguracji bramy jest w `serwer.pub`. Klucz prywatny jest zapisany lokalnie na serwerze z uprawnieniami `0600`.

Wariant Mosquitto dodaje nasłuch na `10.8.0.1:1883` obok nasłuchu lokalnego. Sprawdzono składnię i połączenia z dwoma adresami nasłuchu na osobnej instancji, używając dwóch adresów loopback. Na aktywnym stanowisku broker nadal nasłuchuje na `127.0.0.1:1883`.

Do zestawienia tunelu potrzebne są dostęp do bramy `PI4-36`, jej klucz publiczny oraz uzgodnienie zmiany adresu serwera z opiekunem bramy. Uruchomienie `wg0` na serwerze wymaga `sudo`. Po zestawieniu połączenia trzeba sprawdzić, czy alarm, zdjęcie i status docierają z bramy do serwera, a konfiguracja RFID wraca z serwera do bramy. [Konfiguracja zespołowa WireGuard i mostu](../../brama/konfiguracja/VPN.md).

## Stan testów

- [x] SSH i użycie istniejącego środowiska oraz modelu na Pi.
- [x] Rzeczywisty obraz IMX219, YOLO, dwie zgodne detekcje przed publikacją mapy i podgląd JPEG.
- [x] Wczytanie zdjęcia z katalogu, przypisanie znanych ramek do stref, stabilizacja zajęcia i zwolnienia, zapis czterech stref z testu obsługi kliknięć oraz otwarcie edytora stref Windows.
- [x] Przycisk Enter, limit odstępu dla ruchu, publikacja MQTT i cykliczna mapa z prawdziwej kamery.
- [x] Alarm z symulatora bramy, obraz wysłany przez Pi i odczyt każdego endpointu REST.
- [x] JPEG przed alarmem i po alarmie, duplikaty oraz walidacja błędnych danych.
- [x] Otwieranie zdjęcia w polskim panelu, liczniki osobno dla A–C, bezpieczne renderowanie treści, powrót widoku z utraty HTTP i układ na szerokości 390 px.
- [x] Dodanie, edycja i usunięcie karty w panelu. Właściwy kod bramy potwierdził decyzję `otworz` po dodaniu i `odmowa` po usunięciu karty. Użył odizolowanego pliku kart.
- [x] Węzeł online/offline, Last Will po odłączeniu tunelu i wznowienie transmisji po przywróceniu tunelu i restarcie Mosquitto.
- [x] Autotest i walidacja wiadomości MQTT wersji 1.2.
- [x] Wdrożenie serwera na drugiej Pi, autostart usług oraz test zdjęcia od kamery do panelu na dwóch urządzeniach.
- [x] Zatrzymanie procesu wizji sygnałem SIGTERM przy niedostępnym brokerze i ponowne otwarcie kamery.
- [x] Przygotowanie konfiguracji WireGuard po stronie serwera i test dwóch adresów nasłuchu Mosquitto.
- [ ] Zestawienie docelowego tunelu z bramą `PI4-36` i sprawdzenie transmisji MQTT w obu kierunkach.
- [ ] Kalibracja i pomiar skuteczności detekcji zajęcia i zwolnienia rzeczywistego miejsca parkingowego.
- [ ] Sprawdzenie z fizycznym PIR oraz pomiar opóźnień i skuteczności na infrastrukturze grupy.

## Ograniczenia

- Podczas pomiarów IMX219 widziała pusty kadr stanowiska. Strefy w repozytorium są przykładowe. Procent skuteczności detekcji będzie można policzyć po kalibracji stref i zebraniu opisanych klatek z rzeczywistymi rowerami. Test logiki przypisania i stabilizacji sprawdza zaparkowanie i usunięcie na znanych ramkach wejściowych.
- Użyto klawisza Enter przy niedostępnym fizycznym PIR. Czasy MQTT i HTTP dotyczą lokalnego stanowiska z tunelem SSH i symulatorami. Pomiar po połączeniu rzeczywistych węzłów, bramy i serwera wymaga sprzętu grupy.
- Status HTTP w panelu mówi o dostępności serwera Flask. Stan urządzeń pochodzi z danych MQTT.
