import json
import os
import re
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

# ==========================================
# 1. CONFIGURATION DES FILTRES
# ==========================================
# Laisser vide [] pour surveiller TOUTE LA FRANCE (les 101 départements),
# ou lister les numéros voulus : ["44", "85", "35", "56", "75", "94"]
DEPARTEMENTS = []

# Disciplines : laisser vide [] pour toutes, ou filtrer par mots-clés :
# ["18m", "3D", "Nature", "Campagne", "Extérieur", "TAE", "Beursault", "Jeunes"]
DISCIPLINES_VOULUES = []

# ==========================================
# 2. LISTE DES SITES DE COMITÉS (CD / CR) À SURVEILLER
# ==========================================
SITES_COMITES = [
    {"nom": "CR Bretagne", "url": "https://tiralarcbretagne.fr/?page_id=103"},
    {"nom": "CR Île-de-France", "url": "https://tiralarcidf.com/pages/vs_concours.php"},
    {"nom": "CR Auvergne-Rhône-Alpes", "url": "https://www.tirarc-auvergnerhonealpes.fr/calendrier/"},
    {"nom": "CR Hauts-de-France", "url": "https://www.arc-hauts-de-france.com/competitions/"},
    {"nom": "CR Grand Est", "url": "https://dev.tiralarc-grand-est.fr/vie-sportive/"},
    {"nom": "CD 28 (Eure-et-Loir)", "url": "https://www.archers28.fr/index.php/calendrier-cd28"},
    {"nom": "CD 34 (Hérault)", "url": "https://www.cd34tirarc.com/mandats-des-concours/"},
    {"nom": "CD 35 (Ille-et-Vilaine)", "url": "https://www.cd35tiralarc.com/evenements"},
    {"nom": "CD 83 (Var)", "url": "https://www.cdar83.fr/en-savoir-plus/mandats-168723"},
    {"nom": "CD 94 (Val-de-Marne)", "url": "https://arc-cd94.fr/mandats/"},
    {"nom": "CD 95 (Val-d'Oise)", "url": "https://www.arccd95.fr/concours-2025-2026/"},
]

# ==========================================
# 3. CONFIGURATION TELEGRAM & MÉMOIRE
# ==========================================
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
FICHIER_MEMOIRE = "mandats_vus.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


def charger_memoire():
    if os.path.exists(FICHIER_MEMOIRE):
        with open(FICHIER_MEMOIRE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def sauvegarder_memoire(liste_ids):
    with open(FICHIER_MEMOIRE, "w", encoding="utf-8") as f:
        json.dump(liste_ids, f, indent=2, ensure_ascii=False)


def envoyer_telegram(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print(f"[SIMULATION TELEGRAM]\n{message}\n" + "-" * 40)
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        requests.post(url, json=payload, timeout=10)
    except Exception as e:
        print(f"Erreur envoi Telegram : {e}")


def correspond_aux_filtres(texte):
    texte_min = texte.lower()
    if DISCIPLINES_VOULUES:
        if not any(d.lower() in texte_min for d in DISCIPLINES_VOULUES):
            return False
    if DEPARTEMENTS:
        trouve_dep = False
        for dep in DEPARTEMENTS:
            if re.search(rf"(?:\b|\(){dep}(?:\d{{3}}|\b|\))", texte):
                trouve_dep = True
                break
        if not trouve_dep:
            return False
    return True


def analyser_page(source_nom, url, params=None, appliquer_filtre_dep=True):
    """Scrape générique qui repère tous les liens 'Mandat' ou fichiers .pdf de concours."""
    trouvailles = []
    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        for lien in soup.find_all("a", href=True):
            texte_lien = lien.get_text(strip=True)
            href = lien["href"].strip()

            est_mandat = "mandat" in texte_lien.lower() or (
                href.lower().endswith(".pdf") and "mandat" in href.lower()
            )
            if not est_mandat:
                continue

            url_absolue = urljoin(url, href)

            conteneur = (
                lien.find_parent("tr")
                or lien.find_parent("article")
                or lien.find_parent("div", class_=re.compile(r"views-row|event|concours|card|item"))
                or lien.parent
            )
            infos = " | ".join(conteneur.stripped_strings) if conteneur else texte_lien
            infos = re.sub(r"\s+", " ", infos)[:260]

            if appliquer_filtre_dep and not correspond_aux_filtres(infos):
                continue

            trouvailles.append({
                "source": source_nom,
                "url": url_absolue,
                "infos": infos,
            })
    except Exception as e:
        print(f"[Erreur] Impossible de lire {source_nom} ({url}) : {e}")

    return trouvailles


def main():
    mandats_vus = charger_memoire()
    tous_les_resultats = []

    # 1. Source officielle FFTA
    params_ffta = [("discipline", "All"), ("univers", "All"), ("sort_by", "start"), ("sort_order", "ASC")]
    if DEPARTEMENTS:
        params_ffta.extend([("dep[]", dep) for dep in DEPARTEMENTS])
    tous_les_resultats.extend(
        analyser_page("FFTA Officiel", "https://www.ffta.fr/competitions", params=params_ffta, appliquer_filtre_dep=False)
    )

    # 2. Source nationale Inscript'Arc
    tous_les_resultats.extend(
        analyser_page("Inscript'Arc", "https://www.inscriptarc.fr/competitions", appliquer_filtre_dep=True)
    )

    # 3. Source nationale KiTirOu
    tous_les_resultats.extend(
        analyser_page("KiTirOu", "https://kitirou.com/calendrier-ffta", appliquer_filtre_dep=True)
    )

    # 4. Tous les sites de Comités Départementaux / Régionaux configurés
    for site in SITES_COMITES:
        tous_les_resultats.extend(
            analyser_page(site["nom"], site["url"], appliquer_filtre_dep=True)
        )

    nouveaux = 0
    for item in tous_les_resultats:
        uid = item["url"]
        if uid not in mandats_vus:
            mandats_vus.append(uid)
            nouveaux += 1
            msg = (
                f"🎯 <b>Nouveau mandat ({item['source']})</b>\n\n"
                f"📌 {item['infos']}\n\n"
                f"📄 <a href='{uid}'>Ouvrir le mandat / la page</a>"
            )
            envoyer_telegram(msg)

    if nouveaux > 0:
        sauvegarder_memoire(mandats_vus)
        print(f"{nouveaux} nouveau(x) mandat(s) envoyé(s).")
    else:
        print("Aucun nouveau mandat détecté.")


if __name__ == "__main__":
    main()
