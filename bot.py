import json
import html
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

BASE = "https://www.marchespublics.gov.ma/"
PORTAL = "https://www.marchespublics.gov.ma/index.php"
STATE_PATH = Path("state.json")
STATE_PATH.touch(exist_ok=True)
KEYWORDS = [
    "fourniture", "fournitures", "materiel agricole", "matériel agricole",
    "equipement agricole", "équipement agricole", "agricole", "agriculture",
    "tracteur", "moissonneuse", "motoculteur", "charrue", "semoir",
    "irrigation", "goutte a goutte", "goutte-à-goutte", "pompage",
    "pompe", "forage", "arrosage", "serre", "semence", "semences",
    "engrais", "fertilisant", "phytosanitaire", "elevage", "élevage",
    "apiculture", "ruche", "rucher", "abreuvement", "materiel d'elevage",
    "matériel d'élevage", "alimentation animale", "equipements", "équipements"
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MarchesPublicsMarocAlert/1.0; +https://github.com/abdo4500/marches-publics-maroc)",
    "Accept-Language": "fr-FR,fr;q=0.9,ar;q=0.8"
}
session = requests.Session()
session.headers.update(HEADERS)


def clean(text):
    return re.sub(r"\s+", " ", text or "").strip()


def get_soup(url):
    last_error = None
    for attempt in range(3):
        try:
            response = session.get(url, timeout=30)
            response.raise_for_status()
            return BeautifulSoup(response.text, "html.parser")
        except requests.RequestException as exc:
            last_error = exc
            time.sleep(3 * (attempt + 1))
    raise last_error


def collect_detail_links():
    # The portal exposes public consultation lists and advanced search pages.
    candidates = [
        PORTAL + "?AllCons=&EnCours=&page=entreprise.EntrepriseAdvancedSearch&searchAnnCons=",
        PORTAL + "?page=entreprise.EntrepriseAdvancedSearch&AllCons=&EnCours=&searchAnnCons=",
        "https://www.marchespublics.gov.ma/pmmp/",
    ]
    found = {}
    successful_pages = 0
    for url in candidates:
        try:
            soup = get_soup(url)
            successful_pages += 1
        except requests.RequestException as exc:
            print(f"Could not read listing {url}: {exc}")
            continue

        for a in soup.select("a[href]"):
            href = a.get("href", "")
            if "EntrepriseDetailsConsultation" not in href or "refConsultation=" not in href:
                continue
            absolute = urljoin(BASE, href)
            ref = parse_qs(urlparse(absolute).query).get("refConsultation", [""])[0]
            if ref:
                found[ref] = absolute

        # Include pagination links when the portal exposes them as normal URLs.
        for a in soup.select("a[href]"):
            href = a.get("href", "")
            if "EntrepriseAdvancedSearch" in href and href not in candidates:
                next_url = urljoin(BASE, href)
                try:
                    next_soup = get_soup(next_url)
                    for detail in next_soup.select("a[href]"):
                        dhref = detail.get("href", "")
                        if "EntrepriseDetailsConsultation" in dhref and "refConsultation=" in dhref:
                            absolute = urljoin(BASE, dhref)
                            ref = parse_qs(urlparse(absolute).query).get("refConsultation", [""])[0]
                            if ref:
                                found[ref] = absolute
                except requests.RequestException:
                    pass
    if successful_pages == 0:
        raise RuntimeError("All official portal listing pages failed; refusing to mark an empty baseline.")
    if not found:
        raise RuntimeError("Portal pages loaded but no consultation links were found; selector/page structure needs review.")
    return found


