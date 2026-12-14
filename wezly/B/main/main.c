// =====================================================================
//  ESP32 nr 2: WĘZEŁ ROWERNI B - tylko ESP-WIFI-MESH, bez połączenia z Wi-Fi bramy - Igor
//  (raport: Tabela 16, rozdz. 4.2). ESP-IDF 5.x. Sprzęt: kontaktron lub przycisk na GPIO 4 - GND.
//
//  WYJŚCIE (do roota przez mesh, KONTRAKT.md rozdz. 6) - root zamienia to na MQTT rowerownia/B/<t>:
//    {"t":"drzwi/stan","d":{"wezel":"B-wezel-01","stan":"otwarte"}}                         przy każdej zmianie
//    {"t":"wezel/B-wezel-01/status","d":{"stan":"online","rssi":-75,"skoki":1,"czas_pracy_s":..}} co 60 s
//    {"t":"miejsca","d":{"wezel":"B-wezel-01","liczba":6,"zajete":[1,0,0,0,0,0],"wolne":5}}  przy zmianie i co 60 s
//    (od kontraktu 1.4: przycisk "rower na miejscu" GPIO 5 - GND, każde wciśnięcie przełącza kolejne miejsce, jak w C)
//  skoki = warstwa w mesh - 1 (root = warstwa 1). Innych tematów root nie przepuści.
//
//  GOTOWE: mesh (stały root, ten węzeł dołącza jako zwykły), wysyłanie do roota, przerwanie kontaktronu.
//  TODO:   logika kontaktronu i status co 60 s.
//  Test:   root (wezel_A_root) podłączony do brokera + sprawdz_kontrakt.py -> rowerownia/B/... na brokerze.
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
#include "nvs_flash.h"
#include "driver/gpio.h"
#include "config.h"

#pragma GCC diagnostic ignored "-Wunused-function"   // funkcje GOTOWE używane dopiero w TODO

static const char *TAG = ID_WEZEL_B;
#define PIN_DRZWI 4
#define PIN_MIEJSCE 5      // przycisk "rower na miejscu": GPIO 5 - GND (symulacja czujników miejsc, jak wiata C)

// 1 = ten ESP32 jest tylko PRZEKAŹNIKIEM mesh (krok 9 testu integracji: skoki = 2).
// Dołącza do mesh i przekazuje cudzy ruch, ale sam niczego nie wysyła, więc nie dubluje B-wezel-01.
// Do pracy jako zwykły węzeł B zostaw 0. Przekaźnik budujemy bez edycji pliku:
//   idf.py -B build_przekaznik -DPRZEKAZNIK=1 build
#ifndef TRYB_PRZEKAZNIK
#define TRYB_PRZEKAZNIK 0
#endif

// 1 = węzeł B łączy się TYLKO przez przekaźnik (wymuszone skoki: 2, gdy płytek nie da się rozsunąć).
// BSSID = soft-AP przekaźnika = jego MAC Wi-Fi STA + 1 (18:8b:0e:38:cb:34 -> ...:35).
// Tylko dla B (TRYB_PRZEKAZNIK 0). B nigdy nie łączy się z Wi-Fi bramy: typ MESH_NODE, warstwa 3.
// Build: idf.py -B build_staly -DSTALY_RODZIC=1 build
#ifndef STALY_RODZIC_PRZEKAZNIK
#define STALY_RODZIC_PRZEKAZNIK 0
#endif
#define BSSID_PRZEKAZNIKA {0x18, 0x8b, 0x0e, 0x38, 0xcb, 0x35}

static esp_netif_t *netif_sta;
static QueueHandle_t kolejka_drzwi;
static SemaphoreHandle_t blokada_mesh;           // esp_mesh_send() nie jest wielowejściowe
static volatile bool w_mesh = false;

static int64_t teraz_ms(void) { return esp_timer_get_time() / 1000; }

