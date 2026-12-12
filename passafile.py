"""Passafile: riceve file di qualsiasi tipo dal telefono, via Wi-Fi,
e li salva in una cartella del PC. Nessun dato passa da internet.

Uso normale: doppio clic (apre una finestrella con il codice QR).
Uso per le prove: python passafile.py --senza-finestra --cartella X --porta N
"""
import argparse
import hmac
import json
import os
import queue
import re
import secrets
import shutil
import socket
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

# Nella versione .exe (portatile) le impostazioni stanno accanto all'eseguibile.
if getattr(sys, "frozen", False):
    CARTELLA_PROGRAMMA = Path(sys.executable).resolve().parent
else:
    CARTELLA_PROGRAMMA = Path(__file__).resolve().parent
FILE_IMPOSTAZIONI = CARTELLA_PROGRAMMA / "impostazioni.json"
CARTELLA_PAGINE = CARTELLA_PROGRAMMA / "_pagine_in_arrivo"  # foto in attesa di diventare un PDF
NOME_APP = "Passafile"
PORTA_PREDEFINITA = 8790
DIMENSIONE_MASSIMA = 300 * 1024 * 1024  # 300 MB per file

stato = {"cartella": None, "token": None, "porta": PORTA_PREDEFINITA}
eventi = queue.Queue()  # messaggi per la finestra ("Salvato: ...")
blocco_scrittura = threading.Lock()


# ---------- impostazioni ----------

