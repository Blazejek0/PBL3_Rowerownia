# Podział pracy - etap 2

Każdy ma swój moduł i swój sprzęt. Granice między modułami opisuje `KONTRAKT.md`. Testujemy najpierw osobno, z symulatorami z `wspolne/`, a potem łączymy.

## Kto co robi

| | **Błażej** | **Igor** | **Kacper** |
|---|---|---|---|
| Sprzęt | RPi 4 nr 1, 2× LoRa-E5 mini, ESP32 (wiata C), kontaktron | ESP32-S3 ×3 (root + A, przekaźnik mesh, B), RC522 + karty, przyciski zamiast kontaktronów, dioda zielona + czerwona zamiast przekaźnika i zwory | RPi 4 nr 2 + Camera Module 2 + PIR (lub przycisk), RPi nr 3 + kabel Ethernet |
| Moduł 1 | węzeł LoRa wiaty C + odbiornik LoRa (wątek bramy) | ESP32 nr 1: węzeł drzwiowy A (RFID, kontaktron, diody), ESP-IDF | węzeł wizyjny (YOLO, strefy, PIR, zdjęcie przy alarmie) |
| Moduł 2 | brama v2 (decyzje, alarmy, stan rowerowni, most na serwer) | ESP-WIFI-MESH: ESP32 nr 1 jako root + ESP32 nr 2 (węzeł B) | serwer: broker, baza, strona z miejscami, alarmami, zdjęciami, węzłami |
| Moduł 3 | sieć: Wi-Fi IoT, adresacja, VPN WireGuard, zapora, VLAN/podsieć | - | - |
| Pliki | `blazej/` | `igor/` | `kacper/` |

## Harmonogram

| Tydzień | Błażej | Igor | Kacper |
|---|---|---|---|
| **0** (2-3 dni) | broker na RPi 1 + Wi-Fi `PBL3-IoT` (od teraz wszyscy testują na nim) | ESP-IDF 5.x (VS Code + rozszerzenie ESP-IDF), przykład `mesh/internal_communication` działa | YOLO na RPi 2 (już jest), `strefy.json` dla stanowiska |
| **1** | węzeł LoRa C + odbiornik | `wezel_A_root`: RFID, kontaktron, diody (root bez dzieci działa jak zwykły węzeł Wi-Fi) | węzeł wizyjny w formacie kontraktu |
| **2** | brama v2 | `wezel_B` + przekazywanie przez root | serwer + strona |
| **3** | VPN, most MQTT, zapora | pomoc w integracji, pomiary mesh | zdjęcie przy alarmie na stronie |
| **3** (koniec) | **integracja we trzech, scenariusz demo** | | |
| **4** | raport: LoRa, brama, sieć | raport: ESP32, mesh | raport: wizja, serwer |

## Kiedy zadanie jest „zrobione”

**Błażej**
- [ ] `udawaj_lora.py` + `odbiornik_lora.py`: ramki STATUS/ALARM/ZMIANA zamieniają się na tematy C, zły podpis i stara ramka dają alarm `lora_zly_podpis`, walidator bez BŁĘDÓW
- [ ] prawdziwy węzeł C → odbiornik: przycisk na wiacie daje alarm na brokerze w ≤ 3 s
- [ ] brama v2 z `udawaj_wezly.py`: wszystkie scenariusze 1-9 dają poprawne decyzje, alarmy i `stan`
- [ ] tunel WireGuard działa po restarcie obu RPi, most przenosi tematy na serwer, po zerwaniu tunelu wiadomości docierają po jego powrocie

**Igor**
- [ ] `wezel_A_root` z `udawaj_brame.py`: karta → decyzja → zielona dioda na 5 s (odmowa → czerwona), kontaktron → `drzwi/stan`, odłączenie zasilania → `offline` (Last Will)
- [ ] mesh: B-wezel-01 bez Wi-Fi bramy, wiadomości docierają przez root, `skoki` = 1, wyłączenie węzła B → root publikuje `offline` w ≤ 3 min
- [ ] walidator bez BŁĘDÓW dla wszystkich jego tematów

**Kacper**
- [ ] kamera: `miejsca` zgodne z rzeczywistością dla ≥ 4 stref, przy zmianie i co 60 s, PIR → `ruch`
- [ ] alarm z `udawaj_wezly.py` (opcja 3) → JPEG na `kamera/zdjecie/<id>` w ≤ 5 s
- [ ] serwer z `udawaj_wezly.py --auto` + `udawaj_brame.py`: strona pokazuje wolne miejsca A i C, stan drzwi, węzły online/offline, listę alarmów ze zdjęciami. Zmiana kart na stronie wysyła `konfig/karty`

## Scenariusz demo (integracja)
1. Karta w A → zielona dioda → drzwi otwarte i zamknięte → brak alarmu.
2. Drzwi A otwarte bez karty → alarm na stronie, po chwili ze zdjęciem z kamery.
3. Rower wstawiony w strefę → liczba wolnych miejsc na stronie maleje.
4. Kontaktron w B → zdarzenie dociera przez mesh i root A-drzwi-01 (pokazać `skoki` = 1).
5. Przycisk w wiacie C → alarm LoRa na stronie (RSSI/SNR w statusie).
6. Odłączenie ESP32 A → `wezel_offline` na stronie.
7. Wszystko powyżej szło przez tunel WireGuard (pokazać `wg show` i Wireshark: tylko UDP 51820).
