"""
Ramka LoRa wiaty C - 12 B, kolejność bajtów big-endian (najstarszy bajt pierwszy).
To jest część kontraktu: ESP32 (wezel_lora_C.ino) buduje DOKŁADNIE taką ramkę.

 bajt  pole        opis
 0-1   ID          identyfikator węzła, 0x0C01 = C-lora-01
 2     TYP         0x01 STATUS (co 5 min), 0x02 ALARM (od razu), 0x03 ZMIANA (zmiana miejsc/drzwi)
 3     NR          numer kolejny 0-255, rośnie o 1 przy każdej NOWEJ ramce, zapamiętywany w NVS
 4-5   MIEJSCA     mapa zajętości: bit 0 = miejsce 1 ... bit 15 = miejsce 16 (1 = zajęte)
 6     FLAGI       bit0 drzwi/rygiel otwarte, bit1 sabotaż, bit2 ruch, bity 3-7 = 0
 7     BATERIA     0-100 %, 255 = brak pomiaru (zasilanie sieciowe)
 8-11  PODPIS      pierwsze 4 B z HMAC-SHA256(LORA_KLUCZ, bajty 0-7)

Ramka ALARM nadawana jest 3 razy co 2 s z TYM SAMYM numerem - odbiornik
odrzuca powtórzenia, więc alarm liczy się raz.

Test: python3 lora_ramka.py
"""
import hashlib
import hmac
import struct

DLUGOSC = 12
TYP_STATUS, TYP_ALARM, TYP_ZMIANA = 0x01, 0x02, 0x03
TYPY = {TYP_STATUS: "STATUS", TYP_ALARM: "ALARM", TYP_ZMIANA: "ZMIANA"}
FLAGA_OTWARTE, FLAGA_SABOTAZ, FLAGA_RUCH = 0x01, 0x02, 0x04


class BladRamki(ValueError):
    pass


def podpis(klucz, dane8):
    return hmac.new(klucz, dane8, hashlib.sha256).digest()[:4]


def zbuduj(klucz, id_wezla, typ, nr, miejsca_bity, flagi, bateria):
    dane = struct.pack(">HBBHBB", id_wezla, typ, nr & 0xFF, miejsca_bity & 0xFFFF, flagi & 0xFF, bateria & 0xFF)
    return dane + podpis(klucz, dane)


def rozbierz(klucz, ramka):
    """Zwraca słownik z polami ramki. Rzuca BladRamki przy złej długości lub podpisie."""
    if len(ramka) != DLUGOSC:
        raise BladRamki(f"zła długość: {len(ramka)} B zamiast {DLUGOSC}")
    dane, pod = ramka[:8], ramka[8:]
    if not hmac.compare_digest(podpis(klucz, dane), pod):
        raise BladRamki("zły podpis")
    id_wezla, typ, nr, miejsca, flagi, bateria = struct.unpack(">HBBHBB", dane)
    if typ not in TYPY:
        raise BladRamki(f"nieznany typ 0x{typ:02X}")
    return {
        "id": id_wezla,
        "typ": TYPY[typ],
        "nr": nr,
        "miejsca_bity": miejsca,
        "otwarte": bool(flagi & FLAGA_OTWARTE),
        "sabotaz": bool(flagi & FLAGA_SABOTAZ),
        "ruch": bool(flagi & FLAGA_RUCH),
        "bateria": None if bateria == 255 else bateria,
    }


def bity_na_liste(bity, liczba):
    """0b101 -> [1, 0, 1, 0, ...] (miejsce 1 jako pierwsze)"""
    return [(bity >> i) & 1 for i in range(liczba)]


def nowszy_numer(nr, poprzedni):
    """Czy nr jest nowszy od poprzedniego (z przekręceniem licznika 255 -> 0).
    Równy = powtórzenie, 'starszy' = możliwe odtworzenie starej ramki (atak)."""
    if poprzedni is None:
        return True
    return 1 <= (nr - poprzedni) % 256 <= 127


if __name__ == "__main__":
    import config
    r = zbuduj(config.LORA_KLUCZ, config.LORA_ID_C, TYP_ALARM, 7, 0b00000101, FLAGA_OTWARTE, 255)
    print("ramka:", r.hex().upper(), f"({len(r)} B)")
    print("pola :", rozbierz(config.LORA_KLUCZ, r))
    zla = bytearray(r); zla[4] ^= 0xFF
    try:
        rozbierz(config.LORA_KLUCZ, bytes(zla))
    except BladRamki as e:
        print("zmieniona ramka ->", e)
    assert nowszy_numer(0, 255) and not nowszy_numer(7, 7) and not nowszy_numer(5, 7)
    print("OK")
