import requests
from bs4 import BeautifulSoup
import logging
import urllib3
import re

# Dezactivăm warning-urile SSL
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
requests.packages.urllib3.disable_warnings()

logger = logging.getLogger(__name__)

def scrape_case_list(id_inst, search_term=None, page=1):
    """
    Extrage lista dosarelor (funcționalitate de bază + fallback pe cellpadding).
    """
    session = requests.Session()
    session.verify = False
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    })
    
    url = f"https://portal.just.ro/{id_inst}/SitePages/dosare.aspx"
    params = {"id_inst": id_inst}
    if search_term:
        params["InputKeywords"] = search_term
    
    logger.info(f"Getting page {page} for court {id_inst}")
    
    try:
        response = session.get(url, params=params, timeout=30)
        if response.status_code != 200: return [], 1
    except:
        return [], 1
    
    soup = BeautifulSoup(response.text, "html.parser")
    total_pages = calculate_total_pages(soup, 1)
    
    # Navigare secvențială pentru pagini > 1
    if page > 1:
        current_page = 1
        current_soup = soup
        while current_page < page:
            next_page = current_page + 1
            viewstate = current_soup.find("input", {"name": "__VIEWSTATE"})
            eventvalidation = current_soup.find("input", {"name": "__EVENTVALIDATION"})
            
            if not viewstate or not eventvalidation: break
            
            payload = {
                "__EVENTTARGET": "ctl00$PlaceHolderMain$g_626be793_2d96_4678_b010_57053b52be9c$ctl01",
                "__EVENTARGUMENT": f"dvt_firstrow={{ {(next_page-1)*10+1} }}",
                "__VIEWSTATE": viewstate["value"],
                "__EVENTVALIDATION": eventvalidation["value"],
            }
            if search_term: payload["InputKeywords"] = search_term
            
            try:
                resp = session.post(url, data=payload, timeout=30)
                current_soup = BeautifulSoup(resp.text, "html.parser")
                current_page = next_page
            except: break
        soup = current_soup

    # Extragere tabel (Logica Fallback)
    results = []
    table = soup.find("table", {"cellpadding": "2"})
    if not table:
        for tid in ["ctl00_PlaceHolderMain_g_626be793_2d96_4678_b010_57053b52be9c", "ctl00_PlaceHolderMain_gvDosare", "gvDosare"]:
            table = soup.find("table", {"id": tid})
            if table: break
            
    if table:
        rows = table.find_all("tr")[1:]
        for row in rows:
            cols = row.find_all("td")
            if len(cols) < 5: continue
            link = cols[0].find("a")
            if not link: continue
            
            href = link.get("href", "")
            id_dosar = None
            if "id_dosar=" in href:
                try: id_dosar = href.split("id_dosar=")[1].split("&")[0]
                except: pass
            
            results.append({
                "id_dosar": id_dosar,
                "numar": link.get_text(strip=True),
                "data": cols[1].get_text(strip=True),
                "materie": cols[2].get_text(strip=True),
                "obiect": cols[3].get_text(strip=True),
                "stadiu": cols[4].get_text(strip=True)
            })
            
    return results, total_pages

def calculate_total_pages(soup, current_page):
    try:
        pager = soup.find("td", {"class": "ms-paging"})
        if pager:
            txt = pager.get_text()
            match = re.search(r'din\s+(\d+)', txt) or re.search(r'total:\s*(\d+)', txt)
            if match: return (int(match.group(1)) + 9) // 10
        
        links = soup.find_all("a", href=re.compile(r'page=\d+'))
        mx = current_page
        for l in links:
            m = re.search(r'page=(\d+)', l.get("href", ""))
            if m: mx = max(mx, int(m.group(1)))
        return mx
    except: return 1

