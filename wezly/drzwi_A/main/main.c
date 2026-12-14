// =====================================================================
//  ESP32 nr 1: WĘZEŁ DRZWIOWY ROWERNI A + ROOT SIECI ESP-WIFI-MESH - Igor
//  (zgodnie z raportem: Tabela 16 i rozdz. 4.2 - ESP-WIFI-MESH, rozdz. 13.4 - zadania FreeRTOS)
//  ESP-IDF 5.x, ESP32-S3. Sprzęt: RC522 (SPI), kontaktron MC-38 (lub przycisk), dioda zielona i czerwona,
//  buzzer aktywny (sygnał decyzji, lokalnie) i ultradźwiękowy czujnik odległości HC-SR04 jako czujnik ruchu
//  (zamiast PIR, od kontraktu 1.3: ktoś pojawia się przed czujnikiem -> rowerownia/A/ruch).
//  W prototypie zamiast przekaźnika i zwory: ESP32 -> dioda (zielona = otwórz, czerwona = odmowa) -> drzwi (kontaktron).
//
//  WYJŚCIE MQTT (KONTRAKT.md rozdz. 4) - funkcje wyslij_* są GOTOWE:
//    rowerownia/A/rfid/odczyt               {"wezel":"A-drzwi-01","karta":"04A1B2C3"}                QoS1
//    rowerownia/A/drzwi/stan                {"wezel":"A-drzwi-01","stan":"otwarte"}                   QoS1
//    rowerownia/A/ruch                      {"wezel":"A-drzwi-01","ruch":true}  HC-SR04, max co 10 s QoS1
//    rowerownia/A/wezel/A-drzwi-01/status   {"stan":"online","rssi":-61,"skoki":0,"czas_pracy_s":..}  QoS1 retained
//                                           Last Will {"stan":"offline"}
//    rowerownia/B/...                       wiadomości z węzła B przekazane z mesh (KONTRAKT.md rozdz. 6)
//    rowerownia/B/wezel/B-wezel-01/status   {"stan":"offline"} gdy węzeł B milczy > 3 min
//  WEJŚCIE MQTT:
//    rowerownia/A/rfid/decyzja              -> na_decyzje()  (węzeł sam niczego nie odsyła)
//
//  Zadania FreeRTOS (raport 13.4): RFID (zdarzenia biblioteki rc522), sieć/MQTT (esp-mqtt),
//  odbiór z mesh (zadanie_mesh_rx), kontaktron (przerwanie -> kolejka -> zadanie_drzwi),
//  wiadomości kontrolne (zadanie_status).
//
//  GOTOWE: mesh, MQTT, formaty wiadomości, przekazywanie z mesh, przerwanie kontaktronu.
//  TODO:   oznaczone niżej - logika drzwi, RFID, diody, status, pilnowanie węzła B.
//  Test:   udawaj_brame.py + sprawdz_kontrakt.py na brokerze bramy (192.168.50.1).
// =====================================================================
#include <stdio.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_mesh.h"
#include "esp_mac.h"
#include "esp_timer.h"
#include "rom/ets_sys.h"
#include "nvs_flash.h"
#include "mqtt_client.h"
#include "cJSON.h"
#include "driver/gpio.h"
#include "rc522.h"
#include "driver/rc522_spi.h"
#include "rc522_picc.h"
#include "config.h"

#pragma GCC diagnostic ignored "-Wunused-function"   // funkcje GOTOWE używane dopiero w TODO

static const char *TAG = ID_DRZWI_A;

// ---------------- PINY (ESP32-S3) - dopasuj do płytki ----------------
#define PIN_RC522_MISO   13
#define PIN_RC522_MOSI   11
#define PIN_RC522_SCLK   12
#define PIN_RC522_SDA    10
#define PIN_RC522_RST    9
#define PIN_DRZWI        4     // kontaktron MC-38 - GND, pull-up: magnes przy czujniku = LOW = zamknięte
#define PIN_LED_ZIELONA  5     // zielona = zwora puszcza (w prototypie zamiast przekaźnika i zwory)
#define PIN_LED_CZERWONA 6     // czerwona = odmowa
#define CZAS_ZWORY_MS    5000
#define PIN_BUZZER       7     // buzzer AKTYWNY (moduł 3-pin): S -> GPIO 7, VCC -> 3V3, GND -> GND
#define BUZZER_DRZWI_ALARM 0  // 1 = pisk co 5 s, gdy drzwi otwarte > 60 s. WYŁĄCZONE na czas testów (bez kontaktronu
                               //     drzwi są stale "otwarte" i buzzer piszczałby bez przerwy). Na pokaz ustaw 1.
