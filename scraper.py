import json
import os
import time
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright
import requests

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
TARGET_URL = "https://whereisxur.com/#inventory"
MAX_EMBEDS_PER_MESSAGE = 10


def fetch_xur_items() -> dict:
  with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    context = browser.new_context(
        viewport={"width": 1440, "height": 1600},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
    )
    page = context.new_page()
    page.goto(TARGET_URL, wait_until="networkidle", timeout=60000)

    try:
      page.wait_for_selector(".item-card", timeout=30000)
    except Exception:
      print("Warning: no .item-card elements found within 30s.")
      browser.close()
      return {"catalysts": [], "god_rolls": []}

    # Scroll naar beneden om lazy-loaded secties te triggeren
    for _ in range(5):
      page.evaluate("window.scrollBy(0, 700)")
      page.wait_for_timeout(600)
    page.evaluate("window.scrollTo(0, 0)")

    # Wacht tot zowel het aantal kaarten als het aantal GOD ROLL-labels stabiel is
    prev_state = (-1, -1)
    stable_checks = 0
    for _ in range(15):
      state = page.evaluate("""
                () => {
                    const cards = Array.from(document.querySelectorAll('.item-card'));
                    const godRolls = cards.filter(c =>
                        (c.innerText || '').toUpperCase().includes('GOD ROLL') ||
                        Boolean(c.querySelector('[class*="god" i], [class*="roll" i]'))
                    ).length;
                    return [cards.length, godRolls];
                }
            """)
      current_state = tuple(state)
      if current_state[0] > 0 and current_state == prev_state:
        stable_checks += 1
        if stable_checks >= 3:
          break
      else:
        stable_checks = 0
        prev_state = current_state
      page.wait_for_timeout(1000)

    raw_data = page.evaluate("""
            () => {
                function parseCard(card, index) {
                    let dataItem = {};
                    try {
                        dataItem = JSON.parse(card.getAttribute('data-item') || '{}');
                    } catch (e) {}

                    const fullText = card.innerText || '';
                    const textLines = fullText
                        .split('\\n')
                        .map(s => s.trim())
                        .filter(s => s && !s.toUpperCase().includes('GOD ROLL'));

                    const isGodRoll =
                        fullText.toUpperCase().includes('GOD ROLL') ||
                        Boolean(card.querySelector('[class*="god" i], [class*="roll" i]')) ||
                        Boolean(dataItem.isGodRoll || dataItem.godRoll);

                    const inCatalystGrid = Boolean(card.closest('#catalystGrid'));

                    return {
                        index,
                        inCatalystGrid,
                        isGodRoll,
                        name: dataItem.name || textLines[0] || `Item ${index + 1}`,
                        subtitle: dataItem.itemTypeDisplayName || textLines[1] || '',
                        tier: dataItem.tierType || (inCatalystGrid ? 'Exotic' : 'Legendary')
                    };
                }

                return Array.from(document.querySelectorAll('.item-card')).map((card, i) => parseCard(card, i));
            }
        """)

    browser.close()

  catalysts = []
  god_rolls = []

  for item in raw_data:
    entry = {
        "name": item["name"],
        "subtitle": item["subtitle"],
        "tier": item["tier"],
    }

    if item["inCatalystGrid"]:
      catalysts.append(entry)
    elif item["isGodRoll"]:
      god_rolls.append(entry)

  result = {"catalysts": catalysts, "god_rolls": god_rolls}
  print("Found items:", json.dumps(result, indent=2))
  return result


def build_combined_embeds(data: dict) -> list[dict]:
  embeds = []

  for cat in data["catalysts"]:
    embeds.append({
        "title": f"✨ {cat['name']}",
        "url": TARGET_URL,
        "description": f"**{cat['tier'].upper()} CATALYST**",
        "color": 0xF1C40F,
    })

  for item in data["god_rolls"]:
    weapon_type = f" • {item['subtitle'].upper()}" if item["subtitle"] else ""
    color = 0xF1C40F if item["tier"].lower() == "exotic" else 0x9B59B6
    embeds.append({
        "title": f"⭐ {item['name']} (God Roll)",
        "url": TARGET_URL,
        "description": f"**{item['tier'].upper()}{weapon_type}**",
        "color": color,
    })

  if len(embeds) > MAX_EMBEDS_PER_MESSAGE:
    overflow = len(embeds) - (MAX_EMBEDS_PER_MESSAGE - 1)
    embeds = embeds[: MAX_EMBEDS_PER_MESSAGE - 1]
    embeds.append({
        "title": f"+ {overflow} more item(s)",
        "url": TARGET_URL,
        "description": "View full inventory on whereisxur.com",
        "color": 0x95A5A6,
    })

  if not embeds:
    embeds.append({
        "title": "No items found",
        "url": TARGET_URL,
        "description": "No Exotic Catalysts or God Rolls found this week.",
        "color": 0x95A5A6,
    })

  return embeds


def post_with_rate_limit(payload: dict, max_retries: int = 5) -> requests.Response:
  for attempt in range(max_retries):
    res = requests.post(WEBHOOK_URL, json=payload, timeout=15)
    print(
        f"Attempt {attempt + 1} -> status={res.status_code},"
        f" embeds={len(payload.get('embeds', []))}, body={res.text}"
    )
    if res.status_code != 429:
      return res
    retry_after = float(res.headers.get("Retry-After", 2.0))
    print(f"Discord rate limit (429), wacht {retry_after:.1f}s...")
    time.sleep(retry_after + 0.5)
  return res


def send_single_message(embeds: list[dict]) -> None:
  print("Sending embed titles:", [e.get("title") for e in embeds])
  payload = {
      "username": "Xûr Tracker",
      "content": "**This Week's Exotic Catalysts & God Rolls:**",
      "embeds": embeds,
  }
  res = post_with_rate_limit(payload)
  res.raise_for_status()


if __name__ == "__main__":
  items = fetch_xur_items()
  embeds = build_combined_embeds(items)
  send_single_message(embeds)
