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

    # Scroll naar beneden om lazy-loaded secties (Strange Gear / Catalysts) te triggeren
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

                    let imgSrc = null;
                    const img = card.querySelector('img');
                    if (img) {
                        imgSrc = img.currentSrc || img.getAttribute('src') || img.dataset.src || null;
                    }

                    if (!imgSrc) {
                        const allEls = [card, ...card.querySelectorAll('*')];
                        for (const el of allEls) {
                            const bg = window.getComputedStyle(el).backgroundImage;
                            const match = bg && bg.match(/url\\(["']?(.*?)["']?\\)/);
                            if (match && match[1] && match[1] !== 'none') {
                                imgSrc = match[1];
                                break;
                            }
                        }
                    }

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
                        tier: dataItem.tierType || (inCatalystGrid ? 'Exotic' : 'Legendary'),
                        image: imgSrc
                    };
                }

                return Array.from(document.querySelectorAll('.item-card')).map((card, i) => parseCard(card, i));
            }
        """)

    browser.close()

  catalysts = []
  god_rolls = []

  for item in raw_data:
    img_url = None
    raw_img = item.get("image") or ""
    if raw_img and not raw_img.startswith("data:"):
      resolved = urljoin(TARGET_URL, raw_img)
      if resolved.startswith(("http://", "https://")):
        img_url = resolved

    entry = {
        "name": item["name"],
        "subtitle": item["subtitle"],
        "tier": item["tier"],
        "image": img_url,
    }

    if item["inCatalystGrid"]:
      catalysts.append(entry)
    elif item["isGodRoll"]:
      god_rolls.append(entry)

  result = {"catalysts": catalysts, "god_rolls": god_rolls}
  print("Found items:", json.dumps(result, indent=2))
  return result


def build_catalyst_embeds(catalysts: list[dict]) -> list[dict]:
  embeds = []
  for cat in catalysts:
    embed = {
        "title": f"✨ {cat['name']}",
        "url": TARGET_URL,
        "description": f"**{cat['tier'].upper()} CATALYST**",
        "color": 0xF1C40F,
    }
    if cat["image"]:
      embed["thumbnail"] = {"url": cat["image"]}
    embeds.append(embed)
  return embeds


def build_god_roll_embeds(god_rolls: list[dict]) -> list[dict]:
  embeds = []
  for item in god_rolls:
    weapon_type = f" • {item['subtitle'].upper()}" if item["subtitle"] else ""
    color = 0xF1C40F if item["tier"].lower() == "exotic" else 0x9B59B6
    embed = {
        "title": f"⭐ {item['name']} (God Roll)",
        "url": TARGET_URL,
        "description": f"**{item['tier'].upper()}{weapon_type}**",
        "color": color,
    }
    if item["image"]:
      embed["thumbnail"] = {"url": item["image"]}
    embeds.append(embed)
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


def send_group_in_messages(
    header_text: str, embeds: list[dict], empty_text: str
) -> None:
  if not embeds:
    payload = {
        "username": "Xûr Tracker",
        "content": header_text,
        "embeds": [{
            "title": "No items found",
            "url": TARGET_URL,
            "description": empty_text,
            "color": 0x95A5A6,
        }],
    }
    res = post_with_rate_limit(payload)
    res.raise_for_status()
    return

  for start in range(0, len(embeds), MAX_EMBEDS_PER_MESSAGE):
    chunk = embeds[start : start + MAX_EMBEDS_PER_MESSAGE]
    msg_content = header_text if start == 0 else f"{header_text} *(continued)*"
    payload = {
        "username": "Xûr Tracker",
        "content": msg_content,
        "embeds": chunk,
    }
    res = post_with_rate_limit(payload)
    if res.status_code >= 400:
      print(f"Discord error ({res.status_code}): {res.text}")
      clean_chunk = [
          {k: v for k, v in e.items() if k != "thumbnail"} for e in chunk
      ]
      retry = post_with_rate_limit({
          "username": "Xûr Tracker",
          "content": msg_content,
          "embeds": clean_chunk,
      })
      retry.raise_for_status()
    time.sleep(2.0)


if __name__ == "__main__":
  items = fetch_xur_items()
  catalyst_embeds = build_catalyst_embeds(items["catalysts"])
  god_roll_embeds = build_god_roll_embeds(items["god_rolls"])

  # Bericht 1: alle catalysts met foto
  send_group_in_messages(
      "**This Week's Exotic Catalysts:**",
      catalyst_embeds,
      "No Exotic Catalysts found.",
  )

  time.sleep(2.5)

  # Bericht 2: alle God Rolls met foto
  send_group_in_messages(
      "**This Week's God Rolls:**",
      god_roll_embeds,
      "No God Rolls found this week.",
  )
