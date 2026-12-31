\set ON_ERROR_STOP on
CREATE ROLE ship_prod LOGIN;
\password ship_prod
CREATE DATABASE ship_prod OWNER ship_prod;
REVOKE ALL ON DATABASE ship_prod FROM PUBLIC;
CREATE ROLE ship_preview LOGIN CONNECTION LIMIT 8;
\password ship_preview
CREATE DATABASE ship_preview OWNER ship_preview;
REVOKE ALL ON DATABASE ship_preview FROM PUBLIC;