#define BUZZER_WL        0     // moduł "low level trigger": piszczy przy 0 (dla zwykłego buzzera 2-pin ustaw 1)
// HC-SR04: VCC -> 5Vin, GND -> GND, Trig -> GPIO 14, Echo -> DZIELNIK -> GPIO 15
// (Echo daje 5 V: Echo -- 1 kΩ -- GPIO 15 -- 2 kΩ -- GND, inaczej uszkodzi pin ESP32)
#define PIN_US_TRIG      14
#define PIN_US_ECHO      15
#define US_POMIAR_CO_MS  100   // 10 pomiarów na sekundę
#define US_PROG_CM       100   // ktoś bliżej niż 1 m = obecność przed czujnikiem
#define US_POTWIERDZ     3     // tyle kolejnych pomiarów z rzędu, żeby pojedynczy błędny odczyt nie dał ruchu

static esp_netif_t *netif_sta;
static esp_mqtt_client_handle_t mqtt;
static volatile bool mqtt_ok = false;
static QueueHandle_t kolejka_drzwi;
static volatile int64_t ostatnio_wezel_b_ms = 0;
static volatile bool wezel_b_online = false;

static int64_t teraz_ms(void) { return esp_timer_get_time() / 1000; }

// Ostatnie B/drzwi/stan, które przyszło z mesh, gdy MQTT jeszcze nie działało - publikujemy je po połączeniu,
// bo węzeł B wysyła drzwi/stan tylko przy zmianie i drugi raz go nie przyśle.
static char zaleg_b_drzwi[160];
static portMUX_TYPE blokada_zaleg = portMUX_INITIALIZER_UNLOCKED;

// =====================================================================  GOTOWE - format kontraktu
static void publikuj(const char *temat, const char *json, int qos, int retain)
{
    if (!mqtt_ok) { ESP_LOGW(TAG, "brak MQTT, pomijam %s", temat); return; }
    esp_mqtt_client_publish(mqtt, temat, json, 0, qos, retain);
    ESP_LOGI(TAG, "-> %s %s", temat, json);
}

static void wyslij_odczyt(const char *uid)
{
    char b[96];
    snprintf(b, sizeof(b), "{\"wezel\":\"%s\",\"karta\":\"%s\"}", ID_DRZWI_A, uid);
    publikuj(T_A_ODCZYT, b, 1, 0);
}

static void wyslij_drzwi(int otwarte)
{
    char b[96];
    snprintf(b, sizeof(b), "{\"wezel\":\"%s\",\"stan\":\"%s\"}", ID_DRZWI_A, otwarte ? "otwarte" : "zamkniete");
    publikuj(T_A_DRZWI, b, 1, 0);
}

static void wyslij_ruch(void)
{
    // bez pola "czas": ESP nie zna godziny, serwer bierze czas odbioru (kontrakt 1.3)
    publikuj(T_A_RUCH, "{\"wezel\":\"" ID_DRZWI_A "\",\"ruch\":true}", 1, 0);
}

static void wyslij_status(void)
{
    wifi_ap_record_t ap;
    int rssi = (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) ? ap.rssi : 0;
    char b[128];
    snprintf(b, sizeof(b), "{\"stan\":\"online\",\"rssi\":%d,\"skoki\":0,\"czas_pracy_s\":%lld}",
             rssi, (long long)(teraz_ms() / 1000));
    publikuj(T_A_STATUS_DRZWI, b, 1, 1);
}

static void wyslij_wezel_b_offline(void)
{
    publikuj(T_B_STATUS_WEZEL, "{\"stan\":\"offline\"}", 1, 1);
}

// Tematy, które węzły mesh mogą publikować - inne odrzucamy (ochrona kontraktu)
static bool dozwolony_temat(const char *t)
{
    return strcmp(t, "drzwi/stan") == 0 || strcmp(t, "wezel/" ID_WEZEL_B "/status") == 0;
}

// Wiadomość z mesh {"t":"drzwi/stan","d":{...}} -> publikacja rowerownia/B/<t> z treścią d
static void przekaz_z_mesh(const char *msg)
{
    cJSON *doc = cJSON_Parse(msg);
    cJSON *t = doc ? cJSON_GetObjectItem(doc, "t") : NULL;
    cJSON *d = doc ? cJSON_GetObjectItem(doc, "d") : NULL;
    if (!cJSON_IsString(t) || !cJSON_IsObject(d) || !dozwolony_temat(t->valuestring)) {
        ESP_LOGW(TAG, "mesh: wiadomość spoza kontraktu: %s", msg);
    } else if (!mqtt_ok && strcmp(t->valuestring, "drzwi/stan") == 0) {
        char *dj = cJSON_PrintUnformatted(d);
        taskENTER_CRITICAL(&blokada_zaleg);
        strlcpy(zaleg_b_drzwi, dj, sizeof(zaleg_b_drzwi));
        taskEXIT_CRITICAL(&blokada_zaleg);
        ESP_LOGW(TAG, "brak MQTT, B/drzwi/stan czeka na połączenie: %s", dj);
        cJSON_free(dj);
    } else {
        char temat[96];
        snprintf(temat, sizeof(temat), "%s%s", T_B_PREFIKS, t->valuestring);
        char *dj = cJSON_PrintUnformatted(d);
        publikuj(temat, dj, 1, strncmp(t->valuestring, "wezel/", 6) == 0);
        cJSON_free(dj);
    }
    cJSON_Delete(doc);
}

