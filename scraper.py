import os
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright
import requests

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
TARGET_URL = "https://whereisxur.com"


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
      page.wait_for_function(
          "!document.body.innerText.includes(\"Tracking Xur's location\")",
          timeout=25000,
      )
    except Exception:
      print("Waarschuwing: laadtekst bleef staan, we gaan door met uitlezen.")

    page.wait_for_timeout(3000)

    raw_items = page.evaluate("""
            () => {
                const headings = Array.from(document.querySelectorAll('h1, h2, h3, h4'));
                const catHeading = headings.find(h => /^exotic catalysts$/i.test((h.innerText || '').trim()));
                if (!catHeading) return [];

                let section = catHeading.parentElement;
                while (section && section !== document.body) {
                    const otherHeadings = section.querySelectorAll('h1, h2, h3, h4');
                    if (otherHeadings.length > 1) {
                        section = null;
                        break;
                    }
                    if (section.querySelector('img')) {
                        break;
                    }
                    section = section.parentElement;
                }

                if (!section) {
                    let wrapper = catHeading.parentElement;
                    while (wrapper && wrapper.parentElement && wrapper.parentElement !== document.body) {
                        if (wrapper.nextElementSibling && wrapper.nextElementSibling.querySelector('img')) {
                            section = wrapper.nextElementSibling;
                            break;
                        }
                        wrapper = wrapper.parentElement;
                    }
                }

                if (!section) return [];

                const results = [];
                const seen = new Set();

                const imgs = Array.from(section.querySelectorAll('img'));
                for (const img of imgs) {
                    let card = img.parentElement;
                    while (card && card !== section) {
                        const txt = (card.innerText || '').trim();
                        if (txt.length > 2 && card.querySelectorAll('img').length === 1) {
                            break;
                        }
                        card = card.parentElement;
                    }

                    if (!card || card === section) continue;

                    const lines = (card.innerText || '')
                        .split('\\n')
                        .map(s => s.trim())
                        .filter(s => s && !/^exotic catalysts$/i.test(s));

                    const uniqueLines = [...new Set(lines)];
                    const title = uniqueLines[0];

                    if (!title || seen.has(title.toLowerCase())) continue;
                    seen.add(title.toLowerCase());

                    const rawImg = img.getAttribute('src') || img.getAttribute('data-src') || '';

                    results.push({
                        title: title,
                        description: uniqueLines.slice(1).join(' • ') || 'Exotic Catalyst bij Xûr',
                        image: rawImg || null
                    });
                }

                return results;
            }
        """)

    print(f"Gevonden catalysts: {len(raw_items)}")
    browser.close()

  catalysts = []
  for item in raw_items:
    img_url = None
    if item.get("image"):
      img_url = urljoin(TARGET_URL, item["image"])
      if not img_url.startswith(("http://", "https://")):
        img_url = None

    catalysts.append({
        "title": item["title"][:256],
        "description": item["description"][:2000],
        "image": img_url,
    })

  return catalysts


def post_to_discord(catalysts: list[dict]) -> None:
  if not catalysts:
    payload = {
        "username": "Xûr Catalyst Tracker",
        "embeds": [{
            "title": "Xûr Exotic Catalysts",
            "url": TARGET_URL,
            "description": (
                "Geen Exotic Catalysts gevonden op de pagina (mogelijk is Xûr"
                " nog niet actief of is de indeling gewijzigd)."
            ),
            "color": 0x95A5A6,
        }],
    }
    res = requests.post(WEBHOOK_URL, json=payload, timeout=15)
    res.raise_for_status()
    return

  embeds = []
  for cat in catalysts[:10]:
    embed = {
        "title": cat["title"],
        "url": TARGET_URL,
        "description": cat["description"],
        "color": 0xF1C40F,
    }
    if cat["image"]:
      embed["thumbnail"] = {"url": cat["image"]}
    embeds.append(embed)

  payload = {
      "username": "Xûr Catalyst Tracker",
      "embeds": embeds,
  }
  res = requests.post(WEBHOOK_URL, json=payload, timeout=15)
  res.raise_for_status()


if __name__ == "__main__":
  found = fetch_exotic_catalysts()
  post_to_discord(found)
