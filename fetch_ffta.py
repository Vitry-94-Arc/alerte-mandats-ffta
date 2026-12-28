import json
import math
import os
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.ffta.fr/competitions"
OUT_FILE = "mandats-ffta.json"
MAX_PAGES = int(os.getenv("FFTA_MAX_PAGES", "40"))

VITRY_LAT, VITRY_LON = 48.7872, 2.3900

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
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
    m = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", t)
    if m:
        return m.group(1)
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
    if re.search(r"\b(?:2\s*x\s*)?18\s*m\b|salle|en\s+salle", t):
        return "18m"
    return ""


def extract_location(raw_text):
    cp = ""
    ville = ""

    # 1. Code postal à 5 chiffres + ville juste après
    cp_match = re.search(r"\b(\d{5})\b", raw_text)
    if cp_match:
        cp = cp_match.group(1)
        after_cp = raw_text[cp_match.end():].strip(" -–|,()/")
        m = re.match(r"([A-Za-zÀ-ÖØ-öø-ÿ'’\- ]{2,45})", after_cp)
        if m:
            ville = m.group(1).strip(" -–|,")

    # 2. Motif "à VILLE (91)" ou "VILLE (91)" ou "VILLE - 91"
    if not ville:
        m = re.search(r"(?:\bà\s+|[-–|]\s*)([A-Za-zÀ-ÖØ-öø-ÿ'’\- ]{2,40}?)\s*[\(\[]\s*(97\d|2A|2B|\d{2})\s*[\)\]]", raw_text, re.I)
        if m:
            ville = m.group(1).strip(" -–|,")
            dep = m.group(2).upper()
            if not cp:
                cp = f"{dep}000" if len(dep) == 2 else f"{dep}00"

    # 3. Motif "CP / département" isolé si ville toujours absente
    if not cp:
        dep_match = re.search(r"[\(\[]\s*(97\d|2A|2B|\d{2})\s*[\)\]]|\bdept\.?\s*(97\d|2A|2B|\d{2})\b", raw_text, re.I)
        if dep_match:
            dep = (dep_match.group(1) or dep_match.group(2)).upper()
            cp = f"{dep}000" if len(dep) == 2 else f"{dep}00"

    return ville, cp


def geocode_city(ville, cp, cache):
    key = f"{cp}|{ville}".lower()
    if key in cache:
        return cache[key]
    try:
        params = {"nom": ville, "fields": "centre", "limit": 1}
        if re.fullmatch(r"\d{5}", cp or "") and not cp.endswith("000"):
            params["codePostal"] = cp
        elif cp:
            dep = cp[:3] if cp.startswith(("97", "98")) else cp[:2]
            params["codeDepartement"] = dep

        r = requests.get("https://geo.api.gouv.fr/communes", params=params, timeout=10)
        data = r.json()
        if data and "centre" in data[0]:
            lon, lat = data[0]["centre"]["coordinates"]
            cache[key] = (lat, lon)
            return lat, lon
    except Exception:
        pass
    cache[key] = (None, None)
    return None, None


def extract_cards(soup):
    selectors = [
        "article",
        ".views-row",
        ".competition-card",
        ".node--type-competition",
        "table tbody tr",
    ]
    for sel in selectors:
        found = soup.select(sel)
        if len(found) >= 3:
            return found
    return soup.select("article, .views-row, .competition-card, .node--type-competition")


def fetch_page_html(session, param_name, page_num):
    params = {} if page_num == 0 else {param_name: page_num}
    res = session.get(BASE_URL, params=params, headers=HEADERS, timeout=20)
    res.raise_for_status()
    return res.text


def detect_pagination_param(session):
    base_html = fetch_page_html(session, "page", 0)
    base_soup = BeautifulSoup(base_html, "html.parser")
    base_sigs = {
        " ".join(c.get_text(" ", strip=True).split())[:120]
        for c in extract_cards(base_soup)
    }

    for candidate in ("page", "p", "paged"):
        for start_val in (1, 2):
            try:
                html = fetch_page_html(session, candidate, start_val)
                soup = BeautifulSoup(html, "html.parser")
                sigs = {
                    " ".join(c.get_text(" ", strip=True).split())[:120]
                    for c in extract_cards(soup)
                }
                if sigs and sigs != base_sigs:
                    print(f"Pagination détectée : ?{candidate}=N")
                    return candidate, base_html
            except Exception:
                continue

    print("Pagination non détectée (ou page unique) : utilisation de ?page=N")
    return "page", base_html


def parse_html(html, geo_cache, stats):
    soup = BeautifulSoup(html, "html.parser")
    cards = extract_cards(soup)
    stats["raw_cards"] += len(cards)

    items = []
    for card in cards:
        raw_text = " ".join(card.get_text(" ", strip=True).split())
        if len(raw_text) < 15:
            continue

        link_el = card.select_one("a[href]")
        url = urljoin(BASE_URL, link_el["href"]) if link_el else BASE_URL

        title_el = card.select_one("h2, h3, .title, a")
        titre = title_el.get_text(" ", strip=True) if title_el else "Concours FFTA"

        date_iso = parse_date_iso(raw_text)
        ville, cp = extract_location(raw_text)
        discipline = detect_discipline(raw_text)

        pdf_link = card.select_one('a[href$=".pdf"], a[href*="mandat"]')
        a_mandat = bool(pdf_link)
        mandat_url = urljoin(BASE_URL, pdf_link["href"]) if pdf_link else url

        if not date_iso:
            stats["missing_date"] += 1
            continue
        if not ville:
            stats["missing_ville"] += 1
            if stats["debug_missing_ville"] < 5:
                stats["debug_missing_ville"] += 1
                print("DEBUG sans ville:", raw_text[:200])
            continue
        if not discipline:
            stats["missing_discipline"] += 1
            continue

        lat, lon = geocode_city(ville, cp, geo_cache) if ville else (None, None)
        dist = haversine_km(VITRY_LAT, VITRY_LON, lat, lon) if lat is not None else None

        items.append({
            "id": f"ffta-{date_iso}-{cp}-{re.sub(r'[^a-z0-9]+', '-', ville.lower()).strip('-')}-{re.sub(r'[^a-z0-9]+', '-', titre.lower())[:24]}",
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
    session = requests.Session()
    geo_cache = {}
    stats = {
        "raw_cards": 0,
        "missing_date": 0,
        "missing_ville": 0,
        "missing_discipline": 0,
        "debug_missing_ville": 0,
    }
    all_items = []
    seen = set()

    param_name, first_html = detect_pagination_param(session)

    for page in range(MAX_PAGES):
        try:
            html = first_html if page == 0 else fetch_page_html(session, param_name, page)
            page_items = parse_html(html, geo_cache, stats)
            new_count = 0
            for item in page_items:
                if item["id"] not in seen:
                    seen.add(item["id"])
                    all_items.append(item)
                    new_count += 1
            print(f"Page {page + 1}: {len(page_items)} complets ({new_count} nouveaux)")
            if page > 0 and new_count == 0:
                print("Arrêt anticipé : aucun nouveau concours sur cette page.")
                break
            time.sleep(0.8)
        except Exception as e:
            print(f"Erreur page {page + 1}: {e}")
            break

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_items, f, ensure_ascii=False, indent=2)

    print(
        f"Terminé : {len(all_items)} concours écrits dans {OUT_FILE} "
        f"(blocs vus={stats['raw_cards']}, sans date={stats['missing_date']}, "
        f"sans ville={stats['missing_ville']}, sans discipline={stats['missing_discipline']})"
    )


if __name__ == "__main__":
    main()
