# ClicPy

Petit utilitaire Python pour **écrire dans une fenêtre Windows** en simulant la
souris et le clavier : il clique dans un champ, l'efface, puis tape une valeur.

- Aucune dépendance : seulement la bibliothèque standard (`ctypes` + API Win32 `SendInput`).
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
python -m unittest discover -s tests -v
```
