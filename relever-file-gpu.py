#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Relevé d'état de la file GPU de Fractal — LECTURE SEULE.

Collecte via le SSH du projet (aucune écriture sur Fractal, aucune action sur
le moteur de la file ni sur ses conditions) :
  - fiches en attente (id, priorité, âge) et en cours ;
  - fiches classées faits / echecs dans les dernières 24 h ;
  - VRAM utilisée / totale et le processus de calcul qui la tient (nvidia-smi) ;
  - file ComfyUI (API 127.0.0.1:8188/queue : prompt en cours ou vide) ;
  - C: libre en Go.

Range le relevé daté dans ../file-gpu-etat/etat-AAAA-MM-JJ.md (un fichier par
jour, une section par relevé) et imprime un résumé d'au plus 6 lignes.

Créé le 22 novembre 2026 (amélioration nº 1 — visibilité du matin).
Voir docs/OUTIL-FILE-GPU-V1.md, section « Visibilité du matin ».
"""

import base64
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Toronto")
BASE = Path(__file__).resolve().parent.parent
SORTIE_DIR = BASE / "file-gpu-etat"

SSH_BASE = [
    "ssh",
    "-i", str(Path.home() / ".ssh" / "id_ed25519"),
    "-o", f"ProxyCommand=python3 {Path.home()}/workspace/fractal/tailnet-proxy.py %h %p",
    "-o", "ConnectTimeout=20",
    "-o", "BatchMode=yes",
    "utilisateur@hote-tailnet-exemple",
]

# Script PowerShell envoyé en -EncodedCommand (base64 UTF-16LE) : collecte et
# émet UN seul JSON. Deux pièges vérifiés le 22 nov. 2026 : (1) le passage par
# stdin `-Command -` avale les scripts multi-lignes à fonctions ; (2) la ligne
# de commande SSH Windows plafonne à ~8 191 caractères — d'où la forme compacte
# ci-dessous (noms courts, pas de commentaires) : ne pas l'allonger sans
# revérifier la longueur totale encodée.
#   LF = lire les fiches d'un dossier (id, priorite, soumis_le, age_min)
#   LC = lire les fiches classées des dernières 24 h (id, termine_le)
PS_SCRIPT = r"""
$ErrorActionPreference='SilentlyContinue'
$b='C:\Users\<utilisateur>\onyx-bench\file-gpu'
$n=Get-Date
function LF($d){$l=@();foreach($f in (Get-ChildItem (Join-Path $b $d) -Filter *.json)){$id=$null;$p=$null;$s=$null;$a=$null;try{$j=Get-Content $f.FullName -Raw|ConvertFrom-Json;$id=$j.id;$p=$j.priorite;$s=$j.soumis_le}catch{};if(-not $id){$id=($f.BaseName -replace '^\d{8}-\d{6}-','')};if($s){try{$a=[int](($n-[datetime]::ParseExact($s,'yyyy-MM-dd HH:mm:ss',$null)).TotalMinutes)}catch{}};if($null -eq $a){$a=[int](($n-$f.LastWriteTime).TotalMinutes)};$l+=[ordered]@{id=$id;priorite=$p;soumis_le=$s;age_min=$a}};return @($l)}
function LC($d){$l=@();$m=$n.AddHours(-24);foreach($f in (Get-ChildItem (Join-Path $b $d) -Filter *.json)){if($f.LastWriteTime -ge $m){$id=$null;try{$id=(Get-Content $f.FullName -Raw|ConvertFrom-Json).id}catch{};if(-not $id){$id=($f.BaseName -replace '^\d{8}-\d{6}-','')};$l+=[ordered]@{id=$id;termine_le=$f.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss')}}};return @($l)}
$vu=$null;$vt=$null;$pc=@()
try{$g=(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader,nounits) -split ',';$vu=[int]$g[0].Trim();$vt=[int]$g[1].Trim();foreach($x in (nvidia-smi --query-compute-apps=pid,process_name --format=csv,noheader)){$w=$x -split ',';if($w.Count -ge 2 -and $w[1].Trim() -match 'python'){$pc+=[ordered]@{pid=[int]$w[0].Trim();nom=$w[1].Trim()}}}}catch{}
$c=[ordered]@{etat='injoignable';en_cours=0;prompt_id=$null;en_attente=0}
try{$q=Invoke-RestMethod -Uri 'http://127.0.0.1:8188/queue' -TimeoutSec 5;$c.etat='ok';$c.en_cours=@($q.queue_running).Count;$c.en_attente=@($q.queue_pending).Count;if($c.en_cours -gt 0){$c.prompt_id=$q.queue_running[0][1]}}catch{}
$dk=$null
try{$dk=[math]::Round((Get-PSDrive C).Free/1GB,1)}catch{}
$r=[ordered]@{releve_le=$n.ToString('yyyy-MM-dd HH:mm:ss');en_attente=@(LF 'en-attente');en_cours=@(LF 'en-cours');faits_24h=@(LC 'faits');echecs_24h=@(LC 'echecs');vram_util_mio=$vu;vram_total_mio=$vt;processus_calcul=@($pc);comfyui=$c;c_libre_go=$dk}
Write-Output ($r|ConvertTo-Json -Depth 6 -Compress)
"""


def fmt_age(minutes):
    if minutes is None:
        return "âge inconnu"
    if minutes < 60:
        return f"{minutes} min"
    h, m = divmod(minutes, 60)
    if h < 24:
        return f"{h} h {m:02d}" if m else f"{h} h"
    j, h = divmod(h, 24)
    return f"{j} j {h} h"


def fmt_mio(v):
    return f"{v:,}".replace(",", " ") if isinstance(v, int) else "?"


def collecter():
    """Retourne (donnees | None, erreur | None)."""
    encode = base64.b64encode(PS_SCRIPT.encode("utf-16-le")).decode("ascii")
    cmd = SSH_BASE + ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encode]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=90,
        )
    except subprocess.TimeoutExpired:
        return None, "SSH sans réponse après 90 s"
    except OSError as e:
        return None, f"SSH impossible à lancer : {e}"
    if proc.returncode != 0:
        return None, f"SSH en échec (code {proc.returncode})"
    for ligne in reversed(proc.stdout.splitlines()):
        ligne = ligne.strip()
        if ligne.startswith("{"):
            try:
                return json.loads(ligne), None
            except json.JSONDecodeError:
                continue
    return None, "réponse Fractal illisible (aucun JSON)"


def construire(d, maintenant):
    """Retourne (section markdown, résumé <= 6 lignes)."""
    # Tri côté Python (le Sort-Object distant sur OrderedDictionary est capricieux).
    att = sorted(d["en_attente"], key=lambda f: f.get("age_min") or -1, reverse=True)
    cours = sorted(d["en_cours"], key=lambda f: f.get("age_min") or -1, reverse=True)
    faits = sorted(d["faits_24h"], key=lambda f: f.get("termine_le") or "", reverse=True)
    echecs = sorted(d["echecs_24h"], key=lambda f: f.get("termine_le") or "", reverse=True)
    comfy = d["comfyui"]
    procs = d["processus_calcul"]

    md = [f"## Relevé de {maintenant:%H:%M:%S} (heure de Montréal) — Fractal : {d['releve_le']}", ""]
    md.append(f"### En attente ({len(att)})")
    if att:
        for f in att:
            md.append(f"- `{f['id']}` — priorité {f['priorite']}, soumis le {f['soumis_le']}, âge {fmt_age(f['age_min'])}")
    else:
        md.append("- (aucune fiche)")
    md.append("")
    md.append(f"### En cours ({len(cours)})")
    if cours:
        for f in cours:
            md.append(f"- `{f['id']}` — priorité {f['priorite']}, soumis le {f['soumis_le']}, âge {fmt_age(f['age_min'])}")
    else:
        md.append("- (aucun travail)")
    md.append("")
    md.append(f"### Dernières 24 h — faits ({len(faits)}), échecs ({len(echecs)})")
    for f in faits:
        md.append(f"- fait : `{f['id']}` (classé le {f['termine_le']})")
    for f in echecs:
        md.append(f"- ÉCHEC : `{f['id']}` (classé le {f['termine_le']})")
    if not faits and not echecs:
        md.append("- (rien dans les dernières 24 h)")
    md.append("")
    md.append("### GPU et ComfyUI")
    md.append(f"- VRAM : {fmt_mio(d['vram_util_mio'])} / {fmt_mio(d['vram_total_mio'])} Mio")
    if procs:
        for p in procs:
            md.append(f"- Processus de calcul : `{p['nom']}` (PID {p['pid']})")
    else:
        md.append("- Processus de calcul : aucun processus Python détecté")
    if comfy["etat"] == "ok":
        md.append(f"- ComfyUI : {comfy['en_cours']} prompt en cours, {comfy['en_attente']} en attente interne"
                  + (f" (prompt {comfy['prompt_id']})" if comfy.get("prompt_id") else ""))
    else:
        md.append("- ComfyUI : API injoignable")
    md.append(f"- C: libre : {d['c_libre_go']} Go")
    md.append("")

    # --- Résumé (au plus 6 lignes) ---
    res = [f"File GPU ({maintenant:%H:%M}) : {len(att)} en attente, {len(cours)} en cours ; "
           f"24 h : {len(faits)} fait(s), {len(echecs)} échec(s)."]
    if att:
        a = att[0]
        res.append(f"Plus ancienne attente : {a['id']} (p{a['priorite']}, depuis {fmt_age(a['age_min'])}).")
    else:
        res.append("Aucune fiche en attente.")
    if cours:
        res.append("En cours : " + ", ".join(f["id"] for f in cours) + ".")
    if procs:
        p = procs[0]
        nom = p["nom"].replace("\\", "/").split("/")[-1]
        res.append(f"VRAM : {fmt_mio(d['vram_util_mio'])} / {fmt_mio(d['vram_total_mio'])} Mio, "
                   f"tenue par {nom} (PID {p['pid']}).")
    else:
        res.append(f"VRAM : {fmt_mio(d['vram_util_mio'])} / {fmt_mio(d['vram_total_mio'])} Mio, "
                   "aucun processus de calcul Python.")
    if comfy["etat"] == "ok":
        res.append(f"ComfyUI : {comfy['en_cours']} prompt en cours, {comfy['en_attente']} en attente ; "
                   f"C: libre {d['c_libre_go']} Go.")
    else:
        res.append(f"ComfyUI : API injoignable ; C: libre {d['c_libre_go']} Go.")
    res.append(f"Relevé complet : file-gpu-etat/etat-{maintenant:%Y-%m-%d}.md")
    return "\n".join(md), res[:6]


def main():
    maintenant = datetime.now(TZ)
    SORTIE_DIR.mkdir(parents=True, exist_ok=True)
    fichier = SORTIE_DIR / f"etat-{maintenant:%Y-%m-%d}.md"

    d, erreur = collecter()
    if erreur:
        section = (f"## Relevé de {maintenant:%H:%M:%S} (heure de Montréal)\n\n"
                   f"**Fractal injoignable** — {erreur}. Aucune donnée collectée.\n")
        resume = [f"File GPU ({maintenant:%H:%M}) : Fractal INJOIGNABLE ({erreur}).",
                  f"Relevé : file-gpu-etat/etat-{maintenant:%Y-%m-%d}.md"]
        code = 1
    else:
        section, resume = construire(d, maintenant)
        code = 0

    if not fichier.exists():
        fichier.write_text(f"# État de la file GPU — {maintenant:%Y-%m-%d}\n\n", encoding="utf-8")
    with fichier.open("a", encoding="utf-8") as fh:
        fh.write(section + "\n")

    print("\n".join(resume))
    return code


if __name__ == "__main__":
    sys.exit(main())