def collect_feed_items():
    """
    Backup source: SPLITGLASS publishes an Atom feed of the latest public
    tender notices and links each notice back to the official portal.
    Used only when all official listing pages are unavailable.
    """
    feed_url = "https://splitglass.com/appels-offres-maroc/feed.xml"
    response = session.get(feed_url, timeout=30)
    response.raise_for_status()
    root = ET.fromstring(response.content)
    entries = root.findall(".//{*}entry")
    if not entries:
        raise RuntimeError("Backup Atom feed returned no entries.")

    items = {}
    for entry in entries:
        def atom_text(name):
            node = entry.find("{*}" + name)
            return clean("".join(node.itertext())) if node is not None else ""

        title = atom_text("title")
        entry_id = atom_text("id")
        summary_node = entry.find("{*}summary")
        if summary_node is None:
            summary_node = entry.find("{*}content")
        summary_html = "".join(summary_node.itertext()) if summary_node is not None else ""
        summary = clean(BeautifulSoup(summary_html, "html.parser").get_text(" ", strip=True))

        links = entry.findall("{*}link")
        hrefs = [node.attrib.get("href", "") for node in links if node.attrib.get("href")]
        # Prefer an official PMMP link if the publisher includes one in the entry.
        official_links = []
        for node in BeautifulSoup(summary_html, "html.parser").select("a[href]"):
            href = node.get("href", "")
            if "marchespublics.gov.ma" in urlparse(href).netloc:
                official_links.append(href)
        url = official_links[0] if official_links else (hrefs[0] if hrefs else "")
        if not title or not url:
            continue

        stable_id = entry_id or url
        items[stable_id] = {
            "id": stable_id,
            "reference": stable_id,
            "title": title[:1200],
            "category": "",
            "buyer": "",
            "published": atom_text("updated") or atom_text("published"),
            "deadline": "",
            "place": "",
            "url": url,
            "source_label": "Portail officiel" if official_links else "Flux de veille (lien source)",
            "summary": summary[:1200],
            "matched_keywords": "Tous les secteurs",
        }

    if not items:
        raise RuntimeError("Backup Atom feed loaded, but no usable tender notices were found.")
    return items


def parse_detail(ref, url):
    soup = get_soup(url)
    text = clean(soup.get_text(" ", strip=True))
    title = ""
    for marker in ("Objet :", "Objet:"):
        if marker in text:
            title = text.split(marker, 1)[1].split("Date de mise en ligne", 1)[0].strip()
            break
    if not title:
        title = clean(soup.title.get_text(" ", strip=True) if soup.title else "Nouvel appel d'offres")

    def field(*labels):
        for label in labels:
            match = re.search(re.escape(label) + r"\s*(.*?)\s*(?=(?:Référence|Objet|Date de mise en ligne|Date et heure limite|Acheteur public|Type d'annonce|Catégorie principale|Lieu d'exécution|$))", text, re.I)
            if match:
                return clean(match.group(1))
        return ""

    category = field("Catégorie principale :")
    buyer = field("Acheteur public :")
    deadline = field("Date et heure limite de remise des plis :", "Date et heure limite de remise des plis:")
    published = field("Date de mise en ligne :")
    place = field("Lieu d'exécution :")
    reference = field("Référence :") or ref

    return {
        "id": ref,
        "reference": reference,
        "title": title[:1200],
        "category": category,
        "buyer": buyer,
        "published": published,
        "deadline": deadline,
        "place": place,
        "url": url,
        "matched_keywords": "Tous les marchés publics (sans filtre de domaine)",
    }


def telegram_send(message):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    api = f"https://api.telegram.org/bot{token}/sendMessage"

    # Retry temporary network/Telegram failures instead of stopping the whole scan.
    for attempt in range(5):
        try:
            response = requests.post(api, json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True
            }, timeout=30)
            try:
                payload = response.json()
            except ValueError:
                payload = {"description": response.text[:500]}

            if response.ok and payload.get("ok"):
                return

            description = str(payload.get("description", payload))
            retryable = response.status_code == 429 or response.status_code >= 500
            if not retryable:
                raise RuntimeError(
                    f"Telegram API error HTTP {response.status_code}: {description}"
                )
            if response.status_code == 429:
                wait = int(payload.get("parameters", {}).get("retry_after", 5))
            else:
                wait = min(5 * (attempt + 1), 30)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if attempt == 4:
                raise RuntimeError(f"Telegram connection failed after retries: {exc}") from exc
            wait = min(5 * (attempt + 1), 30)

        if attempt < 4:
            print(f"Temporary Telegram error; retrying in {wait}s (attempt {attempt + 1}/5).")
            time.sleep(wait)

    raise RuntimeError("Telegram send failed after 5 attempts.")


