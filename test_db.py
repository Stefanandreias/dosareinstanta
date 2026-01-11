import os
import psycopg2
from dotenv import load_dotenv

load_dotenv()

conn_params = {
    "host": os.getenv("POSTGRES_HOST"),
    "port": os.getenv("POSTGRES_PORT"),
    "dbname": os.getenv("POSTGRES_DB"),
    "user": os.getenv("POSTGRES_USER"),
    "password": os.getenv("POSTGRES_PASSWORD"),
}

print(f"🔗 Connecting to {conn_params['host']}:{conn_params['port']} "
      f"DB={conn_params['dbname']} USER={conn_params['user']}")

try:
    conn = psycopg2.connect(**conn_params)
    with conn.cursor() as cur:
        cur.execute("SELECT current_database(), current_user, inet_server_addr(), inet_server_port(), version();")
        row = cur.fetchone()
        print("\n✅ Connection successful!")
        print(f"Database: {row[0]}")
        print(f"User: {row[1]}")
        print(f"Server IP: {row[2]}:{row[3]}")
        print(f"PostgreSQL version: {row[4].split()[1]}")
except Exception as e:
    print("\n❌ Connection failed:", e)
finally:
    if 'conn' in locals():
        conn.close()
