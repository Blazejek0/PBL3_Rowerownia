// =====================================================================
//  WĘZEŁ LoRa WIATY C - Błażej
//  Sprzęt: ESP32-S3 + LoRa-E5 mini przez UART (komendy AT, tryb TEST). Sprawdzone na płytce 8.12.2026.
//
//  WYJŚCIE: ramka 12 B dokładnie wg KONTRAKT.md rozdz. 5 (wzór: wspolne/lora_ramka.py)
//    - STATUS co 5 min
//    - ZMIANA od razu po zmianie stanu drzwi lub miejsc
//    - ALARM od razu: otwarcie wiaty / sabotaż, 3 razy co 2 s z TYM SAMYM numerem
//
//  Połączenia:
//    LoRa-E5 TX -> PIN_LORA_RX,  LoRa-E5 RX -> PIN_LORA_TX,  GND - GND,  3V3 - 3V3
//    Na LoRa-E5 mini piny podpisane "TX" i "RX" (bez cyfry) - na TX1/RX1 komendy AT NIE działają.
//    kontaktron / przycisk "drzwi"  : PIN_DRZWI - GND (INPUT_PULLUP, patrz KONTAKTRON_ODWROCONY)
//    przycisk "sabotaż"             : PIN_SABOTAZ - GND
//    przycisk "rower" (symulacja miejsc): PIN_MIEJSCE - GND, każde wciśnięcie przełącza kolejne miejsce
//
//  Test: drugi LoRa-E5 na USB bramy + odbiornik_lora.py + sprawdz_kontrakt.py.
//  Zgodność ramki: wypisana w Serial ramka hex musi przejść lora_ramka.rozbierz().
//  Części GOTOWE nie trzeba zmieniać. TODO - do napisania.
// =====================================================================
#include <Preferences.h>
#include "config.h"

// ---------------- PINY - dopasuj do płytki ----------------
const int PIN_LORA_RX = 18;   // RX ESP32 (do TX modułu)
const int PIN_LORA_TX = 17;   // TX ESP32 (do RX modułu)
const int PIN_DRZWI   = 4;
const int PIN_SABOTAZ = 5;
const int PIN_MIEJSCE = 6;

// Nasz kontaktron jest odwrotny: przy magnesie obwód jest ROZWARTY (sprawdzone na RPi 01.12).
// Dla zwykłego MC-38 (magnes = zwarty) ustaw false.
const bool KONTAKTRON_ODWROCONY = true;

// Wejście z filtrem drgań styków: stan pinu uznajemy za zmieniony dopiero wtedy,
// gdy nowy odczyt utrzymuje się przez `filtrMs`.
// (Definicja musi być na górze: Arduino dopisuje deklaracje funkcji przed pierwszą funkcją w pliku.)
struct Wejscie {
  int pin;
  unsigned long filtrMs;
  bool stan;                 // ustalony stan pinu (true = HIGH)
  bool odczyt;               // ostatni surowy odczyt
  unsigned long kiedy;       // kiedy surowy odczyt się zmienił
};

const uint8_t TYP_STATUS = 0x01, TYP_ALARM = 0x02, TYP_ZMIANA = 0x03;
const uint8_t FLAGA_OTWARTE = 0x01, FLAGA_SABOTAZ = 0x02, FLAGA_RUCH = 0x04;

HardwareSerial lora(1);
Preferences nvs;
uint8_t numer = 0;          // NR ramki, pamiętany w NVS

// ------------------------------------------------------------- GOTOWE
// Wysyła komendę AT i czeka na odpowiedź zawierającą `oczekiwane`.
bool at(const String& komenda, const char* oczekiwane, unsigned long czasMs = 2000) {
  lora.print(komenda + "\r\n");
  unsigned long start = millis();
  String linia;
  while (millis() - start < czasMs) {
    while (lora.available()) {
      char c = lora.read();
      if (c == '\n') {
        linia.trim();
        if (linia.length()) Serial.println("  LoRa-E5: " + linia);
        if (linia.indexOf(oczekiwane) >= 0) return true;
        linia = "";
      } else linia += c;
    }
  }
  Serial.println("  BRAK odpowiedzi na: " + komenda);
  return false;
}

