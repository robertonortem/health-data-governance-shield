-- 02_raw_tables.sql
-- Camada Raw: recebe a massa sintética como chegou, inclusive com anomalias.
-- Sem CHECKs de negócio de propósito: quem separa registros ruins é o Quality Gate (quarentena).

CREATE TABLE IF NOT EXISTS raw_restricted.raw_beneficiarios (
    beneficiario_id  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cpf              TEXT        NOT NULL,  -- PII_DIRETO
    nome             TEXT        NOT NULL,  -- PII_DIRETO
    data_nascimento  DATE        NOT NULL,  -- PII_DIRETO (vira faixa etária na Silver)
    email            TEXT,                  -- PII_DIRETO
    telefone         TEXT,                  -- PII_DIRETO
    plano            TEXT        NOT NULL,
    uf               CHAR(2)     NOT NULL,
    municipio        TEXT        NOT NULL,
    carregado_em     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw_restricted.raw_atendimentos (
    guia               TEXT PRIMARY KEY,
    beneficiario_id    BIGINT        NOT NULL REFERENCES raw_restricted.raw_beneficiarios,
    especialidade      TEXT          NOT NULL,
    grupo_cid          TEXT          NOT NULL,  -- SENSIVEL_SAUDE
    tipo_procedimento  TEXT          NOT NULL,  -- SENSIVEL_SAUDE
    valor_cobrado      NUMERIC(12,2) NOT NULL,
    data_atendimento   DATE          NOT NULL,
    prestador          TEXT          NOT NULL,
    carregado_em       TIMESTAMPTZ   NOT NULL DEFAULT now()
);