// =====================================================================  TODO - logika węzła (uzupełnione)
#define CZAS_ODMOWY_MS   3000
#define BRAK_B_MS        180000     // węzeł B milczy > 3 min -> offline

static SemaphoreHandle_t blokada_karty;                 // chroni dane ostatniej karty (zdarzenia z RFID i MQTT)
static char ostatnia_karta[2 * RC522_PICC_UID_SIZE_MAX + 1] = "";
static int64_t czas_ostatniej_karty_ms = -KARTA_POWTORKA_MS;
static esp_timer_handle_t timer_zwora, timer_odmowa, timer_decyzja;

// ---------------- buzzer: piszcz(n) = n krótkich pisków, piszcz_dlugo(ms) = jeden długi pisk.
// Osobne zadanie, żeby nie blokować MQTT. W kolejce: n > 0 = krótkie piski, n < 0 = długi pisk |n| ms.
static QueueHandle_t kolejka_buzzer;

static void piszcz(int ile)
{
    if (kolejka_buzzer) xQueueSend(kolejka_buzzer, &ile, 0);   // pełna kolejka = pomijamy, nic się nie blokuje
}

static void piszcz_dlugo(int ms)
{
    int v = -ms;
    if (kolejka_buzzer) xQueueSend(kolejka_buzzer, &v, 0);
}

static void zadanie_buzzer(void *arg)
{
    int ile;
    while (1) {
        if (!xQueueReceive(kolejka_buzzer, &ile, portMAX_DELAY)) continue;
        if (ile < 0) {                                   // długi pisk
            gpio_set_level(PIN_BUZZER, BUZZER_WL);
            vTaskDelay(pdMS_TO_TICKS(-ile));
            gpio_set_level(PIN_BUZZER, !BUZZER_WL);
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }
        for (int i = 0; i < ile; i++) {
            gpio_set_level(PIN_BUZZER, BUZZER_WL);
            vTaskDelay(pdMS_TO_TICKS(120));
            gpio_set_level(PIN_BUZZER, !BUZZER_WL);
            vTaskDelay(pdMS_TO_TICKS(100));
        }
    }
}

static void zwora(bool otworz)
{
    gpio_set_level(PIN_LED_ZIELONA, otworz ? 1 : 0);    // zielona dioda udaje zworę, która puszcza
}

static void odmowa(bool wlacz)
{
    gpio_set_level(PIN_LED_CZERWONA, wlacz ? 1 : 0);
}

static void led(uint8_t r, uint8_t g, uint8_t b)
{
    // Opcjonalne: wbudowana RGB (WS2812) wymagałaby komponentu espressif/led_strip.
    // Na razie tylko log: żółty = czekam na decyzję, fioletowy = brak decyzji w DECYZJA_TIMEOUT_MS.
    ESP_LOGD(TAG, "led rgb(%d,%d,%d)", r, g, b);
}

static void timer_zwora_cb(void *arg)   { zwora(false); }
static void timer_odmowa_cb(void *arg)  { odmowa(false); }
static void timer_decyzja_cb(void *arg)
{
    led(128, 0, 128);                                    // fioletowy: brak decyzji
    ESP_LOGW(TAG, "brak decyzji bramy w %d ms", DECYZJA_TIMEOUT_MS);
    // Sygnał awarii przy drzwiach: czerwona dioda + JEDEN DŁUGI pisk (zła karta = 3 krótkie).
    // Drzwi zostają zamknięte - bez decyzji bramy nikogo nie wpuszczamy.
    odmowa(true);
    esp_timer_stop(timer_odmowa);
    esp_timer_start_once(timer_odmowa, CZAS_ODMOWY_MS * 1000LL);
    piszcz_dlugo(1000);
}

static void start_timery(void)
{
    esp_timer_create_args_t a1 = {.callback = timer_zwora_cb, .name = "zwora"};
    esp_timer_create_args_t a2 = {.callback = timer_odmowa_cb, .name = "odmowa"};
    esp_timer_create_args_t a3 = {.callback = timer_decyzja_cb, .name = "decyzja"};
    ESP_ERROR_CHECK(esp_timer_create(&a1, &timer_zwora));
    ESP_ERROR_CHECK(esp_timer_create(&a2, &timer_odmowa));
    ESP_ERROR_CHECK(esp_timer_create(&a3, &timer_decyzja));
}

