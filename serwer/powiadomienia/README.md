# Powiadomienia e-mail (F8) - Błażej

Osobny mały program na serwerze, niezależny od aplikacji www. Słucha alarmów `rowerownia/+/alarm`
i dla każdego wysyła e-mail do operatora. SMS-y pominęliśmy, bo wymagają umowy z operatorem albo płatnej bramki.
Ten sam alarm (rowerownia + typ) najwyżej raz na minutę.

## Uruchomienie

Hasła ustawiamy w zmiennych środowiskowych, **nie w repo**:
```bash
export POWIADOMIENIA_SMTP=smtp.gmail.com
export POWIADOMIENIA_PORT=465
export POWIADOMIENIA_LOGIN=<adres nadawcy>
export POWIADOMIENIA_HASLO=<hasło do aplikacji Gmail>
export POWIADOMIENIA_DO=<adres operatora>
python3 serwer/powiadomienia/powiadomienia.py
```
Test bez wysyłania: `python3 serwer/powiadomienia/powiadomienia.py --proba`.

**Gmail:** konto z weryfikacją dwuetapową → Bezpieczeństwo → Hasła do aplikacji → wygeneruj hasło i wpisz je w `POWIADOMIENIA_HASLO`.

## Sprawdzone (8.12.2026)
Lokalny broker + testowy serwer SMTP: e-mail dla każdego alarmu, powtórka tego samego alarmu w ciągu minuty pominięta.

## Potwierdzenie rezerwacji (F4 + F8)

`serwer/aplikacja/serwer.py` po każdej rezerwacji, w której wpisano adres e-mail, wysyła potwierdzenie
tą samą funkcją `wyslij_email()` i z tymi samymi zmiennymi `POWIADOMIENIA_SMTP/PORT/LOGIN/HASLO`
(`POWIADOMIENIA_DO` nie jest tu potrzebne - odbiorcą jest rezerwujący).

- Wysyłka idzie w osobnym wątku, więc strona odpowiada od razu.
- Brak ustawień SMTP albo brak internetu nie psuje rezerwacji - w logu serwera jest tylko
  `e-mail nie wysłany` z powodem. Gdy serwer ma internet (docelowo VPS), mail dochodzi.
- Zmienne trzeba dodać do usługi serwera, np. w pliku usługi systemd:
  `Environment=POWIADOMIENIA_SMTP=smtp.gmail.com` itd. (hasło tylko na serwerze, nie w repo).
