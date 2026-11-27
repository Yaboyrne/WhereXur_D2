import os
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright
import requests

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
TARGET_URL = "https://whereisxur.com/#inventory"


def fetch_exotic_catalysts() -> list[dict]:
  with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/130.0.0.0 Safari/537.36"
        )
    )
    page = context.new_page()
    page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_selector("#inventory", timeout=30000)
    page.wait_for_timeout(5000)

    # Search inside #inventory for item containers mentioning "Catalyst"
    raw_items = page.evaluate("""
            () => {
                const container = document.querySelector('#inventory') || document.body;
                const results = [];
                const seen = new Set();

                // Look for text nodes or headings containing "Catalyst"
                const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
                let node;
                while ((node = walker.nextNode())) {
                    const text = node.textContent.trim();
                    if (!/catalyst/i.test(text) || text.length > 100) continue;

                    // Walk up a few parent levels to find the enclosing item card with an <img>
                    let el = node.parentElement;
                    let imgSrc = null;
                    let cardText = text;

                    for (let i = 0; i < 5 && el && el !== container; i++) {
                        const img = el.querySelector('img');
                        if (img && img.src) {
                            imgSrc = img.src;
                            const cleanLines = el.innerText
                                .split('\\n')
                                .map(l => l.trim())
                                .filter(Boolean);
                            cardText = cleanLines.join(' — ');
                            break;
                        }
                        el = el.parentElement;
                    }

                    const key = text.toLowerCase();
                    if (!seen.has(key)) {
                        seen.add(key);
                        results.push({
                            name: text,
                            details: cardText,
                            image: imgSrc
                        });
                    }
                }
                return results;
            }
        """)
    browser.close()

  catalysts = []
  for item in raw_items:
    img_url = urljoin(TARGET_URL, item["image"]) if item.get("image") else None
    catalysts.append({
        "name": item["name"],
        "details": item["details"],
        "image": img_url,
    })

  return catalysts


def post_to_discord(catalysts: list[dict]) -> None:
  if not catalysts:
    payload = {
        "username": "Xûr Catalyst Tracker",
        "embeds": [{
            "title": "Xûr Exotic Catalyst",
            "url": TARGET_URL,
            "description": (
                "No Exotic Catalyst found in Xûr's current inventory (or Xûr"
                " is currently away)."
            ),
            "color": 0x95A5A6,
        }],
    }
    requests.post(WEBHOOK_URL, json=payload, timeout=15).raise_for_status()
    return

  embeds = []
  for cat in catalysts[:10]:  # Discord allows up to 10 embeds per message
    embed = {
        "title": cat["name"],
        "url": TARGET_URL,
        "description": cat["details"],
        "color": 0xF1C40F,  # Exotic gold
    }
    if cat["image"]:
      embed["thumbnail"] = {"url": cat["image"]}
    embeds.append(embed)

  payload = {
      "username": "Xûr Catalyst Tracker",
      "embeds": embeds,
  }
  response = requests.post(WEBHOOK_URL, json=payload, timeout=15)
  response.raise_for_status()


if __name__ == "__main__":
  found = fetch_exotic_catalysts()
  post_to_discord(found)
