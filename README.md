# Freight Audit

Sistema para comparar fretes entre plataformas de e-commerce via simulacao automatizada.

## O que este MVP faz
- Le planilha de entrada com credenciais e produtos.
- Executa simulacao por produto e plataforma via Playwright.
- Suporta testes por multiplos CEPs (na propria planilha ou em arquivo separado).
- Gera planilha de saida com:
  - valor do produto,
  - valor do frete,
  - frete gratis,
  - prazo e tipo de entrega (quando encontrado),
  - status e observacoes.
- Gera aba `comparativo` com tabela pivoteada e grafico de barras por produto/plataforma/CEP.
- Persiste historico em SQLite para analise temporal.
- Oferece interface web para preenchimento direto dos dados, execucao, visualizacao em tela, download, consulta de historico e acesso ao manual/templates.

## Estrutura esperada da planilha de entrada

### Aba `credenciais`
Colunas obrigatorias:
- `platform`
- `email`
- `password`

### Aba `produtos`
Colunas obrigatorias:
- `product_id`
- `title`
- `platform`
- `url`

Colunas opcionais:
- `destination_zip_code`
- `quantity`

### Aba `ceps` (opcional)
Colunas:
- `zip_code` (obrigatoria)
- `active` (opcional)
- `description` (opcional)

## Instalacao
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
playwright install chromium
```

## Gerar templates por etapa
```bash
python examples/create_step_templates.py
```

Arquivos gerados em `examples/templates`:
- `step_1_credenciais.xlsx`
- `step_2_produtos.xlsx`
- `step_3_ceps.xlsx`
- `step_4_entrada_completa.xlsx`
- `platform_rules_template.json`

## Execucao via CLI
```bash
python examples/create_input_template.py
python run.py run --input examples/input_template.xlsx --output output_frete.xlsx --db freight_history.db --platform-config examples/platform_rules.json --default-zip-code 01001000 --concurrency 0
```

## Consulta historica via CLI
```bash
python run.py timeline --db freight_history.db --product-id SKU-001
```

## Execucao via Web
```bash
python run.py serve --host 0.0.0.0 --port 8000
```

Depois abra `http://localhost:8000`.

Na interface voce encontra:
- formulario de execucao da simulacao com preenchimento direto na tela (sem upload da planilha de entrada),
- tabela com resultados da execucao exibida no proprio painel,
- botao para baixar a planilha de saida,
- campo de concorrencia para rodar mais de uma simulacao em paralelo (`0` = automatico por plataforma),
- consulta de historico por filtros,
- links para templates e arquivo de regras,
- acesso ao manual operacional.

## Manual operacional
- Arquivo: `docs/manual_operacao.md`
- Via web: `http://localhost:8000/manual`

## Configuracao por plataforma
Use `examples/platform_rules.json` para cadastrar seletores CSS especificos por plataforma.
Sem regra especifica, o sistema cai no scraper heuristico.

## Observacoes importantes
- Sites de e-commerce mudam DOM com frequencia; mantenha seletores por plataforma atualizados.
- CAPTCHA, 2FA e bloqueios sao registrados com status de falha.
- Para ambiente produtivo, recomenda-se:
  - rotacao de IP/proxy,
  - retries com backoff,
  - fila de execucao (ex: Celery/RQ),
  - observabilidade (logs estruturados + metricas).
