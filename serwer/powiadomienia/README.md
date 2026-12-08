# Powiadomienia (F8) - Błażej

Osobny mały program na serwerze, niezależny od aplikacji www. Słucha alarmów `rowerownia/+/alarm`
i dla każdego wysyła e-mail do operatora oraz opcjonalnie powiadomienie push na telefon (ntfy - zamiast płatnego SMS-a).
Ten sam alarm (rowerownia + typ) najwyżej raz na minutę.

## Uruchomienie

Hasła ustawiamy w zmiennych środowiskowych, **nie w repo**:
```bash
export POWIADOMIENIA_SMTP=smtp.gmail.com
export POWIADOMIENIA_PORT=465
export POWIADOMIENIA_LOGIN=<adres nadawcy>
export POWIADOMIENIA_HASLO=<hasło do aplikacji Gmail>
export POWIADOMIENIA_DO=<adres operatora>
export POWIADOMIENIA_NTFY=https://ntfy.sh/<unikalna-nazwa-tematu>     # opcjonalnie
python3 serwer/powiadomienia/powiadomienia.py
```
Test bez wysyłania: `python3 serwer/powiadomienia/powiadomienia.py --proba`.

**Push na telefon:** zainstaluj aplikację **ntfy** (Android / iOS) i zasubskrybuj ten sam temat co w `POWIADOMIENIA_NTFY`.
Nazwa tematu działa jak hasło - wybierz długą i trudną do zgadnięcia.

**Gmail:** konto z weryfikacją dwuetapową → Bezpieczeństwo → Hasła do aplikacji → wygeneruj hasło i wpisz je w `POWIADOMIENIA_HASLO`.

## Sprawdzone (8.12.2026)
Lokalny broker + testowy serwer SMTP + atrapa ntfy: e-mail i push dla alarmów, powtórka tego samego alarmu w ciągu minuty pominięta.
