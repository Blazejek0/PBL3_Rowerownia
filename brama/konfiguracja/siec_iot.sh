#!/bin/bash
# Sieć Wi-Fi PBL3-IoT na bramie: RPi = punkt dostępowy 192.168.50.1, DHCP dla węzłów, stały kanał 6 (wymóg mesh).
# Użycie:  bash siec_iot.sh <haslo>     (hasło min. 8 znaków; to samo trafi potem do WIFI_HASLO w config.py / config.h)
# Wyłączenie (powrót do zwykłego Wi-Fi):  sudo nmcli con down PBL3-IoT
set -e
HASLO="$1"
if [ ${#HASLO} -lt 8 ]; then
    echo "Podaj hasło (min. 8 znaków): bash siec_iot.sh <haslo>"
    exit 1
fi

sudo nmcli con delete PBL3-IoT 2>/dev/null || true      # gdyby została stara wersja
sudo nmcli con add type wifi ifname wlan0 con-name PBL3-IoT ssid PBL3-IoT
sudo nmcli con modify PBL3-IoT 802-11-wireless.mode ap 802-11-wireless.band bg 802-11-wireless.channel 6 \
     wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$HASLO" \
     wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp \
     ipv4.method shared ipv4.addresses 192.168.50.1/24 ipv6.method disabled
# proto rsn + ccmp = samo WPA2/AES. Bez tego RPi nadawało też WPA1/TKIP i ESP32 nie chciało się łączyć.
# Na czas testów sieć NIE startuje sama po restarcie - restart RPi = powrót do zwykłego Wi-Fi.
# Gdy RPi stanie na stałe jako brama:  sudo nmcli con modify PBL3-IoT connection.autoconnect yes
sudo nmcli con modify PBL3-IoT connection.autoconnect no
sudo nmcli con up PBL3-IoT
echo "Gotowe. Sprawdź: nmcli con show --active"