static void na_decyzje(const char *json)
{
    ESP_LOGI(TAG, "decyzja: %s", json);
    cJSON *doc = cJSON_Parse(json);
    cJSON *karta = doc ? cJSON_GetObjectItem(doc, "karta") : NULL;
    cJSON *dec = doc ? cJSON_GetObjectItem(doc, "decyzja") : NULL;
    if (!cJSON_IsString(karta) || !cJSON_IsString(dec)) {
        ESP_LOGW(TAG, "decyzja: zły format");
        cJSON_Delete(doc);
        return;
    }
    xSemaphoreTake(blokada_karty, portMAX_DELAY);
    bool moja = strcmp(karta->valuestring, ostatnia_karta) == 0;   // tylko decyzja dla ostatniej karty
    int64_t opoznienie = teraz_ms() - czas_ostatniej_karty_ms;
    xSemaphoreGive(blokada_karty);
    if (!moja) {
        ESP_LOGW(TAG, "decyzja dla innej karty (%s) - ignoruję", karta->valuestring);
        cJSON_Delete(doc);
        return;
    }
    esp_timer_stop(timer_decyzja);                                 // decyzja przyszła, nie ma co czekać
    ESP_LOGI(TAG, "opóźnienie karta -> decyzja: %lld ms", (long long)opoznienie);
    if (strcmp(dec->valuestring, "otworz") == 0) {
        zwora(true);
        piszcz(1);                                                 // 1 pisk = wejdź
        esp_timer_stop(timer_zwora);
        esp_timer_start_once(timer_zwora, CZAS_ZWORY_MS * 1000LL);
    } else if (strcmp(dec->valuestring, "odmowa") == 0) {
        odmowa(true);
        piszcz(3);                                                 // 3 piski = odmowa
        esp_timer_stop(timer_odmowa);
        esp_timer_start_once(timer_odmowa, CZAS_ODMOWY_MS * 1000LL);
    }
    led(0, 0, 0);
    cJSON_Delete(doc);
}

static void na_karte(const char *uid)
{
    int64_t teraz = teraz_ms();
    xSemaphoreTake(blokada_karty, portMAX_DELAY);
    bool powtorka = strcmp(uid, ostatnia_karta) == 0 && (teraz - czas_ostatniej_karty_ms) < KARTA_POWTORKA_MS;
    if (!powtorka) {
        strncpy(ostatnia_karta, uid, sizeof(ostatnia_karta) - 1);
        ostatnia_karta[sizeof(ostatnia_karta) - 1] = 0;
        czas_ostatniej_karty_ms = teraz;
    }
    xSemaphoreGive(blokada_karty);
    if (powtorka) return;                                          // ta sama karta nie częściej niż co 2 s
    ESP_LOGI(TAG, "karta %s", uid);
    led(255, 200, 0);                                              // żółty: czekam na decyzję
    esp_timer_stop(timer_decyzja);
    esp_timer_start_once(timer_decyzja, DECYZJA_TIMEOUT_MS * 1000LL);
    wyslij_odczyt(uid);
}

static void zadanie_drzwi(void *arg)
{
    // Przerwanie wkłada do kolejki numer pinu przy każdej zmianie (GOTOWE niżej).
    // Stan 1 = otwarte, 0 = zamknięte. Pierwszy stan (i każdy niewysłany) idzie, gdy MQTT jest połączone.
    int odczytany = gpio_get_level(PIN_DRZWI);
    int wyslany = -1;
    uint32_t pin;
    int64_t otwarte_od_ms = odczytany ? teraz_ms() : 0;     // do buzzera: drzwi otwarte za długo
    int64_t ostatni_pisk_ms = 0;
    while (1) {
        if (xQueueReceive(kolejka_drzwi, &pin, pdMS_TO_TICKS(200))) {
            vTaskDelay(pdMS_TO_TICKS(DREBANIE_MS));                // czekamy, aż styk się uspokoi
            xQueueReset(kolejka_drzwi);                            // kasujemy zdarzenia z drgań
            int nowy = gpio_get_level(PIN_DRZWI);
            if (nowy && !odczytany) otwarte_od_ms = teraz_ms();
            odczytany = nowy;
        }
        // drzwi otwarte dłużej niż DRZWI_OTWARTE_MAX_MS: pisk co 5 s, aż ktoś je zamknie
        // (alarm drzwi_otwarte_dlugo i tak wysyła brama - to tylko sygnał na miejscu)
        int64_t t = teraz_ms();
        if (BUZZER_DRZWI_ALARM && odczytany && t - otwarte_od_ms > DRZWI_OTWARTE_MAX_MS && t - ostatni_pisk_ms > 5000) {
            piszcz(1);
            ostatni_pisk_ms = t;
        }
        if (mqtt_ok && odczytany != wyslany) {
            wyslij_drzwi(odczytany);
            wyslany = odczytany;
        }
    }
}

