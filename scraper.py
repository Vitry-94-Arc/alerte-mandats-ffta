import hashlib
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


def generer_id(texte):
    nettoye = re.sub(r"\W+", "", texte.lower())[:120]
    return hashlib.md5(nettoye.encode("utf-8")).hexdigest()


def extraire_tous_concours(html, base_url, source_nom, appliquer_filtre_dep=True):
    """Extrait tous les blocs de compétitions, avec ou sans lien vers un mandat."""
    trouvailles = []
    soup = BeautifulSoup(html, "html.parser")

    # Cibler les conteneurs de lignes/cartes de compétitions
    blocs = soup.select("tr, article, .views-row, .event-item, .concours-item, .card")
    if not blocs:
        blocs = soup.find_all(["li", "div"])

    ids_locaux = set()

    for bloc in blocs:
        infos = " | ".join(bloc.stripped_strings)
        infos = re.sub(r"\s+", " ", infos).strip()

        # Ignorer les blocs trop courts (menus) ou trop longs (conteneurs globaux de page)
        if len(infos) < 25 or len(infos) > 450:
            continue

        # Vérifier que le bloc ressemble à un concours (contient une date ou un mot-clé de tir à l'arc)
        a_date = re.search(r"\b\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?\b|\b(janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\b", infos, re.I)
        a_mot_cle = re.search(r"\b(18\s*m|3d|nature|campagne|tae|beursault|salle|ext[ée]rieur|f[ée]d[ée]ral|archers|tir|concours|championnat|mandat)\b", infos, re.I)
        if not (a_date and a_mot_cle):
            continue

        if appliquer_filtre_dep and not correspond_aux_filtres(infos):
            continue

        # Chercher un lien Mandat/PDF en priorité, sinon un lien vers la fiche du concours
        lien_mandat = None
        lien_fiche = base_url

        for a in bloc.find_all("a", href=True):
            txt_a = a.get_text(strip=True).lower()
            href = a["href"].strip()
            if not href or href.startswith("#") or href.startswith("javascript:"):
                continue
            url_abs = urljoin(base_url, href)

            if "mandat" in txt_a or (href.lower().endswith(".pdf") and "mandat" in href.lower()) or href.lower().endswith(".pdf"):
                lien_mandat = url_abs
                break
            elif lien_fiche == base_url:
                lien_fiche = url_abs

        uid = generer_id(f"{source_nom}_{infos[:100]}")
        if uid in ids_locaux:
            continue
        ids_locaux.add(uid)

        trouvailles.append({
            "id": uid,
            "source": source_nom,
            "infos": infos[:280],
            "a_mandat": bool(lien_mandat),
            "url": lien_mandat if lien_mandat else lien_fiche,
            "date_ajout": datetime.now().strftime("%d/%m/%Y %H:%M"),
        })

    return trouvailles


def scraper_avec_navigateur(url, source_nom, appliquer_filtre_dep=True):
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(user_agent=HEADERS["User-Agent"])
            page.goto(url, wait_until="networkidle", timeout=35000)
            page.wait_for_timeout(3000)
            html = page.content()
            browser.close()
        return extraire_tous_concours(html, url, source_nom, appliquer_filtre_dep)
    except Exception as e:
        print(f"[Erreur Navigateur] {source_nom} : {e}")
        return []


def main():
    mandats_notifies = set(charger_json(FICHIER_MEMOIRE))
    anciens_concours = {c.get("id", c.get("url")): c for c in charger_json(FICHIER_WEB)}
    tous_les_resultats = []

    # 1. FFTA Officiel
    url_ffta = "https://ffta.fr"
    if DEPARTEMENTS:
        url_ffta += "?" + "&".join([f"dep[]={d}" for d in DEPARTEMENTS])
    tous_les_resultats.extend(scraper_avec_navigateur(url_ffta, "FFTA Officiel", appliquer_filtre_dep=False))

    # 2. Inscript'Arc
    tous_les_resultats.extend(scraper_avec_navigateur("https://inscriptarc.fr", "Inscript'Arc", appliquer_filtre_dep=True))

    # 3. KiTirOu
    tous_les_resultats.extend(scraper_avec_navigateur("https://kitirou.com", "KiTirOu", appliquer_filtre_dep=True))

    # 4. Sites Comités
    for site in SITES_COMITES:
        try:
            resp = requests.get(site["url"], headers=HEADERS, timeout=15)
            if resp.ok:
                tous_les_resultats.extend(extraire_tous_concours(resp.text, site["url"], site["nom"], appliquer_filtre_dep=True))
        except Exception as e:
            print(f"[Erreur] {site['nom']} : {e}")

    nouvelles_alertes_whatsapp = []

    for item in tous_les_resultats:
        cid = item["id"]
        # Mise à jour ou ajout dans la base web
        if cid in anciens_concours:
            # Conserver la date de première détection, mais mettre à jour le statut mandat/URL
            item["date_ajout"] = anciens_concours[cid].get("date_ajout", item["date_ajout"])
        anciens_concours[cid] = item

        # Déclencher une alerte WhatsApp uniquement si le mandat est disponible et pas encore notifié
        if item["a_mandat"] and item["url"] not in mandats_notifies:
            mandats_notifies.add(item["url"])
            nouvelles_alertes_whatsapp.append(item)

    if nouvelles_alertes_whatsapp:
        for i in range(0, len(nouvelles_alertes_whatsapp), 5):
            lot = nouvelles_alertes_whatsapp[i:i + 5]
            lignes = [f"🎯 *Nouveaux mandats disponibles ({len(lot)})* :\n"]
            for it in lot:
                lignes.append(f"• *{it['source']}* : {it['infos']}\n📄 {it['url']}\n")
            envoyer_whatsapp("\n".join(lignes))

    # Sauvegarde pour le site web (trié : mandats disponibles en premier, puis plus récents)
    liste_finale = list(anciens_concours.values())
    liste_finale.sort(key=lambda x: (not x.get("a_mandat", False), x.get("date_ajout", "")), reverse=False)

    sauvegarder_json(FICHIER_MEMOIRE, list(mandats_notifies))
    sauvegarder_json(FICHIER_WEB, liste_finale[:600])
    print(f"✅ Base web mise à jour : {len(liste_finale)} concours au total ({len(nouvelles_alertes_whatsapp)} nouveaux mandats).")


if __name__ == "__main__":
    main()
