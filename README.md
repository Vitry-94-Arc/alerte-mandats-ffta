# Alerte Mandats Tir à l'Arc (FFTA & Comités)

Ce projet surveille automatiquement la mise en ligne des mandats de tir à l'arc (FFTA, Inscript'Arc, KiTirOu et Comités Régionaux/Départementaux) et envoie une alerte sur Telegram.

## Installation rapide

1. Créez un bot Telegram via @BotFather et récupérez votre `TELEGRAM_TOKEN` ainsi que votre `TELEGRAM_CHAT_ID` (via @userinfobot).
2. Créez un dépôt privé sur GitHub et importez tous les fichiers contenus dans cette archive (y compris le dossier caché `.github`).
3. Dans les paramètres du dépôt GitHub (**Settings > Secrets and variables > Actions**), ajoutez les deux secrets :
   - `TELEGRAM_TOKEN`
   - `TELEGRAM_CHAT_ID`
4. Allez dans l'onglet **Actions** de votre dépôt GitHub et lancez manuellement le workflow **Surveillance Mandats FFTA** pour tester.

## Personnalisation

Ouvrez `scraper.py` pour ajuster :
- `DEPARTEMENTS` : liste des départements à filtrer (ex: `["44", "85"]`) ou `[]` pour toute la France.
- `DISCIPLINES_VOULUES` : liste des disciplines (ex: `["18m", "3D"]`) ou `[]` pour toutes.
- `SITES_COMITES` : ajoutez ou retirez les URLs des calendriers de vos Comités Départementaux ou Régionaux.
