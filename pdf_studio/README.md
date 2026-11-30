# CRN PDF Studio

Lettore ed editor PDF per Windows, in stile Adobe Acrobat. Scritto in Python con
[PyMuPDF](https://pymupdf.readthedocs.io/) (motore MuPDF) e Qt (PySide6).

![Schermata](assets/screenshot.png)

## Funzioni

**Lettura**
- Visualizzazione a scorrimento continuo, zoom (Ctrl+rotellina, adatta larghezza/pagina)
- Miniature delle pagine, più documenti aperti in schede
- Ricerca nel testo (Ctrl+F, Invio = successivo, Maiusc+Invio = precedente)
- Selezione del testo come in Acrobat: trascina sul testo, doppio/triplo clic per parola/riga,
  Ctrl+A e Ctrl+C; clic destro per copiare, evidenziare o cercare la selezione
- Apre anche immagini, XPS, EPUB (convertiti in PDF); trascinamento dei file sulla finestra
- Documenti protetti da password, file recenti
- Stampa con anteprima del foglio: scelta pagine (intervalli, pari/dispari, miniature selezionate),
  adatta/dimensioni reali/scala, rotazione automatica, fronte-retro, copie, bianco e nero;
  stampa a poster delle tavole grandi su più fogli (sovrapposizione, linee di taglio, sigle)

**Modifica del testo esistente**
- Strumento *Modifica testo*: clic su un paragrafo e si scrive direttamente sulla pagina, come in Word;
  il testo va a capo da solo e mantiene allineamento (anche giustificato) e interlinea
- Usa il font originale: quello incorporato nel PDF, oppure lo stesso font installato in Windows
  (Arial, Calibri, Times…); solo se manca usa il più simile, sempre incorporato nel file
- Maiusc+clic: modifica di una singola riga con scelta di carattere, dimensione e colore
- **Trova e sostituisci** in tutto il documento (Ctrl+H), mantenendo lo stile del testo

**File firmati digitalmente (.p7m)**
- Apre i file CAdES `.p7m` (anche con più firme annidate, formato DER, PEM o Base64)
- Mostra i firmatari (nome, codice fiscale, certificatore, data della firma) e verifica che il
  documento non sia stato modificato dopo la firma
- Se il contenuto non è un PDF (es. fattura XML) lo estrae e lo salva

**Stampante virtuale «CRN PDF»**
- Installata insieme al programma: da Word, Excel, AutoCAD, programmi di calcolo, browser… si sceglie
  *Stampa* → stampante **CRN PDF** e si ottiene un PDF con testo selezionabile
- Il PDF si apre subito in CRN PDF Studio ed è salvato in `Documenti\CRN PDF Studio\Stampe`
- Il programma resta attivo nell'area di notifica (accanto all'orologio) per ricevere le stampe e
  può avviarsi con Windows; gestione da *File → Stampante virtuale «CRN PDF»*

**Esportazione in DXF (CAD)**
- *File → Esporta → Esporta in DXF*: i disegni vettoriali (piante, tavole, schemi) diventano un DXF
  per AutoCAD, BricsCAD, DraftSight, LibreCAD, QCAD
- Linee, polilinee, curve (spline), cerchi, retini pieni, linee tratteggiate, spessori e colori;
  i testi restano testi modificabili
- Mantiene i layer del PDF creati dal programma CAD; altrimenti raggruppa per colore
- Scala del disegno (es. 1:100) e unità (mm, cm, m): le misure nel DXF sono quelle reali
- Le pagine scansionate (immagini) non contengono linee e vengono segnalate

**PDF/A**
- *File → Salva come PDF/A*: PDF/A-1b, 2b (consigliato) e 3b tramite Ghostscript, incluso nell'installer
- Riconosce i file PDF/A aperti (indicato nella barra di stato)

**Assistente Claude** — *non attivo nella versione 1.1* (si abilita con `CLAUDE_ENABLED` in `pdfstudio/__init__.py`)
- Domande sul documento: riassunti, estrazione dati, controllo errori, traduzioni
- Modifiche su richiesta: sostituire testo, riscrivere paragrafi, evidenziare, aggiungere note,
  compilare moduli, ruotare o eliminare pagine — tutte annullabili con Ctrl+Z
