import logging
import time
from datetime import datetime, timezone
from typing import Dict
from db_service import DatabaseService
from scraper import scrape_case_list, scrape_case_details 

logger = logging.getLogger(__name__)

class IntegratedScraper:
    def __init__(self):
        self.db_service = DatabaseService()

    def normalize_case_data(self, raw_data: Dict, court_id: int, court_name: str) -> Dict:
        return {
            "case_number": raw_data.get('numar', ''),
            "portal_case_id": raw_data.get('id_dosar'),
            "court_id": court_id,
            "court_name": court_name,
            "general_info": {
                "registration_date": raw_data.get('data', ''),
                "legal_matter": raw_data.get('materie', ''),
                "object": raw_data.get('obiect', ''),
                "procedural_stage": raw_data.get('stadiu', '')
            },
            "parties": [], "hearings": [], "raw_general": {}
        }

    def scrape_and_save_court_cases(self, court_id: int, court_name: str, max_pages=10, save_details=True):
        start_time = datetime.now(timezone.utc)
        stats = {
            'court_id': court_id,
            'started_at': start_time,
            'cases_found': 0,
            'cases_new': 0, 
            'cases_updated': 0, 
            'errors': []
        }
        
        try:
            self.db_service.save_or_update_court({'court_id': court_id, 'name': court_name})
            
            # --- FORTARE PAGINARE ---
            page = 1
            # Dacă max_pages e None (cum e pe DigitalOcean), punem o limită mare (ex: 50)
            # Dacă e setat (ex: 10), folosim 10.
            limit = max_pages if max_pages else 50
            
            while page <= limit:
                logger.info(f"--- Procesez Pagina {page} (Limita: {limit}) pentru {court_name} ---")
                
                try:
                    # Cerem pagina curentă
                    cases_list, _ = scrape_case_list(court_id, search_term=None, page=page)
                    
                    # 1. VERIFICARE: Dacă lista e goală, ne oprim.
                    if not cases_list:
                        logger.warning(f"Pagina {page} nu conține dosare. Oprire.")
                        break
                    
                    stats['cases_found'] += len(cases_list)
                    logger.info(f"   -> Găsit {len(cases_list)} dosare.")
                    
                    for case_raw in cases_list:
                        try:
                            normalized = self.normalize_case_data(case_raw, court_id, court_name)
                            
                            if save_details and case_raw.get('id_dosar'):
                                time.sleep(0.1) 
                                details = scrape_case_details(court_id, case_raw['id_dosar'])
                                if details:
                                    if 'parti' in details: normalized['parties'] = details['parti']
                                    if 'sedinte' in details: normalized['hearings'] = details['sedinte']
                                    if 'general' in details: normalized['raw_general'] = details['general']
                            
                            res = self.db_service.save_or_update_case(normalized)
                            if res['action'] == 'created': stats['cases_new'] += 1
                            elif res['action'] == 'updated': stats['cases_updated'] += 1
                            
                        except Exception as e:
                            stats['errors'].append(str(e))
                    
                    # --- SCHIMBARE MAJORĂ ---
                    # Am scos verificarea 'if page >= total_pages_detected: break'
                    # Acum bucla continuă forțat până la 'limit', atâta timp cât găsim dosare.
                    
                    page += 1
                    time.sleep(0.5) 
                    
                except Exception as e:
                    logger.error(f"Eroare la pagina {page}: {e}")
                    stats['errors'].append(str(e))
                    break

            stats['completed_at'] = datetime.now(timezone.utc)
            self.db_service.log_scraping_session(stats)
            return stats

        except Exception as e:
            stats['errors'].append(str(e))
            self.db_service.log_scraping_session(stats)
            return stats

    def close(self):
        self.db_service.close()