static void zadanie_status(void *arg)
{
    int64_t ostatni_status_ms = teraz_ms();
    while (1) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        int64_t teraz = teraz_ms();
        if (mqtt_ok && teraz - ostatni_status_ms >= STATUS_CO_MS) {
            wyslij_status();
            ostatni_status_ms = teraz;
        }
        if (mqtt_ok && wezel_b_online && teraz - ostatnio_wezel_b_ms > BRAK_B_MS) {
            wyslij_wezel_b_offline();
            wezel_b_online = false;
        }
    }
}

// =====================================================================  GOTOWE - kontaktron (przerwanie)
static void IRAM_ATTR przerwanie_drzwi(void *arg)
{
    uint32_t pin = (uint32_t)arg;
    xQueueSendFromISR(kolejka_drzwi, &pin, NULL);
}

static void start_kontaktron(void)
{
    kolejka_drzwi = xQueueCreate(10, sizeof(uint32_t));
    gpio_config_t io = {.pin_bit_mask = 1ULL << PIN_DRZWI, .mode = GPIO_MODE_INPUT,
                        .pull_up_en = GPIO_PULLUP_ENABLE, .intr_type = GPIO_INTR_ANYEDGE};
    gpio_config(&io);
    gpio_install_isr_service(0);
    gpio_isr_handler_add(PIN_DRZWI, przerwanie_drzwi, (void *)PIN_DRZWI);
    gpio_config_t wy = {.pin_bit_mask = (1ULL << PIN_LED_ZIELONA) | (1ULL << PIN_LED_CZERWONA),
                        .mode = GPIO_MODE_OUTPUT};
    gpio_config(&wy);
    zwora(false);
    odmowa(false);
    xTaskCreate(zadanie_drzwi, "drzwi", 3072, NULL, 5, NULL);
}

// =====================================================================  HC-SR04 (czujnik ruchu) i buzzer (kontrakt 1.3)
// Pomiar: impuls 10 µs na Trig, czujnik odpowiada stanem wysokim na Echo przez czas lotu dźwięku.
// Przerwanie zapisuje czas trwania Echo, odległość [cm] = czas [µs] / 58.
static TaskHandle_t zadanie_us_uchwyt;
static volatile int64_t echo_start_us, echo_czas_us;

static void IRAM_ATTR przerwanie_echo(void *arg)
{
    int64_t t = esp_timer_get_time();
    if (gpio_get_level(PIN_US_ECHO)) {
        echo_start_us = t;
    } else if (echo_start_us) {
        echo_czas_us = t - echo_start_us;
        echo_start_us = 0;
        BaseType_t obudz = pdFALSE;
        vTaskNotifyGiveFromISR(zadanie_us_uchwyt, &obudz);
        portYIELD_FROM_ISR(obudz);
    }
}

static int zmierz_cm(void)   // -1 = brak odpowiedzi (nic w zasięgu ~4 m albo czujnik niepodłączony)
{
    ulTaskNotifyTake(pdTRUE, 0);                 // kasujemy stare powiadomienie
    echo_start_us = 0;
    gpio_set_level(PIN_US_TRIG, 1);
    ets_delay_us(10);
    gpio_set_level(PIN_US_TRIG, 0);
    if (!ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(40))) return -1;
    return (int)(echo_czas_us / 58);
}

static void zadanie_ultradzwieki(void *arg)
{
    int blisko_z_rzedu = 0, daleko_z_rzedu = US_POTWIERDZ;
    bool obecny = false;
    int64_t ostatni_ruch_ms = -RUCH_MIN_ODSTEP_MS, ostatni_log_ms = 0;
    while (1) {
        vTaskDelay(pdMS_TO_TICKS(US_POMIAR_CO_MS));
        int cm = zmierz_cm();
        bool blisko = cm > 2 && cm < US_PROG_CM;     // < 2 cm to zakłócenie, nie człowiek
        blisko_z_rzedu = blisko ? blisko_z_rzedu + 1 : 0;
        daleko_z_rzedu = blisko ? 0 : daleko_z_rzedu + 1;
        int64_t t = teraz_ms();
        if (t - ostatni_log_ms >= 5000) {            // co 5 s odległość w logu - do ustawiania czujnika
            ESP_LOGI(TAG, "HC-SR04: %d cm", cm);
            ostatni_log_ms = t;
        }
        // ruch = ktoś POJAWIŁ się przed czujnikiem (wcześniej pusto, teraz blisko przez US_POTWIERDZ pomiarów)
        if (!obecny && blisko_z_rzedu >= US_POTWIERDZ) {
            obecny = true;
            ESP_LOGI(TAG, "HC-SR04: ruch (%d cm)", cm);
            if (mqtt_ok && t - ostatni_ruch_ms >= RUCH_MIN_ODSTEP_MS) {
                wyslij_ruch();
                ostatni_ruch_ms = t;
            }
        } else if (obecny && daleko_z_rzedu >= US_POTWIERDZ) {
            obecny = false;                          // odszedł - następne pojawienie się to nowy ruch
        }
    }
}

