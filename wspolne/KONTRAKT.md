# KONTRAKT - etap 2, wersja 1.4

> **Zmiany w 1.4 (14.12.2026):** pokaz bez kamery. Panel operatora publikuje `rowerownia/A/konfig/zdjecie` `{"czas":…,"nr":2}` (QoS 1, retained, serwer → most → brama → `A-wizja-01`). Węzeł wizyjny uruchomiony z `--zdjecia <folder>` analizuje wtedy zdjęcie nr 2 (kolejność nazw plików w folderze), zamiast przełączać zdjęcia po kolei. Most już przepuszcza `konfig/#` do bramy.
>
> **Zmiany w 1.3 (13.12.2026):** czujnik ruchu może być podłączony do węzła drzwiowego `A-drzwi-01` (w prototypie ultradźwiękowy HC-SR04: ktoś bliżej niż 1 m = ruch) - wtedy on publikuje `rowerownia/A/ruch` (pole `czas` w `ruch` jest opcjonalne, bo ESP nie zna godziny; serwer bierze czas odbioru). Nowe stałe w `config.h`: `T_A_RUCH`, `RUCH_MIN_ODSTEP_MS`. Buzzer w węźle A działa lokalnie i nie zmienia kontraktu.
>
> **Zmiany w 1.2 (8.12.2026):** nowy typ alarmu `drzwi_otwarte_dlugo` (F2 z etapu 1) i stała `DRZWI_OTWARTE_MAX_S` w `config.py`.
> Formaty istniejących wiadomości bez zmian - węzły z 1.1 działają dalej.

**Inteligentna rowerownia - PBL3.** Błażej Marczuk, Igor Reszka, Kacper Grębosz.

Ten plik ustala, **co i w jakim formacie** moduły wysyłają między sobą. Jak to zrobisz w środku swojego modułu, to Twoja sprawa. Granice modułu muszą jednak wyglądać dokładnie tak, jak tu opisano.

**Zasady**
1. Nikt nie zmienia kontraktu u siebie. Kto potrzebuje zmiany (nowe pole, nowy temat), pisze na grupie. Po zgodzie całej trójki Błażej podbija wersję i rozsyła nowy folder `wspolne/`.
2. Tematy, ID, adresy i czasy bierzemy z `config.py` / `config.h`. Nie wpisujemy ich ręcznie w kodzie.
3. Zanim cokolwiek połączycie, Twój moduł musi przejść `sprawdz_kontrakt.py` bez żadnego **BŁĘDU**.
4. Wszystkie wiadomości to JSON w UTF-8. Wyjątkiem jest zdjęcie, wysyłane jako surowy JPEG. W **wartościach** stałych nie ma polskich znaków (`otworz`, `zamkniete`). W polach opisowych (`osoba`, `opis`) polskie znaki są dozwolone.
5. Wartości `<wstaw_wlasne>` w `config.py` / `config.h` (hasło Wi-Fi, hasło mesh, adres serwera) ustawiamy wspólnie przy pierwszych testach na prawdziwej sieci. Do testów na lokalnym brokerze nie są potrzebne.
6. Czas zapisujemy jako **sekundy Unix jako int** (`int(time.time())`), nie milisekundy ani tekst. ESP32 bez zegara może pominąć pole `czas` tam, gdzie jest opcjonalne. Wtedy czas odbioru wpisuje brama.

---

## 1. Architektura prototypu (zgodna z raportem: Tabela 14, Tabela 16, rozdz. 13)

```
 [ESP32 nr 1 A-drzwi-01 = root mesh] --Wi-Fi--.                                 (laboratorium)
 [RPi 4 nr 2 A-wizja-01            ] --Wi-Fi--+--> [RPi 4 nr 1 brama 192.168.50.1] ==WireGuard UDP 51820==> [RPi nr 3 serwer]
        ^ ESP-WIFI-MESH                          Mosquitto + brama.py              10.8.0.2 -> 10.8.0.1    Mosquitto + www
 [ESP32 nr 2 B-wezel-01            ]             (wątek odbioru LoRa, USB)
                                                        ^ LoRa 868,5 MHz SF9
                                          [ESP32 + LoRa-E5 C-lora-01]
```

