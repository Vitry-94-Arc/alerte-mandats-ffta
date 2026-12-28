import hashlib
import io
import json
import os
import re
from datetime import datetime
from urllib.parse import quote, urljoin
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from pypdf import PdfReader

# ==========================================
# 1. CONFIGURATION DES FILTRES
# ==========================================
DEPARTEMENTS = []  # Laisser vide [] pour toute la France, ou ex: ["44", "85", "49"]
DISCIPLINES_VOULUES = []  # Laisser vide [] pour toutes, ou ex: ["18m", "3D", "Nature"]

# ==========================================
# 2. LISTE DES SITES DE COMITÉS RÉGIONAUX (CR) & DÉPARTEMENTAUX (CD)
# ==========================================
SITES_COMITES = [
    {"nom": "CR Bretagne", "url": "https://tiralarcbretagne.fr/?page_id=103"},
    {"nom": "CR Île-de-France", "url": "https://tiralarcidf.com/pages/vs_concours.php"},
    {"nom": "CR Auvergne-Rhône-Alpes", "url": "https://www.tirarc-auvergnerhonealpes.fr/calendrier/"},
    {"nom": "CR Hauts-de-France", "url": "https://www.arc-hauts-de-france.com/competitions/"},
    {"nom": "CR Grand Est", "url": "https://dev.tiralarc-grand-est.fr/vie-sportive/"},
    {"nom": "CR Normandie", "url": "https://tiralarc-normandie.fr/calendrier-hivernal-2026/"},
    {"nom": "CR Nouvelle-Aquitaine", "url": "https://www.crnata.fr/calendrier-general-ete-2025/"},
    {"nom": "CR Centre-Val de Loire", "url": "https://www.tiralarc-centrevaldeloire.fr/"},
    {"nom": "CR Pays de la Loire", "url": "https://www.paysdelaloire-tiralarc.fr/"},
    {"nom": "CR Occitanie", "url": "https://www.tiralarc-occitanie.fr/"},
    {"nom": "CR Bourgogne-Franche-Comté", "url": "https://www.tiralarc-bfc.fr/"},
    {"nom": "CR PACA", "url": "https://www.tiralarc-paca.fr/"},
    {"nom": "CD 28 (Eure-et-Loir)", "url": "https://www.archers28.fr/index.php/calendrier-cd28"},
    {"nom": "CD 34 (Hérault)", "url": "https://www.cd34tirarc.com/mandats-des-concours/"},
    {"nom": "CD 35 (Ille-et-Vilaine)", "url": "https://www.cd35tiralarc.com/evenements"},
    {"nom": "CD 44 (Loire-Atlantique)", "url": "https://www.cd44tiralarc.fr/"},
    {"nom": "CD 45 (Loiret)", "url": "https://tiralarccd45.jimdoweb.com/le-calendrier-les-mandats/concours-r%C3%A9gionaux/"},
    {"nom": "CD 49 (Maine-et-Loire)", "url": "https://www.cd49tiralarc.fr/"},
    {"nom": "CD 56 (Morbihan)", "url": "https://www.cd56tiralarc.fr/"},
    {"nom": "CD 62 (Pas-de-Calais)", "url": "https://cdta62.fr/download-category/mandats/"},
    {"nom": "CD 78 (Yvelines)", "url": "https://www.tiralarc78.fr/"},
    {"nom": "CD 83 (Var)", "url": "https://www.cdar83.fr/en-savoir-plus/mandats-168723"},
    {"nom": "CD 85 (Vendée)", "url": "https://www.cd85tiralarc.fr/"},
    {"nom": "CD 91 (Essonne)", "url": "https://www.tiralarc91.fr/"},
    {"nom": "CD 92 (Hauts-de-Seine)", "url": "https://www.tiralarc92.com/en-savoir-plus/mandats-et-resultats-78700"},
    {"nom": "CD 94 (Val-de-Marne)", "url": "https://arc-cd94.fr/mandats/"},
    {"nom": "CD 95 (Val-d'Oise)", "url": "https://www.arccd95.fr/concours-2025-2026/"},
]

