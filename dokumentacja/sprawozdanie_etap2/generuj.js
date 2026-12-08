const fs = require("fs");
const {
  Document, Packer, Paragraph, TextRun, ImageRun, Table, TableRow, TableCell,
  AlignmentType, HeadingLevel, WidthType, ShadingType, BorderStyle, LevelFormat,
  Footer, PageNumber, ExternalHyperlink,
} = require("docx");

const FONT = "Aptos";
const IMG = "./img/";
const SZER = 9026;
// ---------- pomocnicze ----------
const p = (text, opts = {}) => new Paragraph({ spacing: { after: 120 }, ...opts, children: runs(text) });
function runs(text) {
  // **pogrubienie**, `kod`, [[DO UZUPEŁNIENIA]] (żółte)
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\[\[[^\]]+\]\])/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun(text.slice(last, m.index)));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), bold: true }));
    else if (t.startsWith("`")) out.push(new TextRun({ text: t.slice(1, -1), font: "Consolas", size: 20 }));
    else out.push(new TextRun({ text: t.slice(2, -2), highlight: "yellow" }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun(text.slice(last)));
  return out;
}
const h1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const h2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const li = (t) => new Paragraph({ numbering: { reference: "kropki", level: 0 }, spacing: { after: 60 }, children: runs(t) });

let nrRys = 0, nrTab = 0;
function rysunek(plik, szerPx, podpis) {
  const { width, height } = require("child_process")
    .execSync(`python3 -c "from PIL import Image; im=Image.open('${IMG + plik}'); print(im.width, im.height)"`)
    .toString().trim().split(" ").reduce((a, v, i) => (i ? { ...a, height: +v } : { width: +v }), {});
  const w = szerPx, h = Math.round((height * szerPx) / width);
  nrRys++;
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 }, keepNext: true,
      children: [new ImageRun({ type: plik.endsWith(".jpg") ? "jpg" : "png", data: fs.readFileSync(IMG + plik),
        transformation: { width: w, height: h }, altText: { title: podpis, description: podpis, name: plik } })] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 200 },
      children: [new TextRun({ text: `Rysunek ${nrRys}. ${podpis}`, italics: true, size: 20 })] }),
  ];
}
const ram = { style: BorderStyle.SINGLE, size: 4, color: "BFBFBF" };
const ramki = { top: ram, bottom: ram, left: ram, right: ram };
function tabela(naglowki, wiersze, proporcje, podpis) {
  const suma = proporcje.reduce((a, b) => a + b, 0);
  const kol = proporcje.map((x) => Math.floor((x * SZER) / suma));
  kol[kol.length - 1] += SZER - kol.reduce((a, b) => a + b, 0);
  const kom = (t, i, nag) => new TableCell({
    width: { size: kol[i], type: WidthType.DXA }, borders: ramki,
    shading: nag ? { fill: "DCE6F1", type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    children: [new Paragraph({ children: nag ? [new TextRun({ text: t, bold: true, size: 20 })] : runs(t).map(r => r) , style: "tab" })],
  });
  nrTab++;
  return [
    new Table({ width: { size: SZER, type: WidthType.DXA }, columnWidths: kol,
      rows: [new TableRow({ tableHeader: true, children: naglowki.map((t, i) => kom(t, i, true)) }),
        ...wiersze.map((w) => new TableRow({ children: w.map((t, i) => kom(t, i, false)) }))] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 80, after: 200 },
      children: [new TextRun({ text: `Tabela ${nrTab}. ${podpis}`, italics: true, size: 20 })] }),
  ];
}

// ---------- treść ----------


const kod = (linie) => linie.map((l, i) => new Paragraph({
  spacing: { after: 0, before: i === 0 ? 80 : 0 }, shading: { fill: "F2F2F2", type: ShadingType.CLEAR, color: "auto" },
  indent: { left: 200, right: 200 },
  children: [new TextRun({ text: l || " ", font: "Consolas", size: 17 })] }));
const odstep = () => new Paragraph({ spacing: { after: 120 }, children: [] });

const REPO = "https://github.com/Blazejek0/PBL3_Rowerownia";

