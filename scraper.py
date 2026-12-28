from difflib import SequenceMatcher
import hashlib
import io
import json
import math
import os
import re
import subprocess
import tempfile
import unicodedata
from datetime import datetime
from urllib.parse import quote, urljoin, urlparse
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from pypdf import PdfReader

# ==========================================
# 1. CONFIGURATION DES FILTRES
# ==========================================
DEPARTEMENTS = []  # Laisser vide [] pour toute la France, ou ex: ["44", "85", "49"]
DISCIPLINES_VOULUES = []  # Laisser vide [] pour toutes, ou ex: ["18m", "3D", "Nature"]
MAX_ALERTES_DETAILLEES_WHATSAPP = 25

VITRY_LAT = 48.7872
VITRY_LON = 2.3900
FICHIER_GEOCACHE = "geocache_vitry.json"
MAX_APPELS_GEOCODAGE_PAR_RUN = 120

# ==========================================
# 2. LISTE DES SITES DE COMITÉS RÉGIONAUX (CR) & DÉPARTEMENTAUX (CD)
# ==========================================
SITES_COMITES = [
    {"nom": "CR Bretagne", "url": "https://tiralarcbretagne.fr/?page_id=103"},
    {"nom": "CR Île-de-France", "url": "https://tiralarcidf.com/pages/vs_concours.php"},
    {"nom": "CR Île-de-France (Accueil)", "url": "https://tiralarcidf.com/"},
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

MOTS_EXCLUS_VILLE = {
    "france", "cedex", "rue", "avenue", "boulevard", "chemin", "route", "impasse",
    "gymnase", "complexe", "salle", "stade", "terrain", "espace", "parc", "hall",
    "tel", "tél", "mail", "email", "http", "https", "www", "ffta", "mandat"
}

MOIS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre"
]

MOIS_VERS_NUM = {
    "janvier": 1, "janv": 1, "jan": 1,
    "février": 2, "fevrier": 2, "févr": 2, "fevr": 2, "fev": 2,
    "mars": 3, "mar": 3,
    "avril": 4, "avr": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7, "juil": 7,
    "août": 8, "aout": 8,
    "septembre": 9, "sept": 9, "sep": 9,
    "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11,
    "décembre": 12, "decembre": 12, "déc": 12, "dec": 12
}

PAYS_ET_ZONES_HORS_FRANCE = {
    "singapour", "singapore", "sg",
    "belgique", "belgium", "bruxelles", "wallonie", "flandre", "namur", "liège", "liege", "hainaut",
    "suisse", "switzerland", "genève", "geneve", "lausanne", "zurich", "berne", "valais", "fribourg", "vaud",
    "luxembourg", "espagne", "spain", "madrid", "barcelone", "italie", "italy", "rome", "milan",
    "allemagne", "germany", "berlin", "munich", "royaume-uni", "angleterre", "uk", "united kingdom",
    "canada", "québec", "quebec", "montréal", "montreal", "états-unis", "etats-unis", "usa", "united states",
    "monaco", "andorre", "portugal", "pays-bas", "netherlands", "autriche", "pologne",
}

DEPARTEMENTS_FR = {
    f"{i:02d}" for i in range(1, 96)
} | {"2A", "2B", "971", "972", "973", "974", "975", "976", "986", "987", "988"}

MOTS_VIDE_CONCOURS = {
    "concours", "mandat", "tir", "arc", "archers", "compagnie", "club", "tournoi",
    "championnat", "regional", "departemental", "selectif", "qualificatif", "officiel",
    "salle", "exterieur", "du", "de", "des", "la", "le", "les", "au", "aux", "en", "et"
}

DISCIPLINES_CANONIQUES = [
    ("18m", r"\b(?:2\s*x\s*)?18\s*m\b"),
    ("25m", r"\b25\s*m\b"),
    ("3d", r"\b3\s*d\b"),
    ("nature", r"\bnature\b"),
    ("campagne", r"\bcampagne\b"),
    ("beursault", r"\bbeursault\b"),
    ("tae", r"\btae\b|\bfita\b|\bwa\b"),
    ("federal", r"\bf[ée]d[ée]ral\b"),
]