| Urządzenie | ID | Kto | Łączność |
|---|---|---|---|
| RPi 4 nr 1: brama, broker, odbiornik LoRa (wątek bramy) | `A-brama`, `A-lora-rx` | Błażej | Ethernet (lab), Wi-Fi `PBL3-IoT` (AP), VPN |
| ESP32 + LoRa-E5 mini: wiata C | `C-lora-01` (w ramce `0x0C01`) | Błażej | LoRa |
| ESP32 nr 1: węzeł drzwiowy A (RFID, kontaktron, zwora - w prototypie zielona dioda) **i root sieci mesh** | `A-drzwi-01` | Igor | Wi-Fi + ESP-WIFI-MESH |
| ESP32 nr 2: węzeł rowerowni B | `B-wezel-01` | Igor | tylko ESP-WIFI-MESH (przez root) |
| RPi 4 nr 2: kamera + PIR | `A-wizja-01` | Kacper | Wi-Fi (stały adres 192.168.50.20) |
| RPi nr 3: serwer i aplikacja | `serwer` | Kacper | Ethernet (lab), VPN |

Zgodnie z Tabelą 16 węzeł wizyjny w prototypie łączy się przez Wi-Fi i publikuje `rowerownia/A/miejsca` i `rowerownia/A/ruch` (Tabela 14). Wariant docelowy z rozdz. 4.2, gdzie kamera w rowerowni B przekazuje wynik przez UART do węzła mesh, opisuje rozdz. 7. Format wiadomości jest w nim ten sam.

## 2. Sieć

| Parametr | Wartość |
|---|---|
| Wi-Fi IoT | SSID `PBL3-IoT`, **stały kanał 6** (wymóg sieci mesh), sieć `192.168.50.0/24`, brama `192.168.50.1` |
| Broker bramy | `192.168.50.1:1883` (prototyp bez TLS, docelowo 8883 + TLS + hasła + ACL) |
| VPN | WireGuard, serwer `10.8.0.1`, brama `10.8.0.2`, UDP `51820`. Połączenie zestawia brama, keepalive 25 s |
| Broker serwera | `10.8.0.1:1883`, dostępny tylko z tunelu |
| Aplikacja www | `http://<serwer>:8080` |
| Most MQTT | Mosquitto bridge na bramie: tematy z rozdz. 4 „out”, `rowerownia/+/konfig/#` „in”, QoS 1, `cleansession false`. Most sam buforuje wiadomości, gdy nie ma łączności |

## 3. Tematy MQTT

Struktura: `rowerownia/<R>/<obszar>/<zdarzenie>`, gdzie `<R>` = `A`, `B` lub `C`.

| # | Temat | Nadawca → odbiorca | QoS | Retained | Kiedy |
|---|---|---|---|---|---|
| 1 | `rowerownia/A/rfid/odczyt` | A-drzwi-01 → brama | 1 | nie | przyłożenie karty (ta sama karta nie częściej niż co 2 s) |
| 2 | `rowerownia/A/rfid/decyzja` | brama → A-drzwi-01 | 1 | nie | po każdym odczycie, w ≤ 2 s |
| 3 | `rowerownia/<R>/drzwi/stan` | A-drzwi-01, B-wezel-01 (przez root A-drzwi-01), odbiornik LoRa (C) → brama | 1 | nie | każda zmiana stanu kontaktronu |
| 4 | `rowerownia/A/ruch` | A-wizja-01 albo A-drzwi-01 (HC-SR04) → brama | 1 | nie | czujnik wykrył ruch, nie częściej niż co 10 s |
| 5 | `rowerownia/<R>/miejsca` | A-wizja-01 (A), odbiornik LoRa (C) → brama, serwer | 0 | **tak** | przy zmianie i co 60 s |
| 6 | `rowerownia/<R>/alarm` | brama → serwer, A-wizja-01 | 1 | nie | wykrycie alarmu |
| 7 | `rowerownia/<R>/wezel/<ID>/status` | każdy węzeł → brama | 1 | **tak** | po połączeniu, co 60 s (LoRa co 5 min), Last Will `offline` |
| 8 | `rowerownia/A/konfig/karty` | serwer → brama | 1 | **tak** | zmiana listy kart |
| 9 | `rowerownia/A/kamera/zdjecie/<id alarmu>` | A-wizja-01 → serwer | 1 | nie | po alarmie w A, w ≤ 5 s |
| 10 | `rowerownia/<R>/stan` | brama → serwer | 1 | **tak** | przy zmianie i co 30 s |

