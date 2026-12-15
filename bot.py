import json
import html
import os
import re
import unicodedata
import random
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, time as clock_time
from zoneinfo import ZoneInfo
from urllib.parse import urljoin, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

BASE = "https://www.marchespublics.gov.ma/"
PORTAL = "https://www.marchespublics.gov.ma/index.php"
STATE_PATH = Path("state.json")
STATE_PATH.touch(exist_ok=True)
KEYWORDS = [
    # Coopératives et organisations agricoles
    "cooperative", "cooperatives", "cooperative agricole", "cooperatives agricoles",
    "cooperative rurale", "groupement agricole", "groupement d'interet economique agricole",
    "gie agricole", "association agricole", "associations agricoles",
    "organisation professionnelle agricole", "agriculteur", "agriculteurs",
    "exploitant agricole", "producteurs agricoles", "agriculture solidaire",
    "developpement agricole", "developpement rural", "agriculture familiale",
    # Olives, oléiculture et huile d'olive
    "oleicole", "oleicoles", "oleiculture", "olive", "olives", "olivier", "oliviers",
    "huile d'olive", "huiles d'olive", "trituration des olives", "trituration",
    "unite de trituration", "unite de production d'huile d'olive",
    "extraction d'huile d'olive", "moulin a huile", "moulin a olives", "huilerie",
    "margines", "grignons d'olives", "valorisation des olives",
    "valorisation des produits oleicoles", "materiel oleicole", "equipement oleicole",
    "plantation d'oliviers", "recolte des olives",
    # Matériel, machines et outillage agricoles
    "materiel agricole", "materiels agricoles", "equipement agricole",
    "equipements agricoles", "machine agricole", "machines agricoles",
    "machinisme agricole", "outillage agricole", "fournitures agricoles",
    "tracteur", "tracteurs", "motoculteur", "motoculteurs", "moissonneuse",
    "moissonneuses", "semoir", "semoirs", "charrue", "charrues",
    "pulverisateur agricole", "pulverisateurs", "atomiseur agricole",
    "broyeur agricole", "faucheuse", "faucheuses", "remorque agricole",
    "remorques agricoles", "epandeur", "epandeurs", "motopompe", "motopompes",
    "pompe agricole", "pompes agricoles", "ensileuse", "materiel de recolte",
    "materiel de labour", "materiel de semis", "pieces de rechange agricoles",
    # Irrigation et eau agricole
    "irrigation", "irrigation agricole", "irrigation goutte a goutte",
    "goutte a goutte", "systeme d'irrigation", "reseau d'irrigation",
    "materiel d'irrigation", "equipement d'irrigation", "pompage solaire",
    "pompage agricole", "pompe solaire", "pompes solaires", "forage agricole",
    "puits agricoles", "bassin d'accumulation", "reservoir d'eau",
    "citernes agricoles", "tuyaux d'irrigation", "filtres d'irrigation",
    "programmateur d'irrigation", "station de pompage",
    # Cultures, semences et intrants
    "agriculture", "agricole", "agricoles", "production agricole",
    "produits agricoles", "exploitation agricole", "cultures agricoles",
    "cultures cerealieres", "cereales", "maraichage", "arboriculture",
    "arboriculture fruitiere", "agrumes", "agrumiculture", "viticulture",
    "culture de fruits", "culture de legumes", "plantation agricole",
    "pepiniere agricole", "semence", "semences", "plants agricoles",
    "plants fruitiers", "engrais", "fertilisant", "fertilisants",
    "amendements agricoles", "phytosanitaire", "produits phytosanitaires",
    "protection des cultures", "desherbage", "traitement phytosanitaire",
    "fertigation",
    # Stockage, transformation et conditionnement
    "unite de valorisation agricole", "unite de transformation agricole",
    "equipement de transformation agricole", "materiel de transformation agricole",
    "conditionnement agricole", "emballage des produits agricoles",
    "station de conditionnement", "chambre froide agricole", "chambre froide",
    "entrepot frigorifique", "stockage agricole", "silo agricole",
    "silos a cereales", "trieuse agricole", "calibreuse", "machine de lavage",
    "machine de tri", "machine de conditionnement", "ligne de production agricole",
    "concasseur", "sechoir agricole", "sechoir solaire",
    # Élevage, apiculture et matériel associé
    "elevage", "materiel d'elevage", "equipement d'elevage", "elevage bovin",
    "elevage ovin", "elevage caprin", "aviculture", "apiculture",
    "materiel apicole", "ruches", "ruche", "equipement apicole",
    "materiel veterinaire", "abreuvoir", "mangeoire", "traite mecanique",
    "machine a traire", "bergerie", "etable", "alimentation animale", "fourrage",
    # Serres, horticulture et équipements spécialisés
    "serre agricole", "serres agricoles", "construction de serres",
    "filet agricole", "filet anti grele", "filet d'ombrage", "bache agricole",
    "plastique agricole", "geomembrane", "materiel de pepiniere",
    "equipement horticole", "materiel horticole", "debroussailleuse",
    "tronconneuse", "taille haie", "broyeur de vegetaux", "materiel forestier",
    # Programmes et prestations explicitement agricoles
    "fourniture de materiel agricole", "acquisition de materiel agricole",
    "achat de materiel agricole", "acquisition d'equipements agricoles",
    "fourniture et installation d'equipements agricoles",
    "installation d'equipements agricoles", "amenagement agricole",
    "equipement des cooperatives", "appui aux cooperatives",
    "soutien aux agriculteurs", "projet agricole", "programme agricole",
    "subvention agricole", "developpement des filieres agricoles",
    "filiere oleicole", "filiere agricole", "valorisation des produits du terroir",
    "produits du terroir", "economie sociale et solidaire",
    "agriculture durable", "agriculture biologique", "resilience agricole"
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MarchesPublicsMarocAlert/1.0; +https://github.com/abdo4500/marches-publics-maroc)",
    "Accept-Language": "fr-FR,fr;q=0.9,ar;q=0.8"
}
session = requests.Session()
session.headers.update(HEADERS)


