-- Development only: creates the local role/database used by .env.example defaults.
-- Never use these credentials in production.
DO $do$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'gst_user') THEN
    CREATE USER gst_user WITH PASSWORD 'gst_pass';
  ELSE
    ALTER USER gst_user WITH PASSWORD 'gst_pass';
  END IF;
END
$do$;

SELECT 'CREATE DATABASE gst_reconciliation OWNER gst_user'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'gst_reconciliation')\gexec

GRANT ALL PRIVILEGES ON DATABASE gst_reconciliation TO gst_user;
ALTER DATABASE gst_reconciliation OWNER TO gst_user;