// SHA-256 (standard FIPS 180-4), napisany tu wprost, bo biblioteka mbedtls w pakiecie ESP32
// zmienia się między wersjami. Liczy skrót `dlugosc` bajtów z `dane` do `wynik` (32 B).
const uint32_t K256[64] = {
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

uint32_t obrot(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }

void sha256(const uint8_t* dane, int dlugosc, uint8_t* wynik) {
  uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                   0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  // wiadomość + bit 1 + zera + długość w bitach (64 bity) -> wielokrotność 64 B (nasze dane < 120 B)
  uint8_t blok[128] = {0};
  memcpy(blok, dane, dlugosc);
  blok[dlugosc] = 0x80;
  int bloki = (dlugosc + 9 <= 64) ? 1 : 2;
  uint32_t bity = dlugosc * 8;
  for (int i = 0; i < 4; i++) blok[bloki * 64 - 1 - i] = bity >> (8 * i);

  for (int b = 0; b < bloki; b++) {
    uint32_t w[64];
    for (int i = 0; i < 16; i++) {
      const uint8_t* p = blok + b * 64 + 4 * i;
      w[i] = (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
    }
    for (int i = 16; i < 64; i++) {
      uint32_t s0 = obrot(w[i - 15], 7) ^ obrot(w[i - 15], 18) ^ (w[i - 15] >> 3);
      uint32_t s1 = obrot(w[i - 2], 17) ^ obrot(w[i - 2], 19) ^ (w[i - 2] >> 10);
      w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], bb = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; i++) {
      uint32_t t1 = hh + (obrot(e, 6) ^ obrot(e, 11) ^ obrot(e, 25)) + ((e & f) ^ (~e & g)) + K256[i] + w[i];
      uint32_t t2 = (obrot(a, 2) ^ obrot(a, 13) ^ obrot(a, 22)) + ((a & bb) ^ (a & c) ^ (bb & c));
      hh = g; g = f; f = e; e = d + t1; d = c; c = bb; bb = a; a = t1 + t2;
    }
    h[0] += a; h[1] += bb; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
  }
  for (int i = 0; i < 8; i++) {
    wynik[4 * i] = h[i] >> 24; wynik[4 * i + 1] = h[i] >> 16;
    wynik[4 * i + 2] = h[i] >> 8; wynik[4 * i + 3] = h[i];
  }
}

// Podpis = pierwsze 4 B HMAC-SHA256(LORA_KLUCZ, bajty 0-7) - musi zgadzać się z lora_ramka.py.
//   HMAC = SHA256( (klucz ^ 0x5c) + SHA256( (klucz ^ 0x36) + dane ) ),  klucz dopełniony zerami do 64 B
void podpisz(uint8_t* ramka) {
  uint8_t bufor[64 + 32];
  uint8_t wewnetrzny[32], hmac[32];

  for (int i = 0; i < 64; i++) bufor[i] = (i < 16 ? LORA_KLUCZ[i] : 0) ^ 0x36;
  memcpy(bufor + 64, ramka, 8);
  sha256(bufor, 64 + 8, wewnetrzny);

  for (int i = 0; i < 64; i++) bufor[i] = (i < 16 ? LORA_KLUCZ[i] : 0) ^ 0x5c;
  memcpy(bufor + 64, wewnetrzny, 32);
  sha256(bufor, 64 + 32, hmac);

  memcpy(ramka + 8, hmac, 4);
}

// Buduje ramkę 12 B (big-endian) - KONTRAKT.md rozdz. 5
void zbudujRamke(uint8_t* r, uint8_t typ, uint8_t nr, uint16_t miejsca, uint8_t flagi, uint8_t bateria) {
  r[0] = LORA_ID_C >> 8;  r[1] = LORA_ID_C & 0xFF;
  r[2] = typ;             r[3] = nr;
  r[4] = miejsca >> 8;    r[5] = miejsca & 0xFF;
  r[6] = flagi;           r[7] = bateria;
  podpisz(r);
}

// Nadaje gotową ramkę przez AT+TEST=TXLRPKT,"HEX"
bool nadaj(const uint8_t* r) {
  char hex[25];
  for (int i = 0; i < 12; i++) sprintf(hex + 2 * i, "%02X", r[i]);
  Serial.printf("Nadaję ramkę %s\n", hex);
  return at(String("AT+TEST=TXLRPKT,\"") + hex + "\"", "TX DONE", 3000);
}

// Kolejny numer ramki, zapisany w NVS (po restarcie nie wraca do 0 - inaczej odbiornik odrzuci ramki)
uint8_t nastepnyNumer() {
  numer++;
  nvs.putUChar("nr", numer);
  return numer;
}

void ustawModul() {
  // pierwsza odpowiedź modułu bywa przekłamana, więc AT próbujemy do 3 razy
  for (int i = 0; i < 3; i++) {
    if (at("AT", "+AT: OK")) break;
  }
  at("AT+MODE=TEST", "+MODE: TEST");
  at(LORA_RFCFG, "+TEST: RFCFG");
}

// ------------------------------------------------------------- logika węzła
uint16_t miejsca = 0;        // bit i = miejsce i+1 zajęte
bool otwarte = false;
bool sabotaz = false;
unsigned long ostatniaRamka = 0;

// Przycisk miejsca: zmiany zbieramy i wysyłamy jedną ramką po 2,5 s spokoju (limit 1% czasu nadawania)
bool miejscaDoWyslania = false;
unsigned long ostatnieWcisniecie = 0;
int ktoreMiejsce = 0;        // które miejsce przełączy następne wciśnięcie

uint8_t flagi() {
  return (otwarte ? FLAGA_OTWARTE : 0) | (sabotaz ? FLAGA_SABOTAZ : 0);
}

Wejscie kontaktron      = {PIN_DRZWI,   300,         false, false, 0};   // kontaktron: dłuższy filtr
Wejscie przyciskSabotaz = {PIN_SABOTAZ, DREBANIE_MS, true,  true,  0};
Wejscie przyciskMiejsce = {PIN_MIEJSCE, DREBANIE_MS, true,  true,  0};

// Zwraca true, gdy ustalony stan pinu właśnie się zmienił.
bool zmiana(Wejscie& w) {
  bool teraz = digitalRead(w.pin) == HIGH;
  if (teraz != w.odczyt) {
    w.odczyt = teraz;
    w.kiedy = millis();
  }
  if (teraz != w.stan && millis() - w.kiedy >= w.filtrMs) {
    w.stan = teraz;
    return true;
  }
  return false;
}

// Wysyła ramkę z aktualnym stanem. ALARM idzie 3 razy co 2 s z tym samym numerem.
void wyslij(uint8_t typ) {
  uint8_t ramka[12];
  zbudujRamke(ramka, typ, nastepnyNumer(), miejsca, flagi(), 255);   // 255 = brak pomiaru baterii
  nadaj(ramka);
  if (typ == TYP_ALARM) {
    delay(2000);
    nadaj(ramka);
    delay(2000);
    nadaj(ramka);
  }
  ostatniaRamka = millis();
  miejscaDoWyslania = false;   // ta ramka zawiera już aktualne miejsca
}

void setup() {
  Serial.begin(115200);
  lora.begin(9600, SERIAL_8N1, PIN_LORA_RX, PIN_LORA_TX);
  pinMode(PIN_DRZWI, INPUT_PULLUP);
  pinMode(PIN_SABOTAZ, INPUT_PULLUP);
  pinMode(PIN_MIEJSCE, INPUT_PULLUP);
  nvs.begin("lora", false);
  numer = nvs.getUChar("nr", 0);
  Serial.printf("Węzeł LoRa C, kontrakt v%s, ostatni NR %u\n", KONTRAKT_WERSJA, numer);
  delay(500);
  ustawModul();

  // stan drzwi na starcie: HIGH = obwód rozwarty (dla odwróconego kontaktronu odwrotnie)
  kontaktron.stan = kontaktron.odczyt = digitalRead(PIN_DRZWI) == HIGH;
  otwarte = (kontaktron.stan != KONTAKTRON_ODWROCONY);
  Serial.printf("Drzwi na starcie: %s\n", otwarte ? "otwarte" : "zamkniete");
  wyslij(TYP_STATUS);
}

void loop() {
  // 1. drzwi: otwarcie -> ALARM, zamknięcie -> ZMIANA
  if (zmiana(kontaktron)) {
    otwarte = (kontaktron.stan != KONTAKTRON_ODWROCONY);
    Serial.printf("Drzwi: %s\n", otwarte ? "OTWARTE" : "zamkniete");
    if (otwarte) wyslij(TYP_ALARM);
    else wyslij(TYP_ZMIANA);
  }

  // 2. sabotaż: wciśnięcie (LOW) -> ALARM, puszczenie tylko kasuje flagę
  if (zmiana(przyciskSabotaz)) {
    sabotaz = !przyciskSabotaz.stan;
    Serial.printf("Sabotaż: %s\n", sabotaz ? "TAK" : "nie");
    if (sabotaz) wyslij(TYP_ALARM);
  }

  // 3. przycisk miejsca: każde wciśnięcie przełącza kolejne miejsce 1..8
  if (zmiana(przyciskMiejsce) && !przyciskMiejsce.stan) {
    miejsca ^= (1 << ktoreMiejsce);
    Serial.printf("Miejsce %d przełączone\n", ktoreMiejsce + 1);
    ktoreMiejsce = (ktoreMiejsce + 1) % LICZBA_MIEJSC_C;
    miejscaDoWyslania = true;
    ostatnieWcisniecie = millis();
  }
  if (miejscaDoWyslania && millis() - ostatnieWcisniecie > 2500) {
    wyslij(TYP_ZMIANA);
  }

  // 4. STATUS co 5 min (licząc od ostatniej ramki, bo każda ramka niesie pełny stan)
  if (millis() - ostatniaRamka > LORA_STATUS_CO_MS) {
    wyslij(TYP_STATUS);
  }
  delay(5);
}
