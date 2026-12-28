import json
import math
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.ffta.fr/competitions"
OUT_FILE = "mandats-ffta.json"
MAX_PAGES = 5  # Augmente ce nombre pour récupérer plus de concours

VITRY_LAT, VITRY_LON = 48.7872, 2.3900

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MandatsFetcher/1.0; +https://www.ffta.fr)"
}

MOIS_FR = {
    "janvier": 1, "janv": 1, "février": 2, "fevrier": 2, "févr": 2, "fevr": 2,
    "mars": 3, "avril": 4, "avr": 4, "mai": 5, "juin": 6,
    "juillet": 7, "juil": 7, "août": 8, "aout": 8, "septembre": 9, "sept": 9,
    "octobre": 10, "oct": 10, "novembre": 11, "nov": 11, "décembre": 12, "decembre": 12, "déc": 12, "dec": 12,
}


def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    return round(2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def parse_date_iso(text):
    t = text.lower()
    m = re.search(r"(\d{1,2})\s+([a-zéûîôàè]+)\.?\s+(\d{4})", t)
    if m:
        day, month_str, year = int(m.group(1)), m.group(2), int(m.group(3))
        month = MOIS_FR.get(month_str)
        if month:
            return f"{year:04d}-{month:02d}-{day:02d}"
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", t)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return ""


def detect_discipline(text):
    t = text.lower()
    if re.search(r"\b3\s*d\b", t):
        return "3D"
    if "nature" in t:
        return "Nature"
    if "campagne" in t:
        return "Campagne"
    if "beursault" in t:
        return "Beursault"
    if re.search(r"\b(tae|fita|wa)\b", t):
        return "TAE"
    if "fédéral" in t or "federal" in t:
        return "Fédéral"
    if re.search(r"\b25\s*m\b", t):
        return "25m"
    if re.search(r"\b(?:2\s*x\s*)?18\s*m\b|salle", t):
        return "18m"
    return ""


def geocode_city(ville, cp, cache):
    key = f"{cp}|{ville}".lower()
    if key in cache:
        return cache[key]
    try:
        r = requests.get(
            "https://geo.api.gouv.fr/communes",
            params={"codePostal": cp, "nom": ville, "fields": "centre", "limit": 1},
            timeout=10,
        )
        data = r.json()
        if data and "centre" in data[0]:
            lon, lat = data[0]["centre"]["coordinates"]
            cache[key] = (lat, lon)
            return lat, lon
    except Exception:
        pass
    cache[key] = (None, None)
    return None, None


def scrape_page(page_num, geo_cache):
    params = {"page": page_num} if page_num > 0 else {}
    res = requests.get(BASE_URL, params=params, headers=HEADERS, timeout=20)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    items = []
    # Sélection large des blocs de compétition (à ajuster selon le HTML exact renvoyé par ffta.fr)
    cards = soup.select("article, .views-row, .competition-card, .node--type-competition")
    for card in cards:
        raw_text = " ".join(card.get_text(" ", strip=True).split())
        if len(raw_text) < 15:
            continue

        link_el = card.select_one("a[href]")
        url = urljoin(BASE_URL, link_el["href"]) if link_el else BASE_URL

        title_el = card.select_one("h2, h3, .title, a")
        titre = title_el.get_text(" ", strip=True) if title_el else "Concours FFTA"

        date_iso = parse_date_iso(raw_text)
        cp_match = re.search(r"\b(\d{5})\b", raw_text)
        cp = cp_match.group(1) if cp_match else ""

        ville = ""
        if cp_match:
            after_cp = raw_text[cp_match.end():].strip(" -–|,")
            ville_match = re.match(r"([A-Za-zÀ-ÖØ-öø-ÿ'’\- ]{2,40})", after_cp)
            if ville_match:
                ville = ville_match.group(1).strip()

        discipline = detect_discipline(raw_text)
        pdf_link = card.select_one('a[href$=".pdf"], a[href*="mandat"]')
        a_mandat = bool(pdf_link)
        mandat_url = urljoin(BASE_URL, pdf_link["href"]) if pdf_link else url

        if not (date_iso and ville and discipline):
            continue

        lat, lon = geocode_city(ville, cp, geo_cache) if cp else (None, None)
        dist = haversine_km(VITRY_LAT, VITRY_LON, lat, lon) if lat is not None else None

        items.append({
            "id": f"ffta-{date_iso}-{cp}-{re.sub(r'[^a-z0-9]+', '-', ville.lower()).strip('-')}",
            "titre": titre,
            "ville": ville,
            "cp": cp,
            "date_concours": date_iso,
            "date_iso": date_iso,
            "discipline": discipline,
            "distance_vitry_km": dist,
            "a_mandat": a_mandat,
            "url": mandat_url,
            "source": "FFTA",
        })
    return items


def main():
    geo_cache = {}
    all_items = []
    seen = set()

    for page in range(MAX_PAGES):
        try:
            page_items = scrape_page(page, geo_cache)
            print(f"Page {page + 1}: {len(page_items)} concours complets trouvés")
            for item in page_items:
                if item["id"] not in seen:
                    seen.add(item["id"])
                    all_items.append(item)
            time.sleep(1)  # Pause courtoise
        except Exception as e:
            print(f"Erreur page {page + 1}: {e}")
            break

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_items, f, ensure_ascii=False, indent=2)

    print(f"Terminé : {len(all_items)} concours écrits dans {OUT_FILE}")


if __name__ == "__main__":
    main()
