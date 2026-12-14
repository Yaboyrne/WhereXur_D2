import json
import os
import time
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright
import requests

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
TARGET_URL = "https://whereisxur.com/#inventory"
MAX_EMBEDS_PER_MESSAGE = 10


def fetch_catalysts() -> list[dict]:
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
      print("Warning: geen catalyst kaarten gevonden binnen 30s.")
      browser.close()
      return []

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

    raw_items = page.evaluate("""
            () => {
                const cards = Array.from(document.querySelectorAll('#catalystGrid .item-card'));
                return cards.map((card, index) => {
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

                    const lines = (card.innerText || '')
                        .split('\\n')
                        .map(s => s.trim())
                        .filter(Boolean);

                    return {
                        name: dataItem.name || lines[0] || `Catalyst ${index + 1}`,
                        tier: dataItem.tierType || 'Exotic',
                        image: imgSrc
                    };
                });
            }
        """)

    browser.close()

  catalysts = []
  for item in raw_items:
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
    })

  print("Found catalysts:", json.dumps(catalysts, indent=2))
  return catalysts


def build_catalyst_embeds(catalysts: list[dict]) -> list[dict]:
  if not catalysts:
    return [{
        "title": "No Exotic Catalysts found",
        "url": TARGET_URL,
        "description": "No Exotic Catalysts available this week.",
        "color": 0x95A5A6,
    }]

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


def post_with_rate_limit(payload: dict, max_retries: int = 5) -> requests.Response:
  for attempt in range(max_retries):
    res = requests.post(WEBHOOK_URL, json=payload, timeout=15)
    if res.status_code != 429:
      return res
    retry_after = float(res.headers.get("Retry-After", 2.0))
    print(f"Discord rate limit (429), wacht {retry_after:.1f}s...")
    time.sleep(retry_after + 0.5)
  return res


def send_catalysts(embeds: list[dict]) -> None:
  for start in range(0, len(embeds), MAX_EMBEDS_PER_MESSAGE):
    chunk = embeds[start : start + MAX_EMBEDS_PER_MESSAGE]
    header = (
        "**This Week's Exotic Catalysts:**"
        if start == 0
        else "**This Week's Exotic Catalysts:** *(continued)*"
    )
    payload = {
        "username": "Xûr Tracker",
        "content": header,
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
          "content": header,
          "embeds": clean_chunk,
      })
      retry.raise_for_status()
    time.sleep(1.0)


if __name__ == "__main__":
  catalysts = fetch_catalysts()
  embeds = build_catalyst_embeds(catalysts)
  send_catalysts(embeds)