def clean(text):
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_text(value):
    value = unicodedata.normalize("NFKD", str(value or "").lower())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


NORMALIZED_KEYWORDS = [(keyword, normalize_text(keyword)) for keyword in KEYWORDS]


def matching_keywords(item):
    # Strict relevance: match the tender's stated subject only.
    # Do not match the buyer name, broad page text, or incidental mentions.
    haystack = normalize_text(item.get("title", ""))
    return [original for original, normalized in NORMALIZED_KEYWORDS
            if normalized and normalized in haystack]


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

        official_ref = parse_qs(urlparse(url).query).get("refConsultation", [""])[0]
        stable_id = official_ref or entry_id or url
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
            "matched_keywords": "",
            "search_text": (title + " " + summary)[:15000],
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
    # Fail closed: only a real "Objet" field may be used for relevance.
    # Never substitute the page title or any other page text.
    if not title:
        print(f"Detail {ref}: Objet du marché not found; skipping.")
        return None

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
        "matched_keywords": "",
        "search_text": text[:15000],
    }


def telegram_send(message, chat_id):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    api = f"https://api.telegram.org/bot{token}/sendMessage"

    # Exponential backoff for transient failures and Telegram flood control.
    # Permanent formatting errors get one safe plain-text fallback attempt.
    plain_fallback_used = False
    last_error = None
    for attempt in range(6):
        try:
            payload = {
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            }
            if plain_fallback_used:
                payload.pop("parse_mode", None)
                payload["text"] = BeautifulSoup(message, "html.parser").get_text(" ", strip=True)

            response = requests.post(api, json=payload, timeout=(10, 45))
            try:
                result = response.json()
            except ValueError:
                result = {"description": response.text[:500]}

            if response.ok and result.get("ok"):
                return True

            description = str(result.get("description", result))
            last_error = f"HTTP {response.status_code}: {description}"

            if (response.status_code == 400 and not plain_fallback_used
                    and ("parse" in description.lower() or "entity" in description.lower())):
                plain_fallback_used = True
                print("Telegram rejected HTML formatting; retrying this notice as plain text.")
                continue

            if response.status_code == 429:
                retry_after = result.get("parameters", {}).get("retry_after", 10)
                wait = max(1, min(int(retry_after), 120)) + random.uniform(1, 3)
            elif response.status_code >= 500:
                wait = min(8 * (2 ** attempt), 90) + random.uniform(1, 5)
            else:
                raise RuntimeError(f"Telegram rejected this notice: {last_error}")

        except (requests.ConnectionError, requests.Timeout) as exc:
            last_error = str(exc)
            wait = min(8 * (2 ** attempt), 90) + random.uniform(1, 5)
        except requests.RequestException as exc:
            last_error = str(exc)
            wait = min(8 * (2 ** attempt), 90) + random.uniform(1, 5)

        if attempt < 5:
            print(f"Temporary Telegram failure; retry {attempt + 1}/6 in {wait:.1f}s: {last_error}")
            time.sleep(wait)

    raise RuntimeError(f"Telegram send failed after 6 attempts: {last_error}")


def _short(value, limit):
    value = clean(str(value or ""))
    return value if len(value) <= limit else value[:limit - 1].rstrip() + "…"