WHATSAPP_PHONE = os.environ.get("WHATSAPP_PHONE")
WHATSAPP_APIKEY = os.environ.get("WHATSAPP_APIKEY")
FICHIER_MEMOIRE = "mandats_vus.json"
FICHIER_WEB = "mandats.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# Mots à ignorer lorsqu'on cherche le nom de la ville après un code postal
MOTS_EXCLUS_VILLE = {
    "france", "cedex", "rue", "avenue", "boulevard", "chemin", "route", "impasse",
    "gymnase", "complexe", "salle", "stade", "terrain", "espace", "parc", "hall",
    "tel", "tél", "mail", "email", "http", "https", "www", "ffta", "mandat"
}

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
    url = f"https://api.callmebot.com/whatsapp.php?phone={WHATSAPP_PHONE}&text={quote(message)}&apikey={WHATSAPP_APIKEY}"
    try:
        requests.get(url, timeout=15)
    except Exception as e:
        print(f"Erreur WhatsApp : {e}")

def extraire_lieu_depuis_texte(texte):
    """Cherche un code postal (5 chiffres) + nom de commune dans un texte brut ou PDF."""
    if not texte:
        return None, None

    # Nettoyage des retours à la ligne multiples
    propre = re.sub(r"[\r\n\t]+", " ", texte)
    propre = re.sub(r"\s{2,}", " ", propre)

    # 1. Motif standard : 44310 CORCOUE SUR LOGNE ou 44310 Saint-Philbert-de-Grand-Lieu
    for m in re.finditer(r"\b((?:0[1-9]|[1-8]\d|9[0-5]|97[1-6])\d{3})\s+([A-ZÀ-Ÿ][A-Za-zÀ-ÿ'\-\s]{2,38})", propre):
        cp = m.group(1)
        candidat = m.group(2).strip()
        # Couper au premier séparateur ou mot non pertinent
        candidat = re.split(r"[|,;/()\d\n]|\b(?:Tél|Tel|Mail|GPS|Gymnase|Salle|Complexe|Stade|Rue|Avenue|Route|Chemin|Le|La|Les|Du|De|Des|Au|Aux|En|Pour|Par)\b", candidat)[0].strip(" -'")
        mots = [w for w in candidat.split() if w.lower() not in MOTS_EXCLUS_VILLE]
        if mots and 2 <= len(" ".join(mots)) <= 35:
            ville = " ".join(mots).title()
            # Remettre les particules françaises en minuscule
            ville = re.sub(r"\b(De|Du|Des|La|Le|Les|Sur|Sous|En|L'|D')\b", lambda x: x.group(1).lower(), ville)
            ville = ville[0].upper() + ville[1:]
            return cp, ville

    # 2. Motif département entre parenthèses : Nantes (44)
    m_par = re.search(r"\b([A-ZÀ-Ÿ][A-Za-zÀ-ÿ'\-\s]{2,30})\s*\(((?:0[1-9]|[1-8]\d|9[0-5]|2A|2B))\)", propre)
    if m_par:
        ville = m_par.group(1).strip(" -'").title()
        dep = m_par.group(2).upper()
        return f"{dep}000", ville

    return None, None

