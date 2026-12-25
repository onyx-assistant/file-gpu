# Outil — File d'attente GPU (v1)

_Créé le 22 novembre 2026. Petit gestionnaire de créneaux GPU sur Fractal : il formalise en un seul endroit la garde de sérialisation que chaque mission réinventait (vérifier la file ComfyUI, la VRAM, le disque, attendre, revérifier). Emplacement : `C:\Users\<utilisateur>\onyx-bench\file-gpu\` ; moteur lancé toutes les 3 minutes par la tâche planifiée `OnyxFileGPU` (via `wscript.exe` + `run-hidden.vbs`, donc totalement invisible). Registre de réversibilité : nº 1.17 (classe A)._

## Usage en 5 lignes

1. **Soumettre un travail** : `C:\Users\<utilisateur>\onyx-bench\file-gpu\soumettre.cmd <id> <priorite> <commande complète>` — la priorité est un entier, **le plus petit passe en premier** (à égalité, le plus ancien dépôt) ; la commande est exécutée telle quelle (un script `.cmd`, un appel de génération, etc.).
2. **Voir la file** : les fiches `.json` en attente vivent dans `en-attente\`, le travail en cours dans `en-cours\`, et le journal du jour dans `journal\file-gpu-AAAA-MM-JJ.log` (une ligne par décision : attente motivée, début, fin, code de sortie).
3. **Résultats** : après exécution, la fiche est classée dans `faits\` (code de sortie 0) ou `echecs\` (tout autre code).
4. **Conditions d'exécution** (toutes requises, revérifiées à chaque passage) : file ComfyUI vide, **VRAM utilisée < 6 000 Mio**, **C: libre ≥ 100 Go**. Si une condition manque, le moteur attend le passage suivant — **il ne tue jamais rien** : un GPU occupé par un jeu ou une application de l'atelier fait simplement attendre la file.
5. **Tout arrêter** : `schtasks /end /tn OnyxFileGPU` (arrête le passage en cours), puis `schtasks /delete /tn OnyxFileGPU /f` (retire le moteur) ; supprimer le dossier `file-gpu` = retrait complet et propre (voir registre nº 1.17).

## Comment ça marche

- `soumettre.cmd` / `soumettre.ps1` écrivent une fiche JSON (`id`, `priorite`, `commande`, `soumis_le`) dans `en-attente\`, nommée par horodatage de dépôt.
- `moteur.ps1` (un passage = au plus **un** travail) : verrou par fichier tenu ouvert (`moteur.verrou`) contre les instances simultanées ; silence total si la file est vide ; contrôles disque → VRAM (`nvidia-smi`) → file ComfyUI (`127.0.0.1:8188/queue`) ; le travail choisi est exécuté via un `.cmd` temporaire en fenêtre cachée, le moteur attend sa fin, journalise `DEBUT` / `FIN` avec le code de sortie, puis classe la fiche.
- Aucune fenêtre, aucun focus, aucun processus tué : le moteur ne fait que lire l'état et attendre son heure.

## État au 22 novembre 2026

- **Construit et testé à blanc** le jour même, les **deux branches vérifiées** : un travail témoin inoffensif (écriture d'une ligne datée dans un fichier texte), soumis à 18 h 00 pendant qu'un bench ComfyUI occupait le GPU (VRAM 11 705 Mio), a d'abord été **laissé en attente proprement**, journal à l'appui (18:00:13 « Attente : VRAM utilisée 11 705 Mio », puis 18:02:01 à 6 247 Mio — le cache de modèles de ComfyUI), sans rien perturber ; dès la libération du GPU, le passage de **18:05:01 l'a pris et exécuté** (FIN 18:05:02, code 0, ligne témoin écrite, fiche classée dans `faits\`). Le témoin a ensuite été retiré et la file laissée vide.
- **Aucun reroutage du travail en cours** : les missions du moment (réessai Flat Eric, POC B1, session libre) gardent leurs propres gardes ; la file servira aux prochaines missions GPU, qui n'auront plus qu'à soumettre au lieu de réinventer la sérialisation.

## Visibilité du matin (ajouté le 22 novembre 2026)

_Amélioration nº 1 adoptée par l'atelier le 22 nov. 2026 (~20:15 EST). Le soir même, la file est restée « bloquée » des heures — VRAM tenue par une génération POC B1 lancée hors file — avant qu'un diagnostic manuel comprenne la situation. Objectif : que l'état de la file soit visible chaque matin, sans intervention._

- **Script de relevé (lecture seule)** : `tools/relever-file-gpu.py` — collecte via le SSH du projet (clé dédiée + proxy Tailscale) : fiches `en-attente\` (id, priorité, âge), `en-cours\`, `faits\` et `echecs\` des dernières 24 h, VRAM utilisée/totale et processus de calcul qui la tient (`nvidia-smi`), file ComfyUI (`127.0.0.1:8188/queue` : prompt en cours ou vide), C: libre en Go. Il ne fait **que lire** : aucune écriture sur Fractal, aucune action sur le moteur ni sur ses conditions.
- **Sorties** : le relevé daté est rangé dans `file-gpu-etat/etat-AAAA-MM-JJ.md` (un fichier par jour, une section horodatée par relevé) ; le script imprime un **résumé d'au plus 6 lignes**. Si Fractal est injoignable, le relevé du jour consigne l'échec et le résumé le dit en une ligne (code de sortie 1).
- **Intégration au matin** : le cron quotidien `tableau-de-bord-d-onyx-refresh` (08:12:22) porte, depuis le 22 nov. 2026, une étape ajoutée à son corps d'origine (préservé intégralement, revérifié par `cron.view` après modification) : exécuter le script de relevé et inclure son résumé dans le rapport du matin.
- **Réserve et sa fermeture (22 nov. 2026, ~20:26 EST)** : réserve relevée à la livraison — le cron `tableau-de-bord-d-onyx-refresh` est un **space_action** : son corps sert de contexte d'historique et **n'est pas garanti d'exécuter** l'étape de relevé ; l'intégration ci-dessus ne suffisait donc pas à elle seule. Fermeture : un cron quotidien **dédié** `releve-file-gpu-matin` (agent, **08:10:00 America/Toronto**, juste avant les rafraîchissements de 08:12 et 08:17 ; premier passage lun. 23 nov. 2026 08:10:00 EST) exécute `tools/relever-file-gpu.py` et rapporte le résumé (≤ 6 lignes) au chat principal ; si Fractal est injoignable, une seule ligne le dit, sans échec bruyant ; aucune écriture sur Fractal. L'étape du cron du tableau de bord est **conservée comme contexte** (non modifiée). Vérifié par `cron.list` après création.
- **Pièges de transport consignés** (vérifiés à la mise au point) : le script PowerShell distant part en `-EncodedCommand` (base64 UTF-16LE) — le passage par stdin (`-Command -`) avale les scripts multi-lignes à fonctions, et la ligne de commande SSH Windows plafonne à ~8 191 caractères, d'où la forme compacte du script distant (noms courts) : ne pas l'allonger sans revérifier la longueur totale encodée.
- **Premier relevé réel** (22 nov. 2026, 20:17) : 7 fiches en attente (la plus ancienne : `b1b-confirm-joyeux`, 1 h 47), 0 en cours, 0 fait/échec en 24 h ; VRAM 11 288/12 227 Mio tenue par `C:\Python312\python.exe` (PID 54884) ; ComfyUI : 1 prompt en cours (la génération POC B1, hors file — la situation exacte qui avait motivé l'amélioration) ; C: libre 148,7 Go.
