"""
PBL3 - Inteligentna rowerownia, etap 2
WSPÓLNA KONFIGURACJA (Python). Odpowiednik dla ESP32: config.h

Zasady:
- NIE edytuj tego pliku u siebie. Zmiana = zmiana kontraktu = ustalenie na grupie
  i nowa wersja folderu wspolne/ dla wszystkich.
- Tematów MQTT nie wpisuje się "z ręki" w kodzie - zawsze przez funkcje poniżej.
- Wartości "<wstaw_wlasne>" (hasła, adres serwera) ustawiamy wspólnie przy pierwszych testach
  na prawdziwej sieci. Do testów na lokalnym brokerze (localhost) nie są potrzebne.
"""

KONTRAKT_WERSJA = "1.4"
WSTAW = "<wstaw_wlasne>"                 # znacznik wartości do uzupełnienia

# ---------------- Sieć IoT (rowerownia A, lokalnie przy bramie) ----------------
WIFI_SSID = "PBL3-IoT"
WIFI_HASLO = WSTAW                       # hasło sieci PBL3-IoT
WIFI_KANAL = 6                           # stały kanał - sieć mesh B musi działać na tym samym
SIEC_IOT = "192.168.50.0/24"
BRAMA_IP = "192.168.50.1"               # Raspberry Pi 4 nr 1 (broker + brama)
WIZJA_IP = "192.168.50.20"              # Raspberry Pi 4 nr 2 (kamera) - adres stały
MQTT_PORT = 1883                         # w prototypie bez TLS, docelowo 8883 + TLS

# ---------------- Serwer i VPN ----------------
SERWER_LAN_IP = WSTAW                    # adres RPi nr 3 w sieci laboratorium (Endpoint WireGuard)
SERWER_VPN_IP = "10.8.0.1"               # adres serwera w tunelu WireGuard
BRAMA_VPN_IP = "10.8.0.2"                # adres bramy w tunelu WireGuard
WG_PORT = 51820                          # UDP
HTTP_PORT = 8080                         # aplikacja www na serwerze

# ---------------- Identyfikatory węzłów ----------------
ID_BRAMA_A = "A-brama"
ID_DRZWI_A = "A-drzwi-01"                # ESP32 nr 1 - RFID + kontaktron + zwora (w prototypie dioda) ORAZ root sieci mesh (Tabela 16)
ID_WIZJA_A = "A-wizja-01"                # RPi 4 nr 2 - kamera + PIR
ID_WEZEL_B = "B-wezel-01"                # ESP32 nr 2 - węzeł rowerowni B (tylko mesh, przez root)
ID_LORA_C = "C-lora-01"                  # ESP32 + LoRa-E5 mini - wiata C
ID_ODBIORNIK_LORA = "A-lora-rx"          # LoRa-E5 mini na USB bramy (część programu bramy)
ID_SERWER = "serwer"

ROWEROWNIE = ("A", "B", "C")

# ---------------- LoRa (wiata C) ----------------
LORA_ID_C = 0x0C01                       # 2 B identyfikatora w ramce = C-lora-01
LORA_KLUCZ = b"PBL3-rowerownia!"         # 16 B, ten sam w config.h (przed oddaniem projektu zmienić na losowy)
LORA_CZESTOTLIWOSC_MHZ = 868.5
LORA_SF = 9
LORA_BW_KHZ = 125
LORA_MOC_DBM = 14
LICZBA_MIEJSC_C = 8                      # z 16 bitów mapy w ramce używamy pierwszych 8

# ---------------- Czasy (sekundy) ----------------
KARTA_POWTORKA_S = 2                     # ta sama karta z tego samego węzła w 2 s = kopia (QoS1), brama ignoruje
OKNO_KARTY_S = 15                        # drzwi otwarte do 15 s po uprawnionej karcie = OK
DRZWI_OTWARTE_MAX_S = 60                 # drzwi otwarte dłużej = alarm drzwi_otwarte_dlugo (F2)
STATUS_CO_S = 60                         # wiadomość kontrolna węzłów Wi-Fi / mesh
OFFLINE_PO_S = 180                       # brak statusu przez 3 min = węzeł offline
LORA_STATUS_CO_S = 300                   # ramka STATUS z wiaty C co 5 min
LORA_OFFLINE_PO_S = 900                  # 3 brakujące ramki = wiata C offline
MIEJSCA_CO_S = 60                        # mapa zajętości: przy zmianie i co 60 s
STAN_CO_S = 30                           # stan rowerowni z bramy: przy zmianie i co 30 s
RUCH_MIN_ODSTEP_S = 10                   # ruch z PIR nie częściej niż co 10 s
DECYZJA_TIMEOUT_S = 2                    # tyle węzeł drzwiowy czeka na decyzję bramy

# ---------------- Tematy MQTT ----------------
PREFIKS = "rowerownia"


def temat(rowerownia, *czesci):
    """temat("A", "rfid", "odczyt") -> "rowerownia/A/rfid/odczyt" """
    if rowerownia not in ROWEROWNIE and rowerownia != "+":
        raise ValueError(f"nieznana rowerownia: {rowerownia}")
    return "/".join((PREFIKS, rowerownia) + czesci)


def t_odczyt(r="A"):          return temat(r, "rfid", "odczyt")
def t_decyzja(r="A"):         return temat(r, "rfid", "decyzja")
def t_drzwi(r):               return temat(r, "drzwi", "stan")
def t_ruch(r="A"):            return temat(r, "ruch")
def t_miejsca(r):             return temat(r, "miejsca")
def t_alarm(r):               return temat(r, "alarm")
def t_status(r, id_wezla):    return temat(r, "wezel", id_wezla, "status")
def t_karty(r="A"):           return temat(r, "konfig", "karty")
def t_pokaz_zdjecie(r="A"):   return temat(r, "konfig", "zdjecie")   # 1.4: panel wybiera zdjęcie dla YOLO (pokaz bez kamery)
def t_zdjecie(r, alarm_id):   return temat(r, "kamera", "zdjecie", alarm_id)
def t_stan(r):                return temat(r, "stan")


# typy alarmów (pole "typ" w <R>/alarm)
TYPY_ALARMOW = (
    "otwarcie_bez_karty",     # A: drzwi otwarte bez uprawnionej karty w OKNO_KARTY_S
    "drzwi_otwarte_dlugo",    # dowolna rowerownia: drzwi otwarte dłużej niż DRZWI_OTWARTE_MAX_S
    "wiata_otwarta",          # C: ramka ALARM z flagą otwarcia
    "sabotaz",                # C: ramka ALARM z flagą sabotażu
    "wezel_offline",          # dowolny węzeł: Last Will lub brak statusu
    "lora_zly_podpis",        # C: ramka z błędnym podpisem lub powtórzonym numerem
)