def lire_lieu_dans_pdf(url_pdf):
    """Télécharge les premières pages d'un mandat PDF et extrait le code postal et la ville."""
    try:
        resp = requests.get(url_pdf, headers=HEADERS, timeout=12, stream=True)
        if not resp.ok:
            return None, None

        # Limiter la lecture à 2 Mo maximum pour éviter les PDF trop lourds
        contenu = b""
        for chunk in resp.iter_content(chunk_size=65536):
            contenu += chunk
            if len(contenu) > 2 * 1024 * 1024:
                break

        reader = PdfReader(io.BytesIO(contenu))
        texte_pdf = ""
        # Lire uniquement les 2 premières pages (l'adresse du greffe/pas de tir est toujours en page 1 ou 2)
        for page in reader.pages[:2]:
            texte_pdf += "\n" + (page.extract_text() or "")

        return extraire_lieu_depuis_texte(texte_pdf)
    except Exception as e:
        print(f"[Info PDF] Lecture impossible pour {url_pdf} : {e}")
        return None, None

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
    trouvailles = []
    soup = BeautifulSoup(html, "html.parser")

    blocs = soup.select("tr, article, .views-row, .event-item, .concours-item, .card, .download-item, li")
    if not blocs:
        blocs = soup.find_all("div")

    ids_locaux = set()

    for bloc in blocs:
        infos = " | ".join(bloc.stripped_strings)
        infos = re.sub(r"\s+", " ", infos).strip()

        if len(infos) < 20 or len(infos) > 480:
            continue

        a_date = re.search(
            r"\b\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?\b|\b(janvier|janv|février|fevrier|févr|mars|avril|avr|mai|juin|juillet|juil|août|aout|septembre|sept|octobre|oct|novembre|nov|décembre|decembre|déc)\b",
            infos,
            re.I,
        )
        a_mot_cle = re.search(
            r"\b(18\s*m|2x18|3d|nature|campagne|tae|beursault|salle|ext[ée]rieur|f[ée]d[ée]ral|archers|tir|concours|championnat|mandat|loisirs|jeunes|para)\b",
            infos,
            re.I,
        )
        if not (a_date and a_mot_cle):
            continue

        lien_mandat = None
        lien_fiche = base_url

        for a in bloc.find_all("a", href=True):
            txt_a = a.get_text(strip=True).lower()
            href = a["href"].strip()
            if not href or href.startswith("#") or href.startswith("javascript:") or href.startswith("mailto:"):
                continue
            url_abs = urljoin(base_url, href)

            if (
                "mandat" in txt_a
                or "télécharger" in txt_a
                or "telecharger" in txt_a
                or href.lower().endswith(".pdf")
            ):
                lien_mandat = url_abs
                break
            elif lien_fiche == base_url:
                lien_fiche = url_abs

        uid = generer_id(f"{source_nom}_{infos[:100]}")
        if uid in ids_locaux:
            continue
        ids_locaux.add(uid)

        cp, ville = extraire_lieu_depuis_texte(infos)

        trouvailles.append({
            "id": uid,
            "source": source_nom,
            "infos": infos[:280],
            "a_mandat": bool(lien_mandat),
            "url": lien_mandat if lien_mandat else lien_fiche,
            "cp": cp or "",
            "ville": ville or "",
            "filtrer_dep": appliquer_filtre_dep,
            "date_ajout": datetime.now().strftime("%d/%m/%Y %H:%M"),
        })

    return trouvailles

def scraper_urls_avec_navigateur(liste_pages):
    resultats = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(user_agent=HEADERS["User-Agent"])
            page = context.new_page()

            for item in liste_pages:
                try:
                    page.goto(item["url"], wait_until="networkidle", timeout=30000)
                    page.wait_for_timeout(2500)
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    page.wait_for_timeout(1500)
                    html = page.content()
                    trouves = extraire_tous_concours(
                        html, item["url"], item["nom"], appliquer_filtre_dep=item.get("filtrer_dep", True)
                    )
                    print(f"[{item['nom']}] -> {len(trouves)} concours trouvés")
                    resultats.extend(trouves)
                except Exception as e:
                    print(f"[Erreur page] {item['nom']} : {e}")

            browser.close()
    except Exception as e:
        print(f"[Erreur Chromium] : {e}")
    return resultats

