#!/usr/bin/env python3
"""
MSU Dining Hall Daily Menu Emailer.
Fetches menus from msu.nutrislice.com API and emails a daily digest.
"""

import requests
from datetime import datetime
from zoneinfo import ZoneInfo
import time
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import json
import os
import sys
import logging

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
EMAILS_PATH = os.path.join(SCRIPT_DIR, "emails.txt")
LOG_PATH = os.path.join(SCRIPT_DIR, "msu_menu.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_PATH), logging.StreamHandler()],
)
log = logging.getLogger(__name__)

HALLS = {
    "The Edge at Akers": {"slug": "the-edge-at-akers", "id": 71018},
    "The Gallery at Snyder Phillips": {"slug": "the-gallery-at-snyderphillips", "id": 71781},
    "South Pointe at Case": {"slug": "south-pointe-at-case", "id": 71015},
    "The State Room at Kellogg": {"slug": "the-state-room-at-kellogg", "id": 71022},
}

# Gallery serves Battered Pollock almost every day (51 of 58 days in fall 2026), so it is not
# highlighted there. Other halls have it a few days a semester, so it still highlights there.
POLLOCK_EVERYDAY_HALL = "The Gallery at Snyder Phillips"

MEAL_TYPES = {"Breakfast": 40254, "Lunch": 40255, "Dinner": 42074}

API_BASE = "https://msu.api.nutrislice.com"

HIGHLIGHT_KEYWORDS = [
    "beef", "steak", "sirloin", "ribeye", "filet", "strip steak", "flank",
    "tenderloin", "prime rib", "short rib", "brisket", "tri-tip", "pot roast", "lamb",
    "salmon", "fish", "tilapia", "cod", "shrimp", "seafood", "tuna", "mahi",
    "swordfish", "trout", "catfish", "walleye", "crab", "lobster",
    "scallop", "calamari", "pollock", "halibut", "perch", "crawfish",
    "snapper", "grouper", "bass", "haddock", "flounder", "sole", "anchovy",
    "sardine", "mackerel", "whitefish",
]

CEREAL_KEYWORDS = [
    "apple jacks", "cheerios", "rice chex", "cinnamon toast crunch",
    "cocoa pebbles", "cocoa puffs", "frosted flakes", "fruit pebbles",
    "froot loops", "golden grahams", "kashi go lean", "life cereal",
    "lucky charms", "nature valley", "raisin bran", "reeses puffs",
    "special k with red berries",
]

SKIP_CATEGORIES = {"other", "beverage", "grain"}

# "Best Meals" box: a hall's meal with 2+ kinds (Beef / Lamb / Seafood) among its highlights.
# Only steak-type cuts count as Beef; generic beef (bulgogi, barbacoa) still highlights but doesn't count.
BEEF_CUTS = ["steak", "sirloin", "ribeye", "filet", "flank", "tenderloin", "prime rib", "short rib",
             "brisket", "tri-tip", "pot roast"]
COMBO_SKIP = ["soup", "bisque", "chowder", "dip", "sauce", "gumbo", "rangoon", "sandwich", "po boy",
              "stick", "nugget", "portabella", "portobello", "eggplant", "cauliflower", "vegan", "tofu"]

# Basic beef/steak items not highlighted (word in name: reason). Listed in the email Notes.
BASIC_BEEF = {
    "soup": "soup",
    "au jus": "dipping broth",
    "sauce": "pasta sauce",
    "hot dog": "everyday grill item",
    "roast beef": "deli meat",
    "sandwich": "basic sandwich",
    "pizza": "pizza topping",
    "stromboli": "baked roll",
    "pasta bake": "casserole",
    "veggie": "vegetarian, no beef",
}

# Stations left out of the full menu. Comment out a line to show that station again.
HIDDEN_STATIONS = {
    "SALAD BAR": "cold/pre-made, same every day",
    "DELI": "cold sandwich fillings, same every day",
    "NOOK": "yogurt, granola, cookies, ice cream, same every day",
    "DOLCE": "Brody desserts and ice cream",
    "ALLERGEN CONSCIOUS": "packaged gluten-free/vegan muffins, cookies, soy yogurt",
}

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "MSU-Menu-Emailer/1.0"})

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def load_emails():
    if os.path.exists(EMAILS_PATH):
        with open(EMAILS_PATH) as f:
            return [line.strip() for line in f if line.strip() and not line.startswith("#")]
    return []