TEXTES_INCONNUS_RE = re.compile(
    r"^(?:à\s*confirmer|a\s*confirmer|nc|n/?a|ind[ée]termin[ée]|non\s*pr[ée]cis[ée])$",
    re.I,
)


def nettoyer_champ_inconnu(val):
    s = (val or "").strip()
    return "" if TEXTES_INCONNUS_RE.match(s) else s


def charger_json(chemin):
    if os.path.exists(chemin):
        with open(chemin, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
    return []


def sauvegarder_json(chemin, donnees):
    tmp = f"{chemin}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(donnees, f, indent=2, ensure_ascii=False)
    os.replace(tmp, chemin)


def charger_geocache():
    if os.path.exists(FICHIER_GEOCACHE):
        with open(FICHIER_GEOCACHE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    return {}


def sauvegarder_geocache(cache):
    tmp = f"{FICHIER_GEOCACHE}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, FICHIER_GEOCACHE)


def distance_haversine_km(lat1, lon1, lat2, lon2):
    rayon_terre_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return round(2 * rayon_terre_km * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def deduire_dep_depuis_source_ou_url(source, url):
    for src in (source or "", url or ""):
        m = re.search(r"\b(?:cd|dep|dept|dpt)[-_ ]?(97[1-6]|98[6-8]|2[ab]|0[1-9]|[1-8]\d|9[0-5])\b", src, re.I)
        if m:
            return m.group(1).upper()
    return None


def geocoder_commune_france(cp, ville, source="", url=""):
    cp_clean = (cp or "").strip().upper()
    ville_clean = nettoyer_champ_inconnu(ville)

    # 1. API Adresse (BAN) uniquement si CP réel (pas un faux CP en 000)
    if ville_clean or re.fullmatch(r"(?:0[1-9]|[1-8]\d|9[0-5])\d{3}", cp_clean):
        params = {"q": f"{ville_clean} {cp_clean}".strip() or cp_clean, "limit": 1}
        if re.fullmatch(r"(?:0[1-9]|[1-8]\d|9[0-5])\d{3}", cp_clean) and not cp_clean.endswith("000"):
            params["postcode"] = cp_clean
        try:
            resp = requests.get("https://api-adresse.data.gouv.fr/search/", params=params, headers=HEADERS, timeout=6)
            resp.raise_for_status()
            features = resp.json().get("features") or []
            if features:
                lon, lat = features[0]["geometry"]["coordinates"]
                return [lat, lon]
        except Exception:
            pass

    # 2. Repli API Découpage administratif (commune)
    try:
        if ville_clean:
            q_params = {"nom": ville_clean, "fields": "centre", "format": "json", "limit": 1}
            if re.fullmatch(r"(?:0[1-9]|[1-8]\d|9[0-5]|2[AB])\d{3}", cp_clean) and not cp_clean.endswith("000"):
                q_params["codePostal"] = cp_clean
            resp = requests.get("https://geo.api.gouv.fr/communes", params=q_params, headers=HEADERS, timeout=6)
            resp.raise_for_status()
            communes = resp.json() or []
            if communes:
                coords = (communes[0].get("centre") or {}).get("coordinates")
                if coords and len(coords) == 2:
                    return [coords[1], coords[0]]
    except Exception:
        pass

    # 3. Repli centroïde du département
    dep = None
    if re.fullmatch(r"(?:97[1-6]|98[6-8]|2[AB]|0[1-9]|[1-8]\d|9[0-5])\d{3}", cp_clean):
        dep = cp_clean[:3] if cp_clean.startswith(("97", "98")) else cp_clean[:2]
    else:
        dep = deduire_dep_depuis_source_ou_url(source, url)

    if dep:
        try:
            resp = requests.get(
                f"https://geo.api.gouv.fr/departements/{dep}",
                params={"fields": "centre"},
                headers=HEADERS,
                timeout=6,
            )
            resp.raise_for_status()
            coords = (resp.json().get("centre") or {}).get("coordinates")
            if coords and len(coords) == 2:
                return [coords[1], coords[0]]
        except Exception:
            pass

    return None


def enrichir_distance_vitry(item, geocache, appels_restants):
    cp = (item.get("cp") or "").strip().upper()
    ville = nettoyer_champ_inconnu(item.get("ville"))
    dep_fallback = deduire_dep_depuis_source_ou_url(item.get("source"), item.get("url"))
    cle = f"{cp}|{ville.lower()}|{dep_fallback or ''}"

    if isinstance(item.get("distance_vitry_km"), (int, float)):
        return appels_restants

    if cle in geocache and geocache[cle]:
        lat, lon = geocache[cle]
        item["distance_vitry_km"] = distance_haversine_km(VITRY_LAT, VITRY_LON, lat, lon)
        return appels_restants

    if appels_restants <= 0:
        return appels_restants

    coords = geocoder_commune_france(cp, ville, item.get("source", ""), item.get("url", ""))
    if coords:
        geocache[cle] = coords
        item["distance_vitry_km"] = distance_haversine_km(VITRY_LAT, VITRY_LON, coords[0], coords[1])

    return appels_restants - 1


def formater_infos_avec_distance(item):
    infos = (item.get("infos") or "").strip()
    dist = item.get("distance_vitry_km")
    if not isinstance(dist, (int, float)):
        return infos
    tag = f"🧭 {dist} km de Vitry"
    if "km de Vitry" in infos:
        return re.sub(r"🧭\s*\d+(?:\.\d+)?\s*km de Vitry", tag, infos)
    return f"{infos} | {tag}" if infos else tag


def normaliser_url(url):
    if not url:
        return ""
    parsed = urlparse(url.strip())
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{parsed.scheme.lower()}://{netloc}{path}{query}" if parsed.scheme else url.strip().rstrip("/")


def envoyer_whatsapp(message):
    if not WHATSAPP_PHONE or not WHATSAPP_APIKEY:
        print(f"[SIMULATION WHATSAPP]\n{message}\n" + "-" * 40)
        return
    url = f"https://api.callmebot.com/whatsapp.php?phone={WHATSAPP_PHONE}&text={quote(message)}&apikey={WHATSAPP_APIKEY}"
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        print(f"Erreur WhatsApp : {e}")


def normaliser_annee(an_str, mois_num):
    maintenant = datetime.now()
    if an_str:
        a = int(an_str)
        return 2000 + a if a < 100 else a
    if maintenant.month >= 10 and mois_num <= 5:
        return maintenant.year + 1
    return maintenant.year


def formater_date_fr(dt):
    j = "1er" if dt.day == 1 else f"{dt.day:02d}"
    return f"{j} {MOIS_FR[dt.month - 1]} {dt.year}"


def extraire_date_depuis_texte(texte):
    if not texte:
        return None, None

    propre = re.sub(r"[\r\n\t]+", " ", texte)

    m_plage_txt = re.search(
        r"\b(?:du\s+)?(\d{1,2})(?:er)?\s*(?:au|et|&|-)\s*(\d{1,2})(?:er)?\s+(janvier|janv\.?|février|fevrier|févr\.?|mars|avril|avr\.?|mai|juin|juillet|juil\.?|août|aout|septembre|sept\.?|octobre|oct\.?|novembre|nov\.?|décembre|decembre|déc\.?)\s*(\d{4})?\b",
        propre,
        re.I,
    )
    if m_plage_txt:
        j1, j2 = int(m_plage_txt.group(1)), int(m_plage_txt.group(2))
        mois = MOIS_VERS_NUM.get(m_plage_txt.group(3).lower().rstrip("."))
        if mois and 1 <= j1 <= 31 and 1 <= j2 <= 31:
            an = normaliser_annee(m_plage_txt.group(4), mois)
            try:
                d1 = datetime(an, mois, j1)
                d2 = datetime(an, mois, j2)
                libelle = formater_date_fr(d1) if j1 == j2 else f"Du {'1er' if j1 == 1 else f'{j1:02d}'} au {formater_date_fr(d2)}"
                return libelle, d2.strftime("%Y-%m-%d")
            except ValueError:
                pass

    m_plage_num = re.search(
        r"\b(?:du\s+)?(\d{1,2})\s*(?:au|et|&|-)\s*(\d{1,2})[\/.-](\d{1,2})(?:[\/.-](\d{2,4}))?\b",
        propre,
        re.I,
    )
    if m_plage_num:
        j1, j2, mois = int(m_plage_num.group(1)), int(m_plage_num.group(2)), int(m_plage_num.group(3))
        if 1 <= mois <= 12 and 1 <= j1 <= 31 and 1 <= j2 <= 31:
            an = normaliser_annee(m_plage_num.group(4), mois)
            try:
                d1 = datetime(an, mois, j1)
                d2 = datetime(an, mois, j2)
                libelle = formater_date_fr(d1) if j1 == j2 else f"Du {'1er' if j1 == 1 else f'{j1:02d}'} au {formater_date_fr(d2)}"
                return libelle, d2.strftime("%Y-%m-%d")
            except ValueError:
                pass

    m_txt = re.search(
        r"\b(\d{1,2})(?:er)?\s+(janvier|janv\.?|février|fevrier|févr\.?|mars|avril|avr\.?|mai|juin|juillet|juil\.?|août|aout|septembre|sept\.?|octobre|oct\.?|novembre|nov\.?|décembre|decembre|déc\.?)\s*(\d{4})?\b",
        propre,
        re.I,
    )
    if m_txt:
        j = int(m_txt.group(1))
        mois = MOIS_VERS_NUM.get(m_txt.group(2).lower().rstrip("."))
        if mois and 1 <= j <= 31:
            an = normaliser_annee(m_txt.group(3), mois)
            try:
                d = datetime(an, mois, j)
                return formater_date_fr(d), d.strftime("%Y-%m-%d")
            except ValueError:
                pass

    m_num = re.search(r"\b(\d{1,2})[\/.-](\d{1,2})(?:[\/.-](\d{2,4}))?\b", propre)
    if m_num:
        j, mois = int(m_num.group(1)), int(m_num.group(2))
        if 1 <= mois <= 12 and 1 <= j <= 31:
            an = normaliser_annee(m_num.group(3), mois)
            try:
                d = datetime(an, mois, j)
                return formater_date_fr(d), d.strftime("%Y-%m-%d")
            except ValueError:
                pass

    return None, None


def extraire_date_mandat_fiable(texte):
    if not texte:
        return None, None

    aujourdhui = datetime.now().strftime("%Y-%m-%d")
    lignes = [re.sub(r"\s+", " ", l).strip() for l in re.splitlines() if l.strip()]
    candidats = []

    for idx, ligne in enumerate(lignes[:80]):
        date_fr, date_iso = extraire_date_depuis_texte(ligne)
        if not date_fr or not date_iso:
            continue

        score = 0
        l_min = ligne.lower()
        if re.search(r"\b(concours|comp[ée]tition|mandat|championnat|tir|greffe|peloton|dimanche|samedi)\b", l_min):
            score += 4
        if re.search(r"\b(du\s+\d|au\s+\d|les\s+\d|\b18\s*m\b|\b3\s*d\b|nature|campagne)\b", l_min):
            score += 3
        if re.search(r"\b([ée]dit[ée]|imprim[ée]|g[ée]n[ée]r[ée]|maj|mise\s*[àa]\s*jour|version|copyright)\b", l_min):
            score -= 8
        if date_iso < aujourdhui:
            score -= 6
        if idx < 25:
            score += 1

        candidats.append((score, idx, date_fr, date_iso))

    if candidats:
        candidats.sort(key=lambda x: (-x[0], x[1]))
        if candidats[0][0] >= -2:
            return candidats[0][2], candidats[0][3]

    return extraire_date_depuis_texte(texte)


def extraire_lieu_depuis_texte(texte):
    if not texte:
        return None, None

    propre = re.sub(r"[\r\n\t]+", " ", texte)
    propre = re.sub(r"\s{2,}", " ", propre)

    for m in re.finditer(r"\b((?:0[1-9]|[1-8]\d|9[0-5]|97[1-6])\d{3})\s+([A-ZÀ-Ÿ][A-Za-zÀ-ÿ'\-\s]{2,38})", propre):
        cp = m.group(1)
        candidat = m.group(2).strip()
        candidat = re.split(
            r"[|,;/()\d\n]|\b(?:Tél|Tel|Mail|GPS|Gymnase|Salle|Complexe|Stade|Rue|Avenue|Route|Chemin|Le|La|Les|Du|De|Des|Au|Aux|En|Pour|Par)\b",
            candidat,
        )[0].strip(" -'")
        mots = [w for w in candidat.split() if w.lower() not in MOTS_EXCLUS_VILLE]
        if mots and 2 <= len(" ".join(mots)) <= 35:
            ville = " ".join(mots).title()
            ville = re.sub(r"\b(De|Du|Des|La|Le|Les|Sur|Sous|En|L'|D')\b", lambda x: x.group(1).lower(), ville)
            ville = ville[0].upper() + ville[1:]
            return cp, ville

    m_par = re.search(r"\b([A-ZÀ-Ÿ][A-Za-zÀ-ÿ'\-\s]{2,30})\s*\(((?:0[1-9]\vert{}[1-8]\d\vert{}9[0-5]\vert{}2A\vert{}2B))\)", propre)
    if m_par:
        ville = m_par.group(1).strip(" -'").title()
        dep = m_par.group(2).upper()
        return f"{dep}000", ville

    return None, None


def extraire_texte_pdf_avec_ocr_fallback(contenu_pdf):
    reader = PdfReader(io.BytesIO(contenu_pdf))
    pages_txt = []
    for page in reader.pages[:3]:
        try:
            txt = page.extract_text(extraction_mode="layout") or page.extract_text() or ""
        except TypeError:
            txt = page.extract_text() or ""
        pages_txt.append(txt)

    texte = "\n".join(pages_txt).strip()
    if len(re.sub(r"\s+", "", texte)) >= 80:
        return texte

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = os.path.join(tmpdir, "mandat.pdf")
            with open(pdf_path, "wb") as f:
                f.write(contenu_pdf)
            prefix = os.path.join(tmpdir, "page")
            subprocess.run(
                ["pdftoppm", "-png", "-r", "150", "-f", "1", "-l", "2", pdf_path, prefix],
                check=True,
                timeout=25,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            ocr_chunks = []
            for img_name in sorted(os.listdir(tmpdir)):
                if img_name.endswith(".png"):
                    res = subprocess.run(
                        ["tesseract", os.path.join(tmpdir, img_name), "stdout", "-l", "fra", "--psm", "6"],
                        capture_output=True,
                        text=True,
                        timeout=25,
                    )
                    if res.returncode == 0 and res.stdout:
                        ocr_chunks.append(res.stdout)
            ocr_txt = "\n".join(ocr_chunks).strip()
            return ocr_txt or texte
    except Exception:
        return texte


def analyser_pdf_mandat(url_pdf, source_nom="", infos_fallback=""):
    try:
        resp = requests.get(url_pdf, headers=HEADERS, timeout=15, stream=True)
        resp.raise_for_status()

        ctype = resp.headers.get("content-type", "").lower()
        if "pdf" not in ctype and not url_pdf.lower().endswith(".pdf"):
            return None, None, None, None

        contenu = b""
        for chunk in resp.iter_content(chunk_size=65536):
            contenu += chunk
            if len(contenu) > 4 * 1024 * 1024:
                break

        texte_pdf = extraire_texte_pdf_avec_ocr_fallback(contenu)

        cp, ville = extraire_lieu_depuis_texte(texte_pdf)
        if not cp or not ville:
            cp_f, ville_f = extraire_lieu_depuis_texte(infos_fallback)
            cp = cp or cp_f
            ville = ville or ville_f

        if not cp:
            dep = deduire_dep_depuis_source_ou_url(source_nom, url_pdf)
            if dep:
                cp = f"{dep}000"

        date_fr, date_iso = extraire_date
