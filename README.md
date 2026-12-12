# Passafile

**Passa qualsiasi file dal telefono al PC Windows, via Wi-Fi. Senza cavi, senza app, senza account, senza internet.**

Apri Passafile sul PC, inquadra il codice QR con la fotocamera del telefono e invia: documenti, foto, video, PDF, scansioni, zip. I file arrivano in una cartella del PC con il loro nome.

## Scarica

👉 **[Scarica Passafile.exe](https://github.com/lekam7/passafile/releases/latest/download/Passafile.exe)** (Windows 10/11, non serve installarlo)

## Come si usa

1. Metti `Passafile.exe` in una cartella del PC (per esempio sul Desktop) e fai doppio clic.
   - Se Windows mostra "Windows ha protetto il PC": **Ulteriori informazioni** → **Esegui comunque**.
   - Se compare il Firewall: spunta **Reti private** e premi **Consenti accesso**.
2. Inquadra il codice QR con la fotocamera del telefono (iPhone o Android).
3. Tocca **Scegli i file** e invia. Fatto.

Il telefono e il PC devono essere sulla **stessa rete Wi-Fi**.

## Cosa sa fare

- **Qualsiasi tipo di file**, fino a 300 MB l'uno, anche più file insieme.
- Tiene il **nome originale**; se esiste già un file con lo stesso nome non lo sovrascrive: aggiunge "(2)".
- Puoi dare un nome al file prima di inviarlo.
- **Più foto in un solo PDF**: spunta l'opzione e le foto diventano un PDF unico (fino a 50 pagine).
- **Comando rapido per iPhone**: la pagina spiega come creare "Invia al PC" e inviare direttamente dal tasto **Condividi** di qualsiasi app (Note, Foto, File…).
- Scegli tu la cartella di arrivo (all'inizio `Desktop\File ricevuti`).

## Privacy e sicurezza

- I file viaggiano **solo nella tua rete Wi-Fi**: niente cloud, niente server esterni, nessun account.
- L'indirizzo nel QR contiene una **chiave segreta** generata sul tuo PC: senza quella nessuno nella rete può inviarti file.
- Il codice è tutto in un file, [`passafile.py`](passafile.py): puoi leggerlo.

## Per chi usa Python

```
pip install -r requirements.txt
python passafile.py
```

Per creare l'eseguibile: `pip install pyinstaller` e poi `pyinstaller --onefile --name Passafile passafile.py`.

## Sostieni il progetto

Passafile è gratuito. Se ti è utile, lascia una ⭐ al progetto: aiuta altre persone a trovarlo.

Fa parte degli strumenti di [Vegapunk](https://github.com/lekam7/vegapunk), un secondo cervello in italiano per Claude Code pensato per chi non programma.

## Licenza

MIT: usalo, modificalo e condividilo liberamente.