def carica_impostazioni():
    dati = {}
    if FILE_IMPOSTAZIONI.exists():
        try:
            dati = json.loads(FILE_IMPOSTAZIONI.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dati = {}
    stato["cartella"] = dati.get("cartella") or str(Path.home() / "Desktop" / "File ricevuti")
    stato["token"] = dati.get("token") or secrets.token_urlsafe(9)
    stato["porta"] = int(dati.get("porta") or PORTA_PREDEFINITA)


def salva_impostazioni():
    FILE_IMPOSTAZIONI.write_text(
        json.dumps({k: stato[k] for k in ("cartella", "token", "porta")}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def indirizzo_locale():
    """Indirizzo del PC nella rete di casa (non invia nulla: serve solo a scoprirlo)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def indirizzo_pagina():
    return f"http://{indirizzo_locale()}:{stato['porta']}/?k={stato['token']}"


# ---------- salvataggio ----------

def riconosci_tipo(inizio: bytes):
    """Indovina l'estensione dai primi byte, se il nome non ce l'ha. Ogni tipo di file e' accettato."""
    if inizio.startswith(b"%PDF"):
        return ".pdf"
    if inizio.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if inizio.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if inizio[4:8] == b"ftyp" and inizio[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc"):
        return ".heic"
    if inizio[4:8] == b"ftyp" and inizio[8:10] == b"qt":
        return ".mov"
    if inizio[4:8] == b"ftyp":
        return ".mp4"
    if inizio.startswith(b"PK\x03\x04"):
        return ".zip"
    if inizio.startswith(b"GIF8"):
        return ".gif"
    return ""


def nome_dalla_richiesta(intestazioni):
    """Il nome arriva codificato dalla pagina, o in chiaro (UTF-8) dal comando rapido."""
    grezzo = intestazioni.get("X-Nome", "")
    try:
        grezzo = grezzo.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return nome_pulito(unquote(grezzo))


def nome_pulito(nome_originale: str):
    """Restituisce (nome, estensione); l'estensione viene dal nome, se c'e'."""
    nome = Path(nome_originale or "").name
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", nome).strip(" .")
    m = re.match(r"^(.*?)(\.[A-Za-z0-9]{1,10})$", nome)
    base, estensione = (m.group(1), m.group(2).lower()) if m and m.group(1).strip(" .") else (nome, "")
    return base.strip(" .")[:80], estensione


def percorso_libero(cartella: Path, base: str, estensione: str):
    candidato = cartella / f"{base}{estensione}"
    n = 2
    while candidato.exists():
        candidato = cartella / f"{base} ({n}){estensione}"
        n += 1
    return candidato


def unisci_in_pdf(pagine, destinazione: Path):
    from PIL import Image

    immagini = [Image.open(p).convert("RGB") for p in pagine]
    immagini[0].save(destinazione, "PDF", save_all=True, append_images=immagini[1:], resolution=200)


# ---------- pagina per il telefono ----------

PAGINA = r"""<!doctype html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>Invia al PC</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#15171c;color:#e8eaf0;font:17px/1.45 -apple-system,system-ui,sans-serif;padding:20px 16px 40px}
h1{font-size:24px;margin:6px 0 2px}
.sotto{color:#9aa1b2;margin:0 0 22px;font-size:15px}
.bottone{display:block;width:100%;padding:18px;border:0;border-radius:14px;background:#3b82f6;color:#fff;
 font-size:19px;font-weight:600;text-align:center}
.bottone:active{background:#2563eb}
input[type=file]{display:none}
.campo{display:block;color:#9aa1b2;font-size:15px;margin-bottom:14px}
.campo input{display:block;width:100%;margin-top:6px;background:#1e2129;color:#e8eaf0;border:1px solid #343947;
 border-radius:12px;padding:13px;font-size:17px}
.spunta{display:flex;align-items:center;gap:10px;margin:0 0 18px;font-size:16px}
.spunta input{width:22px;height:22px;accent-color:#3b82f6}
#esito{margin:18px 0 0;padding:0;list-style:none}
#esito li{padding:10px 12px;border-radius:10px;background:#1e2129;margin-bottom:8px;font-size:15px;word-break:break-word}
#esito li.ok{border-left:4px solid #34d399}
#esito li.no{border-left:4px solid #f87171}
#esito li.attesa{border-left:4px solid #9aa1b2;color:#9aa1b2}
details{margin-top:30px;background:#1e2129;border-radius:14px;padding:14px 16px}
summary{font-weight:600}
ol{padding-left:22px;margin:12px 0 4px}
li{margin-bottom:8px}
.riga{display:flex;gap:8px;margin:10px 0}
.riga input{flex:1;min-width:0;background:#15171c;color:#e8eaf0;border:1px solid #343947;border-radius:10px;padding:10px;font-size:14px}
.riga button{border:0;border-radius:10px;background:#343947;color:#fff;padding:0 14px;font-size:15px}
b{color:#fff}
</style></head><body>
<h1>Invia al PC</h1>
<p class="sotto">Qualsiasi tipo di file. Arrivano nella cartella <b>__CARTELLA__</b></p>

<label class="campo">Nome del file (facoltativo)
<input id="nome" type="text" placeholder="es. Bolletta gas novembre" autocomplete="off"></label>
<label class="spunta"><input id="unisci" type="checkbox"> Più foto insieme: uniscile in un solo PDF</label>

<label class="bottone" for="file">Scegli i file</label>
<input id="file" type="file" multiple>
<ul id="esito"></ul>

<details open>
<summary>Inviare dal tasto Condividi (Note, Foto, File…)</summary>
<p>Prima tocca <b>Copia</b> qui sotto, poi apri l'app <b>Comandi</b>. Si fa una volta sola.</p>
<div class="riga"><input id="url" readonly value="__URL_CARICA__"><button id="copia">Copia</button></div>
<ol>
<li>In Comandi tocca <b>+</b> e chiama il comando <b>Invia al PC</b>.</li>
<li>Aggiungi l'azione <b>Ripeti con ogni elemento</b> di <b>Input comando rapido</b>:
 così ogni scansione parte da sola.</li>
<li>Dentro la ripetizione aggiungi <b>Ottieni contenuti dell'URL</b> e incolla l'indirizzo copiato.
 Tocca la freccia dell'azione:
 <b>Metodo</b> = POST · <b>Corpo richiesta</b> = File · <b>File</b> = <b>Elemento ripetuto</b> ·
 <b>Intestazioni</b>: aggiungi la chiave <b>X-Nome</b>, come valore scegli <b>Elemento ripetuto</b>,
 toccalo e scegli la proprietà <b>Nome</b>. Così il file tiene il nome che ha in Note.</li>
<li>Sempre dentro la ripetizione aggiungi <b>Mostra notifica</b> con <b>Contenuti dell'URL</b>:
 ti dice "Salvato sul PC" con il nome del file.</li>
<li>Tocca la <b>ⓘ</b> in basso e attiva <b>Mostra nel foglio di condivisione</b>.</li>
</ol>
<p><b>Ogni volta:</b> in qualsiasi app tocca <b>Condividi</b> → <b>Invia al PC</b> → fatto.</p>
</details>

<script>
const INDIRIZZO = document.getElementById('url').value;
const esito = document.getElementById('esito');
const campoNome = document.getElementById('nome');
const unisci = document.getElementById('unisci');

function riga(testo) {
  const li = document.createElement('li');
  li.className = 'attesa'; li.textContent = testo; esito.prepend(li); return li;
}
function fine(li, ok, testo) { li.className = ok ? 'ok' : 'no'; li.textContent = (ok ? '✓ ' : '✗ ') + testo; }
async function invia(corpo, nome, extra) {
  const r = await fetch(INDIRIZZO, {method: 'POST', body: corpo,
    headers: Object.assign({'X-Nome': encodeURIComponent(nome)}, extra || {})});
  return [r.ok, await r.text()];
}
// Converte una foto (anche HEIC) in JPEG, lato massimo 2500 px.
function inJpeg(file) {
  return new Promise((ok, ko) => {
    const img = new Image(); const u = URL.createObjectURL(file);
    img.onload = () => {
      const s = Math.min(1, 2500 / Math.max(img.naturalWidth, img.naturalHeight));
      const c = document.createElement('canvas');
      c.width = Math.round(img.naturalWidth * s); c.height = Math.round(img.naturalHeight * s);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(u);
      c.toBlob(b => b ? ok(b) : ko(), 'image/jpeg', 0.88);
    };
    img.onerror = () => { URL.revokeObjectURL(u); ko(); };
    img.src = u;
  });
}
const eFoto = f => f.type.startsWith('image/') || /\.(heic|heif|jpe?g|png)$/i.test(f.name);

document.getElementById('file').addEventListener('change', async (e) => {
  const files = [...e.target.files];
  e.target.value = '';
  if (!files.length) return;
  const nome = campoNome.value.trim();

  if (unisci.checked && files.length > 1 && files.every(eFoto)) {
    const li = riga('Preparo il PDF di ' + files.length + ' pagine…');
    const gruppo = Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
    try {
      let risposta = [false, 'nessuna pagina inviata'];
      for (let i = 0; i < files.length; i++) {
        li.textContent = 'Invio pagina ' + (i + 1) + ' di ' + files.length + '…';
        const jpg = await inJpeg(files[i]);
        risposta = await invia(jpg, nome, {'X-Gruppo': gruppo, 'X-Pagina': String(i + 1),
                                           'X-Pagine': String(files.length)});
        if (!risposta[0]) break;
      }
      fine(li, risposta[0], risposta[1]);
      if (risposta[0] && campoNome.value.trim() === nome) campoNome.value = '';
    } catch (err) {
      fine(li, false, 'il PC non risponde o una foto non si legge');
    }
    return;
  }

  let tuttoOk = true;
  for (let i = 0; i < files.length; i++) {
    const f = files[i];
    const est = (f.name.match(/\.[A-Za-z0-9]{1,10}$/) || [''])[0];
    const n = nome ? (files.length > 1 ? nome + ' ' + (i + 1) : nome) + est : f.name;
    const li = riga('Invio di ' + n + '…');
    try { const [ok, t] = await invia(f, n); fine(li, ok, t); tuttoOk = tuttoOk && ok; }
    catch (err) { fine(li, false, n + ': il PC non risponde'); tuttoOk = false; }
  }
  if (tuttoOk && campoNome.value.trim() === nome) campoNome.value = '';
});
document.getElementById('copia').addEventListener('click', (e) => {
  const c = document.getElementById('url');
  c.focus(); c.select(); c.setSelectionRange(0, 9999);
  document.execCommand('copy');
  e.target.textContent = 'Copiato';
});
</script>
</body></html>
"""


def html(testo):
    return (testo.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


# ---------- server ----------

class Gestore(BaseHTTPRequestHandler):
    server_version = NOME_APP.replace(" ", "")

    def log_message(self, *args):  # niente righe di log a schermo
        pass

    def _rispondi(self, codice, testo, tipo="text/plain; charset=utf-8"):
        dati = testo.encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dati)

    def _autorizzato(self, parti):
        dato = parse_qs(parti.query).get("k", [""])[0]
        return hmac.compare_digest(dato.encode(), stato["token"].encode())

    def do_GET(self):
        parti = urlparse(self.path)
        if parti.path != "/" or not self._autorizzato(parti):
            self._rispondi(403, "Indirizzo non valido. Inquadra di nuovo il codice QR sul PC.")
            return
        base = f"http://{self.headers.get('Host', '')}/carica?k={stato['token']}"
        pagina = (PAGINA.replace("__CARTELLA__", html(Path(stato["cartella"]).name))
                  .replace("__URL_CARICA__", html(base)))
        self._rispondi(200, pagina, "text/html; charset=utf-8")

    def do_POST(self):
        parti = urlparse(self.path)
        if parti.path != "/carica" or not self._autorizzato(parti):
            self._rispondi(403, "Indirizzo non valido.")
            return
        try:
            lunghezza = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            lunghezza = 0
        if lunghezza <= 0:
            self._rispondi(400, "Non è arrivato nessun file.")
            return
        if lunghezza > DIMENSIONE_MASSIMA:
            self._rispondi(413, "File troppo grande (massimo 300 MB).")
            return
        if self.headers.get("X-Gruppo"):
            self._ricevi_pagina(lunghezza)
            return

        inizio = self.rfile.read(min(lunghezza, 16))
        cartella = Path(stato["cartella"])
        base, estensione = nome_dalla_richiesta(self.headers)
        if not estensione:
            estensione = riconosci_tipo(inizio)
        if not base:
            base = "File " + datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        try:
            cartella.mkdir(parents=True, exist_ok=True)
            with blocco_scrittura:
                destinazione = percorso_libero(cartella, base, estensione)
                destinazione.touch()
            provvisorio = destinazione.with_name(destinazione.name + ".parziale")
            restano = lunghezza - len(inizio)
            with open(provvisorio, "wb") as f:
                f.write(inizio)
                while restano > 0:
                    pezzo = self.rfile.read(min(restano, 1024 * 1024))
                    if not pezzo:
                        break
                    f.write(pezzo)
                    restano -= len(pezzo)
            if restano > 0:  # invio interrotto a metà
                provvisorio.unlink(missing_ok=True)
                destinazione.unlink(missing_ok=True)
                return
            os.replace(provvisorio, destinazione)
        except OSError as errore:
            self._rispondi(500, f"Non riesco a salvare nella cartella: {errore}")
            return
        eventi.put(f"{datetime.now():%H:%M}  {destinazione.name}")
        self._rispondi(200, f"Salvato sul PC: {destinazione.name}")

    def _ricevi_pagina(self, lunghezza):
        """Una foto di un gruppo: quando arrivano tutte, diventano un solo PDF."""
        gruppo = self.headers.get("X-Gruppo", "")
        try:
            pagina = int(self.headers.get("X-Pagina", "0"))
            pagine = int(self.headers.get("X-Pagine", "0"))
        except ValueError:
            pagina = pagine = 0
        if not re.fullmatch(r"[a-z0-9]{6,40}", gruppo) or not 1 <= pagina <= pagine <= 50:
            self._rispondi(400, "Invio delle pagine non valido.")
            return
        if lunghezza > 40 * 1024 * 1024:
            self._rispondi(413, "Foto troppo grande (massimo 40 MB).")
            return
        dati = self.rfile.read(lunghezza)
        if len(dati) < lunghezza:
            return
        if riconosci_tipo(dati[:16]) not in (".jpg", ".png"):
            self._rispondi(415, "Per unire le pagine servono foto JPG o PNG.")
            return

        cartella_temp = CARTELLA_PAGINE / gruppo
        try:
            cartella_temp.mkdir(parents=True, exist_ok=True)
            (cartella_temp / f"{pagina:03d}").write_bytes(dati)
            with blocco_scrittura:
                arrivate = sorted(cartella_temp.iterdir())
                if len(arrivate) < pagine:
                    self._rispondi(200, f"Pagina {pagina} di {pagine} ricevuta")
                    return
                base, _ = nome_dalla_richiesta(self.headers)
                if not base:
                    base = "Foto " + datetime.now().strftime("%Y-%m-%d %H.%M.%S")
                cartella = Path(stato["cartella"])
                cartella.mkdir(parents=True, exist_ok=True)
                destinazione = percorso_libero(cartella, base, ".pdf")
                provvisorio = destinazione.with_name(destinazione.name + ".parziale")
                unisci_in_pdf(arrivate, provvisorio)
                os.replace(provvisorio, destinazione)
            shutil.rmtree(cartella_temp, ignore_errors=True)
        except Exception as errore:  # anche foto illeggibili
            self._rispondi(500, f"Non riesco a creare il PDF: {errore}")
            return
        eventi.put(f"{datetime.now():%H:%M}  {destinazione.name} ({pagine} pagine)")
        self._rispondi(200, f"Salvato sul PC: {destinazione.name} ({pagine} pagine)")


def avvia_server():
    server = ThreadingHTTPServer(("0.0.0.0", stato["porta"]), Gestore)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ---------- finestra ----------

def finestra():
    import tkinter as tk
    from tkinter import filedialog

    import qrcode
    from PIL import ImageTk

    SFONDO, RIQUADRO, TESTO, GRIGIO, BLU = "#15171c", "#1e2129", "#e8eaf0", "#9aa1b2", "#3b82f6"
    radice = tk.Tk()
    radice.title(NOME_APP)
    radice.configure(bg=SFONDO, padx=22, pady=18)
    radice.resizable(False, False)

    tk.Label(radice, text=NOME_APP, bg=SFONDO, fg=TESTO, font=("Segoe UI", 17, "bold")).pack(anchor="w")
    tk.Label(radice, text="Inquadra il codice con la fotocamera del telefono", bg=SFONDO, fg=GRIGIO,
             font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 12))

    etichetta_qr = tk.Label(radice, bg=SFONDO)
    etichetta_qr.pack()
    etichetta_url = tk.Label(radice, bg=SFONDO, fg=GRIGIO, font=("Consolas", 9))
    etichetta_url.pack(pady=(6, 14))

    def disegna_qr():
        url = indirizzo_pagina()
        immagine = qrcode.make(url, box_size=6, border=2).convert("RGB")
        foto = ImageTk.PhotoImage(immagine)
        etichetta_qr.configure(image=foto)
        etichetta_qr.image = foto
        etichetta_url.configure(text=url)

    tk.Label(radice, text="Cartella dove arrivano i file", bg=SFONDO, fg=GRIGIO, font=("Segoe UI", 10)).pack(anchor="w")
    etichetta_cartella = tk.Label(radice, bg=RIQUADRO, fg=TESTO, font=("Segoe UI", 10), anchor="w",
                                  padx=10, pady=8, wraplength=330, justify="left")
    etichetta_cartella.pack(fill="x", pady=(4, 8))

    def mostra_cartella():
        etichetta_cartella.configure(text=stato["cartella"])

    def cambia_cartella():
        scelta = filedialog.askdirectory(title="Scegli la cartella per i file ricevuti",
                                         initialdir=str(Path.home() / "Desktop"))
        if scelta:
            stato["cartella"] = str(Path(scelta))
            salva_impostazioni()
            mostra_cartella()

    def apri_cartella():
        Path(stato["cartella"]).mkdir(parents=True, exist_ok=True)
        os.startfile(stato["cartella"])

    riga = tk.Frame(radice, bg=SFONDO)
    riga.pack(fill="x")
    stile = dict(bd=0, fg="#ffffff", font=("Segoe UI", 10, "bold"), padx=14, pady=7, cursor="hand2",
                 activeforeground="#ffffff")
    tk.Button(riga, text="Cambia cartella", command=cambia_cartella, bg=BLU, activebackground="#2563eb",
              **stile).pack(side="left")
    tk.Button(riga, text="Apri cartella", command=apri_cartella, bg="#343947", activebackground="#454b5c",
              **stile).pack(side="left", padx=8)

    tk.Label(radice, text="Ultimi file arrivati", bg=SFONDO, fg=GRIGIO, font=("Segoe UI", 10)).pack(anchor="w", pady=(16, 4))
    elenco = tk.Listbox(radice, height=5, bg=RIQUADRO, fg=TESTO, bd=0, highlightthickness=0,
                        font=("Segoe UI", 10), activestyle="none")
    elenco.pack(fill="x")

    def controlla_eventi():
        try:
            while True:
                elenco.insert(0, eventi.get_nowait())
        except queue.Empty:
            pass
        radice.after(500, controlla_eventi)

    mostra_cartella()
    disegna_qr()
    controlla_eventi()
    radice.mainloop()


def main():
    argomenti = argparse.ArgumentParser()
    argomenti.add_argument("--senza-finestra", action="store_true")
    argomenti.add_argument("--cartella")
    argomenti.add_argument("--porta", type=int)
    opzioni = argomenti.parse_args()

    carica_impostazioni()
    if opzioni.cartella:
        stato["cartella"] = opzioni.cartella
    if opzioni.porta:
        stato["porta"] = opzioni.porta
    prova = bool(opzioni.cartella or opzioni.porta)
    if not prova:
        salva_impostazioni()

    try:
        avvia_server()
        shutil.rmtree(CARTELLA_PAGINE, ignore_errors=True)  # resti di invii interrotti
    except OSError:
        messaggio = NOME_APP + " è già aperto (controlla tra le finestre in basso)."
        if opzioni.senza_finestra:
            print(messaggio)
        else:
            import tkinter.messagebox as avviso
            avviso.showinfo(NOME_APP, messaggio)
        sys.exit(1)

    if opzioni.senza_finestra:
        print(indirizzo_pagina(), flush=True)
        threading.Event().wait()
    else:
        finestra()


if __name__ == "__main__":
    main()
