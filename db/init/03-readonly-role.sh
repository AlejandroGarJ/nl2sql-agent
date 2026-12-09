#!/usr/bin/env bash
# Creates the role the agent connects with. This is the last line of defence:
# even if every check in the application failed, this role can only read.
set -euo pipefail

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v ro_user="${AGENT_DB_USER:-nl2sql_reader}" \
     -v ro_password="${AGENT_DB_PASSWORD:-nl2sql_reader}" \
     -v db_name="$POSTGRES_DB" <<'SQL'
CREATE ROLE :"ro_user" LOGIN PASSWORD :'ro_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db_name" TO :"ro_user";
GRANT USAGE ON SCHEMA public TO :"ro_user";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"ro_user";

-- Column-level privileges: staff passwords and photos are never readable,
-- not even with SELECT *. The agent's queries fail instead of leaking them.
REVOKE SELECT ON public.staff FROM :"ro_user";
GRANT SELECT (staff_id, first_name, last_name, address_id, email, store_id,
              active, username, last_update) ON public.staff TO :"ro_user";

-- Defaults applied to every session of this role.
ALTER ROLE :"ro_user" SET default_transaction_read_only = on;
ALTER ROLE :"ro_user" SET statement_timeout = '5s';
ALTER ROLE :"ro_user" SET idle_in_transaction_session_timeout = '10s';
SQL
