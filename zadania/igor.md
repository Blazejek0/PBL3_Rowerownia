# Igor - ESP32: węzeł drzwiowy A + root mesh, węzeł B (ESP-WIFI-MESH)

> Ścieżki w tym pliku pochodzą z paczki startowej. Gdzie co jest w repo: tabela „Struktura” w głównym README.md.

Najpierw przeczytaj `../wspolne/KONTRAKT.md` (rozdz. 1, 3, 4 i 6), potem `../wspolne/START.md`.

Zgodnie z raportem (Tabela 16, rozdz. 4.2 i 13.4):
- **ESP32 nr 1** jest jednocześnie węzłem drzwiowym A i rootem sieci **ESP-WIFI-MESH**. Tylko on łączy się z Wi-Fi bramy i z MQTT.
- **ESP32 nr 2** to węzeł rowerowni B. Ma tylko mesh, a jego wiadomości idą przez root.
- Oba programy są w **ESP-IDF** (C, FreeRTOS), bo ESP-WIFI-MESH to biblioteka ESP-IDF. Kontaktron obsługuje przerwanie, a pozostałe części działają jako osobne zadania FreeRTOS.

## Twoje moduły

| # | Co | Projekt | Termin |
|---|---|---|---|
| 0 | ESP-IDF 5.x (VS Code + rozszerzenie „ESP-IDF”), uruchomiony przykład `examples/mesh/internal_communication` na 2 płytkach | - | tydzień 0 |
| 1 | Węzeł drzwiowy A: RFID, kontaktron, diody zielona i czerwona. Root bez dzieci działa jak zwykły węzeł Wi-Fi | `wezel_A_root/` | tydzień 1 |
| 2 | Węzeł B + przekazywanie przez root | `wezel_B/` | tydzień 2 |

W `main/main.c` części **GOTOWE** są już napisane zgodnie z kontraktem: konfiguracja mesh ze stałym rootem, MQTT z Last Will, formaty JSON, przekazywanie z mesh na MQTT, przerwanie kontaktronu, obsługa RC522. Ty piszesz funkcje **TODO**. Każda ma w komentarzu listę kroków.

`main/config.h` to kopia `../wspolne/config.h`. Nie edytuj jej, tylko podmień, gdy zmieni się kontrakt.

## Budowanie
```bash
cd wezel_A_root            # albo wezel_B
idf.py set-target esp32s3
idf.py build flash monitor
```
Za pierwszym razem `idf.py build` pobierze bibliotekę czytnika `abobija/rc522` (wpisana w `main/idf_component.yml`).

> Kodu nie dało się skompilować przy pisaniu szkieletu. Wywołania API są sprawdzone w nagłówkach ESP-IDF 5.3 i w przykładach `mesh/*` oraz biblioteki rc522. Przy pierwszym `idf.py build` mogą jednak wyjść drobne błędy, wtedy popraw je w części GOTOWE i daj znać na grupie. Gdyby root nie łączył się z Wi-Fi bramy, porównaj `start_mesh()` z przykładem `mesh/manual_networking`.

## Jak testować
1. Wartości `<wstaw_wlasne>` w `config.h` (hasło Wi-Fi, hasło mesh) ustawiamy razem przy pierwszym teście na sieci `PBL3-IoT`.
2. `python3 ../wspolne/udawaj_brame.py --host 192.168.50.1` odpowiada na karty (znane karty: `04A1B2C3`, `DEADBEEF`, albo `--wszystkie`).
3. `python3 ../wspolne/sprawdz_kontrakt.py --host 192.168.50.1` musi pokazywać same **OK** dla tematów `A/...` i `B/...`.
4. Węzeł B: monitor portu pokazuje „w mesh, warstwa 2 (skoki do roota: 1)”, a na brokerze pojawia się `rowerownia/B/...`.

## Na co uważać
- **Kontaktron MC-38:** magnes przy czujniku daje styk zwarty, czyli LOW przy pull-upie = zamknięte. HIGH = otwarte.
- **Diody zamiast przekaźnika i zwory:** zielona na GPIO 5 (`zwora()`, świeci 5 s po `otworz`), czerwona na GPIO 6 (`odmowa()`, 3 s). Każda przez rezystor 220-330 Ω do GND. Drzwi udaje kontaktron albo przycisk.
- **Kontaktrony:** mamy jeden (jest u Błażeja w wiacie C), więc w A i B użyj przycisków albo przewodu zwieranego do GND. Zwarte = LOW = drzwi zamknięte, rozwarte = otwarte - działa tak samo jak MC-38.
- **Trzecie ESP32 (przekaźnik mesh):** to węzeł B bez czujników. Żeby było widać dwa skoki, węzeł B nie może słyszeć roota (różne pomieszczenia) albo w kodzie B trzeba wskazać przekaźnik jako stałego rodzica.
- **Mesh:** kanał 6, taki sam jak `PBL3-IoT`. Root jest stały, więc węzeł B nigdy nie połączy się z Wi-Fi bramy bezpośrednio. Dzięki temu na demo zawsze widać drogę przez root.
- W zadaniach FreeRTOS używaj `vTaskDelay`, nie aktywnego czekania. Nie wysyłaj MQTT z przerwania (po to jest kolejka).

## Do raportu (zbieraj na bieżąco)
- opóźnienie karta → decyzja (czas w logu przy wysłaniu odczytu i przy decyzji)
- RSSI węzła B do roota, czas dołączenia węzła do mesh po restarcie
- co się dzieje, gdy root traci Wi-Fi bramy (ile wiadomości z B przepada)
