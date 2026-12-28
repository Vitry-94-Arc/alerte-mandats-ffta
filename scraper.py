import json
import os
import re
from datetime import datetime
from urllib.parse import quote, urljoin
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

# ==========================================
# 1. CONFIGURATION DES FILTRES
# ==========================================
DEPARTEMENTS = []  # Laisser vide [] pour toute la France, ou ex: ["44", "85", "49"]
DISCIPLINES_VOULUES = []  # Laisser vide [] pour toutes, ou ex: ["18m", "3D", "Nature"]

# ==========================================
# 2. LISTE DES SITES DE COMITÉS (CD / CR)
# ==========================================
SITES_COMITES = [
    {"nom": "CR Bretagne", "url": "https://tiralarcbretagne.fr"},
    {"nom": "CR Île-de-France", "url": "https://tiralarcidf.com"},
    {"nom": "CR Auvergne-Rhône-Alpes", "url": "https://tirarc-auvergnerhonealpes.fr"},
    {"nom": "CR Hauts-de-France", "url": "https://arc-hauts-de-france.com"},
    {"nom": "CD 28 (Eure-et-Loir)", "url": "https://archers28.fr"},
    {"nom": "CD 34 (Hérault)", "url": "https://cd34tirarc.com"},
    {"nom": "CD 35 (Ille-et-Vilaine)", "url": "https://cd35tiralarc.com"},
    {"nom": "CD 83 (Var)", "url": "https://cdar83.fr"},
    {"nom": "CD 94 (Val-de-Marne)", "url": "https://arc-cd94.fr"},
]

WHATSAPP_PHONE = os.environ.get("WHATSAPP_PHONE")
WHATSAPP_APIKEY = os.environ.get("WHATSAPP_APIKEY")
FICHIER_MEMOIRE = "mandats_vus.json"
FICHIER_WEB = "mandats.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


def charger_json(chemin):
    if os.path.exists(chemin):
        with open(chemin, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def sauvegarder_json(chemin, donnees):
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(donnees, f, indent=2, ensure_ascii=False)


def envoyer_whatsapp(message):
    if not WHATSAPP_PHONE or not WHATSAPP_APIKEY:
        print(f"[SIMULATION WHATSAPP]\n{message}\n" + "-" * 40)
        return
    url = f"https://callmebot.com{WHATSAPP_PHONE}&text={quote(message)}&apikey={WHATSAPP_APIKEY}"
    try:
        requests.get(url, timeout=15)
    except Exception as e:
        print(f"Erreur WhatsApp : {e}")


def correspond_aux_filtres(texte):
    texte_min = texte.lower()
    if DISCIPLINES_VOULUES and not any(d.lower() in texte_min for d in DISCIPLINES_VOULUES):
        return False
    if DEPARTEMENTS:
        if not any(re.search(rf"(?:\b|\(){dep}(?:\d{{3}}|\b|\))", texte) for dep in DEPARTEMENTS):
            return False
    return True


def extraire_depuis_html(html, base_url, source_nom, appliquer_filtre_dep=True):
    trouvailles = []
    soup = BeautifulSoup(html, "html.parser")

    for lien in soup.find_all("a", href=True):
        texte_lien = lien.get_text(strip=True)
        href = lien["href"].strip()

        est_mandat = "mandat" in texte_lien.lower() or (
            href.lower().endswith(".pdf") and "mandat" in href.lower()
        )
        if not est_mandat:
            continue

        url_absolue = urljoin(base_url, href)
        conteneur = (
            lien.find_parent("tr")
            or lien.find_parent("article")
            or lien.find_parent("li")
            or lien.find_parent("div", class_=re.compile(r"views-row|event|concours|card|item|row"))
            or lien.parent
        )
        infos = " | ".join(conteneur.stripped_strings) if conteneur else texte_lien
        infos = re.sub(r"\s+", " ", infos)[:240]

        if appliquer_filtre_dep and not correspond_aux_filtres(infos):
            continue

        trouvailles.append({
            "source": source_nom,
            "url": url_absolue,
            "infos": infos,
            "date_ajout": datetime.now().strftime("%d/%m/%Y %H:%M"),
        })
    return trouvailles


def scraper_avec_navigateur(url, source_nom, appliquer_filtre_dep=True):
    """Charge la page dans Chromium pour exécuter le JavaScript (indispensable pour FFTA)."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(user_agent=HEADERS["User-Agent"])
            page.goto(url, wait_until="networkidle", timeout=35000)
            page.wait_for_timeout(3000)  # Laisse le temps aux listes AJAX de s'afficher
            html = page.content()
            browser.close()
        return extraire_depuis_html(html, url, source_nom, appliquer_filtre_dep)
    except Exception as e:
        print(f"[Erreur Navigateur] {source_nom} : {e}")
        return []


def main():
    mandats_vus = charger_json(FICHIER_MEMOIRE)
    liste_web = charger_json(FICHIER_WEB)
    tous_les_resultats = []

    # 1. FFTA Officiel (via navigateur Chromium)
    url_ffta = "https://www.ffta.fr/competitions"
    if DEPARTEMENTS:
        query_deps = "&".join([f"dep[]={d}" for d in DEPARTEMENTS])
        url_ffta = f"{url_ffta}?{query_deps}"
    tous_les_resultats.extend(scraper_avec_navigateur(url_ffta, "FFTA Officiel", appliquer_filtre_dep=False))

    # 2. Inscript'Arc (via navigateur Chromium)
    tous_les_resultats.extend(
        scraper_avec_navigateur("https://www.inscriptarc.fr/competitions", "Inscript'Arc", appliquer_filtre_dep=True)
    )

    # 3. KiTirOu (via navigateur Chromium)
    tous_les_resultats.extend(
        scraper_avec_navigateur("https://kitirou.com/calendrier-ffta", "KiTirOu", appliquer_filtre_dep=True)
    )

    # 4. Sites des Comités Régionaux et Départementaux
    for site in SITES_COMITES:
        try:
            resp = requests.get(site["url"], headers=HEADERS, timeout=15)
            if resp.ok:
                tous_les_resultats.extend(
                    extraire_depuis_html(resp.text, site["url"], site["nom"], appliquer_filtre_dep=True)
                )
        except Exception as e:
            print(f"[Erreur] {site['nom']} : {e}")

    print(f"Total brut trouvé avant dédoublonnage : {len(tous_les_resultats)}")

    nouveaux_items = []
    for item in tous_les_resultats:
        if item["url"] not in mandats_vus:
            mandats_vus.append(item["url"])
            nouveaux_items.append(item)
            liste_web.insert(0, item)

    if nouveaux_items:
        for i in range(0, len(nouveaux_items), 5):
            lot = nouveaux_items[i:i + 5]
            lignes = [f"🎯 *Nouveaux mandats tir à l'arc ({len(lot)})* :\n"]
            for it in lot:
                lignes.append(f"• *{it['source']}* : {it['infos']}\n📄 {it['url']}\n")
            envoyer_whatsapp("\n".join(lignes))

        sauvegarder_json(FICHIER_MEMOIRE, mandats_vus)
        sauvegarder_json(FICHIER_WEB, liste_web[:300])
        print(f"✅ {len(nouveaux_items)} nouveau(x) mandat(s) ajouté(s).")
    else:
        # Crée mandats.json vide s'il n'existe pas encore pour éviter une erreur sur le site web
        if not os.path.exists(FICHIER_WEB):
            sauvegarder_json(FICHIER_WEB, [])
        print("Aucun nouveau mandat.")


if __name__ == "__main__":
    main()
