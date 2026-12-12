# ReelCheck

Lokalny panel do sprawdzania wypowiedzi z rolek i komentarzy. Przepisuje dźwięk na tekst, porównuje zdania z oficjalnymi danymi i przy rozstrzygnięciu pokazuje źródło. Na razie rozstrzyga sam tylko zdania o inflacji w Polsce i stolicach państw UE. Przy innych tematach pisze **Brak rozstrzygnięcia** i pomaga poszukać publikacji.

<img src="docs/panel.png" width="720" alt="Panel ReelCheck z dwoma wynikami. „Stolicą Holandii jest Haga” jest sprzeczne z danymi, bo stolicą jest Amsterdam. „W Polsce w 2022 roku inflacja wyniosła 16,6%” zależy od miary: to odczyt za grudzień, a średnia roczna to 14,4%.">

Pierwsza wersja działa na komputerze z Windows i przeglądarką Chromium. Rozszerzenie i wersja WWW używają tego samego panelu oraz lokalnego serwera. Konto Meta ani klucze API nie są potrzebne.

## Instalacja

1. Zainstaluj [uv](https://docs.astral.sh/uv/).
2. Pobierz repozytorium przez `git clone https://github.com/danieloza/reelcheck.git` albo **Code → Download ZIP** i rozpakuj je.
3. Uruchom [Instaluj.cmd](Instaluj.cmd). Instalator tworzy środowisko Python 3.12 w `.venv` i pobiera [Whisper small](https://huggingface.co/Systran/faster-whisper-small) do `.models` (ok. 486 MB plus zależności). Sprawdza sumy SHA-256.
4. Uruchom [Start.cmd](Start.cmd). Panel otworzy się w przeglądarce pod adresem `http://127.0.0.1:8791/`. Zostaw okno serwera otwarte. Kolejne uruchomienie skorzysta z działającej instancji.

Do porównań AI potrzebna jest lokalna [Ollama](https://ollama.com/) z modelem `qwen3.5:4b`. Jeżeli go brakuje, pobierz go przez `ollama pull qwen3.5:4b`. Serwer sam nie pobiera modeli. Bez Ollamy reszta panelu działa normalnie.

Po kliknięciu statusu u góry panelu zobaczysz, które modele są dostępne. W razie braku pamięci zamknij niepotrzebne programy. Zamknięcie okna serwera lub Ctrl+C wyłącza usługę uruchomioną z pliku Start.cmd.

## Wypróbuj

1. W panelu kliknij **Sprawdź nagranie testowe**. Próbka to 14 sekund polskiej mowy wygenerowanej w Windows głosem Microsoft Paulina. Whisper przepisuje ją od początku. Można odsłuchać fragment, klikając jego czas.
2. Kliknij **Sprawdź komentarz do tego zdania** pod pierwszym wynikiem i wpisz „Czyli ceny spadły o 7,8%.”. ReelCheck pokaże różnicę między zmianą tempa inflacji a zmianą cen.
3. Spróbuj też wpisać „Ziemia jest płaska.”. Po analizie sprawdź hasło i kliknij **Szukaj**. Otwórz wybraną publikację albo kliknij **Porównaj z tym fragmentem** (wymaga Ollamy). Omawiaj tylko wypowiedź, którą faktycznie zawiera źródło.

## Dodanie rozszerzenia do przeglądarki

1. W pasku adresu Chrome wpisz `chrome://extensions`. W Edge odpowiednia strona to `edge://extensions`.
2. Włącz **Tryb programisty** i kliknij **Załaduj rozpakowane**.
3. Wskaż folder [extension](extension/) z plikiem manifest.json. Przypnij ikonę ReelCheck.
4. Otwórz wybraną rolkę, zatrzymaj na początku i włącz dźwięk. Kliknij ikonę na pasku przeglądarki. W panelu wybierz **Nagraj kartę**, odtwórz rolkę i kliknij **Zatrzymaj** przed powtórką, przewinięciem lub reklamą. Nagranie obejmuje cały dźwięk karty od chwili kliknięcia. Sprawdź słowa i liczby, a potem wybierz **Sprawdź wypowiedzi**.
5. Otwórz komentarze. W panelu wybierz **Komentarz → Wskaż komentarz na stronie** i kliknij podświetlony tekst. Esc anuluje wybór. Alternatywnie użyj menu prawego przycisku na zaznaczeniu albo wklej tekst. Przed analizą sprawdź, czy pole „Co padło w rolce?” odnosi się do tej samej dyskusji. Możesz je wyczyścić.
6. Po zmianie karty ponownie kliknij ikonę rozszerzenia na właściwej stronie. Po aktualizacji plików kliknij ikonę przeładowania na stronie rozszerzeń.

Rozszerzenie było testowane w Chromium z izolowanym profilem i własną stroną testową. Rzeczywisty układ Instagrama może utrudnić wskazanie komentarza. Edge i zalogowane konto na Instagramie wymagają oddzielnej próby. To narzędzie do przeglądarki na komputerze. Nie publikuje komentarzy, nie działa w aplikacji mobilnej i nie obsługuje DM ani wzmianek.

Wersja WWW działa bez instalowania rozszerzenia. Otwórz rolkę w innej karcie, a przy udostępnianiu wybierz tę kartę wraz z dźwiękiem. Użyj przycisku zatrzymania w przeglądarce albo wróć do panelu. Możesz też wskazać lokalny plik lub wkleić tekst.

## Co dokładnie sprawdza

- Whisper small działa na CPU w trybie int8. Przyjmuje WebM, MP4, M4A, WAV, MP3, AAC, Ogg i FLAC do 32 MiB i 180 sekund. Język polski, angielski lub wykrywanie automatyczne. Znaczniki czasu wskazują początek segmentu Whisper. Edycja tekstu wyłącza przypisanie znaczników do zdań.
- Reguły dla wybranych polskich zdań rozpoznają wskaźnik roczny dla Polski, zmiany tempa wzrostu cen i cen oraz obecne stolice 27 państw UE. Korzystają z [tabeli GUS](https://stat.gov.pl/obszary-tematyczne/ceny-handel/wskazniki-cen/wskazniki-cen-towarow-i-uslug-konsumpcyjnych-pot-inflacja-/roczne-wskazniki-cen-towarow-i-uslug-konsumpcyjnych/) za lata 1950–2025 oraz [profili państw UE](https://european-union.europa.eu/principles-countries-history/eu-countries_pl) sprawdzonych 12 grudnia 2026 r. Dane są lokalną kopią i wymagają ręcznej aktualizacji. Proste wyrażenia subiektywne są oznaczane jako opinia.
- „Inflacja w 2022 roku” może oznaczać średnią roczną (14,4%) albo odczyt za wybrany miesiąc rok do roku (16,6% w grudniu). Dlatego liczby porównujemy też z [miesięczną tabelą GUS](https://stat.gov.pl/obszary-tematyczne/ceny-handel/wskazniki-cen/wskazniki-cen-towarow-i-uslug-konsumpcyjnych-pot-inflacja-/miesieczne-wskazniki-cen-towarow-i-uslug-konsumpcyjnych-od-1982-roku/) za lata 1982–2025. Gdy pasuje tylko ona, wynik brzmi **Zależy od miary** i podaje miesiąc. **Sprzeczne z danymi** oznacza, że nie pasuje żadna. Zaokrąglenie do pełnych procentów nie jest błędem.
- Dla innych tematów wynik początkowy zwykle brzmi **Brak rozstrzygnięcia**. Użyj wyszukiwarki lub wklej fragment publikacji. Wyniki Demagoga to linki do lektury. Jeśli żaden tytuł w Demagogu nie pasuje do całego hasła, ReelCheck pyta o każde jego słowo osobno i wyżej stawia artykuły ze słowami rzadkimi. Przy części wyników pokazujemy wstęp z polskiej Wikipedii z linkiem do artykułu i historii jego autorów ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)). Trafienie na liście nie stanowi dowodu.
- Opcjonalny Qwen 3.5 4B porównuje treść zdania z wybranym fragmentem, kontekstem rolki lub wklejonym źródłem. Dostaje do 3500 znaków i pierwsze 40 zdań materiału. Model najpierw pisze uzasadnienie, potem wskazuje numer zdania, a serwer pobiera cytat z tekstu. Bez rozstrzygnięcia nie ma cytatu, a fragment, w którym brakuje liczby z wypowiedzi, nie może jej potwierdzić. Interpretacja modelu może być błędna, szczególnie przy liczbach, ironii i wyrwanych z kontekstu cytatach. Gdy rozstrzygnęła lokalna tabela, porównania AI nie pokazujemy. To nie jest automatyczna ocena wiarygodności całego nagrania, obrazu ani autora.

## Prywatność

Serwer nasłuchuje na `127.0.0.1:8791`. Rozszerzenie korzysta z uprawnień do panelu bocznego, menu kontekstowego, nagrania karty i chwilowego wskazania konkretnego tekstu po kliknięciu użytkownika. Nie odpytuje prywatnych API Instagrama. Z okna udostępniania wersji WWW do rejestratora trafia wyłącznie ścieżka audio. Plik wideo wybrany z dysku trafia w całości do lokalnego dekodera.

Aplikacja nie prowadzi historii i nie zapisuje materiałów na dysku. W menu **?** można usunąć materiał z panelu. Serwer wywołuje lokalną Ollamę na porcie 11434. Kliknięcie **Szukaj** przekazuje widoczne hasło do Demagoga i polskiej Wikipedii, a przy braku trafnych wyników również jego pojedyncze słowa (do sześciu). Usuń dane prywatne przed wysłaniem. Linki do publikacji otwierają strony zewnętrzne. Nie wystawiaj serwera do sieci.

## Testy

Polecenia w PowerShell w katalogu projektu. Testy Pythona korzystają z lokalnego modelu, jeśli jest dostępny. Testy Chromium wymagają działającego serwera, Node.js i Playwright Chromium.

```powershell
uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check server tests scripts
npm install --no-save --package-lock=false playwright
npx playwright install chromium
node tests/ui.cjs
node tests/extension.cjs
```

Jeśli Playwright jest zainstalowany poza projektem, zmienna `PLAYWRIGHT_CORE` może wskazywać jego katalog `playwright-core`. Opcjonalne `node tests/ui.cjs --live` sprawdza dostęp do obu serwisów na haśle „Ziemia płaska” i porównuje fragment w lokalnej Ollamie. Wyniki wyszukiwarki i dostępność zewnętrznych usług mogą się zmieniać.
