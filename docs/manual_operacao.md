FREIGHT AUDIT - MANUAL DE OPERACAO

1. OBJETIVO
Este sistema compara valor de frete entre plataformas de e-commerce para o mesmo produto e CEP.

2. VISAO GERAL DO FLUXO
1) Preencher planilhas de entrada.
2) (Opcional) Ajustar regras por plataforma no JSON.
3) Rodar simulacao via Web ou CLI.
4) Analisar planilha de saida (abas resultados e comparativo).
5) Consultar historico no SQLite.

3. ETAPA 1 - PLANILHA DE CREDENCIAIS
Arquivo modelo: examples/templates/step_1_credenciais.xlsx
Aba: credenciais
Colunas obrigatorias:
- platform
- email
- password

Exemplo:
platform=mercado_livre | email=conta@empresa.com | password=senha
platform=amazon         | email=conta@empresa.com | password=senha

4. ETAPA 2 - PLANILHA DE PRODUTOS
Arquivo modelo: examples/templates/step_2_produtos.xlsx
Aba: produtos
Colunas obrigatorias:
- product_id
- title
- platform
- url

Colunas opcionais:
- destination_zip_code
- quantity

Regras:
- product_id pode se repetir em plataformas diferentes para comparar o mesmo item.
- platform deve bater com a plataforma das credenciais/regras.
- url deve ser pagina do produto.

5. ETAPA 3 - PLANILHA DE CEPS (OPCIONAL)
Arquivo modelo: examples/templates/step_3_ceps.xlsx
Aba: ceps
Colunas:
- zip_code (obrigatoria)
- active (opcional, True/False)
- description (opcional)

Uso:
- Se o produto nao tiver destination_zip_code, o sistema testa os CEPs ativos desta aba.
- Se nao houver CEP no produto e nem na aba ceps, use --default-zip-code.

6. ETAPA 4 - PLANILHA COMPLETA
Arquivo modelo: examples/templates/step_4_entrada_completa.xlsx
Abas:
- credenciais
- produtos
- ceps

Esta planilha unica ja esta pronta para rodar o sistema de ponta a ponta.

7. REGRAS POR PLATAFORMA (OPCIONAL)
Arquivo exemplo: examples/platform_rules.json
Use para definir seletores especificos de login, preco e frete por plataforma.
Sem regra, o sistema usa modo heuristico.

8. EXECUCAO VIA INTERFACE WEB
1) Inicie o servidor:
   python run.py serve --host 0.0.0.0 --port 8000
2) Abra no navegador:
   http://localhost:8000
3) Envie os arquivos da simulacao.
   - Opcional: ajuste o campo "Concorrencia" para rodar varias simulacoes em paralelo (0 a 10).
   - Com valor 0, o sistema define automaticamente a concorrencia por plataforma.
4) Baixe o resultado apos o processamento.

9. EXECUCAO VIA CLI
Comando base:
python run.py run --input <entrada.xlsx> --output <saida.xlsx> --db <historico.db> --platform-config <regras.json> --zip-codes-file <ceps.xlsx> --default-zip-code 01001000 --concurrency 0

Exemplo:
python run.py run --input examples/templates/step_4_entrada_completa.xlsx --output output_frete.xlsx --db freight_history.db --platform-config examples/platform_rules.json --default-zip-code 01001000 --concurrency 0

10. CONSULTA DE HISTORICO VIA CLI
python run.py timeline --db freight_history.db --product-id SKU-001 --platform amazon --zip-code 01001000 --limit 100

11. INTERPRETACAO DA SAIDA
Aba resultados:
- Uma linha por produto/plataforma/CEP testado.
- Campos principais: product_price, freight_value, free_shipping, delivery_time, status, notes.

Aba comparativo:
- Matriz com frete por plataforma para cada produto+CEP.
- Colunas menor_frete e plataforma_menor_frete para decisao rapida.

12. ERROS COMUNS
- "Credencial ausente": faltou linha da plataforma na aba credenciais.
- "Captcha detectado": o site bloqueou automacao temporariamente.
- "Arquivo de regras nao encontrado": caminho JSON incorreto.
- Sem resultado de frete: ajuste seletores no platform_rules.json.

13. BOAS PRATICAS
- Validar periodicamente os seletores das plataformas.
- Usar banco historico por ambiente (ex: homologacao/producao).
- Rodar em horario de menor bloqueio para reduzir CAPTCHA.