// =====================================================================  GOTOWE - format kontraktu
static void wyslij_do_roota(const char *t, const char *d_json)
{
    if (TRYB_PRZEKAZNIK) return;                      // przekaźnik nic nie publikuje
    if (!w_mesh) { ESP_LOGW(TAG, "poza mesh, pomijam %s", t); return; }
    char msg[256];
    int n = snprintf(msg, sizeof(msg), "{\"t\":\"%s\",\"d\":%s}", t, d_json);
    mesh_data_t dane = {.data = (uint8_t *)msg, .size = n + 1, .proto = MESH_PROTO_JSON, .tos = MESH_TOS_P2P};
    xSemaphoreTake(blokada_mesh, portMAX_DELAY);
    esp_err_t err = esp_mesh_send(NULL, &dane, MESH_DATA_P2P, NULL, 0);   // NULL = do roota
    xSemaphoreGive(blokada_mesh);
    if (err != ESP_OK) ESP_LOGW(TAG, "esp_mesh_send: %s", esp_err_to_name(err));
    else ESP_LOGI(TAG, "-> mesh %s", msg);
}

static void wyslij_drzwi(int otwarte)
{
    char d[96];
    snprintf(d, sizeof(d), "{\"wezel\":\"%s\",\"stan\":\"%s\"}", ID_WEZEL_B, otwarte ? "otwarte" : "zamkniete");
    wyslij_do_roota("drzwi/stan", d);
}

static void wyslij_status(void)
{
    wifi_ap_record_t ap;
    int rssi = (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) ? ap.rssi : 0;   // sygnał od rodzica w mesh
    char d[128];
    snprintf(d, sizeof(d), "{\"stan\":\"online\",\"rssi\":%d,\"skoki\":%d,\"czas_pracy_s\":%lld}",
             rssi, esp_mesh_get_layer() - 1, (long long)(teraz_ms() / 1000));
    wyslij_do_roota("wezel/" ID_WEZEL_B "/status", d);
}

// =====================================================================  TODO (uzupełnione)
static void zadanie_drzwi(void *arg)
{
    // Stan 1 = otwarte, 0 = zamknięte. Po dołączeniu do mesh (i po każdym powrocie) wysyłamy bieżący stan.
    int odczytany = gpio_get_level(PIN_DRZWI);
    int wyslany = -1;
    bool byl_w_mesh = false;
    uint32_t pin;
    while (1) {
        if (xQueueReceive(kolejka_drzwi, &pin, pdMS_TO_TICKS(200))) {
            vTaskDelay(pdMS_TO_TICKS(DREBANIE_MS));        // czekamy, aż styk się uspokoi
            xQueueReset(kolejka_drzwi);                    // kasujemy zdarzenia z drgań
            odczytany = gpio_get_level(PIN_DRZWI);
        }
        if (w_mesh && !byl_w_mesh) wyslany = -1;           // świeżo w mesh -> wyślij stan jeszcze raz
        byl_w_mesh = w_mesh;
        if (w_mesh && odczytany != wyslany) {
            wyslij_drzwi(odczytany);
            wyslany = odczytany;
        }
    }
}

static void zadanie_status(void *arg)
{
    int64_t ostatni_status_ms = -STATUS_CO_MS;             // pierwszy status zaraz po wejściu do mesh
    while (1) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        if (w_mesh && teraz_ms() - ostatni_status_ms >= STATUS_CO_MS) {
            wyslij_status();
            ostatni_status_ms = teraz_ms();
        }
    }
}

// =====================================================================  miejsca B (kontrakt 1.4)
// Każde wciśnięcie przycisku przełącza KOLEJNE miejsce (1, 2, 3, ...), tak jak w wiacie C.
static int zajete[LICZBA_MIEJSC_B];

