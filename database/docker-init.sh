#!/bin/sh
# Run by the PostgreSQL image on the first start of an empty data volume (compose.yaml mounts
# database/bootstrap at /bootstrap). The bootstrap reads the role passwords from the
# ELUCIS_*_PASSWORD variables and includes 02_database_setup.sql from its own folder.
psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname postgres \
  -f /bootstrap/01_roles_and_databases.sql