def load_config():
    file_emails = load_emails()
    if os.environ.get("SENDER_EMAIL"):
        secret_raw = os.environ.get("RECIPIENT_EMAILS", "")
        secret_emails = [e.strip() for e in secret_raw.split(",") if e.strip()]
        all_emails = list(dict.fromkeys(file_emails + secret_emails))
        cc_raw = os.environ.get("CC_EMAILS", "")
        return {
            "sender_email": os.environ["SENDER_EMAIL"],
            "recipient_emails": all_emails,
            "cc_emails": [e.strip() for e in cc_raw.split(",") if e.strip()],
            "app_password": os.environ["APP_PASSWORD"],
        }
    with open(CONFIG_PATH) as f:
        config = json.load(f)
    all_emails = list(dict.fromkeys(file_emails + config.get("recipient_emails", [])))
    config["recipient_emails"] = all_emails
    config.setdefault("cc_emails", [])
    return config


def _is_cereal(name):
    low = name.lower()
    if any(kw in low for kw in CEREAL_KEYWORDS):
        return True
    return low in ("captain crunch", "captain crunch berries")


def _parse_day_menu(day_data):
    """Parse one day's menu_items into {physical_station: [item_names]} using menu_info."""
    menu_info = day_data.get("menu_info") or {}
    menu_id_to_station = {}
    station_positions = {}
    for mid, info in menu_info.items():
        name = info.get("section_options", {}).get("display_name", "")
        if name:
            menu_id_to_station[int(mid)] = name
            station_positions[name] = info.get("position", 999)

    stations = {}
    seen = set()
    for item in day_data.get("menu_items", []):
        if item.get("is_station_header") or item.get("is_section_title"):
            continue
        food = item.get("food")
        if not food or not food.get("name"):
            continue
        name = food["name"]
        cat = item.get("category", "other")
        mid = item.get("menu_id")
        station = menu_id_to_station.get(mid, "Other")
        # Nutrislice files some entrees (e.g. Lamb Gyro) under "other" with the sauces, so keep highlights
        if name in seen or _is_cereal(name) or (cat in SKIP_CATEGORIES and not is_highlight(name, station)):
            continue
        stations.setdefault(station, []).append(name)
        seen.add(name)

    sorted_stations = dict(sorted(stations.items(), key=lambda x: station_positions.get(x[0], 999)))
    return sorted_stations


def fetch_menu(hall_id, date):
    date_str = date.strftime("%Y-%m-%d")
    meals = {}
    failed = False
    for meal_name, meal_id in MEAL_TYPES.items():
        url = (f"{API_BASE}/menu/api/weeks/school/{hall_id}"
               f"/menu-type/{meal_id}/{date.year}/{date.month:02d}/{date.day:02d}")
        # A closed hall answers 200 with no items, so any other status or a network error is a
        # failed download, not a closure. Try 3 times before giving up on this meal.
        data = None
        for attempt in range(3):
            try:
                resp = SESSION.get(url, timeout=30)
                if resp.status_code == 200:
                    data = resp.json()
                    break
                problem = f"HTTP {resp.status_code}"
            except (requests.RequestException, json.JSONDecodeError) as e:
                problem = type(e).__name__
            log.warning("  Failed to fetch %s (meal %s), try %d of 3: %s", hall_id, meal_name, attempt + 1, problem)
            if attempt < 2:
                time.sleep(10)
        if data is None:
            failed = True
            continue

        for day in data.get("days", []):
            if day["date"] == date_str:
                stations = _parse_day_menu(day)
                if stations:
                    meals[meal_name] = stations
                break

    if not meals:
        return {"closed": True, "failed": failed}
    return {"meals": meals, "failed": failed}