static void wyslij_miejsca(void)
{
    char lista[64] = "", d[160];
    int wolne = 0, n = 0;
    for (int i = 0; i < LICZBA_MIEJSC_B; i++) {
        n += snprintf(lista + n, sizeof(lista) - n, "%s%d", i ? "," : "", zajete[i]);
        wolne += !zajete[i];
    }
    snprintf(d, sizeof(d), "{\"wezel\":\"%s\",\"liczba\":%d,\"zajete\":[%s],\"wolne\":%d}",
             ID_WEZEL_B, LICZBA_MIEJSC_B, lista, wolne);
    wyslij_do_roota("miejsca", d);
}

static void zadanie_miejsca(void *arg)
{
    int nastepne = 0, poprzedni = 1;                 // 1 = przycisk puszczony (pull-up)
    bool byl_w_mesh = false, zmiana = true;
    int64_t ostatnio_ms = 0;
    while (1) {
        vTaskDelay(pdMS_TO_TICKS(20));
        int teraz = gpio_get_level(PIN_MIEJSCE);
        if (teraz == 0 && poprzedni == 1) {           // wciśnięcie
            vTaskDelay(pdMS_TO_TICKS(DREBANIE_MS));
            if (gpio_get_level(PIN_MIEJSCE) == 0) {
                zajete[nastepne] = !zajete[nastepne];
                ESP_LOGI(TAG, "miejsce %d: %s", nastepne + 1, zajete[nastepne] ? "zajęte" : "wolne");
                nastepne = (nastepne + 1) % LICZBA_MIEJSC_B;
                zmiana = true;
            }
        }
        poprzedni = teraz;
        if (w_mesh && !byl_w_mesh) zmiana = true;     // świeżo w mesh -> wyślij mapę od razu
        byl_w_mesh = w_mesh;
        if (w_mesh && (zmiana || teraz_ms() - ostatnio_ms >= MIEJSCA_CO_MS)) {
            wyslij_miejsca();
            ostatnio_ms = teraz_ms();
            zmiana = false;
        }
    }
}

// =====================================================================  GOTOWE - kontaktron, mesh
static void IRAM_ATTR przerwanie_drzwi(void *arg)
{
    uint32_t pin = (uint32_t)arg;
    xQueueSendFromISR(kolejka_drzwi, &pin, NULL);
}