static void start_buzzer_ruch(void)
{
    gpio_config_t wy = {.pin_bit_mask = (1ULL << PIN_BUZZER) | (1ULL << PIN_US_TRIG), .mode = GPIO_MODE_OUTPUT};
    gpio_config(&wy);
    gpio_set_level(PIN_BUZZER, !BUZZER_WL);         // cisza
    gpio_set_level(PIN_US_TRIG, 0);
    gpio_config_t we = {.pin_bit_mask = 1ULL << PIN_US_ECHO, .mode = GPIO_MODE_INPUT,
                        .pull_down_en = GPIO_PULLDOWN_ENABLE, .intr_type = GPIO_INTR_ANYEDGE};
    gpio_config(&we);
    kolejka_buzzer = xQueueCreate(4, sizeof(int));
    xTaskCreate(zadanie_buzzer, "buzzer", 2048, NULL, 4, NULL);
    xTaskCreate(zadanie_ultradzwieki, "hcsr04", 3072, NULL, 4, &zadanie_us_uchwyt);
    gpio_install_isr_service(0);                     // drugi raz (kontaktron) zwróci tylko INVALID_STATE
    gpio_isr_handler_add(PIN_US_ECHO, przerwanie_echo, NULL);
}

// =====================================================================  GOTOWE - RFID (biblioteka abobija/rc522)
static rc522_spi_config_t rc522_cfg = {
    .host_id = SPI3_HOST,
    .bus_config = &(spi_bus_config_t){.miso_io_num = PIN_RC522_MISO, .mosi_io_num = PIN_RC522_MOSI,
                                      .sclk_io_num = PIN_RC522_SCLK},
    .dev_config = {.spics_io_num = PIN_RC522_SDA},
    .rst_io_num = PIN_RC522_RST,
};
static rc522_driver_handle_t rc522_sterownik;
static rc522_handle_t rc522_czytnik;

static void na_zdarzenie_rc522(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    rc522_picc_state_changed_event_t *e = (rc522_picc_state_changed_event_t *)data;
    if (e->picc->state != RC522_PICC_STATE_ACTIVE) return;
    char uid[2 * RC522_PICC_UID_SIZE_MAX + 1] = "";
    for (int i = 0; i < e->picc->uid.length; i++) sprintf(uid + 2 * i, "%02X", e->picc->uid.value[i]);   // WIELKIE hex
    na_karte(uid);
}

static void start_rfid(void)
{
    rc522_spi_create(&rc522_cfg, &rc522_sterownik);
    rc522_driver_install(rc522_sterownik);
    rc522_config_t cfg = {.driver = rc522_sterownik};
    rc522_create(&cfg, &rc522_czytnik);
    rc522_register_events(rc522_czytnik, RC522_EVENT_PICC_STATE_CHANGED, na_zdarzenie_rc522, NULL);
    rc522_start(rc522_czytnik);
}

// =====================================================================  alarm z bramy -> buzzer przy drzwiach
// Brama liczy alarmy (otwarcie_bez_karty, drzwi_otwarte_dlugo) i publikuje rowerownia/A/alarm.
// Węzeł A tylko go słucha i daje sygnał na miejscu: 10 krótkich pisków + czerwona dioda.
#define T_A_ALARM "rowerownia/A/alarm"

static void na_alarm(const char *json)
{
    cJSON *doc = cJSON_Parse(json);
    cJSON *typ = doc ? cJSON_GetObjectItem(doc, "typ") : NULL;
    if (cJSON_IsString(typ) && (strcmp(typ->valuestring, "otwarcie_bez_karty") == 0 ||
                                strcmp(typ->valuestring, "drzwi_otwarte_dlugo") == 0)) {
        ESP_LOGW(TAG, "ALARM z bramy: %s - buzzer", typ->valuestring);
        odmowa(true);
        esp_timer_stop(timer_odmowa);
        esp_timer_start_once(timer_odmowa, CZAS_ODMOWY_MS * 1000LL);
        piszcz(10);
    }
    cJSON_Delete(doc);
}

