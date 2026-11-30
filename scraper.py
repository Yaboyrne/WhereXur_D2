import json
import os
import time
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright
import requests

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
TARGET_URL = "https://whereisxur.com/#inventory"


def fetch_exotic_catalysts() -> list[dict]:
  with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    context = browser.new_context(
        viewport={"width": 1280, "height": 800},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
    )
    page = context.new_page()
    page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=60000)

    try:
      page.wait_for_selector("#catalystGrid .item-card", timeout=30000)
    except Exception:
      print("Warning: #catalystGrid .item-card did not appear within 30s.")
      browser.close()
      return []

    # Wacht tot het aantal kaarten stabiel is
    prev_count = 0
    stable_checks = 0
    for _ in range(15):
      count = page.locator("#catalystGrid .item-card").count()
      if count > 0 and count == prev_count:
        stable_checks += 1
        if stable_checks >= 2:
          break
      else:
        stable_checks = 0
        prev_count = count
      page.wait_for_timeout(1000)

    page.wait_for_timeout(2000)

    raw_cards = page.evaluate("""
            () => {
                const cards = document.querySelectorAll('#catalystGrid .item-card');
                return Array.from(cards).map((card, index) => {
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

                    const textLines = (card.innerText || '')
                        .split('\\n')
                        .map(s => s.trim())
                        .filter(Boolean);

                    return {
                        index,
                        name: dataItem.name || textLines[0] || `Exotic Catalyst ${index + 1}`,
                        tier: dataItem.tierType || 'Exotic',
                        image: imgSrc
                    };
                });
            }
        """)

    browser.close()

  catalysts = []
  for item in raw_cards:
    img_url = None
    raw_img = item.get("image") or ""
    if raw_img and not raw_img.startswith("data:"):
      resolved = urljoin(TARGET_URL, raw_img)
      if resolved.startswith(("http://", "https://")):
        img_url = resolved

    catalysts.append({
        "name": item["name"],
        "tier": item["tier"],
        "image": img_url,
        "raw_image": raw_img,
    })

  print("Gevonden catalysts:", json.dumps(catalysts, indent=2))
  return catalysts


def send_single_embed(embed: dict) -> None:
  payload = {
      "username": "Xûr Catalyst Tracker",
      "embeds": [embed],
  }
  res = requests.post(WEBHOOK_URL, json=payload, timeout=15)
  if res.status_code >= 400:
    print(f"Discord fout ({res.status_code}): {res.text}")
    # Probeer zonder afbeelding als de thumbnail door Discord geweigerd werd
    if "thumbnail" in embed:
      fallback_embed = {k: v for k, v in embed.items() if k != "thumbnail"}
      fallback_embed["description"] = (
          f"{fallback_embed['description']}\n*(Afbeelding kon niet geladen"
          " worden)*"
      )
      retry = requests.post(
          WEBHOOK_URL,
          json={"username": "Xûr Catalyst Tracker", "embeds": [fallback_embed]},
          timeout=15,
      )
      retry.raise_for_status()
      return
  res.raise_for_status()


def post_to_discord(catalysts: list[dict]) -> None:
  if not catalysts:
    send_single_embed({
        "title": "Xûr Exotic Catalysts",
        "url": TARGET_URL,
        "description": (
            "Geen Exotic Catalysts gevonden op de pagina (Xûr is mogelijk weg)."
        ),
        "color": 0x95A5A6,
    })
    return

  for cat in catalysts[:10]:
    embed = {
        "title": cat["name"],
        "url": TARGET_URL,
        "description": f"**{cat['tier'].upper()}**",
        "color": 0xF1C40F,
    }
    if cat["image"]:
      embed["thumbnail"] = {"url": cat["image"]}
    send_single_embed(embed)
    time.sleep(0.6)


if __name__ == "__main__":
  found = fetch_exotic_catalysts()
  post_to_discord(found)
