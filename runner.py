#!/usr/bin/env python3
"""
Runner principal pentru scrapingul portal.just.ro
- Iterează prin instanțe
- Folosește IntegratedScraper pentru a salva datele în PostgreSQL
- Include sesiune requests cu SSL dezactivat
"""

import json
import logging
import time
import requests
import urllib3
from datetime import datetime, timezone
from integrated_scraper import IntegratedScraper

# Dezactivează avertismente SSL
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
requests.packages.urllib3.disable_warnings()

# -----------------------------------------------------------------------------
# CONFIG LOGGING
# -----------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("runner.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------------
# HELPER: Sesiune Requests cu SSL dezactivat
# -----------------------------------------------------------------------------
def _make_session():
    """Creează o sesiune requests globală cu SSL dezactivat"""
    session = requests.Session()
    session.verify = False
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/119.0.0.0 Safari/537.36"
        )
    })
    return session


# -----------------------------------------------------------------------------
# MAIN RUNNER
# -----------------------------------------------------------------------------
def main():
    logger.info("=== INITIALIZARE RUNNER ===")

    # Încarcă lista de instanțe din instante.json
    try:
        with open("instante.json", "r", encoding="utf-8") as f:
            courts = json.load(f)
        logger.info(f"Loaded {len(courts)} courts from instante.json")
    except Exception as e:
        logger.error(f"Failed to load instante.json: {e}")
        return

    # Creează sesiunea HTTP globală
    session = _make_session()

    # Instanțe de test (poți schimba / extinde)
    instante = [
        (81, "Curtea Militară de Apel BUCUREȘTI"),
        (57, "Curtea de Apel ALBA IULIA"),
        (281, "Judecătoria PLOIEȘTI"),
        (174, "Tribunalul PRAHOVA"),
    ]

    scraper = IntegratedScraper()

    for court_id, court_name in instante:
        try:
            logger.info(f"=== START {court_name} (ID={court_id}) === ")
            
            # AICI E MODIFICAREA: max_pages=None (ca pe Digital Ocean)
            stats = scraper.scrape_and_save_court_cases(
                court_id=court_id,
                court_name=court_name,
                max_pages=None,    # <--- Schimbă din 1 sau 10 în None
                save_details=True
            )

            logger.info(
                f"=== DONE {court_name}: {stats.get('cases_found', 0)} cases, "
                f"{stats.get('cases_new', 0)} new, {stats.get('cases_updated', 0)} updated === "
            )

        except Exception as e:
            logger.error(f"Fatal error at court {court_name}: {e}")
            continue
            
        # Pauză între instanțe să nu blocăm serverul
        time.sleep(2)

    scraper.close()
    logger.info("=== ALL COURTS PROCESSED ===")


# -----------------------------------------------------------------------------
# ENTRY POINT
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    main()
