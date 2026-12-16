#!/usr/bin/env bash
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username postgres --dbname capstone \
  -v cdc="$CDC_PASSWORD" -v ingest="$INGEST_DB_PASSWORD" \
  -v app="$APP_DB_PASSWORD" -v airflow="$AIRFLOW_DB_PASSWORD" \
  -v litellm="$LITELLM_DB_PASSWORD" -v langfuse="$LANGFUSE_DB_PASSWORD" \
  -v agent="$AGENT_DB_PASSWORD" <<'SQL'
CREATE ROLE cdc LOGIN REPLICATION PASSWORD :'cdc';
CREATE ROLE ingest LOGIN PASSWORD :'ingest';
CREATE ROLE agent_app LOGIN PASSWORD :'app';
CREATE ROLE airflow LOGIN PASSWORD :'airflow';
CREATE ROLE litellm LOGIN PASSWORD :'litellm';
CREATE ROLE langfuse LOGIN PASSWORD :'langfuse';
CREATE ROLE agent_state LOGIN PASSWORD :'agent';
CREATE DATABASE airflow OWNER airflow;
CREATE DATABASE litellm OWNER litellm;
CREATE DATABASE langfuse OWNER langfuse;
CREATE DATABASE agent OWNER agent_state;
REVOKE ALL ON DATABASE capstone FROM PUBLIC;
GRANT CONNECT ON DATABASE capstone TO cdc, ingest, agent_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
for pair in 'airflow airflow' 'litellm litellm' 'langfuse langfuse' 'agent agent_state'; do
  read -r db role <<< "$pair"
  psql -v ON_ERROR_STOP=1 -U postgres -d "$db" -v db="$db" -v role="$role" <<'SQL'
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT ALL ON DATABASE :"db" TO :"role";
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
done
