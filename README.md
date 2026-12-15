# ClicPy

Petit utilitaire Python pour **écrire dans une fenêtre Windows** en simulant la
souris et le clavier : il clique dans un champ, l'efface, puis tape une valeur.

- Aucune dépendance : seulement la bibliothèque standard (`ctypes` + API Win32 `SendInput`).
- Gère les accents et tous les caractères Unicode (é, à, ç, €, emojis…), quelle que soit la disposition du clavier.
- Coordonnées **relatives à la fenêtre** par défaut : le script fonctionne même si la fenêtre est déplacée.
- Gère la mise à l'échelle de l'affichage (DPI 125 %, 150 %…).
- Python 3.8 ou plus, **Windows uniquement**.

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
python -m clicpy position
```

Cliquez sur la fenêtre cible, survolez le champ voulu, puis notez les valeurs
`relatif=(x, y)`. Arrêtez avec `Ctrl+C`.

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

Chaque champ accepte les mêmes options que `fill_field` (`clear`, `enter`, `tab`,
`delay`, `interval`, `relative`, `window`).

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

## Méthodes d'effacement

| Mode | Touches simulées | Quand l'utiliser |
|---|---|---|
| `ctrl-a` | Ctrl+A, Suppr | La plupart des champs |
| `home-end` | Début, Maj+Fin, Suppr | Quand Ctrl+A sélectionne autre chose que le champ |
| `backspace` | Fin, puis 50 × Retour arrière | Champs qui ignorent la sélection |
| `none` | — | Ajouter du texte sans effacer |

## Limites

- Si l'application cible est lancée **en administrateur**, le script doit l'être aussi
  (Windows bloque les entrées simulées d'un processus moins privilégié).
- La session doit être ouverte et l'écran déverrouillé : les entrées simulées ne
  fonctionnent pas sur un écran verrouillé ou une session RDP réduite.
- Pendant l'exécution, ne touchez pas à la souris ni au clavier.
