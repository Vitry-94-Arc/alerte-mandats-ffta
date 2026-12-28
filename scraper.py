import json
import os
import re
from datetime import datetime
from urllib.parse import quote, urljoin
import requests
from bs4 import BeautifulSoup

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
    {"nom": "CR Grand Est", "url": "https://tiralarc-grand-est.fr"},
    {"nom": "CD 28 (Eure-et-Loir)", "url": "https://archers28.fr"},
    {"nom": "CD 34 (Hérault)", "url": "https://cd34tirarc.com"},
    {"nom": "CD 35 (Ille-et-Vilaine)", "url": "https://cd35tiralarc.com"},
    {"nom": "CD 83 (Var)", "url": "https://cdar83.fr"},
    {"nom": "CD 94 (Val-de-Marne)", "url": "https://arc-cd94.fr"},
    {"nom": "CD 95 (Val-d'Oise)", "url": "https://arccd95.fr"},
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


def analyser_page(source_nom, url, params=None, appliquer_filtre_dep=True):
    trouvailles = []
    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        for lien in soup.find_all("a", href=True):
            texte_lien = lien.get_text(strip=True)
            href = lien["href"].strip()
            est_mandat = "mandat" in texte_lien.lower() or (href.lower().endswith(".pdf") and "mandat" in href.lower())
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
            infos = re.sub(r"\s+", " ", infos)[:240]

            if appliquer_filtre_dep and not correspond_aux_filtres(infos):
                continue

            trouvailles.append({
                "source": source_nom,
                "url": url_absolue,
                "infos": infos,
                "date_ajout": datetime.now().strftime("%d/%m/%Y %H:%M"),
            })
    except Exception as e:
        print(f"[Erreur] {source_nom} : {e}")
    return trouvailles


def main():
    mandats_vus = charger_json(FICHIER_MEMOIRE)
    liste_web = charger_json(FICHIER_WEB)
    tous_les_resultats = []

    params_ffta = [("discipline", "All"), ("univers", "All"), ("sort_by", "start"), ("sort_order", "ASC")]
    if DEPARTEMENTS:
        params_ffta.extend([("dep[]", dep) for dep in DEPARTEMENTS])
    tous_les_resultats.extend(analyser_page("FFTA Officiel", "https://ffta.fr", params=params_ffta, appliquer_filtre_dep=False))
    tous_les_resultats.extend(analyser_page("Inscript'Arc", "https://inscriptarc.fr", appliquer_filtre_dep=True))
    tous_les_resultats.extend(analyser_page("KiTirOu", "https://kitirou.com", appliquer_filtre_dep=True))

    for site in SITES_COMITES:
        tous_les_resultats.extend(analyser_page(site["nom"], site["url"], appliquer_filtre_dep=True))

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
        sauvegarder_json(FICHIER_WEB, liste_web[:300])  # Garde les 300 derniers mandats sur le site
        print(f"{len(nouveaux_items)} nouveau(x) mandat(s) ajouté(s).")
    else:
        print("Aucun nouveau mandat.")


if __name__ == "__main__":
    main()
