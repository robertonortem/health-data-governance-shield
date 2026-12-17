-- 01_schemas_and_roles.sql
-- Camadas de dados e roles de grupo (sem login). Executado pelo administrador; idempotente.
-- Usuários de login, senhas e privilégios no banco ficam em src/shield/db.py (dependem de variáveis de ambiente).

-- Fecha o schema public: ninguém cria nem lê objetos ali por padrão.
REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA IF NOT EXISTS raw_restricted;  -- dados sintéticos com PII (restrito)
CREATE SCHEMA IF NOT EXISTS silver_masked;   -- pseudonimizado (continua sendo dado pessoal)
CREATE SCHEMA IF NOT EXISTS gold_analytics;  -- views agregadas com supressão de células pequenas
CREATE SCHEMA IF NOT EXISTS gov_audit;       -- trilha de auditoria do gateway de IA

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'role_etl_writer') THEN
        CREATE ROLE role_etl_writer NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'role_ai_readonly') THEN
        CREATE ROLE role_ai_readonly NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'role_audit_writer') THEN
        CREATE ROLE role_audit_writer NOLOGIN;
    END IF;
END
$$;

-- ETL: lê e escreve nas três camadas de dados; não cria objetos (DDL é do administrador).
GRANT USAGE ON SCHEMA raw_restricted, silver_masked, gold_analytics TO role_etl_writer;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON ALL TABLES IN SCHEMA raw_restricted, silver_masked, gold_analytics TO role_etl_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA raw_restricted, silver_masked, gold_analytics
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO role_etl_writer;

-- IA: só enxerga o schema Gold. O SELECT é concedido view a view (lista explícita) em 03_gold_views.sql.
GRANT USAGE ON SCHEMA gold_analytics TO role_ai_readonly;

-- Auditoria: só o schema de auditoria. O INSERT (sem SELECT, UPDATE ou DELETE) é concedido
-- quando a tabela ai_audit_log for criada.
GRANT USAGE ON SCHEMA gov_audit TO role_audit_writer;