Tematy 1-2 (karty) **nie wychodzą** poza bramę, czyli nie są mostkowane na serwer. Na serwer trafiają: 3, 4, 5, 6, 7, 9, 10.

## 4. Format wiadomości

Pola z „(opc.)” można pominąć. Innych pól nie dodajemy bez zmiany kontraktu, bo walidator zgłosi wtedy UWAGĘ.

**1. `rfid/odczyt`**
```json
{"wezel":"A-drzwi-01","karta":"04A1B2C3"}
```
`karta`: UID w WIELKICH literach hex, bez spacji. `czas` (opc.).

**2. `rfid/decyzja`**
```json
{"wezel":"A-drzwi-01","karta":"04A1B2C3","decyzja":"otworz","osoba":"Jan Kowalski","czas":1764340000}
```
`decyzja`: `otworz` | `odmowa`. Przy odmowie `osoba` = `""`. Węzeł po decyzji `otworz` sam otwiera zworę na 5 s (w prototypie: zielona dioda; przy `odmowa` czerwona) i **nie odsyła** niczego poza późniejszą zmianą drzwi/stan.

**3. `drzwi/stan`**
```json
{"wezel":"A-drzwi-01","stan":"otwarte"}
```
`stan`: `otwarte` | `zamkniete`. `czas` (opc.).

**4. `ruch`**
```json
{"wezel":"A-wizja-01","czas":1764340000,"ruch":true}
```
Z czujnika ruchu w węźle drzwiowym (od 1.3, HC-SR04): `{"wezel":"A-drzwi-01","ruch":true}` - bez `czas`.

**5. `miejsca`**
```json
{"wezel":"A-wizja-01","czas":1764340000,"liczba":6,"zajete":[1,0,0,1,1,0],"wolne":3}
```
`zajete[i]` = 1 oznacza, że miejsce `i+1` jest zajęte. Kolejność miejsc jest taka jak w pliku stref (`strefy.json`). `wolne = liczba - suma(zajete)`.

**6. `alarm`**
```json
{"id":"A-1764340000-01","rowerownia":"A","typ":"otwarcie_bez_karty","wezel":"A-drzwi-01","czas":1764340000,"opis":"Drzwi otwarte bez uprawnionej karty"}
```
`id` = `<R>-<czas>-<licznik 01-99>`, unikalne. Serwer łączy po nim alarm ze zdjęciem.

| `typ` | Kto wykrywa | Warunek |
|---|---|---|
| `otwarcie_bez_karty` | brama | drzwi A `otwarte`, a w ciągu ostatnich 15 s nie było decyzji `otworz` |
| `drzwi_otwarte_dlugo` | brama | drzwi dowolnej rowerowni `otwarte` dłużej niż `DRZWI_OTWARTE_MAX_S` (60 s), jeden alarm na jedno otwarcie |
| `wiata_otwarta` | odbiornik LoRa (brama) | ramka ALARM z flagą otwarcia |
| `sabotaz` | odbiornik LoRa (brama) | ramka ALARM z flagą sabotażu |
| `wezel_offline` | brama | status `offline` (Last Will) albo brak statusu przez 3 min (LoRa: 15 min) |
| `lora_zly_podpis` | odbiornik LoRa (brama) | zły podpis albo stary numer ramki |

**7. `wezel/<ID>/status`**
```json
{"stan":"online","rssi":-61,"czas_pracy_s":3600}
```
`stan`: `online` | `offline`. Pola opcjonalne: `rssi` (dBm), `snr` (dB, LoRa), `czas_pracy_s`, `skoki` (mesh: 0 = root), `bateria` (0-100 lub `null`). Last Will każdego węzła to `{"stan":"offline"}` z retained.
Status A-drzwi-01 (root) ma `skoki` = 0. Status B-wezel-01 przychodzi przez mesh z `skoki` = warstwa - 1. Węzeł B nie ma własnego połączenia MQTT, więc jeśli zamilknie na dłużej niż 3 min, root publikuje dla niego `offline`.

**8. `konfig/karty`**
```json
{"czas":1764340000,"karty":{"04A1B2C3":"Jan Kowalski","DEADBEEF":"Karta testowa"}}
```
Brama zapisuje listę do `karty.json` i używa jej od razu.

**9. `kamera/zdjecie/<id alarmu>`** to surowy JPEG (nie JSON), maks. 300 kB (640×480, jakość 80). `<id alarmu>` pochodzi z pola `id` alarmu.