def is_highlight(item_name, station_name, hall_name=None):
    name_lower = item_name.lower()
    if ("burger" in name_lower or "taco" in name_lower) and not any(k in name_lower for k in ("salmon", "shrimp", "lamb")):
        return False
    if "gravy" in name_lower:
        return False
    if "battered pollock" in name_lower and hall_name == POLLOCK_EVERYDAY_HALL:
        return False
    if "scalloped" in name_lower:
        return False
    if "rangoon" in name_lower or "vegan" in name_lower:
        return False
    if "salad" in name_lower:
        return False
    if station_name in ("S2", "SALAD BAR"):
        return False
    if ("beef" in name_lower or "steak" in name_lower) and any(k in name_lower for k in BASIC_BEEF):
        return False
    return any(kw in name_lower for kw in HIGHLIGHT_KEYWORDS)


def combo_kind(item_name):
    n = item_name.lower()
    if any(k in n for k in COMBO_SKIP):
        return None
    if any(k in n for k in BEEF_CUTS) and "chicken" not in n:
        return "Beef"
    if "lamb" in n:
        return "Lamb"
    if "beef" in n:
        return None
    return "Seafood"


def hall_url(hall_name):
    return f"https://msu.nutrislice.com/menu/{HALLS[hall_name]['slug']}"