// =====================================================================  GOTOWE - MQTT
static void na_mqtt(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    esp_mqtt_event_handle_t e = data;
    switch ((esp_mqtt_event_id_t)id) {
    case MQTT_EVENT_CONNECTED:
        mqtt_ok = true;
        ESP_LOGI(TAG, "MQTT OK");
        esp_mqtt_client_subscribe(mqtt, T_A_DECYZJA, 1);
        esp_mqtt_client_subscribe(mqtt, T_A_ALARM, 1);       // sygnał alarmu na miejscu (buzzer)
        wyslij_status();
        {
            char b[sizeof(zaleg_b_drzwi)];
            taskENTER_CRITICAL(&blokada_zaleg);
            strlcpy(b, zaleg_b_drzwi, sizeof(b));
            zaleg_b_drzwi[0] = 0;
            taskEXIT_CRITICAL(&blokada_zaleg);
            if (b[0]) publikuj(T_B_DRZWI, b, 1, 0);         // zaległy stan drzwi B z mesh
        }
        break;
    case MQTT_EVENT_DISCONNECTED:
        mqtt_ok = false;
        break;
    case MQTT_EVENT_DATA:
        if (e->topic_len == (int)strlen(T_A_DECYZJA) && strncmp(e->topic, T_A_DECYZJA, e->topic_len) == 0) {
            char b[256];
            int n = e->data_len < (int)sizeof(b) - 1 ? e->data_len : (int)sizeof(b) - 1;
            memcpy(b, e->data, n);
            b[n] = 0;
            na_decyzje(b);
        } else if (e->topic_len == (int)strlen(T_A_ALARM) && strncmp(e->topic, T_A_ALARM, e->topic_len) == 0) {
            char b[384];
            int n = e->data_len < (int)sizeof(b) - 1 ? e->data_len : (int)sizeof(b) - 1;
            memcpy(b, e->data, n);
            b[n] = 0;
            na_alarm(b);
        }
        break;
    default:
        break;
    }
}

static void start_mqtt(void)
{
    static char uri[48];
    snprintf(uri, sizeof(uri), "mqtt://%s:%d", BRAMA_IP, MQTT_PORT);
    esp_mqtt_client_config_t c = {
        .broker.address.uri = uri,
        .credentials.client_id = ID_DRZWI_A,
        .session.keepalive = 30,
        // Tuż po starcie mesh (dołączanie dzieci) pakiety potrafią iść kilka sekund: CONNECT docierał
        // do brokera po 9 s, a domyślny limit to 10 s. Dłuższy limit + szybsze ponowienie.
        .network.timeout_ms = 20000,
        .network.reconnect_timeout_ms = 3000,
        .session.last_will = {.topic = T_A_STATUS_DRZWI, .msg = "{\"stan\":\"offline\"}", .qos = 1, .retain = 1},
    };
    mqtt = esp_mqtt_client_init(&c);
    esp_mqtt_client_register_event(mqtt, ESP_EVENT_ANY_ID, na_mqtt, NULL);
    esp_mqtt_client_start(mqtt);
}

// =====================================================================  GOTOWE - ESP-WIFI-MESH (root)
static void zadanie_mesh_rx(void *arg)
{
    static uint8_t buf[MESH_MPS + 1];
    mesh_addr_t od;
    mesh_data_t dane;
    int flaga;
    while (1) {
        dane.data = buf;
        dane.size = MESH_MPS;
        if (esp_mesh_recv(&od, &dane, portMAX_DELAY, &flaga, NULL, 0) != ESP_OK || dane.size == 0) continue;
        buf[dane.size] = 0;
        ostatnio_wezel_b_ms = teraz_ms();      // w prototypie jedynym węzłem mesh jest B-wezel-01
        wezel_b_online = true;
        przekaz_z_mesh((char *)buf);
    }
}

// MQTT startuje kilka sekund po IP - w tym czasie do roota dołączają węzły mesh i ruch Wi-Fi jest niestabilny
#define OPOZNIENIE_MQTT_MS 4000
static void zadanie_start_mqtt(void *arg)
{
    vTaskDelay(pdMS_TO_TICKS(OPOZNIENIE_MQTT_MS));
    start_mqtt();
    vTaskDelete(NULL);
}

static void na_ip(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    ip_event_got_ip_t *e = (ip_event_got_ip_t *)data;
    ESP_LOGI(TAG, "IP od bramy: " IPSTR, IP2STR(&e->ip_info.ip));
    static bool raz = false;
    if (!raz) { raz = true; xTaskCreate(zadanie_start_mqtt, "start_mqtt", 4096, NULL, 5, NULL); }
}