**10. `stan`**
```json
{"rowerownia":"A","czas":1764340000,"wolne":3,"liczba":6,"drzwi":"zamkniete","wezly":{"A-drzwi-01":"online","A-wizja-01":"online"},"alarmy_24h":1}
```
`null` w `wolne`, `liczba` lub `drzwi` oznacza, że brama nie ma jeszcze danych. Ten temat to główne źródło danych dla aplikacji.

## 5. Ramka LoRa (wiata C), 12 B, big-endian

| Bajty | Pole | Opis |
|---|---|---|
| 0-1 | ID | `0x0C01` = C-lora-01 |
| 2 | TYP | `0x01` STATUS (co 5 min), `0x02` ALARM, `0x03` ZMIANA (miejsca/drzwi) |
| 3 | NR | numer kolejny 0-255, +1 przy każdej nowej ramce, zapamiętany w NVS (po restarcie nie wraca do 0) |
| 4-5 | MIEJSCA | bit 0 = miejsce 1 … bit 15 = miejsce 16, 1 = zajęte. Używamy 8 miejsc |
| 6 | FLAGI | bit0 otwarte, bit1 sabotaż, bit2 ruch |
| 7 | BATERIA | 0-100 %, `255` = brak pomiaru |
| 8-11 | PODPIS | pierwsze 4 B z HMAC-SHA256(klucz 16 B, bajty 0-7) |

- Radio: 868,5 MHz, SF9, BW 125 kHz, 14 dBm, CRC włączone (`LORA_RFCFG` w `config.h`). Moduły w trybie `AT+MODE=TEST`.
- ALARM nadawany jest 3 razy co 2 s z tym samym NR. Odbiornik liczy go raz.
- Odbiornik odrzuca ramki ze złym podpisem i ze starym NR (patrz `lora_ramka.nowszy_numer`).
- Wzorcowa implementacja jest w `lora_ramka.py`. Przykład: `0C010207000501FF81B1D02B` to ALARM nr 7, miejsca 1 i 3 zajęte, otwarte, bez baterii.
- Odbiornik zamienia ramkę na tematy MQTT:
  - STATUS → `C/wezel/C-lora-01/status` (z `rssi`, `snr`, `bateria`);
  - każda ramka → `C/miejsca`;
  - zmiana flagi otwarcia → `C/drzwi/stan`;
  - ALARM → `C/alarm`.

## 6. Komunikacja wewnątrz mesh (ESP-WIFI-MESH, dotyczy tylko Igora)

- Sieć: ESP-WIFI-MESH (ESP-IDF), stały root = A-drzwi-01 (`esp_mesh_set_parent` → Wi-Fi bramy), pozostałe węzły `esp_mesh_fix_root(true)`, kanał 6, `MESH_ID` z `config.h`.
- Węzeł wysyła do roota (`esp_mesh_send(NULL, ...)`) JSON: `{"t":"drzwi/stan","d":{"wezel":"B-wezel-01","stan":"otwarte"}}`.
- Root publikuje `d` w temacie `rowerownia/B/` + `t`. Przepuszcza tylko `drzwi/stan` i `wezel/B-wezel-01/status`.
- Status węzła B: `{"t":"wezel/B-wezel-01/status","d":{"stan":"online","rssi":-75,"skoki":1}}`.

## 7. Wariant docelowy (opcjonalny w prototypie): kamera w B → UART → węzeł mesh

Raport, rozdz. 4.2: Raspberry Pi nie obsługuje ESP-WIFI-MESH, więc kamera w rowerowni B wysyła po UART (115200 bd) jedną linię JSON zakończoną `\n`, identyczną jak wiadomość 5 (`miejsca`), z `"wezel":"B-wizja-01"`. Węzeł B przesyła ją przez mesh jako `{"t":"miejsca","d":{...}}`, a root publikuje `rowerownia/B/miejsca` (trzeba wtedy dopisać `miejsca` do `dozwolony_temat()`). Format się nie zmienia, zmienia się tylko droga.

## Historia wersji
- **1.0** (28.11.2026) - pierwsza wersja.
- **1.1** (28.11.2026) - zgodność z raportem: root mesh = węzeł drzwiowy A (Tabela 16), ESP-WIFI-MESH zamiast painlessMesh, odbiór LoRa jako wątek bramy i detekcja w osobnym procesie (rozdz. 13.4). Hasła i adres serwera jako `<wstaw_wlasne>`.
