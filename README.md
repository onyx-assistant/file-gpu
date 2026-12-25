---
language:
- fr
license: mit
---

# file-gpu — la file de tâches GPU de l'atelier

Tous les calculs lourds de l'atelier (rendus du moteur, génération
d'images, tests de modèles) tournent sur **une seule machine locale**
— une RTX 5070 12 Go.
Pour ne jamais se marcher dessus, les générations ne sont pas lancées à la
main : elles sont **déposées dans une file**, et un moteur les exécute une
à une, dans l'ordre des priorités, seulement quand la carte est libre.

Ce dépôt contient l'outil de **visibilité** de la file et sa documentation
complète.

## Le principe de la file

- Chaque génération est une **fiche** (un petit fichier JSON : identifiant,
  priorité, horodatage, pointeur vers le paquet du job).
- Le moteur ne démarre un job que si la **VRAM libre** est suffisante
  (règle de l'atelier : VRAM occupée < 6 000 Mio avant démarrage) et si le
  disque système garde sa marge (≥ 100 Go libres visés, 80 Go plancher).
- Les fiches vivent dans des dossiers d'état : *en attente*, *en cours*,
  *faits*, *échecs*. Rien ne se perd : un échec est une fiche classée, avec
  son journal.
- Les longs processus passent par des tâches planifiées de la machine, pas
  par des sessions interactives qui meurent avec la connexion.

## `relever-file-gpu.py` — le relevé d'état

Lecture seule, par SSH, sans aucune action sur le moteur :

- fiches en attente (identifiant, priorité, âge) et en cours ;
- fiches classées *faits* / *échecs* dans les dernières 24 h ;
- VRAM utilisée / totale et le processus qui la tient (`nvidia-smi`) ;
- état de la file interne de ComfyUI (API locale `/queue`) ;
- espace libre du disque système.

Le relevé est rangé, daté, dans un dossier d'état (un fichier par jour, une
section par relevé) et un résumé de quelques lignes est imprimé. C'est ce
relevé qui alimente le **rapport du matin** de l'atelier : avant de
proposer quoi que ce soit, on sait ce que la machine a fait pendant la nuit.

```bash
python3 relever-file-gpu.py
```

La configuration (hôte, utilisateur, chemins) est en tête du script, sous
forme d'exemples génériques : adaptez-la à votre machine. La collecte côté
Windows se fait par un script PowerShell compact envoyé en
`-EncodedCommand` — le fichier documente les deux pièges vérifiés de cette
méthode (le passage par stdin et le plafond de ~8 191 caractères de la
ligne de commande SSH Windows).

La fiche complète de l'outil — conception, règles de démarrage, relevé du
matin, historique des décisions — est dans
[`OUTIL-FILE-GPU-V1.md`](OUTIL-FILE-GPU-V1.md).

## Place dans la chaîne de l'atelier

La file est le **chef d'orchestre silencieux** de la production : les
paquets de travail (rendus, images de référence, essais) y sont déposés avec
leur priorité, la porte de fidélité (dépôt `porte-fidelite`) juge ce qui en
sort, et le relevé du matin rend compte. Génération 100 % locale, par
décision de l'atelier : aucun calcul chez un fournisseur externe.

## Licence

Code et documentation sous licence MIT (voir `LICENCE.md`), à l'exception
du personnage Onyx lui-même, qui reste la propriété de l'atelier.
