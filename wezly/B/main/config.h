// =====================================================================
//  PBL3 - Inteligentna rowerownia, etap 2
//  WSPÓLNA KONFIGURACJA (ESP32). Odpowiednik dla Pythona: config.py
//
//  - Arduino IDE / ESP-IDF widzą tylko pliki z folderu projektu, dlatego kopia tego pliku
//    leży w każdym projekcie (obok .ino albo w main/). Kopii NIE edytuj - podmień ją na nową wersję
//    z wspolne/, gdy zmieni się kontrakt.
//  - Tematów MQTT nie wpisuje się "z ręki" - tylko stałe poniżej.
// =====================================================================
#pragma once
#include <stdint.h>

#define KONTRAKT_WERSJA "1.4"

// ---------------- Sieć IoT ----------------
#define WIFI_SSID   "PBL3-IoT"
#define WIFI_HASLO  "<wstaw_wlasne>"       // hasło PBL3-IoT - ustawiamy przy wspólnych testach
#define WIFI_KANAL  6                    // stały kanał AP - mesh musi być na tym samym
#define BRAMA_IP    "192.168.50.1"
#define MQTT_PORT   1883

// ---------------- Identyfikatory ----------------
#define ID_DRZWI_A  "A-drzwi-01"
#define ID_WEZEL_B  "B-wezel-01"
#define ID_LORA_C   "C-lora-01"

// ---------------- Tematy MQTT ----------------
#define T_A_ODCZYT        "rowerownia/A/rfid/odczyt"
#define T_A_DECYZJA       "rowerownia/A/rfid/decyzja"
#define T_A_DRZWI         "rowerownia/A/drzwi/stan"
#define T_A_RUCH          "rowerownia/A/ruch"
#define T_A_STATUS_DRZWI  "rowerownia/A/wezel/A-drzwi-01/status"
#define T_B_DRZWI         "rowerownia/B/drzwi/stan"
#define T_B_STATUS_WEZEL  "rowerownia/B/wezel/B-wezel-01/status"
#define T_B_PREFIKS       "rowerownia/B/"     // root dokleja do niego pole "t" z sieci mesh

// ---------------- ESP-WIFI-MESH (root = A-drzwi-01, węzeł = B-wezel-01) - tylko Igor ----------------
#define MESH_ID          {0x50, 0x42, 0x4C, 0x33, 0x00, 0x01}   // 6 B identyfikatora sieci mesh
#define MESH_HASLO       "<wstaw_wlasne>"   // hasło AP sieci mesh (min. 8 znaków)
#define MESH_MAX_WARSTW  4

// ---------------- LoRa (wiata C) - tylko Błażej ----------------
#define LORA_ID_C        0x0C01
// 16 B klucza podpisu ramek - ten sam co LORA_KLUCZ w config.py ("PBL3-rowerownia!"), przed oddaniem zmienić
static const uint8_t LORA_KLUCZ[16] = {'P','B','L','3','-','r','o','w','e','r','o','w','n','i','a','!'};
#define LORA_RFCFG       "AT+TEST=RFCFG,868.5,SF9,125,12,15,14,ON,OFF,OFF"
#define LICZBA_MIEJSC_C  8
#define LICZBA_MIEJSC_B  6      // rowerownia B: miejsca z przycisku (symulacja jak w C), od kontraktu 1.4
#define MIEJSCA_CO_MS    60000  // mapa miejsc: przy zmianie i co 60 s (MIEJSCA_CO_S w config.py)

// ---------------- Czasy (milisekundy) ----------------
#define OKNO_KARTY_MS        15000
#define STATUS_CO_MS         60000
#define LORA_STATUS_CO_MS    300000
#define DECYZJA_TIMEOUT_MS   2000
#define KARTA_POWTORKA_MS    2000   // ta sama karta nie częściej niż co 2 s
#define DREBANIE_MS          50     // eliminacja drgań styków kontaktronu
#define DRZWI_OTWARTE_MAX_MS 60000  // drzwi otwarte dłużej = alarm w bramie (DRZWI_OTWARTE_MAX_S w config.py), buzzer w A
#define RUCH_MIN_ODSTEP_MS   10000  // ruch z czujnika nie częściej niż co 10 s (jak RUCH_MIN_ODSTEP_S w config.py)