const tresc = [
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 },
    children: [new TextRun({ text: "Inteligentna rowerownia - system kontroli dostępu i monitorowania stojaków", bold: true, size: 32 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 },
    children: [new TextRun({ text: "Sprawozdanie - Etap 2: Implementacja rozwiązania", size: 26 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 360 },
    children: [new TextRun({ text: "Grupa 1 - Błażej Marczuk, Igor Reszka, Kacper Grębosz · wersja robocza, stan na 8.12.2026", size: 20, color: "595959" })] }),

  p("Sprawozdanie podsumowuje realizację prototypu w odniesieniu do założeń z etapu 1: listę zrealizowanych funkcjonalności, architekturę systemu (sprzęt, oprogramowanie, interfejsy, konfiguracja sieci) oraz sposób przekazania kodu. Zgodnie z ustaleniami z prowadzącym nacisk położono na działanie systemu, konfigurację i skalowalność; pomiary przewidziane są w etapie 3. Fragmenty oznaczone na żółto są do uzupełnienia po zakończeniu prac nad modułami."),

  // ------------------------------------------------------------------ 1
  h1("1. Zrealizowane funkcjonalności"),
  p("Tabela 1 zestawia funkcje F1-F9 zaplanowane w etapie 1 (rozdz. 6) z ich realizacją w prototypie."),
  ...tabela(["Funkcja (etap 1)", "Realizacja w prototypie", "Stan"], [
    ["F1. Kontrola dostępu", "karta RFID (RC522) w rowerowni A; decyzję `otworz` / `odmowa` podejmuje lokalnie brama na podstawie listy kart synchronizowanej z serwerem; zworę zastępują diody (zielona - otwarcie, czerwona - odmowa)", "brama: działa (test z symulatorem węzła); węzeł A: [[Igor]]"],
    ["F2. Stan drzwi", "kontaktron w wiacie C, przycisk w rowerowniach A i B; alarmy `otwarcie_bez_karty` (A), `wiata_otwarta` (C) i `drzwi_otwarte_dlugo` (każda rowerownia)", "wiata C: działa na sprzęcie; A, B: brama gotowa, węzły [[Igor]]; alarm `drzwi_otwarte_dlugo` (drzwi otwarte > 60 s): działa na sprzęcie (wiata C, alarm po 64 s)"],
    ["F3. Zajętość miejsc", "kamera z YOLO w rowerowni A; w wiacie C mapa 8 miejsc w ramce LoRa (przycisk symulujący zajęcie)", "brama i wiata C: działa; kamera: [[Kacper]]"],
    ["F4. Rezerwacje", "aplikacja na serwerze", "[[Kacper]]"],
    ["F5. Wykrywanie kradzieży", "otwarcie bez karty (A), otwarcie wiaty (C), sabotaż obudowy węzła C (przycisk), ruch z PIR i zdjęcie przy alarmie (A)", "A, C: brama i odbiornik działają; sabotaż: sprawdzony w odbiorniku, przycisk na ESP32 [[do testu]]; PIR i zdjęcie: [[Kacper]]"],
    ["F6. Podgląd z kamery", "zdjęcie JPEG wysyłane automatycznie po alarmie w A", "[[Kacper]]"],
    ["F7. Aplikacja webowa", "strona na serwerze: wolne miejsca, stan drzwi, węzły, alarmy, zarządzanie kartami", "[[Kacper]]"],
    ["F8. Powiadomienia", "osobny program na serwerze: e-mail do operatora (SMTP) dla każdego alarmu; SMS pominięty (wymaga umowy z operatorem lub płatnej bramki); potwierdzenia rezerwacji razem z F4", "alarmy: działa (test z testowym serwerem pocztowym); uruchomienie na serwerze [[do zrobienia]]; rezerwacje: [[Kacper]]"],
    ["F9. Diagnostyka", "status każdego węzła (Wi-Fi co 60 s, LoRa co 5 min), Last Will `offline`, brak statusu przez 3 min (LoRa 15 min) - alarm `wezel_offline`", "brama i odbiornik: działa (test z symulatorem); węzły ESP32: [[Igor]]"],
  ], [2.2, 5.2, 3.2], "Funkcjonalności z etapu 1 i ich realizacja"),

  // ------------------------------------------------------------------ 2
  h1("2. Architektura systemu"),
  h2("2.1. Prototyp a architektura z etapu 1"),
  p("Prototyp zachowuje architekturę z etapu 1: trzy typy rowerowni (A - Ethernet i Wi-Fi, B - Wi-Fi mesh, C - LoRa), bramę jako węzeł agregujący w rowerowni A i serwer połączony z bramą tunelem VPN. Ze względu na dostępny sprzęt część elementów uproszczono (Tabela 2); format danych i ścieżka komunikacji pozostają takie same jak w wariancie docelowym."),
  ...rysunek("architektura.png", 600, "Architektura prototypu (stan na 8.12.2026)"),
  ...tabela(["Element", "Etap 1 (wariant docelowy)", "Prototyp"], [
    ["Serwer", "VPS: broker, baza, aplikacja, WireGuard", "Raspberry Pi 4 nr 3 w sieci laboratorium, ta sama konfiguracja"],
    ["Rowerownia A", "RFID + zwora, kontaktron, kamera, PIR, brama", "RC522 + diody zamiast zwory, przycisk zamiast kontaktronu, kamera + PIR, brama"],
    ["Rowerownia B", "węzeł przez mesh z przekaźnikiem, RFID, kamera", "węzeł ESP32 przez przekaźnik mesh do roota w A, przycisk drzwi; bez RFID i kamery"],
    ["Wiata C", "węzeł LoRa: RFID + zwora, kontaktron, opcjonalnie kamera", "ESP32-S3 + LoRa-E5: kontaktron, przyciski sabotażu i zajęcia miejsca; bez RFID i kamery"],
    ["Bezpieczeństwo MQTT", "TLS (8883), hasła, ACL", "bez TLS - sieć IoT odcięta zaporą; docelowo jak w etapie 1"],
  ], [2, 4, 4.5], "Uproszczenia prototypu względem architektury z etapu 1"),

  h2("2.2. Architektura oprogramowania"),
  p("Podział na moduły jest taki jak w Tabeli 13 sprawozdania z etapu 1. Moduły różnych węzłów komunikują się wyłącznie przez tematy MQTT i ramkę LoRa, opisane we wspólnym dokumencie `KONTRAKT.md` (wersja 1.2)."),
  li("**Brama (Python, RPi 4 nr 1):** osobne wątki - komunikacja MQTT, logika (kontrola dostępu, alarmy, stan rowerowni), odbiór LoRa z portu szeregowego, pilnowanie węzłów i cykliczna publikacja stanu. Wątki wymieniają dane przez kolejkę (rozdz. 13.4 etapu 1). Przekazanie danych na serwer z buforem realizuje most Mosquitto."),
  li("**Węzeł wiaty C (C++/Arduino, ESP32-S3):** pętla główna z odczytem wejść (filtr drgań styków), budowa i podpis ramki (HMAC-SHA256), sterowanie modułem LoRa-E5 komendami AT; numer ramki zapisywany w pamięci nieulotnej."),
  li("**Węzły ESP32 A i B (C, ESP-IDF):** zadania FreeRTOS - RFID, sieć i MQTT, wiadomości kontrolne; kontaktron obsługiwany przerwaniem; ESP-WIFI-MESH ze stałym rootem w węźle A. [[Igor - uzupełnić]]"),
  li("**Węzeł wizyjny (Python, RPi 4 nr 2):** przechwytywanie obrazu, detekcja YOLO w osobnym procesie, przypisanie do stref miejsc, PIR, zdjęcie przy alarmie. [[Kacper - uzupełnić]]"),
  li("**Serwer (Python):** broker, baza danych i aplikacja www [[Kacper - uzupełnić]]; obok działa niezależny program powiadomień (F8), który słucha alarmów na brokerze."),
  p("Każdy moduł można uruchomić i sprawdzić bez pozostałych: wspólny folder zawiera symulatory bramy, węzłów i modułu LoRa oraz walidator, który sprawdza temat i format każdej wiadomości na brokerze."),

  h2("2.3. Interfejsy"),
  p("Tematy MQTT mają strukturę `rowerownia/<rowerownia>/<obszar>/...`; wiadomości są w formacie JSON. Tabela 3 przedstawia tematy używane w prototypie (rozszerzenie Tabeli 14 z etapu 1)."),
  ...tabela(["Temat", "Nadawca → odbiorca", "QoS / retained"], [
    ["`rowerownia/A/rfid/odczyt`", "węzeł drzwiowy A → brama", "1"],
    ["`rowerownia/A/rfid/decyzja`", "brama → węzeł drzwiowy A", "1"],
    ["`rowerownia/<R>/drzwi/stan`", "węzły drzwiowe A, B, odbiornik LoRa (C) → brama", "1"],
    ["`rowerownia/A/ruch`", "węzeł wizyjny → brama", "1"],
    ["`rowerownia/<R>/miejsca`", "węzeł wizyjny (A), odbiornik LoRa (C) → brama, serwer", "0 / tak"],
    ["`rowerownia/<R>/alarm`", "brama → serwer, węzeł wizyjny", "1"],
    ["`rowerownia/<R>/wezel/<ID>/status`", "każdy węzeł → brama (Last Will `offline`)", "1 / tak"],
    ["`rowerownia/A/konfig/karty`", "serwer → brama", "1 / tak"],
    ["`rowerownia/A/kamera/zdjecie/<id>`", "węzeł wizyjny → serwer", "1"],
    ["`rowerownia/<R>/stan`", "brama → serwer (podsumowanie rowerowni)", "1 / tak"],
  ], [4, 4.5, 1.5], "Tematy MQTT prototypu"),
  p("Łącze LoRa przenosi binarną ramkę o stałej długości 12 B (Tabela 4). Odbiornik w bramie zamienia ją na tematy z Tabeli 3, dzięki czemu reszta systemu nie rozróżnia, którą drogą przyszły dane."),
  ...tabela(["Bajty", "Pole", "Opis"], [
    ["0-1", "ID", "`0x0C01` - węzeł C-lora-01"],
    ["2", "TYP", "STATUS (co 5 min), ALARM (3 nadania z tym samym numerem), ZMIANA"],
    ["3", "NR", "numer kolejny 0-255 - ochrona przed odtworzeniem starej ramki"],
    ["4-5", "MIEJSCA", "mapa zajętości 8 miejsc"],
    ["6-7", "FLAGI, BATERIA", "otwarte / sabotaż / ruch; stan baterii (255 = brak pomiaru)"],
    ["8-11", "PODPIS", "pierwsze 4 B HMAC-SHA256 z bajtów 0-7 (klucz 16 B)"],
  ], [1.2, 2.2, 6], "Ramka LoRa wiaty C"),

  h2("2.4. Konfiguracja sieci"),
  ...tabela(["Sieć / łącze", "Konfiguracja"], [
    ["Wi-Fi IoT rowerowni A", "punkt dostępowy na bramie: SSID `PBL3-IoT`, WPA2, kanał 6 (stały - wymóg ESP-WIFI-MESH), pasmo 2,4 GHz"],
    ["Adresacja IoT", "`192.168.50.0/24`: brama `.1`, węzeł wizyjny `.20` (stały), pozostałe węzły z DHCP bramy"],
    ["Broker MQTT bramy", "Mosquitto 2.0, `192.168.50.1:1883`, dane zapisywane na dysk (persistence)"],
    ["ESP-WIFI-MESH (B)", "kanał 6, stały root w węźle A-drzwi-01, węzeł B przez przekaźnik mesh"],
    ["LoRa (C)", "tryb TEST (bez LoRaWAN), 868,5 MHz, SF9, BW 125 kHz, 14 dBm, CRC; brama odbiera przez LoRa-E5 na USB"],
    ["VPN brama - serwer", "WireGuard, serwer `10.8.0.1`, brama `10.8.0.2`, UDP 51820, tunel zestawia brama (keepalive 25 s); działa - test z komputerem jako serwerem"],
    ["Most MQTT", "Mosquitto bridge na bramie: zdarzenia i stan „out”, `konfig/#` „in”, QoS 1, bufor na czas braku łączności; tematy kart RFID zostają lokalnie; działa, bufor sprawdzony przy zerwaniu tunelu"],
  ], [2.6, 7], "Konfiguracja sieci prototypu"),
  p("Zapora `nftables` na bramie przepuszcza z sieci IoT tylko połączenia z brokerem MQTT oraz DHCP i DNS; przekazywanie ruchu do innych sieci jest zablokowane, więc węzły nie mają dostępu do sieci uczelni ani internetu (Rysunek 2). SSH jest dozwolone z sieci kablowej i z tunelu VPN."),
  ...rysunek("zapora.png", 440, "Reguły zapory na bramie"),

  h2("2.5. Skalowalność"),
  li("**Nowa rowerownia** to kolejna brama z własnym brokerem i dodatkowy klient WireGuard na serwerze; tematy już zawierają identyfikator rowerowni (`rowerownia/<R>/...`), więc serwer i aplikacja nie wymagają zmian."),
  li("**Nowy węzeł** dostaje identyfikator i publikuje w tych samych tematach; brama sama dopisuje go do stanu rowerowni po pierwszym statusie i pilnuje jego obecności."),
  li("**Decyzje lokalne:** kontrola dostępu i alarmy działają w bramie także bez łączności z serwerem; most MQTT buforuje wiadomości do czasu przywrócenia tunelu."),
  li("**Łącze LoRa:** ramka 12 B z identyfikatorem węzła pozwala obsłużyć wiele wiat jednym odbiornikiem; przy SF9 ramka trwa ok. 144 ms, co przy limicie 1 % czasu nadawania mieści się z zapasem."),
  li("**Wspólny kontrakt i walidator** pozwalają rozwijać moduły niezależnie i sprawdzać zgodność przed połączeniem."),

  // ------------------------------------------------------------------ 3
  h1("3. Weryfikacja działania"),
  p("Każdy moduł sprawdzano najpierw z symulatorami, a potem na sprzęcie. Rysunki 3-5 pokazują pełny tor wiaty C: ESP32 z kontaktronem → LoRa → brama → MQTT. Brama przyjmuje ramki STATUS, ZMIANA i ALARM, pomija powtórki alarmu, a walidator potwierdza zgodność wszystkich wiadomości z kontraktem."),
  ...rysunek("stanowisko.jpg", 400, "Stanowisko testowe: brama RPi 4 z LoRa-E5 na USB oraz węzeł wiaty C (ESP32-S3 + LoRa-E5, kontaktron)"),
  ...kod(["Drzwi: zamkniete", "Nadaję ramkę 0C010324000000FF6A0B4758", "  LoRa-E5: +TEST: TX DONE", "Drzwi: OTWARTE",
    "Nadaję ramkę 0C010225000001FF371D682D", "  LoRa-E5: +TEST: TX DONE      (ALARM nadany 3 razy z tym samym numerem)"]),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 80, after: 200 },
    children: [new TextRun({ text: `Wydruk węzła wiaty C (monitor portu szeregowego ESP32)`, italics: true, size: 20 })] }),
  ...rysunek("esp_brama.png", 470, "Brama: odbiór ramek z węzła wiaty C i alarm wiata_otwarta"),
  ...rysunek("esp_walidator.png", 470, "Walidator kontraktu: wiadomości wiaty C na brokerze bramy"),
  p("Rysunek 6 pokazuje alarm `drzwi_otwarte_dlugo` (F2) dla wiaty pozostawionej otwartej oraz ramki STATUS wysyłane przez węzeł wiaty co 5 minut."),
  ...rysunek("f2_brama.png", 470, "Brama: alarm drzwi otwartych zbyt długo i cykliczne ramki STATUS węzła wiaty C"),
  p("Logikę bramy sprawdzono z symulatorem węzłów Igora i Kacpra (Rysunek 7): decyzje dla karty znanej i nieznanej, alarm przy otwarciu drzwi bez karty, aktualizacja miejsc, drzwi B przez mesh i alarm po zaniku węzła."),
  ...rysunek("brama_2.png", 560, "Brama z symulatorem węzłów rowerowni A i B"),
  p("Laptop podłączony do sieci PBL3-IoT otrzymał adres z DHCP bramy i połączył się z brokerem oraz przez SSH (Rysunek 8)."),
  ...rysunek("siec_test.png", 420, "Dostęp do brokera i bramy z sieci PBL3-IoT"),
  h2("3.1. Tunel VPN i most MQTT"),
  p("Do czasu uruchomienia serwera na RPi 4 nr 3 rolę serwera pełnił komputer z Windows (WireGuard i Mosquitto, adres w tunelu `10.8.0.1`), podłączony do sieci PBL3-IoT. Konfiguracja bramy jest taka sama jak docelowa - przy serwerze RPi zmieniają się tylko adres i klucz publiczny serwera. Tunel zestawia brama i podtrzymuje go co 25 s (Rysunek 9)."),
  ...rysunek("vpn_wg_show.png", 470, "Tunel WireGuard na bramie: uzgodnione klucze (handshake) i przesyłane dane"),
  p("Most Mosquitto na bramie przekazuje na serwer zdarzenia i stan wszystkich rowerowni; tematy kart RFID pozostają lokalnie. Test zerwania łączności: przy wyłączonym tunelu brama dalej odbierała ramki z wiaty C i generowała alarmy, a po ponownym włączeniu tunelu most dosłał je na serwer (Rysunek 10 - alarmy z 15:17:40 i 15:17:59 dotarły po przywróceniu tunelu)."),
  ...rysunek("vpn_bufor.png", 470, "Broker serwera: alarmy wiaty C dostarczone po przywróceniu tunelu"),
  p("Zrzuty z programu Wireshark potwierdzają, że ruch między bramą a serwerem jest szyfrowany: w sieci Wi-Fi widać wyłącznie pakiety WireGuard (UDP 51820) z nieczytelną zawartością (Rysunek 11), natomiast wewnątrz tunelu - wiadomości MQTT z potwierdzeniami QoS 1 (Rysunek 12)."),
  ...rysunek("vpn_wireshark_wifi.png", 600, "Wireshark, sieć Wi-Fi: wyłącznie zaszyfrowane pakiety WireGuard"),
  ...rysunek("vpn_wireshark_tunel.png", 600, "Wireshark, interfejs tunelu: wiadomości MQTT (Publish / Publish Ack) między bramą a serwerem"),
  p("[[Do uzupełnienia: węzły ESP32 A i B oraz mesh (Igor), węzeł wizyjny i strona (Kacper), uruchomienie na serwerze RPi 4 nr 3.]]"),

  // ------------------------------------------------------------------ 4
  h1("4. Kod źródłowy"),
  new Paragraph({ spacing: { after: 120 }, children: [
    new TextRun("Kod znajduje się w repozytorium "),
    new ExternalHyperlink({ link: REPO, children: [new TextRun({ text: REPO, style: "Hyperlink", color: "0563C1", underline: {} })] }),
    new TextRun(" [[ustalić dostęp dla prowadzącego: repozytorium publiczne, zaproszenie albo archiwum ZIP]]."),
  ] }),
  ...tabela(["Folder", "Zawartość", "Autor"], [
    ["`wspolne/`", "kontrakt (tematy, wiadomości, ramka LoRa), konfiguracja, symulatory, walidator", "wspólne"],
    ["`brama/`", "program bramy z odbiornikiem LoRa, konfiguracja Wi-Fi, brokera, zapory i VPN", "Błażej Marczuk"],
    ["`wezly/wiata_C/`", "węzeł LoRa wiaty C (ESP32-S3)", "Błażej Marczuk"],
    ["`wezly/drzwi_A/`, `wezly/B/`", "węzeł drzwiowy A z rootem mesh, węzeł rowerowni B (ESP-IDF)", "Igor Reszka"],
    ["`wezly/wizja/`, `serwer/aplikacja/`", "węzeł wizyjny (YOLO), serwer i aplikacja www", "Kacper Grębosz"],
    ["`serwer/powiadomienia/`", "powiadomienia e-mail (F8)", "Błażej Marczuk"],
    ["`narzedzia/`", "nadajnik i podsłuch LoRa do testów", "Błażej Marczuk"],
  ], [2.6, 5.5, 2], "Struktura repozytorium"),

  // ------------------------------------------------------------------ 5
  h1("5. Scenariusz demonstracji"),
  li("Karta w rowerowni A → zielona dioda → otwarcie i zamknięcie drzwi → brak alarmu."),
  li("Drzwi A otwarte bez karty → alarm na stronie, po chwili ze zdjęciem z kamery."),
  li("Rower wstawiony w strefę → liczba wolnych miejsc na stronie maleje."),
  li("Drzwi w rowerowni B → zdarzenie dociera przez mesh i root A-drzwi-01."),
  li("Otwarcie wiaty C (kontaktron) → alarm LoRa na stronie, z RSSI i SNR w statusie węzła."),
  li("Odłączenie węzła ESP32 → alarm `wezel_offline` na stronie."),
  li("Cały ruch do serwera idzie tunelem WireGuard (`wg show`, w Wiresharku tylko UDP 51820)."),
];

const doc = new Document({
  creator: "Grupa 1", title: "Sprawozdanie etap 2 - Inteligentna rowerownia",
  styles: {
    default: { document: { run: { font: FONT, size: 22 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 30, bold: true, color: "1F3864" }, paragraph: { spacing: { before: 360, after: 160 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 25, bold: true, color: "2F5496" }, paragraph: { spacing: { before: 240, after: 120 }, keepNext: true, outlineLevel: 1 } },
      { id: "tab", name: "Tabela tekst", basedOn: "Normal", run: { font: FONT, size: 20 }, paragraph: { spacing: { after: 0 } } },
    ],
  },
  numbering: { config: [{ reference: "kropki", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
    style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] }] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1418, bottom: 1418, left: 1440, right: 1440 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
      children: [new TextRun({ children: [PageNumber.CURRENT], size: 18, color: "7F7F7F" })] })] }) },
    children: tresc,
  }],
});
Packer.toBuffer(doc).then((b) => { fs.writeFileSync("./Sprawozdanie_etap2_Grupa1_robocze.docx", b); console.log("ok"); });
