# PBL3 – Inteligentna rowerownia (etap 2)

Grupa 1: Błażej Marczuk, Igor Reszka, Kacper Grębosz.

## Struktura

Foldery odpowiadają częściom systemu z architektury w etapie 1. Każdy podfolder ma jednego właściciela.

```
wspolne/                 wszyscy  KONTRAKT.md, config.py / config.h, symulatory, walidator
wezly/
  drzwi_A/               Igor     ESP32 nr 1: węzeł drzwiowy A + root mesh (ESP-IDF)
  B/                     Igor     ESP32 nr 2: węzeł rowerowni B przez mesh (ESP-IDF)
  wizja/                 Kacper   RPi z kamerą: YOLO, strefy miejsc
  wiata_C/               Błażej   ESP32-S3 + LoRa-E5: węzeł wiaty C
brama/
  program/               Błażej   brama.py + odbiornik LoRa (wątek), karty.json
  konfiguracja/          Błażej   Wi-Fi PBL3-IoT, Mosquitto, zapora, VPN WireGuard, most MQTT
serwer/
  aplikacja/             Kacper   serwer.py, strona, Mosquitto serwera
  powiadomienia/         Błażej   e-mail do operatora przy alarmie (F8)
  konfiguracja/          Błażej   WireGuard serwera
narzedzia/
  test_lora/             Błażej   nadajnik i podsłuch LoRa do testów bez ESP32
zadania/                 opisy zadań każdego z paczek startowych (igor.md, kacper.md, blazej.md)
```

Programy w Pythonie uruchamiamy z głównego folderu repo, np. `python3 brama/program/brama.py`.
Same znajdują `wspolne/`, więc nic nie trzeba kopiować.

Na start: `wspolne/KONTRAKT.md`, potem `wspolne/START.md`, potem swój plik w `zadania/`.

## Zasady

1. **Każdy zmienia tylko swoje foldery** (tabela wyżej). Dzięki temu nie będzie konfliktów przy pushowaniu.
2. **`wspolne/` zmieniamy tylko po ustaleniu na grupie.** Potrzebujesz nowego pola albo tematu - piszesz na grupie, ustalamy, jedna osoba wprowadza zmianę i podnosi wersję kontraktu.
3. Tematy, ID i adresy bierzemy z `config.py` / `config.h`, nic nie wpisujemy z ręki.
4. **Do repo trafia tylko kod, który działa** (przetestowany chociaż na symulatorach). Przed pushem moduł musi przejść `wspolne/sprawdz_kontrakt.py` bez żadnego BŁĘDU.
5. **Żadnych haseł ani kluczy w repo.** Hasło Wi-Fi, klucze WireGuard itp. zostają jako `<wstaw_wlasne>` - wpisujemy je tylko lokalnie na urządzeniu.

## Jak pracować z gitem (podstawy)

Pierwszy raz:
```bash
git clone <adres repo>
cd <folder repo>
```
Za każdym razem, zanim zaczniesz pracę:
```bash
git pull
```
Gdy coś działa i chcesz to wrzucić:
```bash
git add <twoje foldery>          # np. git add wezly/wizja serwer/aplikacja
git commit -m "krótko co zmieniłeś"
git push
```
Jeśli `git push` odpowie, że ktoś wrzucił coś wcześniej: zrób `git pull`, a potem jeszcze raz `git push`.

## Sprawdzanie, czy wszystko się łączy

Bez sprzętu (każdy u siebie, wymaga Mosquitto):
```bash
python3 wspolne/sprawdz_kontrakt.py            # walidator - zostaw włączony w osobnym oknie
python3 wspolne/udawaj_wezly.py                 # udaje węzły (do testów bramy i serwera)
python3 wspolne/udawaj_brame.py                 # udaje bramę (do testów węzłów)
```
Na prawdziwej sieci: podłącz się do Wi-Fi `PBL3-IoT` i uruchom `python3 wspolne/sprawdz_kontrakt.py --host 192.168.50.1`.

## Stan (8.12.2026, kontrakt 1.2)

| Moduł | Stan |
|---|---|
| Sieć PBL3-IoT, broker na bramie, zapora | działa na RPi (PI4-36) |
| Odbiornik LoRa + brama v2 | działa, przetestowane na prawdziwych modułach LoRa i z symulatorem węzłów; alarm „drzwi otwarte zbyt długo” (F2, kontrakt 1.2) |
| Powiadomienia e-mail (F8) | działa na testowym serwerze pocztowym, do uruchomienia na serwerze |
| Węzeł LoRa wiaty C (ESP32) | działa: ESP32 → LoRa → brama → MQTT, walidator same OK |
| VPN WireGuard + most MQTT | działa (serwer testowy: komputer z Windows), bufor przy zerwaniu tunelu sprawdzony |
| Autostart bramy | do zrobienia |
| Moduły Igora i Kacpra | szkielety z TODO |
