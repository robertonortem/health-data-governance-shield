# Mascaramento, camada Silver e views Gold, explicados pelo autor

Como usar este arquivo: em cada pergunta há um **Entendendo** (orientação curta), um **Onde ver** e um espaço **Minha explicação**. Leia a orientação, confira nos arquivos indicados e escreva a resposta com as suas palavras, como se explicasse para um colega numa entrevista. Quando conseguir explicar sem olhar a orientação, apague os blocos "Entendendo".

---

## 1. Por que HMAC com chave e não SHA-256 puro do CPF?

> **Entendendo:** um CPF tem apenas 11 dígitos, o que representa cerca de 1 bilhão de combinações válidas. Se o projeto usasse `SHA-256` puro, sem chave secreta, qualquer pessoa com acesso ao banco poderia calcular o hash de todos os CPFs possíveis num computador comum, montar uma tabela de consulta e descobrir o CPF original de cada linha. Com `HMAC-SHA256`, o cálculo do `beneficiario_token` combina o CPF com um segredo (`SHIELD_HMAC_KEY`, com no mínimo 32 bytes ou 64 caracteres hexadecimais): o token continua determinístico para permitir o vínculo entre beneficiários e atendimentos, mas não pode ser recalculado por tentativa e erro sem a chave.
>
> **Onde ver:** `src/shield/privacy.py` e `governance/data_catalog.yaml`.

**Minha explicação:**

_(escreva aqui)_

---

## 2. Por que a Silver continua sendo dado pessoal, se não tem nome nem CPF?

> **Entendendo:** ao montar `silver_masked.beneficiarios` e `silver_masked.atendimentos` a partir dos registros da Raw fora da quarentena, o comando `shield data transform` aplica redação por projeção (a consulta à Raw nem seleciona `nome`, `email` e `telefone`, pois o que não é lido não tem como vazar), converte `data_nascimento` na data de corte do lote para as 10 faixas etárias da ANS (`0-18`, `19-23`, `24-28`, `29-33`, `34-38`, `39-43`, `44-48`, `49-53`, `54-58` e `59 ou mais`) e substitui o CPF por `beneficiario_token`. Ainda assim, trata-se de pseudonimização (LGPD, art. 12 e art. 13, §4º): quem possuir a chave HMAC e uma lista de CPFs consegue recalcular os tokens e reidentificar pessoas, além de cada linha ainda reunir quase-identificadores como UF, município, plano e faixa etária ligados ao histórico assistencial. Por isso a Silver continua classificada como dado pessoal restrito, sem acesso para `app_ai`.
>
> **Onde ver:** `src/shield/silver.py`, `sql/04_silver.sql` e `governance/data_catalog.yaml`.

**Minha explicação:**

_(escreva aqui)_

---

## 3. Por que a chave fica no Python e não numa função SQL, e o que fazer se ela vazar?

> **Entendendo:** se o `HMAC-SHA256` fosse calculado dentro do PostgreSQL, a chave secreta precisaria ser enviada em instruções SQL ou variáveis de sessão do banco, correndo o risco de ficar gravada em logs de consultas, auditorias ou visões de diagnóstico. Mantendo `SHIELD_HMAC_KEY` apenas na memória do processo Python, o banco recebe somente o `beneficiario_token` já calculado e a coluna `token_key_version`, que registra qual versão da chave gerou aquela linha. Se a chave vazar, quem tiver o segredo e uma base de CPFs poderá reidentificar os registros; o procedimento de resposta é gerar uma chave nova, avançar `token_key_version`, reprocessar a camada Silver e invalidar extrações geradas com a versão anterior.
>
> **Onde ver:** `src/shield/privacy.py`, `src/shield/silver.py` e `sql/04_silver.sql`.

**Minha explicação:**

_(escreva aqui)_

---

## 4. Por que suprimir grupos com menos de 5 beneficiários, e por que isso não é k-anonimato (e qual o limite do ataque por diferença)?

> **Entendendo:** na camada `gold_analytics`, as três views (`vw_atendimentos_especialidade_uf_mes`, `vw_atendimentos_grupo_cid_mes` e `vw_beneficiarios_faixa_plano`) aplicam `HAVING COUNT(DISTINCT beneficiario_token) >= 5`. O usuário `app_ai` recebe `SELECT` apenas nessas views, view a view (como pode ser conferido com `shield gold show <view>`): no PostgreSQL a view executa a leitura das tabelas-base com os privilégios do seu dono, permitindo que `app_ai` leia o agregado sem ter acesso à Silver. Esse corte omite células pequenas em que 1 ou 2 beneficiários poderiam ser deduzidos pelo contexto, mas não é k-anonimato: k-anonimato é uma propriedade de microdados linha a linha que exige que cada registro individual seja indistinguível de pelo menos `k - 1` outros nos quase-identificadores. Além disso, a supressão simples tem um limite documentado: ela não impede o ataque por diferença, em que alguém subtrai totais de views ou recortes distintos para estimar uma célula omitida, o que exigiria supressão complementar ou privacidade diferencial como evolução. Há também um custo de utilidade, medido no próprio projeto: com 500 beneficiários, a view por especialidade, UF e mês esconde 491 de 568 células (cerca de 86%) e 1.011 de 1.479 atendimentos. Quanto mais fino o recorte, mais a supressão apaga; o equilíbrio entre privacidade e utilidade é uma decisão de governança, não só técnica.
>
> **Onde ver:** `sql/05_gold_views.sql` e `tests/integration/test_silver_gold.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 5. O que um teste de propriedade prova que um teste com exemplo fixo não prova?

> **Entendendo:** um teste com exemplo fixo valida apenas os poucos registros pensados por quem o escreveu, podendo deixar passar casos de borda em tamanhos de lote, nomes compostos, formatos de contato ou combinações inesperadas. Com Hypothesis, o teste de propriedade gera diversas massas sintéticas com sementes e quantidades aleatórias e verifica a invariante de que nenhum CPF, nome, e-mail ou telefone da entrada aparece em nenhum campo da Silver; já o teste de integração faz essa mesma varredura diretamente no banco sobre a Silver e a Gold. Para garantir que a suíte realmente detecta falhas (o "teste do teste"), foi verificado uma vez que remover a redação do código faz esses testes reprovarem na hora.
>
> **Onde ver:** `tests/property/test_sem_vazamento.py` e `tests/integration/test_silver_gold.py`.

**Minha explicação:**

_(escreva aqui)_

---

## Frases que não usar

- "Os dados da Silver são anônimos": os dados deste projeto são sintéticos desde a geração e, na camada Silver, são pseudonimizados com `HMAC-SHA256`, o que continua sendo dado pessoal perante a LGPD (art. 12 e art. 13, §4º).
- "O token é criptografado, dá para descriptografar": `HMAC-SHA256` não se decifra; é um código de autenticação baseado em hash com chave, que só pode ser recalculado a partir do CPF original por quem possuir a chave secreta.
- "Com 5 pessoas ninguém é identificado": exigir ao menos 5 beneficiários distintos por grupo é um limiar de mitigação para células pequenas, não uma garantia absoluta contra reidentificação ou contra ataques por diferença.
- "A IA não acessa a Silver porque o prompt proíbe": o bloqueio real está nos privilégios do PostgreSQL, onde `app_ai` não tem permissão na Raw nem na Silver e só possui `SELECT` nas views de `gold_analytics`.
