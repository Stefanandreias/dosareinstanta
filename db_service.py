import os
import json
import logging
import psycopg2
from psycopg2.extras import Json
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

class DatabaseService:
    def __init__(self):
        self.connection = None
        self.connect()
        self.create_tables()

    def connect(self):
        try:
            self.connection = psycopg2.connect(
                host=os.getenv("POSTGRES_HOST"),
                port=os.getenv("POSTGRES_PORT", "5432"),
                database=os.getenv("POSTGRES_DB"),
                user=os.getenv("POSTGRES_USER"),
                password=os.getenv("POSTGRES_PASSWORD"),
            )
            self.connection.autocommit = True
            logger.info("Connected to PostgreSQL.")
        except Exception as e:
            logger.error(f"PostgreSQL connection failed: {e}")
            raise

    def create_tables(self):
        with self.connection.cursor() as cursor:
            # Tabel Instanțe
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS courts (
                    court_id INTEGER PRIMARY KEY,
                    court_name TEXT NOT NULL,
                    region TEXT,
                    scraping_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    last_scraped_at TIMESTAMPTZ
                );
            """)

            # Tabel Sesiuni de Scraping (lipsea inainte)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS scraping_sessions (
                    id BIGSERIAL PRIMARY KEY,
                    court_id INTEGER REFERENCES courts(court_id),
                    started_at TIMESTAMPTZ,
                    completed_at TIMESTAMPTZ,
                    duration_seconds FLOAT,
                    cases_found INTEGER,
                    cases_new INTEGER,
                    cases_updated INTEGER,
                    status TEXT,
                    errors JSONB
                );
            """)

            # Tabel Dosare
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS cases (
                    id BIGSERIAL PRIMARY KEY,
                    court_id INTEGER NOT NULL REFERENCES courts(court_id) ON DELETE CASCADE,
                    court_name TEXT,
                    portal_case_id TEXT,
                    case_number TEXT NOT NULL,
                    
                    registration_date TEXT,
                    last_modification_date TEXT,
                    section TEXT,
                    legal_matter TEXT,
                    object TEXT,
                    procedural_stage TEXT,

                    parties JSONB NOT NULL DEFAULT '[]'::jsonb,
                    hearings JSONB NOT NULL DEFAULT '[]'::jsonb,
                    raw_general JSONB NOT NULL DEFAULT '{}'::jsonb,

                    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
            """)

            # Indexuri unice
            cursor.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS uq_cases_court_portal
                ON cases(court_id, portal_case_id) WHERE portal_case_id IS NOT NULL;
            """)
            cursor.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS uq_cases_court_number
                ON cases(court_id, case_number) WHERE portal_case_id IS NULL;
            """)

    def save_or_update_court(self, court_data: dict):
        """Salvează sau actualizează informațiile despre instanță"""
        try:
            with self.connection.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO courts (court_id, court_name, region, scraping_enabled, updated_at)
                    VALUES (%s, %s, %s, %s, NOW())
                    ON CONFLICT (court_id) DO UPDATE SET
                        court_name = EXCLUDED.court_name,
                        region = EXCLUDED.region,
                        updated_at = NOW();
                """, (
                    court_data['court_id'],
                    court_data['name'],
                    court_data.get('region', ''),
                    court_data.get('scraping_enabled', True)
                ))
        except Exception as e:
            logger.error(f"Error saving court {court_data.get('court_id')}: {e}")

    def save_or_update_case(self, case: dict):
        """
        Salvează sau actualizează un dosar.
        Returnează: {'action': 'created' | 'updated' | 'error'}
        """
        court_id = case["court_id"]
        portal_case_id = case.get("portal_case_id")  # Poate fi None
        case_number = case["case_number"]
        
        # Extragem datele din structura imbricată 'general_info' dacă există
        gen = case.get("general_info", {})
        
        params = (
            court_id,
            case.get("court_name"),
            portal_case_id,
            case_number,
            gen.get("registration_date") or case.get("registration_date"),
            gen.get("last_modification_date") or case.get("last_modification_date"),
            gen.get("section") or case.get("section"),
            gen.get("legal_matter") or case.get("legal_matter"),
            gen.get("object") or case.get("object"),
            gen.get("procedural_stage") or case.get("procedural_stage"),
            json.dumps(case.get("parties", []), ensure_ascii=False),
            json.dumps(case.get("hearings", []), ensure_ascii=False),
            json.dumps(case.get("raw_general", {}), ensure_ascii=False),
        )

        try:
            with self.connection.cursor() as cursor:
                # Detectăm inserția vs update folosind xmax (Postgres specific trick)
                # Dacă xmax = 0, a fost insert.
                
                query_base = """
                    INSERT INTO cases (
                        court_id, court_name, portal_case_id, case_number,
                        registration_date, last_modification_date, section, legal_matter, object, procedural_stage,
                        parties, hearings, raw_general,
                        first_seen_at, last_seen_at, updated_at
                    )
                    VALUES (
                        %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s::jsonb, %s::jsonb, %s::jsonb,
                        NOW(), NOW(), NOW()
                    )
                """
                
                conflict_clause = """
                    DO UPDATE SET
                        court_name = EXCLUDED.court_name,
                        registration_date = EXCLUDED.registration_date,
                        last_modification_date = EXCLUDED.last_modification_date,
                        section = EXCLUDED.section,
                        legal_matter = EXCLUDED.legal_matter,
                        object = EXCLUDED.object,
                        procedural_stage = EXCLUDED.procedural_stage,
                        parties = EXCLUDED.parties,
                        hearings = EXCLUDED.hearings,
                        raw_general = EXCLUDED.raw_general,
                        last_seen_at = NOW(),
                        updated_at = NOW()
                    RETURNING (xmax = 0) AS is_insert;
                """

                # Logică duală pentru conflict: preferăm id_dosar, fallback pe numar_dosar
                if portal_case_id:
                    full_query = query_base + " ON CONFLICT (court_id, portal_case_id) " + conflict_clause
                else:
                    # Fallback pe unique index (court_id, case_number)
                    # NOTA: Trebuie să existe indexul condițional creat mai sus
                    full_query = query_base + " ON CONFLICT (court_id, case_number) " + conflict_clause

                cursor.execute(full_query, params)
                row = cursor.fetchone()
                
                if row and row[0]:
                    return {'action': 'created'}
                else:
                    return {'action': 'updated'}

        except Exception as e:
            logger.error(f"Error saving case {case_number}: {e}")
            return {'action': 'error', 'message': str(e)}

    def log_scraping_session(self, stats: dict):
        """Loghează rezultatele sesiunii în DB"""
        try:
            with self.connection.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO scraping_sessions 
                    (court_id, started_at, completed_at, duration_seconds, cases_found, cases_new, cases_updated, status, errors)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                """, (
                    stats.get('court_id'),
                    stats.get('started_at'),
                    stats.get('completed_at'),
                    stats.get('duration_seconds'),
                    stats.get('cases_found', 0),
                    stats.get('cases_new', 0),
                    stats.get('cases_updated', 0),
                    stats.get('status', 'unknown'),
                    json.dumps(stats.get('errors', []), ensure_ascii=False)
                ))
                
                # Update last scraped on court
                if stats.get('status') in ['success', 'partial_success']:
                    cursor.execute("UPDATE courts SET last_scraped_at = NOW() WHERE court_id = %s", (stats.get('court_id'),))
                    
        except Exception as e:
            logger.error(f"Failed to log session: {e}")

    def close(self):
        if self.connection:
            self.connection.close()
            logger.info("PostgreSQL connection closed.")