def format_alert(item):
    title = html.escape(_short(item.get("title") or "Objet non précisé", 700))
    place = html.escape(_short(item.get("place") or "Non précisée", 120))
    deadline = html.escape(_short(item.get("deadline") or "Voir l'annonce", 120))
    reference = html.escape(_short(item.get("reference") or item.get("id") or "N/A", 100))
    buyer = html.escape(_short(item.get("buyer") or "Non précisé", 180))
    category = html.escape(_short(item.get("category") or "Marché public", 120))
    published = html.escape(_short(item.get("published") or "Voir l'annonce", 100))
    url = html.escape(str(item.get("url") or ""), quote=True)
    source_label = html.escape(_short(item.get("source_label") or "Portail officiel", 70))

    return (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🇲🇦 <b>MARCHÉS PUBLICS MAROC</b>\n"
        "       <b>🔔 NOUVEL APPEL D’OFFRES</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"📌 <b>Référence :</b> <code>{reference}</code>\n"
        f"📦 <b>Objet du marché</b>\n{title}\n\n"
        f"🏛 <b>Maître d’ouvrage :</b> {buyer}\n"
        f"🗂 <b>Catégorie :</b> {category}\n"
        f"📍 <b>Lieu :</b> {place}\n"
        f"🗓 <b>Publication :</b> {published}\n"
        f"⏳ <b>Date limite :</b> {deadline}\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 <a href=\"{url}\"><b>CONSULTER L’AVIS COMPLET</b></a>\n"
        f"🛰 <i>Source : {source_label}</i>\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )


def register_subscribers(state):
    """Read /start and /stop commands and maintain the broadcast subscriber list."""
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    api = f"https://api.telegram.org/bot{token}/getUpdates"
    subscribers = {str(value) for value in state.get("subscribers", [])}
    admin_chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if admin_chat_id:
        subscribers.add(str(admin_chat_id))

    offset = int(state.get("telegram_update_offset", 0) or 0)
    try:
        response = requests.get(api, params={"offset": offset, "timeout": 0, "allowed_updates": json.dumps(["message"])}, timeout=20)
        response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError(result.get("description", "Telegram getUpdates failed"))
        for update in result.get("result", []):
            offset = max(offset, int(update.get("update_id", 0)) + 1)
            message = update.get("message") or {}
            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            parts = clean(message.get("text", "")).split()
            if chat_id is None or not parts:
                continue
            command = parts[0].split("@", 1)[0].lower()
            chat_key = str(chat_id)
            if command == "/start":
                is_new = chat_key not in subscribers
                subscribers.add(chat_key)
                try:
                    if is_new:
                        telegram_send("✅ Vous êtes inscrit(e) aux alertes des nouveaux marchés publics marocains. Envoyez /stop pour arrêter.", chat_id)
                    else:
                        telegram_send("✅ Votre abonnement aux alertes est déjà actif. Vous recevrez les nouveaux marchés agricoles correspondants.", chat_id)
                except Exception as exc:
                    print(f"Could not send /start confirmation to {chat_key}: {exc}")
                print(f"Telegram subscriber active: {chat_key} (new={is_new})")
            elif command == "/stop":
                subscribers.discard(chat_key)
                try:
                    telegram_send("Vous êtes désinscrit(e) des alertes. Envoyez /start pour vous réinscrire.", chat_id)
                except Exception as exc:
                    print(f"Could not send unsubscribe confirmation to {chat_key}: {exc}")
        state["telegram_update_offset"] = offset
    except Exception as exc:
        print(f"Could not read Telegram subscriber commands: {exc}")
    state["subscribers"] = sorted(subscribers)
    print(f"Telegram subscribers registered: {len(subscribers)}")
    return sorted(subscribers)


def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8") or "{}")
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(state):
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def morocco_now():
    return datetime.now(ZoneInfo("Africa/Casablanca"))


def main():
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"):
        print("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secret.", file=sys.stderr)
        sys.exit(2)

    now = morocco_now()
    event_name = os.getenv("GITHUB_EVENT_NAME", "")
    # Scheduled runs follow the portal's published daily window in Morocco.
    # Manual runs and code pushes remain available for immediate testing.
    if event_name == "schedule" and now.time() < clock_time(7, 30):
        print(f"Outside portal monitoring hours: {now:%Y-%m-%d %H:%M:%S %Z}. Skipping scheduled scan.")
        return

    state = load_state()
    subscribers = register_subscribers(state)
    save_state(state)
    seen = {str(value) for value in state.get("seen_ids", [])}
    pending = state.get("pending_items", {})
    if not isinstance(pending, dict):
        pending = {}

    # Discover new notices from the official portal; use the Atom feed only
    # when the official listing is unavailable.
    source = "official"
    links = {}
    try:
        links = collect_detail_links()
        print(f"Official portal: found {len(links)} consultation detail links.")
    except Exception as official_error:
        print(f"Official portal unavailable: {official_error}")
        if state.get("bulk_resend_pending"):
            print("Bulk resend is pending; refusing feed fallback because it does not provide the official Objet field.")
        else:
            try:
                links = collect_feed_items()
                source = "feed"
                print(f"Backup Atom feed: found {len(links)} recent notices.")
            except Exception as feed_error:
                print(f"Backup feed also unavailable: {feed_error}")
                print("Continuing with the durable Telegram pending queue.")

    # Purge non-agricultural notices left by older versions of the bot.
    old_pending_count = len(pending)
    pending = {key: item for key, item in pending.items() if matching_keywords(item)}
    removed_pending = old_pending_count - len(pending)
    if removed_pending:
        print(f"Removed {removed_pending} non-agricultural notice(s) from the pending queue.")

    added = 0
    bulk_mode = bool(state.get("bulk_resend_pending"))
    bulk_unresolved = False

    if bulk_mode:
        if source != "official" or not links:
            bulk_unresolved = True
            print("Bulk resend not started: official tender detail links are unavailable.")
        else:
            scanned = 0
            matched = 0
            for ref, url in links.items():
                key = str(ref)
                bulk_key = "bulk:" + key
                if bulk_key in seen or bulk_key in pending:
                    continue
                try:
                    item = parse_detail(ref, url)
                    scanned += 1
                except Exception as exc:
                    bulk_unresolved = True
                    print(f"Bulk resend: detail {key} could not be read; will retry: {exc}")
                    continue
                if item is None:
                    continue
                matches = matching_keywords(item)
                if not matches:
                    continue
                item["source_label"] = "Portail officiel"
                item["matched_keywords"] = ", ".join(matches[:10])
                pending[bulk_key] = item
                added += 1
                matched += 1
            print(f"BULK RESEND SCAN | official_details_read={scanned} | agriculture_matches={matched} | queued={added}")

    else:
        # Normal monitoring: strict deduplication of previously delivered notices.
        for ref, value in links.items():
            key = str(ref)
            if key in seen or key in pending:
                continue
            try:
                if source == "feed":
                    item = value
                else:
                    item = parse_detail(ref, value)
                    if item is None:
                        continue
                    item["source_label"] = "Portail officiel"
            except Exception as exc:
                print(f"Detail unavailable for {ref}; skipping because Objet cannot be verified: {exc}")
                continue
            matches = matching_keywords(item)
            if not matches:
                continue
            item["matched_keywords"] = ", ".join(matches[:10])
            pending[key] = item
            added += 1

    state["initialized"] = True
    state["pending_items"] = pending
    state["seen_ids"] = sorted(seen)
    save_state(state)
    print(f"Added {added} new notice(s) to durable queue; {len(pending)} waiting for Telegram.")
    sent = 0
    failed = 0
    # Retry oldest queued alerts first. A notice is marked seen only after
    # Telegram confirms success; failed messages remain for the next run.
    for key in list(pending.keys()):
        item = pending[key]
        delivered_to = {str(value) for value in item.get("delivered_to", [])}
        failed_recipients = 0
        for recipient in subscribers:
            if recipient in delivered_to:
                continue
            try:
                telegram_send(format_alert(item), recipient)
                delivered_to.add(recipient)
                item["delivered_to"] = sorted(delivered_to)
                pending[key] = item
                state["pending_items"] = pending
                save_state(state)
            except Exception as exc:
                failed_recipients += 1
                print(f"Telegram send failed for notice {key} to {recipient}: {exc}")
        missing_recipients = set(subscribers) - delivered_to
        if missing_recipients:
            failed += 1
            print(f"Notice {key} remains queued for {len(missing_recipients)} recipient(s).")
            continue
        seen.add(key)
        pending.pop(key, None)
        state["seen_ids"] = sorted(seen)
        state["pending_items"] = pending
        save_state(state)
        sent += 1
        print(f"Telegram confirmed notice {key}: delivered to all {len(subscribers)} subscriber(s).")
        if pending:
            delay = random.uniform(10, 20)
            print(f"Next offer will be sent after {delay:.1f}s.")
            time.sleep(delay)

    if bulk_mode:
        bulk_left = any(str(key).startswith("bulk:") for key in pending)
        if not bulk_left and not bulk_unresolved:
            state["bulk_resend_pending"] = False
            print("BULK RESEND COMPLETE | all verified matching notices were processed.")
        else:
            state["bulk_resend_pending"] = True
            print(f"BULK RESEND CONTINUES | remaining_bulk={sum(1 for key in pending if str(key).startswith('bulk:'))} | unresolved_details={bulk_unresolved}")

    state["seen_ids"] = sorted(seen)
    state["pending_items"] = pending
    state["last_scan_local"] = morocco_now().isoformat()
    state["last_scan_source"] = source if links else "queue-only"
    save_state(state)
    print(
        f"FINAL RESULT | source={state['last_scan_source']} | "
        f"new={added} | sent={sent} | failed={failed} | "
        f"still_pending={len(pending)} | total_seen={len(seen)}"
    )


if __name__ == "__main__":
    main()