def build_html(today, today_data):
    day_name = DAY_NAMES[today.weekday()]

    hl_by_hall = {}
    for hall_name in today_data:
        data = today_data[hall_name]
        for meal, stations in data.get("meals", {}).items():
            for station, items in stations.items():
                for item_name in items:
                    if is_highlight(item_name, station, hall_name):
                        key = (hall_name, station, item_name)
                        hl_by_hall.setdefault(key, []).append(meal)
    best = {}
    for hall_name in today_data:
        for meal, stations in today_data[hall_name].get("meals", {}).items():
            kinds = {}
            for station, items in stations.items():
                for i in items:
                    kind = combo_kind(i) if is_highlight(i, station, hall_name) else None
                    if kind:
                        kinds.setdefault(kind, []).append(i)
            if len(kinds) >= 2:
                best[(hall_name, meal)] = kinds
    hall_stations = {}
    for (hall, station, name), meals in hl_by_hall.items():
        hall_stations.setdefault(hall, {}).setdefault(station, []).append(
            f"{name} ({', '.join(meals)})")

    parts = [f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
body {{ font-family: -apple-system, Helvetica, Arial, sans-serif; max-width: 900px; margin: 0 auto; padding: 20px; color: #333; }}
h1 {{ color: #18453B; border-bottom: 3px solid #18453B; padding-bottom: 8px; font-size: 1.4em; }}
.hall {{ margin-bottom: 18px; }}
.hall-name {{ color: #fff; background: #18453B; padding: 6px 10px; font-weight: bold; font-size: 1.05em; border-radius: 4px 4px 0 0; }}
.hall-body {{ background: #f9f9f9; border: 1px solid #ddd; border-top: none; border-radius: 0 0 4px 4px; padding: 4px 10px; }}
.meal-row td {{ vertical-align: top; padding: 6px 0; border-bottom: 1px solid #e5e5e5; font-size: 0.88em; color: #555; line-height: 1.45; }}
.meal-row:last-child td {{ border-bottom: none; }}
.meal-label {{ font-weight: bold; color: #18453B; width: 80px; padding-right: 8px !important; }}
.station {{ font-weight: bold; color: #444; font-size: 0.85em; }}
.station-line {{ margin: 0 0 4px 0; }}
.sep {{ color: #ccc; padding: 0 3px; }}
.item-hl {{ font-weight: bold; color: #b71c1c; }}
.closed {{ color: #999; font-style: italic; }}
.hl-box {{ background: #fff3e0; border: 2px solid #e65100; border-radius: 8px; padding: 12px; margin-bottom: 18px; }}
.hl-box h2 {{ color: #e65100; margin: 0 0 6px 0; font-size: 1.05em; border: none; }}
.hl-item {{ margin: 3px 0; font-size: 0.93em; }}
.best-box {{ background: #e8f5e9; border: 2px solid #2e7d32; border-radius: 8px; padding: 12px; margin-bottom: 18px; }}
.best-box h2 {{ color: #2e7d32; margin: 0 0 6px 0; font-size: 1.05em; border: none; }}
.meal-best {{ background: #e8f5e9; }}
.closed-halls {{ background: #f5f5f5; border: 1px solid #ddd; border-radius: 8px; padding: 12px 16px; margin-bottom: 18px; }}
.closed-halls h2 {{ color: #999; margin: 0 0 8px 0; font-size: 1.05em; border: none; }}
.closed-hall-entry {{ margin: 4px 0; font-size: 0.93em; color: #666; }}
.closed-hall-name {{ font-weight: bold; color: #555; }}
.notes {{ font-size: 0.82em; color: #888; margin-top: 24px; border-top: 1px solid #ddd; padding-top: 10px; }}
.notes div {{ margin: 4px 0; }}
.note {{ color: #888; font-size: 0.8em; margin-top: 24px; }}
</style></head><body>
<h1>[MSU Menu] {day_name}, {today.strftime('%B %d')}</h1>
<p style="margin:0 0 12px;font-size:0.9em;"><a href="https://eatatstate.msu.edu/dining-hall-hours">Dining hall hours</a> (check before going; around breaks the posted menu can list meals that are not served)</p>
"""]

    if best:
        parts.append('<div class="best-box">')
        parts.append('<h2>Best Meals Today (2+ kinds: Beef / Lamb / Seafood)</h2>')
        for (hall, meal), kinds in best.items():
            got = ' <span class="sep">|</span> '.join(f'<b>{k}:</b> {", ".join(v)}' for k, v in kinds.items())
            parts.append(f'<div class="hl-item"><b><a href="{hall_url(hall)}" style="color:inherit;">{hall}</a>'
                         f' - {meal}</b>: {got}</div>')
        parts.append('</div>')

    if hall_stations:
        parts.append('<div class="hl-box">')
        parts.append('<h2>Beef / Lamb / Fish / Shellfish Today</h2>')
        for hall in hall_stations:
            parts.append(f'<div style="font-weight:bold;margin-top:6px;font-size:0.93em;">'
                         f'<a href="{hall_url(hall)}" style="color:inherit;">{hall}</a></div>')
            for station, items in hall_stations[hall].items():
                parts.append(f'<div class="hl-item">{station}: {", ".join(items)}</div>')
        parts.append('</div>')

    unavailable_halls = [h for h in HALLS if h not in today_data or "meals" not in today_data.get(h, {})]
    if unavailable_halls:
        parts.append('<div class="closed-halls">')
        parts.append(f'<h2>Closed / No Menu ({len(unavailable_halls)})</h2>')
        for h in unavailable_halls:
            parts.append(f'<div class="closed-hall-entry"><span class="closed-hall-name">{h}</span>'
                         ' <span style="color:#888;font-size:0.85em;">-- No menu available today</span></div>')
        parts.append('</div>')

    halls_with_menus = [h for h in HALLS if h in today_data and "meals" in today_data.get(h, {})]
    if not halls_with_menus:
        parts.append('<p class="closed">No menu data available for any dining hall today.</p>')
    for hall_name in halls_with_menus:
        meals = today_data[hall_name]["meals"]
        parts.append('<div class="hall">')
        parts.append(f'<div class="hall-name"><a href="{hall_url(hall_name)}" style="color:#fff;">{hall_name}</a></div>')
        parts.append('<div class="hall-body"><table width="100%" cellpadding="0" cellspacing="0">')
        for meal_time in MEAL_TYPES:
            stations = meals.get(meal_time)
            if not stations:
                continue
            chunks = []
            for station, items in stations.items():
                if station in HIDDEN_STATIONS:
                    continue
                foods = ' <span class="sep">|</span> '.join(
                    f'<span class="item-hl">{i}</span>' if is_highlight(i, station, hall_name) else i
                    for i in items)
                chunks.append(f'<div class="station-line"><span class="station">{station}:</span> {foods}</div>')
            if not chunks:
                continue
            row = "".join(chunks)
            if (hall_name, meal_time) in best:
                label = f'<td class="meal-label meal-best">{meal_time}<div style="font-size:0.8em;color:#2e7d32;">2+ kinds</div></td>'
            else:
                label = f'<td class="meal-label">{meal_time}</td>'
            parts.append(f'<tr class="meal-row">{label}'
                         f'<td>{row}</td></tr>')
        parts.append('</table></div></div>')

    hidden = ", ".join(f"{st.title()} ({why})" for st, why in HIDDEN_STATIONS.items())
    basic = ", ".join(f"{w.title()} ({why})" for w, why in BASIC_BEEF.items())
    parts.append('<div class="notes"><b>Notes</b> (highlight rules are based on my own taste)'
                 '<div>- Not highlighted: Burger and Taco (everyday; salmon/shrimp/lamb ones still highlighted), Gravy (side dish), Salad (not a meat), '
                 'S2 sushi station (always has fish/shellfish), Salad bar (cold/pre-made), '
                 'Battered Pollock at Gallery only (everyday there), Scalloped Potatoes (not seafood), Crab Rangoon (everyday), Vegan items (no meat or seafood)</div>'
                 f'<div>- Basic beef not highlighted (beef/steak items with these words): {basic}</div>'
                 f'<div>- Hidden stations: {hidden}. To show one again, remove it from HIDDEN_STATIONS in the script.</div>'
                 '<div>- Best Meals: a hall meal with 2+ kinds. Beef counts only steak-type cuts (sirloin, brisket, short rib, etc.); soups, sauces, sandwiches, and veggie "steaks" do not count.</div></div>')
    parts.append('<p class="note">Auto-generated from msu.nutrislice.com</p></body></html>')
    return "\n".join(parts)


def send_email(html, config, today):
    cc = config.get("cc_emails", [])
    # Everyone not in Cc is a Bcc recipient: listed only in the SMTP envelope, never in a
    # header, so recipients cannot see each other's addresses.
    bcc = [r for r in config.get("recipient_emails", []) if r not in cc]
    day_name = DAY_NAMES[today.weekday()]
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"[MSU Menu] {day_name}, {today.strftime('%B %-d')}"
    msg["From"] = config["sender_email"]
    msg["To"] = config["sender_email"]
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg.attach(MIMEText(html, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as server:
        server.login(config["sender_email"], config["app_password"])
        server.sendmail(config["sender_email"], cc + bcc, msg.as_string())


def main():
    log.info("=== MSU Menu Emailer starting ===")
    config = load_config()
    # East Lansing date, not the server's: GitHub runners use UTC and often start many hours late.
    today = datetime.now(ZoneInfo("America/Detroit"))

    log.info("Date: %s", today.strftime("%Y-%m-%d"))
    today_data = {}
    for hall_name, info in HALLS.items():
        log.info("  Fetching %s", hall_name)
        today_data[hall_name] = fetch_menu(info["id"], today)

    # Breaks: the residential halls open and close together, and Nutrislice sometimes keeps a
    # menu posted for a closed hall (Akers on Thanksgiving 2026). Skip the email unless every
    # hall except Kellogg (weekday lunch only) has a menu.
    missing = [h for h in HALLS if h != "The State Room at Kellogg" and not today_data[h].get("meals")]
    broken = [h for h in missing if today_data[h].get("failed")]
    if broken:
        # Not a closure: the download failed. Exit non-zero so the run shows as failed.
        log.error("Could not download the menu for %s; no email sent.", ", ".join(broken))
        sys.exit(1)
    if missing:
        log.info("No menu at %s; treating all halls as closed, skipping email.", ", ".join(missing))
        return

    log.info("Building email...")
    html = build_html(today, today_data)

    out_path = os.path.join(SCRIPT_DIR, "latest_menu.html")
    with open(out_path, "w") as f:
        f.write(html)
    log.info("Saved local copy: %s", out_path)

    log.info("Sending email...")
    try:
        send_email(html, config, today)
        # Count only: this log is public on GitHub Actions, so never write addresses to it.
        log.info("Email sent to %d recipient(s)", len(dict.fromkeys(config.get("cc_emails", []) + config.get("recipient_emails", []))))
    except Exception as e:
        log.error("Failed to send email: %s %s", type(e).__name__, getattr(e, "smtp_code", ""))
        sys.exit(1)

    log.info("Done.")


if __name__ == "__main__":
    main()
