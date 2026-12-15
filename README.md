# ClicPy

Petit utilitaire Python pour **écrire dans une fenêtre Windows** en simulant la
souris et le clavier : il clique dans un champ, l'efface, puis tape une valeur.

- Aucune dépendance pour la saisie : seulement la bibliothèque standard (`ctypes` + API Win32 `SendInput`).
- Lecture de multimètres Keysight 34465A / Keithley DMM6500 en Ethernet (VISA), en parallèle, avec calcul et envoi du résultat.
- Gère les accents et tous les caractères Unicode (é, à, ç, €, emojis…), quelle que soit la disposition du clavier.
- Coordonnées **relatives à la fenêtre** par défaut : le script fonctionne même si la fenêtre est déplacée.
- Gère la mise à l'échelle de l'affichage (DPI 125 %, 150 %…), y compris en multi-écrans.
- Trois méthodes de saisie pour s'adapter à chaque application (voir plus bas).
- Signale clairement quand Windows va bloquer la saisie (application lancée en administrateur).

## Compatibilité

| | Pris en charge |
|---|---|
| Windows | 7, 8.1, 10, 11, Server 2016+ |
| Python | 3.8 à 3.13, en **32 ou 64 bits** |
| Dispositions clavier | Toutes (AZERTY, QWERTY, QWERTZ…) |
| Dépendances | Aucune |

Testé automatiquement à chaque modification (GitHub Actions) sur Windows
Server 2022 et 2025, avec Python 3.8, 3.12 (32 bits) et 3.13 : un vrai champ
texte est rempli avec chaque méthode, puis son contenu est vérifié.

Windows 7 et 8.1 utilisent les mêmes fonctions Windows avec un mode de
repli pour la mise à l'échelle, mais ils ne sont pas testés automatiquement.
Python 3.8 est la dernière version qui s'installe sur Windows 7.

Pour vérifier votre configuration :

```bat
python -m clicpy info
```

## Installation

```bat
pip install .
```

Ou sans installation : lancez `python -m clicpy ...` depuis le dossier du projet.

## Utilisation en ligne de commande

### 1. Trouver la fenêtre

```bat
python -m clicpy list
python -m clicpy list bloc-notes
```

### 2. Trouver les coordonnées du champ

```bat
python -m clicpy capture
```

Survolez un champ avec la souris, puis appuyez sur **Ctrl** (seul). Un bip
confirme le relevé, et ClicPy affiche la commande et le code Python prêts à
copier :

```
[1] 'Sans titre - Bloc-notes' (Notepad.exe)  ->  x=200, y=150
    python -m clicpy write -w "Sans titre - Bloc-notes" -x 200 -y 150 -v "..."
    clicpy.fill_field('Sans titre - Bloc-notes', 200, 150, "...")
```

Relevez autant de champs que nécessaire, puis appuyez sur **Échap**. Les
raccourcis comme Ctrl+C ne déclenchent pas de relevé.

