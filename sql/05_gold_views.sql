-- 05_gold_views.sql
-- Gold: só agregados, com supressão de células pequenas (menos de 5 beneficiários distintos).
-- Supressão de células não é k-anonimato, e supressão simples não impede ataque por
-- diferença entre views; limite documentado no ADR-001 e no texto de estudo 03.
--
-- As views rodam com os privilégios do dono (o administrador). É isso que deixa a IA ler
-- o agregado sem ter acesso à Silver. O SELECT é concedido view a view, nunca no schema.

CREATE OR REPLACE VIEW gold_analytics.vw_atendimentos_especialidade_uf_mes AS
SELECT
    a.especialidade,
    b.uf,
    date_trunc('month', a.data_atendimento)::date AS mes,
    count(DISTINCT a.beneficiario_token)          AS beneficiarios_distintos,
    count(*)                                      AS atendimentos,
    sum(a.valor_cobrado)                          AS valor_total
FROM silver_masked.atendimentos a
JOIN silver_masked.beneficiarios b USING (beneficiario_token)
GROUP BY a.especialidade, b.uf, date_trunc('month', a.data_atendimento)
HAVING count(DISTINCT a.beneficiario_token) >= 5;

CREATE OR REPLACE VIEW gold_analytics.vw_atendimentos_grupo_cid_mes AS
SELECT
    a.grupo_cid,
    date_trunc('month', a.data_atendimento)::date AS mes,
    count(DISTINCT a.beneficiario_token)          AS beneficiarios_distintos,
    count(*)                                      AS atendimentos
FROM silver_masked.atendimentos a
GROUP BY a.grupo_cid, date_trunc('month', a.data_atendimento)
HAVING count(DISTINCT a.beneficiario_token) >= 5;

CREATE OR REPLACE VIEW gold_analytics.vw_beneficiarios_faixa_plano AS
SELECT
    b.faixa_etaria,
    b.plano,
    count(DISTINCT b.beneficiario_token) AS beneficiarios_distintos
FROM silver_masked.beneficiarios b
GROUP BY b.faixa_etaria, b.plano
HAVING count(DISTINCT b.beneficiario_token) >= 5;

GRANT SELECT ON gold_analytics.vw_atendimentos_especialidade_uf_mes TO role_ai_readonly;
GRANT SELECT ON gold_analytics.vw_atendimentos_grupo_cid_mes        TO role_ai_readonly;
GRANT SELECT ON gold_analytics.vw_beneficiarios_faixa_plano         TO role_ai_readonly;