def scrape_case_details(id_inst, id_dosar):
    """
    LOGICA REPARATĂ PENTRU DETALII ȘI DUPLICATE
    """
    if not id_dosar: return {}
    
    url = f"https://portal.just.ro/{id_inst}/SitePages/Dosar.aspx"
    params = {"id_dosar": id_dosar, "id_inst": id_inst}
    
    try:
        response = requests.get(url, params=params, verify=False, timeout=30)
        soup = BeautifulSoup(response.text, "html.parser")
    except:
        return {}
        
    details = {"general": {}, "parti": [], "sedinte": []}
    
    # Găsim toate tabelele principale
    tables = soup.find_all("table", {"width": "100%"})
    
    for t in tables:
        # Luăm textul brut al tabelului pentru a identifica ce conține
        txt_sample = t.get_text()[:500] 
        
        # 1. Informații Generale
        if "Data inregistrarii" in txt_sample and not details["general"]:
            for row in t.find_all("tr"):
                cols = row.find_all("td")
                if len(cols) == 2:
                    k = cols[0].get_text(strip=True).replace(":", "")
                    v = cols[1].get_text(strip=True)
                    details["general"][k] = v
                    
        # 2. Părți (Fix Duplicate: Adăugat BREAK)
        elif "Calitate parte" in txt_sample and not details["parti"]:
            # Folosim recursive=False pentru a nu lua rânduri din tabele imbricate
            rows = t.find_all("tr", recursive=False)
            # Dacă nu găsește așa (structură ciudată), încercăm find_all normal dar sărim headerul
            if len(rows) < 2: 
                rows = t.find_all("tr")
            
            for row in rows[1:]:
                cols = row.find_all("td")
                if len(cols) >= 2:
                    nume = cols[0].get_text(strip=True)
                    calitate = cols[1].get_text(strip=True)
                    if nume and calitate:
                        details["parti"].append({"nume": nume, "calitate": calitate})
            
            # CRITIC: Break pentru a nu procesa tabelul de două ori dacă e imbricat
            # Asta rezolvă problema din imaginea cu JSON-ul duplicat
            continue 

        # 3. Ședințe (Fix Lipsă Informații: Spargere după <br>)
        elif ("Solutia pe scurt" in txt_sample or "Dosare_Sedinta.aspx" in str(t)) and not details["sedinte"]:
            all_rows = t.find_all("tr", recursive=False)
            if len(all_rows) < 2: all_rows = t.find_all("tr") # Fallback
            
            seen_dates = set()
            i = 0
            while i < len(all_rows):
                row = all_rows[i]
                date_link = row.find("a", href=re.compile(r"Dosare_Sedinta\.aspx"))
                
                if date_link:
                    hearing_date = date_link.get_text(strip=True)
                    # Evităm duplicatele de dată vizuală
                    if hearing_date in seen_dates: 
                        i += 1; continue
                    seen_dates.add(hearing_date)
                    
                    hearing = {
                        "data": hearing_date,
                        "ora": "", "complet": "", "tip_solutie": "", "solutia_completa": "", "document": ""
                    }
                    
                    # Verificăm rândul IMEDIAT URMĂTOR pentru detalii (Ora, Complet etc.)
                    if i + 1 < len(all_rows):
                        details_row = all_rows[i + 1]
                        details_html = str(details_row)
                        
                        # Spargem HTML-ul după <br>
                        lines = re.split(r'<br\s*/?>', details_html, flags=re.IGNORECASE)
                        
                        for line in lines:
                            clean = BeautifulSoup(line, 'html.parser').get_text().strip()
                            if not clean: continue
                            
                            # Identificare câmpuri după prefix
                            if clean.startswith("Ora estimata:") or clean.startswith("Ora estimată:"):
                                hearing["ora"] = clean.split(":", 1)[1].strip()
                            elif clean.startswith("Complet:"):
                                hearing["complet"] = clean.split(":", 1)[1].strip()
                            elif clean.startswith("Tip solutie:") or clean.startswith("Tip soluție:"):
                                hearing["tip_solutie"] = clean.split(":", 1)[1].strip()
                            elif clean.startswith("Solutia pe scurt:") or clean.startswith("Soluția pe scurt:"):
                                hearing["solutia_completa"] = clean.split(":", 1)[1].strip()
                            elif clean.startswith("Document:"):
                                hearing["document"] = clean.split(":", 1)[1].strip()

                    details["sedinte"].append(hearing)
                    # Sărim peste rândul cu detalii, deci avansăm cu 2
                    i += 2
                else:
                    i += 1
            continue

    return details