static void na_mesh(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    switch (id) {
    case MESH_EVENT_PARENT_CONNECTED:
        w_mesh = true;
        ESP_LOGI(TAG, "w mesh, warstwa %d (skoki do roota: %d)", esp_mesh_get_layer(), esp_mesh_get_layer() - 1);
        break;
    case MESH_EVENT_PARENT_DISCONNECTED: {
        mesh_event_disconnected_t *d = (mesh_event_disconnected_t *)data;
        w_mesh = false;
        ESP_LOGW(TAG, "poza mesh (reason %d, rssi %d) - szukam rodzica", d->reason, d->rssi);
        break;
    }
    case MESH_EVENT_NO_PARENT_FOUND:
        ESP_LOGW(TAG, "nie znaleziono rodzica (skan %d)", ((mesh_event_no_parent_found_t *)data)->scan_times);
        break;
    case MESH_EVENT_LAYER_CHANGE:
        ESP_LOGI(TAG, "nowa warstwa %d", esp_mesh_get_layer());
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
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_mesh_init());
    ESP_ERROR_CHECK(esp_event_handler_register(MESH_EVENT, ESP_EVENT_ANY_ID, na_mesh, NULL));
    ESP_ERROR_CHECK(esp_mesh_set_max_layer(MESH_MAX_WARSTW));
    ESP_ERROR_CHECK(esp_mesh_disable_ps());
    ESP_ERROR_CHECK(esp_mesh_set_ap_assoc_expire(30));
    ESP_ERROR_CHECK(esp_mesh_fix_root(true));          // root jest stały (A-drzwi-01), ten węzeł nie kandyduje

    mesh_cfg_t cfg = MESH_INIT_CONFIG_DEFAULT();
    uint8_t mesh_id[6] = MESH_ID;
    memcpy((uint8_t *)&cfg.mesh_id, mesh_id, 6);
    cfg.channel = WIFI_KANAL;
    cfg.router.ssid_len = strlen(WIFI_SSID);           // ta sama konfiguracja sieci co na roocie
    memcpy((uint8_t *)&cfg.router.ssid, WIFI_SSID, cfg.router.ssid_len);
    memcpy((uint8_t *)&cfg.router.password, WIFI_HASLO, strlen(WIFI_HASLO));
    ESP_ERROR_CHECK(esp_mesh_set_ap_authmode(WIFI_AUTH_WPA2_PSK));
    cfg.mesh_ap.max_connection = 6;
    cfg.mesh_ap.nonmesh_max_connection = 0;
    memcpy((uint8_t *)&cfg.mesh_ap.password, MESH_HASLO, strlen(MESH_HASLO));
    ESP_ERROR_CHECK(esp_mesh_set_config(&cfg));
#if STALY_RODZIC_PRZEKAZNIK && !TRYB_PRZEKAZNIK
    // Bez samoorganizacji: mesh nie szuka innego rodzica (np. roota), łączy się tylko z przekaźnikiem
    // i sam ponawia próby, gdy przekaźnik zniknie. Root = warstwa 1, przekaźnik = 2, B = 3 (skoki: 2).
    ESP_ERROR_CHECK(esp_mesh_set_self_organized(false, false));
    wifi_config_t rodzic = {0};
    uint8_t bssid[6] = BSSID_PRZEKAZNIKA;
    // ESP-IDF wymaga też SSID: soft-AP węzła mesh nazywa się ESPM_ + 3 ostatnie bajty jego MAC Wi-Fi STA
    snprintf((char *)rodzic.sta.ssid, sizeof(rodzic.sta.ssid), "ESPM_%02X%02X%02X", bssid[3], bssid[4], bssid[5] - 1);
    memcpy(rodzic.sta.bssid, bssid, 6);
    memcpy(rodzic.sta.password, MESH_HASLO, strlen(MESH_HASLO));   // soft-AP mesh chroni hasło mesh
    rodzic.sta.bssid_set = true;
    rodzic.sta.channel = WIFI_KANAL;
    mesh_addr_t mid;
    memcpy(mid.addr, mesh_id, 6);
    ESP_ERROR_CHECK(esp_mesh_set_parent(&rodzic, &mid, MESH_NODE, 3));
    ESP_LOGW(TAG, "tryb testowy: stały rodzic = przekaźnik " MACSTR, MAC2STR(bssid));
#endif
    ESP_ERROR_CHECK(esp_mesh_start());
}

void app_main(void)
{
    ESP_LOGI(TAG, "Węzeł rowerowni B (mesh), kontrakt v%s", KONTRAKT_WERSJA);
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    blokada_mesh = xSemaphoreCreateMutex();
    kolejka_drzwi = xQueueCreate(10, sizeof(uint32_t));
    gpio_config_t io = {.pin_bit_mask = 1ULL << PIN_DRZWI, .mode = GPIO_MODE_INPUT,
                        .pull_up_en = GPIO_PULLUP_ENABLE, .intr_type = GPIO_INTR_ANYEDGE};
    gpio_config(&io);
    gpio_install_isr_service(0);
    gpio_isr_handler_add(PIN_DRZWI, przerwanie_drzwi, (void *)PIN_DRZWI);
    gpio_config_t przycisk = {.pin_bit_mask = 1ULL << PIN_MIEJSCE, .mode = GPIO_MODE_INPUT,
                              .pull_up_en = GPIO_PULLUP_ENABLE};
    gpio_config(&przycisk);
    start_mesh();
    xTaskCreate(zadanie_drzwi, "drzwi", 3072, NULL, 5, NULL);
    xTaskCreate(zadanie_status, "status", 3072, NULL, 4, NULL);
    if (!TRYB_PRZEKAZNIK) xTaskCreate(zadanie_miejsca, "miejsca", 3072, NULL, 4, NULL);
}
