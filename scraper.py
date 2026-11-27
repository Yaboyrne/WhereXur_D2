import os
from playwright.sync_api import sync_playwright
import requests

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
TARGET_URL = "https://whereisxur.com/#inventory"


def haal_xur_inventory_op() -> str:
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

    # Laad de pagina zonder op achtergrond-trackers te wachten
    page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=60000)

    # Wacht tot de inventory-sectie aanwezig is en laat scripts even uitladen
    page.wait_for_selector("#inventory", timeout=30000)
    page.wait_for_timeout(5000)

    inventory_el = page.query_selector("#inventory")
    if inventory_el:
      tekst = inventory_el.inner_text().strip()
    else:
      tekst = page.inner_text("body").strip()

    browser.close()

  regels = [regel.strip() for regel in tekst.splitlines() if regel.strip()]
  samenvatting = "\n".join(regels)
  return samenvatting[:1800]


def stuur_naar_discord(inhoud: str) -> None:
  if not inhoud:
    inhoud = (
        "Kon geen tekst vinden onder #inventory. Controleer de pagina-structuur."
    )

  payload = {
      "username": "Xûr Tracker",
      "embeds": [{
          "title": "Xûr Inventory Update",
          "url": TARGET_URL,
          "description": f"```\n{inhoud}\n```",
          "color": 0x5865F2,
      }],
  }
  response = requests.post(WEBHOOK_URL, json=payload, timeout=15)
  response.raise_for_status()


if __name__ == "__main__":
  data = haal_xur_inventory_op()
  stuur_naar_discord(data)