def format_alert(item):
    # Escape scraped portal text so special characters cannot break Telegram HTML.
    title = html.escape(item.get("title") or "Objet non précisé")
    place = html.escape(item.get("place") or "Non précisée")
    deadline = html.escape(item.get("deadline") or "Voir le lien officiel")
    url = html.escape(item["url"], quote=True)
    source_label = html.escape(item.get("source_label", "Portail officiel"))
    summary = html.escape(item.get("summary", ""))
    summary_line = f"\\n\\n📝 <b>INFORMATIONS</b>\\n{summary}" if summary else ""
    return (
        "━━━━━━━━━━━━━━━━━━\n"
        "📢 <b>NOUVEL APPEL D’OFFRES</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 <b>OBJET</b>\n{title}\n\n"
        f"📍 <b>VILLE</b>\n{place}\n\n"
        f"📅 <b>DATE LIMITE</b>\n{deadline}\n\n"
        f"🔗 <a href=\"{url}\">CONSULTER L’ANNONCE ({source_label})</a>"
        f"{summary_line}"
    )


def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8") or "{}")
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(state):
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"):
        print("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secret.", file=sys.stderr)
        sys.exit(2)

    state = load_state()
    seen = set(state.get("seen_ids", []))
    source = "official"
    try:
        links = collect_detail_links()
        print(f"Official portal: found {len(links)} consultation detail links.")
    except Exception as official_error:
        print(f"Official portal unavailable: {official_error}")
        print("Trying the backup Atom feed.")
        links = collect_feed_items()
        source = "feed"
        print(f"Backup feed: found {len(links)} recent notices.")

    current = set(links)
    # One-time backlog delivery: progress is saved after every successful send.
    backfill_complete = state.get("backfill_complete", False)
    backfill_sent = set(state.get("backfill_sent_ids", []))
    new_items = []
    failed_ids = set()
    for ref, value in links.items():
        if backfill_complete and ref in seen:
            continue
        if not backfill_complete and ref in backfill_sent:
            continue
        try:
            item = value if source == "feed" else parse_detail(ref, value)
            new_items.append(item)
        except requests.RequestException as exc:
            failed_ids.add(ref)
            print(f"Could not parse {ref}; it will be retried next scan: {exc}")

    if not state.get("initialized"):
        state["initialized"] = True
        state["seen_ids"] = []
        save_state(state)

    sent_ids = set()
    for item in new_items:
        try:
            telegram_send(format_alert(item))
        except Exception as exc:
            failed_ids.add(item["id"])
            print(f"Telegram send failed for {item['reference']}; queued for retry: {exc}")
            continue

        sent_ids.add(item["id"])
        if not backfill_complete:
            backfill_sent.add(item["id"])
            state["backfill_sent_ids"] = sorted(backfill_sent)
        state["seen_ids"] = sorted(seen | sent_ids | backfill_sent)
        save_state(state)
        print(f"Sent alert for {item['reference']}")
        time.sleep(1.2)

    if not backfill_complete and not failed_ids and len(backfill_sent) >= len(current):
        state["backfill_complete"] = True
        print(f"Backlog delivery complete: {len(backfill_sent)} notices sent.")
    state["seen_ids"] = sorted(seen | sent_ids | backfill_sent)
    save_state(state)
    print(f"Scan complete. Public tenders sent this run: {len(sent_ids)}; failed and queued for retry: {len(failed_ids)}")


if __name__ == "__main__":
    main()
