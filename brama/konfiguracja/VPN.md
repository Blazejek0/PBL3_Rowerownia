# VPN brama - serwer (WireGuard) i most MQTT - Błażej

Sprawdzone 8.12.2026: brama (RPi PI4-36, `10.8.0.2`) i komputer z Windows jako serwer testowy (`10.8.0.1`),
tunel przez sieć PBL3-IoT. Przy RPi Kacpra zmienia się tylko `Endpoint` i klucz publiczny serwera.

## Brama (RPi)
```bash
sudo apt install -y wireguard
cd ~ && umask 077 && wg genkey | tee brama.key | wg pubkey > brama.pub
# /etc/wireguard/wg0.conf według wg0_brama.conf (PrivateKey = zawartość brama.key, PublicKey = klucz serwera)
sudo chmod 600 /etc/wireguard/wg0.conf
sudo wg-quick up wg0          # na stałe: sudo systemctl enable --now wg-quick@wg0
sudo wg show                  # musi być "latest handshake: ... seconds ago"
sudo cp mosquitto_most.conf /etc/mosquitto/conf.d/most.conf && sudo systemctl restart mosquitto
```

## Serwer
- RPi: `serwer/konfiguracja/wg0_serwer.conf` (`sudo wg-quick up wg0`), Mosquitto z `listener 1883` i dostępem z tunelu.
- Windows (test): aplikacja WireGuard → *Add empty tunnel* z `ListenPort = 51820`, `Address = 10.8.0.1/24`, `[Peer]` z kluczem bramy
  i `AllowedIPs = 10.8.0.2/32`; Mosquitto z `listener 1883` + `allow_anonymous true`;
  zapora: `netsh advfirewall firewall add rule name="WireGuard PBL3" dir=in action=allow protocol=UDP localport=51820`
  oraz to samo dla TCP 1883.

## Wyniki testu
- `wg show`: handshake, keepalive co 25 s.
- Most: alarm z wiaty C (ESP32 → LoRa → brama) dociera na broker serwera; tematy kart RFID zostają lokalnie.
- Bufor: alarmy wygenerowane przy wyłączonym tunelu dotarły po jego włączeniu.
- Wireshark: na Wi-Fi tylko WireGuard (UDP 51820, zaszyfrowane), w tunelu czytelne MQTT z potwierdzeniami QoS 1.

Uwaga: przy wyłączaniu tunelu Windows zrywa też otwarte SSH - program bramy uruchamiaj w `tmux`.