- Richiede una chiave API di Anthropic (console.anthropic.com), salvata nel Gestore credenziali
  di Windows; il documento viene inviato ad Anthropic solo quando si usa l'assistente

**Commenti e disegno** (barra a sinistra)
- Aggiungi testo (nel contenuto della pagina o come commento modificabile)
- Evidenzia, sottolinea, barra il testo; note adesive
- Disegno a mano libera, rettangoli, ellissi, linee, frecce (colore e spessore regolabili)
- Inserimento immagini e **firma** (disegnata, digitata o da immagine)
- Bianchetto, **oscuramento definitivo** (redazione) del contenuto, ritaglio pagina
- Gomma per eliminare commenti/disegni; doppio clic con la mano per modificare un commento
- **Moduli compilabili**: campi evidenziati, scrittura diretta nel campo, Tab per il successivo, caselle,
  pulsanti di scelta ed elenchi; moduli XFA ibridi compilabili, avviso per quelli XFA dinamici
- Annulla/Ripeti (Ctrl+Z / Ctrl+Y)

**Pagine**
- Ruota, elimina, duplica, inserisci pagina vuota o pagine da altro PDF/immagini
- Riordina trascinando le miniature (selezione multipla con Ctrl/Maiusc)
- Estrai pagine, dividi il documento, unisci più file
- Ritaglia pagine: margini in mm o rimozione automatica dei bordi bianchi, su più pagine, con anteprima

**Creazione ed esportazione**
- Nuovo PDF vuoto (A4, A3, A5, Lettera…), PDF da immagini, unione di file
- Filigrana, numeri di pagina, proprietà/metadati
- Protezione con password (AES 256 bit) e rimozione protezione
- Riduzione della dimensione del file
- Esporta come immagini PNG/JPG, testo, Word (.docx)
- OCR per documenti scansionati (richiede [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki))

## Avvio dai sorgenti

```bat
cd pdf_studio
py -3 -m pip install -r requirements.txt
py -3 main.py [file.pdf]
```

## Creare l'eseguibile per Windows

1. Installare Python 3.10+ per Windows.
2. Eseguire `build_windows.bat` → crea `dist\CRNPDFStudio\CRNPDFStudio.exe` (cartella portabile).
3. (Facoltativo) Aprire `installer.iss` con [Inno Setup 6](https://jrsoftware.org/isinfo.php) e compilare:
   si ottiene `dist\CRNPDFStudio-Setup-1.0.0.exe`, con collegamenti nel menu Start e
   associazione facoltativa dei file `.pdf`.

In alternativa, il workflow GitHub Actions `.github/workflows/pdf-studio-windows.yml` compila
automaticamente eseguibile e installer su Windows a ogni push: si scaricano dalla sezione
*Actions → ultima esecuzione → Artifacts*.

## Test

```bash
python -m pytest -q tests
```

## Struttura

| File | Contenuto |
|---|---|
| `pdfstudio/document.py` | Tutte le operazioni sul PDF (senza interfaccia), annulla/ripeti |
| `pdfstudio/viewer.py` | Visualizzatore pagine e gestione degli strumenti col mouse |
| `pdfstudio/thumbnails.py` | Pannello miniature con riordino |
| `pdfstudio/textedit.py` | Modifica del testo esistente: paragrafi, righe, trova e sostituisci, scelta dei font |
| `pdfstudio/p7m.py` | Lettura e verifica dei file firmati .p7m |
| `pdfstudio/dxf_export.py` | Esportazione dei disegni vettoriali in DXF |
| `pdfstudio/pdfa.py` | Conversione e controllo PDF/A (Ghostscript) |
| `pdfstudio/assistant.py` | Strumenti e conversazione dell'assistente Claude |
| `pdfstudio/assistant_panel.py` | Pannello laterale dell'assistente |
| `pdfstudio/dialogs.py` | Finestre di dialogo (testo, firma, filigrana, password…) |
| `pdfstudio/mainwindow.py` | Finestra principale, menu e barre degli strumenti |

## Licenza

PyMuPDF/MuPDF e Ghostscript (incluso per il PDF/A) sono distribuiti con licenza **AGPL-3.0**: va bene per uso personale e
interno, ma per distribuire o vendere il programma a terzi come software chiuso serve una
licenza commerciale di Artifex (oppure rilasciare il codice sotto AGPL).