def main():
    mandats_notifies = set(charger_json(FICHIER_MEMOIRE))
    anciens_concours = {c.get("id", c.get("url")): c for c in charger_json(FICHIER_WEB)}
    tous_les_resultats = []

    pages_dynamiques = []
    for num_page in range(3):
        url_ffta = f"https://www.ffta.fr/competitions?sort_by=start&sort_order=ASC&page={num_page}"
        if DEPARTEMENTS:
            url_ffta += "&" + "&".join([f"dep[]={d}" for d in DEPARTEMENTS])
        pages_dynamiques.append({"nom": f"FFTA Officiel (p.{num_page + 1})", "url": url_ffta, "filtrer_dep": False})

    pages_dynamiques.extend([
        {"nom": "Inscript'Arc", "url": "https://www.inscriptarc.fr/competitions", "filtrer_dep": True},
        {"nom": "KiTirOu", "url": "https://kitirou.com/calendrier-ffta", "filtrer_dep": True},
        {"nom": "CR Auvergne-Rhône-Alpes", "url": "https://www.tirarc-auvergnerhonealpes.fr/calendrier/", "filtrer_dep": True},
        {"nom": "CR Grand Est", "url": "https://dev.tiralarc-grand-est.fr/vie-sportive/", "filtrer_dep": True},
        {"nom": "CR Normandie", "url": "https://tiralarc-normandie.fr/calendrier-hivernal-2026/", "filtrer_dep": True},
    ])

    tous_les_resultats.extend(scraper_urls_avec_navigateur(pages_dynamiques))

    urls_deja_faites = {p["url"] for p in pages_dynamiques}
    for site in SITES_COMITES:
        if site["url"] in urls_deja_faites:
            continue
        try:
            resp = requests.get(site["url"], headers=HEADERS, timeout=15)
            if resp.ok:
                trouves = extraire_tous_concours(resp.text, site["url"], site["nom"], appliquer_filtre_dep=True)
                if trouves:
                    print(f"[{site['nom']}] -> {len(trouves)} concours trouvés")
                tous_les_resultats.extend(trouves)
        except Exception as e:
            print(f"[Erreur HTTP] {site['nom']} : {e}")

    nouvelles_alertes_whatsapp = []
    pdfs_lus_ce_run = 0

    for item in tous_les_resultats:
        cid = item["id"]
        ancien = anciens_concours.get(cid)

        # Réutiliser le lieu déjà extrait précédemment pour éviter de retélécharger le même PDF
        if ancien and ancien.get("ville"):
            item["cp"] = ancien.get("cp", "")
            item["ville"] = ancien.get("ville", "")
        elif item["a_mandat"] and (not item["ville"] or not item["cp"]) and pdfs_lus_ce_run < 40:
            # Lire le mandat PDF pour trouver la ville et le code postal exacts
            cp_pdf, ville_pdf = lire_lieu_dans_pdf(item["url"])
            pdfs_lus_ce_run += 1
            if ville_pdf:
                item["cp"] = cp_pdf or item["cp"]
                item["ville"] = ville_pdf
                # Enrichir infos pour les filtres et la recherche
                item["infos"] = f"{item['cp']} {item['ville']} | {item['infos']}"[:300]

        if item.pop("filtrer_dep", True) and not correspond_aux_filtres(f"{item['cp']} {item['ville']} {item['infos']}"):
            continue

        if ancien:
            item["date_ajout"] = ancien.get("date_ajout", item["date_ajout"])
        anciens_concours[cid] = item

        if item["a_mandat"] and item["url"] not in mandats_notifies:
            mandats_notifies.add(item["url"])
            nouvelles_alertes_whatsapp.append(item)

    if nouvelles_alertes_whatsapp:
        for i in range(0, len(nouvelles_alertes_whatsapp), 5):
            lot = nouvelles_alertes_whatsapp[i:i + 5]
            lignes = [f"🎯 *Nouveaux mandats disponibles ({len(lot)})* :\n"]
            for it in lot:
                lieu_str = f"{it['ville']} ({it['cp'][:2]})" if it.get("ville") and it.get("cp") else it.get("ville", "")
                prefixe = f"📍 {lieu_str} — " if lieu_str else ""
                lignes.append(f"• *{it['source']}* : {prefixe}{it['infos']}\n📄 {it['url']}\n")
            envoyer_whatsapp("\n".join(lignes))

    liste_finale = list(anciens_concours.values())
    liste_finale.sort(key=lambda x: (not x.get("a_mandat", False), x.get("date_ajout", "")), reverse=False)

    sauvegarder_json(FICHIER_MEMOIRE, list(mandats_notifies))
    sauvegarder_json(FICHIER_WEB, liste_finale[:1000])
    print(f"✅ Terminé : {len(liste_finale)} concours enregistrés ({pdfs_lus_ce_run} PDF analysés, {len(nouvelles_alertes_whatsapp)} nouveaux mandats).")

if __name__ == "__main__":
    main()