static void na_mesh(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    switch (id) {
    case MESH_EVENT_PARENT_CONNECTED:
        ESP_LOGI(TAG, "root połączony z Wi-Fi %s (warstwa %d)", WIFI_SSID, esp_mesh_get_layer());
        esp_netif_dhcpc_stop(netif_sta);       // jak w przykładzie ESP-IDF: root pobiera adres z DHCP bramy
        esp_netif_dhcpc_start(netif_sta);
        break;
    case MESH_EVENT_CHILD_CONNECTED:
        ESP_LOGI(TAG, "do mesh dołączył węzeł");
        break;
    case MESH_EVENT_CHILD_DISCONNECTED: {
        mesh_event_child_disconnected_t *c = (mesh_event_child_disconnected_t *)data;
        ESP_LOGW(TAG, "węzeł " MACSTR " odłączył się od mesh, reason %d", MAC2STR(c->mac), c->reason);
        break;
    }
    case MESH_EVENT_PARENT_DISCONNECTED: {
        mesh_event_disconnected_t *d = (mesh_event_disconnected_t *)data;
        ESP_LOGW(TAG, "root stracił Wi-Fi bramy, reason %d, rssi %d", d->reason, d->rssi);
        break;
    }
    case MESH_EVENT_ROUTING_TABLE_ADD:
    case MESH_EVENT_ROUTING_TABLE_REMOVE:
        ESP_LOGI(TAG, "tablica routingu mesh: %d węzłów", esp_mesh_get_routing_table_size());
        break;
    default:
        break;
    }
}

static void start_mesh(void)
{
    ESP_ERROR_CHECK(esp_netif_create_default_wifi_mesh_netifs(&netif_sta, NULL));
    wifi_init_config_t wc = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&wc));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, na_ip, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_mesh_init());
    ESP_ERROR_CHECK(esp_event_handler_register(MESH_EVENT, ESP_EVENT_ANY_ID, na_mesh, NULL));
    ESP_ERROR_CHECK(esp_mesh_set_max_layer(MESH_MAX_WARSTW));
    ESP_ERROR_CHECK(esp_mesh_disable_ps());
    ESP_ERROR_CHECK(esp_mesh_set_ap_assoc_expire(30));   // 10 s było na granicy (rozłączenia co ~12 s)
    ESP_ERROR_CHECK(esp_mesh_fix_root(true));          // stały root - bez głosowania (tak samo na węźle B)

    mesh_cfg_t cfg = MESH_INIT_CONFIG_DEFAULT();
    uint8_t mesh_id[6] = MESH_ID;
    memcpy((uint8_t *)&cfg.mesh_id, mesh_id, 6);
    cfg.channel = WIFI_KANAL;
    cfg.router.ssid_len = strlen(WIFI_SSID);
    memcpy((uint8_t *)&cfg.router.ssid, WIFI_SSID, cfg.router.ssid_len);
    memcpy((uint8_t *)&cfg.router.password, WIFI_HASLO, strlen(WIFI_HASLO));
    ESP_ERROR_CHECK(esp_mesh_set_ap_authmode(WIFI_AUTH_WPA2_PSK));
    cfg.mesh_ap.max_connection = 6;
    cfg.mesh_ap.nonmesh_max_connection = 0;
    memcpy((uint8_t *)&cfg.mesh_ap.password, MESH_HASLO, strlen(MESH_HASLO));
    ESP_ERROR_CHECK(esp_mesh_set_config(&cfg));

    // Ten węzeł jest rootem: łączy się bezpośrednio z Wi-Fi bramy (dokumentacja ESP-WIFI-MESH:
    // "the root node should call esp_mesh_set_parent", pozostałe węzły tylko esp_mesh_fix_root)
    wifi_config_t rodzic = {0};
    memcpy(rodzic.sta.ssid, WIFI_SSID, strlen(WIFI_SSID));
    memcpy(rodzic.sta.password, WIFI_HASLO, strlen(WIFI_HASLO));
    rodzic.sta.channel = WIFI_KANAL;
    ESP_ERROR_CHECK(esp_mesh_set_parent(&rodzic, NULL, MESH_ROOT, MESH_ROOT_LAYER));
    ESP_ERROR_CHECK(esp_mesh_start());
    xTaskCreate(zadanie_mesh_rx, "mesh_rx", 4096, NULL, 5, NULL);
}

void app_main(void)
{
    ESP_LOGI(TAG, "Węzeł drzwiowy A + root mesh, kontrakt v%s", KONTRAKT_WERSJA);
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    blokada_karty = xSemaphoreCreateMutex();
    start_timery();
    start_buzzer_ruch();
    start_kontaktron();
    start_rfid();
    start_mesh();
    xTaskCreate(zadanie_status, "status", 3072, NULL, 4, NULL);
}
