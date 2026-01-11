import os
import psycopg2
from dotenv import load_dotenv

# Încarcă variabilele de mediu
load_dotenv()

def fix_database_schema():
    print("🔌 Conectare la PostgreSQL...")
    try:
        conn = psycopg2.connect(
            host=os.getenv("POSTGRES_HOST"),
            port=os.getenv("POSTGRES_PORT", "5432"),
            database=os.getenv("POSTGRES_DB"),
            user=os.getenv("POSTGRES_USER"),
            password=os.getenv("POSTGRES_PASSWORD"),
        )
        conn.autocommit = True
        cursor = conn.cursor()

        print("⚠️  Șterg tabelul 'cases' vechi pentru a curăța erorile...")
        cursor.execute("DROP TABLE IF EXISTS cases CASCADE;")

        print("🛠️  Recreez tabelul 'cases' cu structura CORECTĂ...")
        
        # Creăm tabelul cu constrângerea explicită UNIQUE
        # Aceasta este cheia pentru ca "ON CONFLICT" să funcționeze
        cursor.execute("""
            CREATE TABLE cases (
                id BIGSERIAL PRIMARY KEY,
                court_id INTEGER NOT NULL REFERENCES courts(court_id) ON DELETE CASCADE,
                court_name TEXT,
                portal_case_id TEXT,  -- ID-ul de pe portal (ex: 57/2024)
                case_number TEXT NOT NULL, -- Numărul dosarului
                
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
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

                -- CONSTRÂNGEREA DE UNICITATE CRITICĂ
                -- Fără asta, 'ON CONFLICT (court_id, portal_case_id)' dă eroare
                CONSTRAINT uq_cases_portal UNIQUE (court_id, portal_case_id)
            );
        """)
        
        # Opțional: Index secundar pentru căutări rapide după număr
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_cases_number ON cases(court_id, case_number);")

        print("✅ Schema a fost reparată cu succes!")
        print("   Acum tabelul 'cases' are constrângerea 'uq_cases_portal'.")
        
        cursor.close()
        conn.close()

    except Exception as e:
        print(f"❌ Eroare la repararea bazei de date: {e}")

if __name__ == "__main__":
    fix_database_schema()