Pour générer directement un scénario avec tous les champs relevés (il ne reste
qu'à remplir les valeurs) :

```bat
python -m clicpy capture -o mon_scenario.json
```

Les coordonnées sont relatives à la fenêtre **sous la souris** : inutile de
cliquer dessus avant. `python -m clicpy position` affiche aussi la position en
continu.

### 3. Écrire dans le champ

```bat
python -m clicpy write --window "Bloc-notes" -x 200 -y 150 --value "Bonjour à tous"
```

| Option | Rôle |
|---|---|
| `-w`, `--window` | Titre (ou partie du titre, sans tenir compte de la casse) de la fenêtre |
| `-x`, `-y` | Position du champ (relative à la zone cliente de la fenêtre) |
| `-v`, `--value` | Texte à écrire (`-` pour le lire sur l'entrée standard) |
| `--screen` | `x`/`y` sont des coordonnées écran absolues |
| `--method` | Méthode de saisie : `unicode` (défaut), `keys`, `paste` |
| `--clear` | Méthode d'effacement : `ctrl-a` (défaut), `home-end`, `backspace`, `none` |
| `--enter` / `--tab` | Appuyer sur Entrée / Tab après la saisie |
| `--delay` | Pause entre les étapes (défaut : 0,1 s) |
| `--interval` | Pause entre chaque caractère (pour les applications lentes) |
| `--wait` | Attendre N secondes avant de commencer |

### 4. Remplir plusieurs champs (scénario JSON)

```bat
python -m clicpy run exemples\scenario.json
```

```json
{
  "window": "Mon application",
  "defaults": { "clear": "ctrl-a", "delay": 0.15 },
  "fields": [
    { "name": "Nom",    "x": 120, "y": 80,  "value": "Dupont" },
    { "name": "Prénom", "x": 120, "y": 115, "value": "Jérôme", "enter": true }
  ]
}
```

Chaque champ accepte les mêmes options que `fill_field` (`method`, `clear`,
`enter`, `tab`, `delay`, `interval`, `relative`, `window`). Le fichier peut être
enregistré avec le Bloc-notes, avec ou sans BOM.

## Mesurer avec des multimètres et envoyer le résultat

La commande `mesure` lit **en parallèle** plusieurs multimètres en VISA (SCPI),
calcule un résultat (par défaut `a / b`) puis l'écrit dans la fenêtre cible.

Appareils pris en charge (reconnus automatiquement avec `*IDN?`) :
- **Keysight** 34465A (et 34460A, 34461A, 34470A, 34410A, 34411A) ;
- **Keithley** DMM6500 (et DAQ6510, DMM7510, 2000, 2010…), en jeu de
  commandes **SCPI** : sur la face avant, *Menu > Système > Paramètres >
  Jeu de commandes*, et non TSP ;
- tout autre appareil SCPI qui répond à `READ?` (requête modifiable).

### Installation

Cette partie nécessite `pyvisa`. Dans votre environnement virtuel :

```bat
pip install -r requirements.txt
```

`pyvisa-py` (installé avec) suffit pour l'Ethernet, sans autre logiciel. Si
Keysight IO Libraries ou NI-VISA est installé, il est utilisé en priorité.

### 1. Tester la connexion

```bat
python -m clicpy idn TCPIP::192.168.1.10::INSTR TCPIP::192.168.1.11::INSTR
```

```
TCPIP::192.168.1.10::INSTR  ->  Keysight Technologies,34465A,MY12345678,...
TCPIP::192.168.1.11::INSTR  ->  KEITHLEY INSTRUMENTS,MODEL DMM6500,04512345,...
```

L'adresse IP s'affiche sur la face avant de l'appareil (menu des paramètres
réseau / LAN). Le PC et les appareils doivent être sur le même réseau.
En cas d'échec avec `::INSTR`, essayez le port direct
`TCPIP::192.168.1.10::5025::SOCKET`.

### En cas d'erreur (`VI_ERROR_TMO`…) : diagnostic

```bat
python -m clicpy diag 192.168.1.10
```

Le diagnostic teste les ports réseau de l'appareil, une requête `*IDN?` en
socket direct (sans VISA), puis `*IDN?`, `SYST:ERR?` et la lecture via VISA en
`::INSTR` et en `::5025::SOCKET`. Il termine par la cause probable et l'adresse
qui fonctionne. Causes fréquentes de `VI_ERROR_TMO` alors que la page web de
l'appareil s'ouvre :

- **Keithley DMM6500 en mode TSP** : il répond à `*IDN?` mais pas aux autres
  commandes SCPI. Sur la face avant, *Menu > Système > Paramètres > Jeu de
  commandes* = **SCPI**, puis redémarrez l'appareil ;
- **port VXI-11 bloqué** : utilisez `TCPIP::<ip>::5025::SOCKET` ;
- **mesure plus longue que le délai** : augmentez `timeout_ms` ;
- **déclenchement non immédiat** (34465A) : ajoutez `"TRIG:SOUR IMM"` dans `setup`.

### Envoyer des commandes SCPI à la main

```bat
python -m clicpy scpi TCPIP::192.168.1.10::INSTR "*IDN?" "CONF:VOLT:DC" "READ?"
```

Les commandes contenant `?` affichent la réponse de l'appareil.

### 2. Configurer (`exemples/mesure.json`)

```json
{
  "instruments": {
    "a": { "resource": "TCPIP::192.168.1.10::INSTR", "function": "VOLT:DC",
           "range": "AUTO", "nplc": 1 },
    "b": { "resource": "TCPIP::192.168.1.11::INSTR", "function": "CURR:DC" }
  },
  "formula": "a / b",
  "format": { "decimals": 6, "decimal_separator": "," },
  "target": { "window": "Mon application", "x": 120, "y": 80, "enter": true },
  "interval": 1,
  "count": 1,
  "csv": ""
}
```

| Clé | Rôle |
|---|---|
| `instruments` | Les appareils. Le nom (`a`, `b`, ou `tension`, `courant`…) est utilisé dans la formule |
| `resource` | Adresse VISA de l'appareil |
| `function` | Optionnel : `VOLT:DC`, `VOLT:AC`, `CURR:DC`, `CURR:AC`, `RES`, `FRES`, `FREQ`, `TEMP`… **Sans `function`, l'appareil garde le réglage de sa face avant** |
| `range`, `nplc` | Optionnels : calibre (`"AUTO"` ou valeur) et temps d'intégration |
| `setup`, `query` | Optionnels : commandes SCPI en plus, requête de lecture personnalisée |
| `timeout_ms` | Délai de réponse (défaut 5000) |
| `formula` | Calcul avec `+ - * /`, parenthèses et `abs()`, ex. `a / b * 1000` |
| `format` | `decimals`, `decimal_separator` (`","` ou `"."`), `scientific`, `prefix`, `suffix` |
| `target` | Où écrire : mêmes options que `write` (`window`, `x`, `y`, `clear`, `method`, `enter`, `tab`…) |
| `interval`, `count` | Secondes entre deux mesures ; nombre de mesures (`0` = sans fin) |
| `csv` | Fichier où enregistrer chaque mesure (s'ouvre dans Excel) |

Les coordonnées du champ s'obtiennent avec `python -m clicpy capture`.

### 3. Lancer

```bat
python -m clicpy mesure exemples\mesure.json --test     :: mesurer sans envoyer
python -m clicpy mesure exemples\mesure.json            :: mesurer et envoyer
python -m clicpy mesure exemples\mesure.json --count 0 --interval 2 --csv mesures.csv
```

```
13:13:01  a=1.2345  b=0.5  ->  a / b = 2,469000  [envoyé]
```

Les deux appareils sont interrogés en même temps, chacun dans son propre fil
d'exécution. Sans erreur, la valeur est écrite dans le champ. Une division par
zéro ou un dépassement de calibre (OVLD) n'envoie rien. En mesure unique,
l'erreur arrête le programme. En mesure répétée, elle est signalée et la mesure
suivante a lieu normalement.

En mesure répétée, ClicPy reprend la main sur la souris et le clavier à chaque
envoi : n'utilisez pas le PC pendant ce temps.

### Interface graphique

![Interface ClicPy : réglages repliés et dépliés](docs/interface.png)

Une fenêtre étroite, en une seule colonne, à placer à côté de l'autre logiciel.
Elle reste au premier plan (option désactivable).

Lancez-la par **double-clic sur `interface.bat`**, qui utilise `.venv` s'il
existe et n'ouvre pas de console. Vous pouvez aussi taper :

```bat
python -m clicpy gui
python -m clicpy gui exemples\mesure.json      :: avec des réglages de départ
```

1. **⚙** affiche les réglages : adresses VISA des deux appareils, fonction
   (« Face avant » garde le réglage de l'appareil), formule, décimales, champ
   cible. **Relever (survol + Ctrl)** : survolez le champ cible dans l'autre
   logiciel et appuyez sur **Ctrl**.
2. **▶ Démarrer** : A, B et le résultat se mettent à jour en continu. Le modèle
   détecté s'affiche au-dessus de chaque mesure.
3. **Cliquez sur une valeur** pour l'envoyer dans le champ. Elle part sans
   unité, avec le séparateur choisi.
4. **⚙** replie les réglages : il ne reste que les trois valeurs.

Un appareil en erreur (déconnexion, OVLD) est signalé en rouge sous sa valeur,
qui devient grisée. L'autre appareil continue d'être affiché. Les réglages sont
mémorisés à la fermeture (`%APPDATA%\ClicPy\interface.json`), et l'interface
s'ouvre ensuite directement en version repliée. **Ouvrir… / Enregistrer…**
utilisent le même format que `mesure.json`.

### Avec un seul appareil

- **Interface** : laissez l'adresse de l'autre appareil vide, ou gardez-la. Un
  appareil absent (éteint, débranché) est marqué « non connecté », l'autre est
  mesuré et envoyé normalement, et l'absent est réessayé toutes les 5 secondes
  en arrière-plan. Il réapparaît dès qu'il répond. Le résultat calculé reste
  vide tant qu'il manque une valeur à la formule.
- **Commande `mesure`** : ne déclarez qu'un appareil et adaptez la formule
  (par exemple `"formula": "a"` ou `"a * 1000"`). En ligne de commande, un
  appareil déclaré mais absent arrête la mesure, pour ne jamais envoyer de
  résultat incomplet.

### Essayer sans appareil

`exemples/mesure_simulee.json` simule un 34465A et un DMM6500 (nécessite
`pip install pyvisa-sim`). À lancer depuis le dossier du projet :

```bat
python -m clicpy mesure exemples\mesure_simulee.json --test
python -m clicpy gui exemples\mesure_simulee.json
```

### Depuis Python

```python
from clicpy import instruments as ins

config = ins.load_config("exemples/mesure.json")
with ins.Bench(config.instruments) as bench:
    v = bench.read()                 # {"a": 1.2345, "b": 0.5}
print(v["a"] / v["b"])
```

## Clavier numérique virtuel (tactile)

![Clavier ClicPy : tailles petite, moyenne et grande](docs/clavier.png)

Un pavé numérique minuscule, pour saisir une valeur au doigt dans n'importe
quelle application. Lancez-le par **double-clic sur `clavier.bat`**, ou avec
`python -m clicpy clavier`.

1. Touchez le champ dans l'application.
2. Touchez les chiffres : ils s'écrivent directement dans ce champ.

| Touche | Action |
|---|---|
| `0`–`9`, `,`, `−` | Chiffres, séparateur décimal, signe moins |
| `⌫` | Efface un caractère (maintenir pour effacer en continu) |
| `C` | Efface tout le champ |
| `⏎` | Entrée (valide la saisie) |

Le clavier ne prend jamais le focus, comme le clavier visuel de Windows :
l'application garde son champ actif pendant la saisie. Il reste au premier plan
et n'apparaît pas dans la barre des tâches.

**Appui long** (ou clic droit) sur une touche ouvre le menu des réglages :
- séparateur décimal (virgule ou point) ;
- taille des touches : petite (162 px de côté), moyenne (210 px) ou grande
  (274 px) ;
- méthode de saisie : « Touches du clavier » pour les applications qui ignorent
  la saisie Unicode ;
- premier plan ;
- quitter.

Les réglages et la position de la fenêtre sont mémorisés
(`%APPDATA%\ClicPy\clavier.json`). Si la position mémorisée n'est plus
visible, par exemple après une prise en main à distance ou un écran débranché,
le clavier revient en bas à droite de l'écran. Relancer `clavier.bat` ramène le
clavier déjà ouvert au lieu d'en ouvrir un second.

En cas de souci :
- `clavier.bat reset` replace le clavier en bas à droite ;
- `clavier.bat debug` le lance avec une console, pour lire les erreurs.

Les erreurs de démarrage s'affichent aussi dans une fenêtre et sont
enregistrées dans `%APPDATA%\ClicPy\clavier.log`.

## Utilisation depuis Python

```python
import clicpy

# Tout-en-un : clic -> effacement -> saisie
clicpy.fill_field("Bloc-notes", 200, 150, "Bonjour à tous", enter=True)

# Ou étape par étape
clicpy.click("Mon application", 120, 80)
clicpy.clear_field("home-end")
clicpy.write("Jérôme")
```

## Méthodes de saisie

| Méthode | Fonctionnement | Quand l'utiliser |
|---|---|---|
| `unicode` | Envoie chaque caractère en Unicode | Par défaut : la plupart des applications, tous les caractères, tous les claviers |
| `keys` | Simule les vraies touches selon la disposition clavier (Maj, AltGr…) | Applications qui ignorent la saisie Unicode : Java, anciens logiciels, Citrix, bureau à distance |
| `paste` | Copie dans le presse-papiers puis Ctrl+V | Textes longs, ou applications qui refusent toute frappe simulée |

Avec `keys`, un caractère absent du clavier (par exemple « ê », qui nécessite
une touche morte en AZERTY) est envoyé en Unicode. Avec `paste`, le texte qui
était dans le presse-papiers est remis ensuite. Une image ou un fichier copié
avant, en revanche, est perdu.

## Méthodes d'effacement

| Mode | Touches simulées | Quand l'utiliser |
|---|---|---|
| `ctrl-a` | Ctrl+A, Suppr | La plupart des champs |
| `home-end` | Début, Maj+Fin, Suppr | Quand Ctrl+A sélectionne autre chose que le champ |
| `backspace` | Fin, puis 50 × Retour arrière | Champs qui ignorent la sélection |
| `none` | — | Ajouter du texte sans effacer |

## Limites

- Si l'application cible est lancée **en administrateur**, le script doit l'être aussi :
  Windows bloque les entrées simulées d'un processus moins privilégié, sans aucune
  erreur. ClicPy le détecte et s'arrête avec un message clair. Pour désactiver
  ce contrôle : `set CLICPY_SKIP_ADMIN_CHECK=1`.
- La session doit être ouverte et l'écran déverrouillé : les entrées simulées ne
  fonctionnent pas sur un écran verrouillé ou une session RDP réduite.
- Pendant l'exécution, ne touchez pas à la souris ni au clavier.
- Écrans de connexion, UAC et jeux en plein écran (DirectInput) ne sont pas pris en charge.

## Tests

À lancer sous Windows, dans une session de bureau ouverte :

```bat
pip install pyvisa pyvisa-py pyvisa-sim
python -m unittest discover -s tests -v
```

Les multimètres y sont simulés (`tests/sim_instruments.yaml`), donc aucun
appareil n'est nécessaire.
