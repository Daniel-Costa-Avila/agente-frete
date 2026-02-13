from __future__ import annotations

import asyncio
import json
import re
import uuid
from html import escape
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from openpyxl import Workbook

from .db import query_timeline
from .runner import run_audit
from .types import SimulationResult
from .utils import normalize_platform


DATA_DIR = Path("web_data")
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"
DB_DIR = DATA_DIR / "db"

TEMPLATE_DIR = Path("examples/templates")
MANUAL_PATH = Path("docs/manual_operacao.md")

TEMPLATE_FILES = {
    "step_1_credenciais.xlsx": TEMPLATE_DIR / "step_1_credenciais.xlsx",
    "step_2_produtos.xlsx": TEMPLATE_DIR / "step_2_produtos.xlsx",
    "step_3_ceps.xlsx": TEMPLATE_DIR / "step_3_ceps.xlsx",
    "step_4_entrada_completa.xlsx": TEMPLATE_DIR / "step_4_entrada_completa.xlsx",
    "input_template.xlsx": Path("examples/input_template.xlsx"),
    "platform_rules.json": Path("examples/platform_rules.json"),
    "platform_rules_template.json": TEMPLATE_DIR / "platform_rules_template.json",
}


def _ensure_dirs() -> None:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    DB_DIR.mkdir(parents=True, exist_ok=True)
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    MANUAL_PATH.parent.mkdir(parents=True, exist_ok=True)


def _save_upload(upload: UploadFile, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("wb") as target:
        content = upload.file.read()
        target.write(content)


def _safe_db_name(value: Optional[str]) -> str:
    safe_db_name = (value or "freight_history.db").strip() or "freight_history.db"
    if not safe_db_name.endswith(".db"):
        safe_db_name = f"{safe_db_name}.db"
    return safe_db_name


def _normalize_zip_code(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    return digits if digits else None


def _write_manual_input_workbook(
    path: Path,
    credentials: list[dict[str, str]],
    products: list[dict[str, Any]],
    zip_codes: list[str],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    credentials_sheet = workbook.active
    credentials_sheet.title = "credenciais"
    credentials_sheet.append(["platform", "email", "password"])
    for item in credentials:
        credentials_sheet.append([item["platform"], item["email"], item["password"]])

    products_sheet = workbook.create_sheet("produtos")
    products_sheet.append(["product_id", "title", "platform", "url", "destination_zip_code", "quantity"])
    for item in products:
        products_sheet.append(
            [
                item["product_id"],
                item["title"],
                item["platform"],
                item["url"],
                item.get("destination_zip_code"),
                item["quantity"],
            ]
        )

    if zip_codes:
        zip_sheet = workbook.create_sheet("ceps")
        zip_sheet.append(["zip_code", "active", "description"])
        for zip_code in zip_codes:
            zip_sheet.append([zip_code, True, ""])

    workbook.save(path)


def _parse_direct_run_payload(payload: dict[str, Any]) -> dict[str, Any]:
    credentials_payload = payload.get("credentials")
    if not isinstance(credentials_payload, list) or not credentials_payload:
        raise HTTPException(status_code=400, detail="Inclua ao menos 1 credencial")

    credentials: list[dict[str, str]] = []
    for index, item in enumerate(credentials_payload, start=1):
        if not isinstance(item, dict):
            raise HTTPException(status_code=400, detail=f"Credencial #{index} invalida")

        platform = normalize_platform(str(item.get("platform", "")).strip())
        email = str(item.get("email", "")).strip()
        password = str(item.get("password", "")).strip()

        if not platform or not email or not password:
            raise HTTPException(
                status_code=400,
                detail=f"Credencial #{index} deve preencher plataforma, email e senha",
            )

        credentials.append({"platform": platform, "email": email, "password": password})

    products_payload = payload.get("products")
    if not isinstance(products_payload, list) or not products_payload:
        raise HTTPException(status_code=400, detail="Inclua ao menos 1 produto")

    products: list[dict[str, Any]] = []
    for index, item in enumerate(products_payload, start=1):
        if not isinstance(item, dict):
            raise HTTPException(status_code=400, detail=f"Produto #{index} invalido")

        product_id = str(item.get("product_id", "")).strip()
        title = str(item.get("title", "")).strip()
        platform = normalize_platform(str(item.get("platform", "")).strip())
        url = str(item.get("url", "")).strip()
        destination_zip_code = _normalize_zip_code(str(item.get("destination_zip_code", "")).strip())

        quantity_raw = item.get("quantity", 1)
        try:
            quantity = int(quantity_raw)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"Quantidade invalida no produto #{index}") from None
        if quantity < 1:
            raise HTTPException(status_code=400, detail=f"Quantidade deve ser >= 1 no produto #{index}")

        if not product_id or not title or not platform or not url:
            raise HTTPException(
                status_code=400,
                detail=f"Produto #{index} deve preencher product_id, title, platform e url",
            )

        products.append(
            {
                "product_id": product_id,
                "title": title,
                "platform": platform,
                "url": url,
                "destination_zip_code": destination_zip_code,
                "quantity": quantity,
            }
        )

    known_credential_platforms = {item["platform"] for item in credentials}
    if "*" not in known_credential_platforms:
        product_platforms = {item["platform"] for item in products}
        missing_platforms = sorted(product_platforms - known_credential_platforms)
        if missing_platforms:
            joined = ", ".join(missing_platforms)
            raise HTTPException(
                status_code=400,
                detail=f"Credenciais ausentes para plataformas dos produtos: {joined}",
            )

    zip_codes_payload = payload.get("zip_codes", [])
    if zip_codes_payload is None:
        zip_codes_payload = []
    if not isinstance(zip_codes_payload, list):
        raise HTTPException(status_code=400, detail="Campo zip_codes deve ser uma lista")

    zip_codes: list[str] = []
    for item in zip_codes_payload:
        normalized = _normalize_zip_code(str(item))
        if normalized and normalized not in zip_codes:
            zip_codes.append(normalized)

    default_zip_code = _normalize_zip_code(str(payload.get("default_zip_code", "")).strip())
    db_name_raw = payload.get("db_name", "freight_history.db")
    db_name = _safe_db_name(str(db_name_raw) if db_name_raw is not None else None)

    try:
        concurrency = int(payload.get("concurrency", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Concorrencia invalida") from None
    if concurrency < 0 or concurrency > 10:
        raise HTTPException(status_code=400, detail="Concorrencia deve estar entre 0 e 10")

    platform_rules_json = payload.get("platform_rules_json")
    rules_content: Optional[str] = None
    if platform_rules_json is not None:
        if not isinstance(platform_rules_json, str):
            raise HTTPException(status_code=400, detail="platform_rules_json deve ser texto")
        stripped_rules = platform_rules_json.strip()
        if stripped_rules:
            try:
                parsed_rules = json.loads(stripped_rules)
            except json.JSONDecodeError as exc:
                raise HTTPException(status_code=400, detail=f"JSON de regras invalido: {exc.msg}") from None
            rules_content = json.dumps(parsed_rules, ensure_ascii=False, indent=2)

    return {
        "credentials": credentials,
        "products": products,
        "zip_codes": zip_codes,
        "default_zip_code": default_zip_code,
        "db_name": db_name,
        "concurrency": concurrency,
        "rules_content": rules_content,
    }


def _simulation_row_to_dict(row: SimulationResult) -> dict[str, Any]:
    return {
        "collected_at": row.collected_at.isoformat(timespec="seconds"),
        "product_id": row.product_id,
        "title": row.title,
        "platform": row.platform,
        "tested_zip_code": row.tested_zip_code,
        "product_price": row.product_price,
        "freight_value": row.freight_value,
        "free_shipping": row.free_shipping,
        "delivery_time": row.delivery_time,
        "delivery_type": row.delivery_type,
        "status": row.status,
        "notes": row.notes,
    }


def _template_links_html() -> str:
    links = []
    for filename in TEMPLATE_FILES:
        links.append(f'<li><a href="/template/{filename}">{filename}</a></li>')
    return "\n".join(links)


def _home_html() -> str:
    html = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Freight Audit Web</title>
  <style>
    :root {
      --bg: #f3f7f5;
      --fg: #18251f;
      --card: #ffffff;
      --accent: #18794e;
      --muted: #5e6f66;
      --border: #d5e1da;
      --warning: #f6fbf8;
      --danger: #a73f32;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: linear-gradient(180deg, #e8f2ed 0%, var(--bg) 50%, #f9fbfa 100%);
      font-family: "Segoe UI", Tahoma, sans-serif;
      color: var(--fg);
    }
    .container {
      max-width: 1200px;
      margin: 24px auto 60px;
      padding: 0 16px;
      display: grid;
      gap: 16px;
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 20px;
      box-shadow: 0 10px 25px rgba(23, 52, 37, 0.08);
    }
    h1, h2, h3 { margin: 0 0 10px; }
    p { margin-top: 0; color: var(--muted); }
    .grid {
      display: grid;
      gap: 10px;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    }
    label {
      display: block;
      margin-top: 10px;
      font-weight: 600;
      font-size: 0.95rem;
    }
    input[type=text], input[type=number], input[type=url], input[type=email], input[type=password], textarea {
      width: 100%;
      margin-top: 6px;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 9px 10px;
      font: inherit;
    }
    textarea {
      min-height: 90px;
      resize: vertical;
    }
    button {
      margin-top: 14px;
      background: var(--accent);
      color: white;
      border: 0;
      border-radius: 10px;
      padding: 10px 14px;
      font-weight: 700;
      cursor: pointer;
    }
    .secondary {
      background: #f4f8f6;
      color: #1b3a2d;
      border: 1px solid var(--border);
    }
    .danger {
      background: #fff2f0;
      color: var(--danger);
      border: 1px solid #f2c2bb;
    }
    .small {
      margin-top: 0;
      padding: 6px 10px;
      border-radius: 8px;
      font-size: 0.85rem;
      font-weight: 600;
    }
    ul {
      margin: 8px 0 0;
      padding-left: 18px;
    }
    .note {
      margin-top: 8px;
      padding: 10px;
      border: 1px dashed var(--border);
      border-radius: 10px;
      background: var(--warning);
      color: #3e5b4c;
      font-size: 0.94rem;
    }
    .scroll-x {
      width: 100%;
      overflow-x: auto;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      margin-top: 12px;
      font-size: 0.9rem;
    }
    th, td {
      border: 1px solid var(--border);
      padding: 6px 8px;
      text-align: left;
      vertical-align: top;
    }
    th { background: #eff5f2; }
    td input {
      margin-top: 0;
      min-width: 120px;
    }
    .table-actions {
      margin-top: 8px;
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    .hidden { display: none; }
    .result-actions {
      display: flex;
      align-items: center;
      gap: 10px;
      margin-top: 8px;
      flex-wrap: wrap;
    }
    .download-btn {
      display: inline-block;
      background: var(--accent);
      color: white;
      text-decoration: none;
      padding: 8px 12px;
      border-radius: 8px;
      font-weight: 700;
    }
  </style>
</head>
<body>
  <div class="container">
    <section class="card">
      <h1>Freight Audit Web</h1>
      <p>Painel unico para executar simulacoes, consultar historico e baixar materiais de apoio.</p>
      <div class="grid">
        <div>
          <a href="/manual"><button class="secondary" type="button">Abrir manual</button></a>
        </div>
      </div>
      <div class="note">Preencha os dados direto na tela para rodar a simulacao sem enviar planilha de entrada.</div>
    </section>

    <section class="card">
      <h2>Templates e arquivos modelo</h2>
      <p>Use estes arquivos para preencher cada etapa do processo, se quiser manter o fluxo em planilhas.</p>
      <ul>
        __TEMPLATE_LINKS__
      </ul>
    </section>

    <section class="card">
      <h2>1) Rodar simulacao direto na tela</h2>
      <p>Informe credenciais e produtos, inicie a busca e visualize os resultados abaixo.</p>

      <form id="direct-run-form">
        <h3>Credenciais</h3>
        <div class="scroll-x">
          <table>
            <thead>
              <tr>
                <th>Plataforma</th>
                <th>Email</th>
                <th>Senha</th>
                <th>Acao</th>
              </tr>
            </thead>
            <tbody id="credentials-body"></tbody>
          </table>
        </div>
        <div class="table-actions">
          <button class="secondary small" type="button" id="add-credential-row">Adicionar credencial</button>
        </div>

        <h3>Produtos</h3>
        <div class="scroll-x">
          <table>
            <thead>
              <tr>
                <th>Product ID</th>
                <th>Titulo</th>
                <th>Plataforma</th>
                <th>URL</th>
                <th>CEP destino</th>
                <th>Qtd</th>
                <th>Acao</th>
              </tr>
            </thead>
            <tbody id="products-body"></tbody>
          </table>
        </div>
        <div class="table-actions">
          <button class="secondary small" type="button" id="add-product-row">Adicionar produto</button>
        </div>

        <div class="grid">
          <div>
            <label>CEPs extras (opcional, um por linha)</label>
            <textarea id="zip-codes-text" placeholder="01001000&#10;01310930"></textarea>
          </div>
          <div>
            <label>CEP padrao (opcional)</label>
            <input type="text" id="default-zip-code" placeholder="01001000" />
          </div>
          <div>
            <label>Nome do banco historico</label>
            <input type="text" id="db-name" value="freight_history.db" />
          </div>
          <div>
            <label>Concorrencia (0 = automatico por plataforma)</label>
            <input type="number" id="concurrency" min="0" max="10" value="0" />
          </div>
        </div>

        <label>Regras de plataforma em JSON (opcional)</label>
        <textarea id="platform-rules-json" placeholder='{"mercado_livre": {"needs_login": false}}'></textarea>

        <div class="note">Campos obrigatorios: credenciais (plataforma, email, senha) e produtos (product_id, titulo, plataforma, url).</div>
        <button type="submit">Rodar simulacao</button>
      </form>

      <div id="run-status" class="note hidden"></div>
      <div id="run-result" class="hidden"></div>
    </section>

    <section class="card">
      <h2>2) Consultar historico</h2>
      <p>Filtro rapido para visualizar o que ja foi salvo no SQLite.</p>
      <form id="timeline-form">
        <div class="grid">
          <div>
            <label>Banco</label>
            <input type="text" name="db_name" value="freight_history.db" />
          </div>
          <div>
            <label>Produto (opcional)</label>
            <input type="text" name="product_id" placeholder="SKU-001" />
          </div>
          <div>
            <label>Plataforma (opcional)</label>
            <input type="text" name="platform" placeholder="mercado_livre" />
          </div>
          <div>
            <label>CEP (opcional)</label>
            <input type="text" name="zip_code" placeholder="01001000" />
          </div>
          <div>
            <label>Limite</label>
            <input type="number" min="1" max="1000" name="limit" value="100" />
          </div>
        </div>

        <button type="submit">Buscar historico</button>
      </form>

      <div id="timeline-status" class="note hidden"></div>
      <div id="timeline-result" class="hidden"></div>
    </section>
  </div>

  <script>
    const runForm = document.getElementById("direct-run-form");
    const runStatusBox = document.getElementById("run-status");
    const runResultBox = document.getElementById("run-result");
    const credentialsBody = document.getElementById("credentials-body");
    const productsBody = document.getElementById("products-body");
    const addCredentialButton = document.getElementById("add-credential-row");
    const addProductButton = document.getElementById("add-product-row");

    function escapeHtml(value) {
      return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
    }

    function setRunStatus(message, show) {
      runStatusBox.textContent = message || "";
      runStatusBox.classList.toggle("hidden", !show);
    }

    function addCredentialRow(values = {}) {
      const row = document.createElement("tr");
      row.innerHTML =
        `<td><input type="text" data-field="platform" placeholder="mercado_livre" value="${escapeHtml(values.platform || "")}" /></td>` +
        `<td><input type="email" data-field="email" placeholder="usuario@dominio.com" value="${escapeHtml(values.email || "")}" /></td>` +
        `<td><input type="password" data-field="password" placeholder="******" value="${escapeHtml(values.password || "")}" /></td>` +
        '<td><button class="danger small remove-row" type="button">Remover</button></td>';
      credentialsBody.appendChild(row);
    }

    function addProductRow(values = {}) {
      const row = document.createElement("tr");
      row.innerHTML =
        `<td><input type="text" data-field="product_id" placeholder="SKU-001" value="${escapeHtml(values.product_id || "")}" /></td>` +
        `<td><input type="text" data-field="title" placeholder="Nome do produto" value="${escapeHtml(values.title || "")}" /></td>` +
        `<td><input type="text" data-field="platform" placeholder="mercado_livre" value="${escapeHtml(values.platform || "")}" /></td>` +
        `<td><input type="url" data-field="url" placeholder="https://..." value="${escapeHtml(values.url || "")}" /></td>` +
        `<td><input type="text" data-field="destination_zip_code" placeholder="01001000" value="${escapeHtml(values.destination_zip_code || "")}" /></td>` +
        `<td><input type="number" data-field="quantity" min="1" value="${escapeHtml(values.quantity || "1")}" /></td>` +
        '<td><button class="danger small remove-row" type="button">Remover</button></td>';
      productsBody.appendChild(row);
    }

    function collectRows(bodyElement, fieldNames) {
      const rows = [];
      for (const tr of bodyElement.querySelectorAll("tr")) {
        const row = {};
        let hasAnyValue = false;
        for (const field of fieldNames) {
          const input = tr.querySelector(`[data-field="${field}"]`);
          const value = input ? String(input.value || "").trim() : "";
          row[field] = value;
          if (value) {
            hasAnyValue = true;
          }
        }
        if (hasAnyValue) {
          rows.push(row);
        }
      }
      return rows;
    }

    function renderSimulationRows(rows) {
      if (!rows.length) {
        return "<p>Nenhum resultado retornado.</p>";
      }

      let html = '<div class="scroll-x"><table><thead><tr>' +
        "<th>Data</th><th>Produto</th><th>Titulo</th><th>Plataforma</th><th>CEP</th><th>Preco</th><th>Frete</th><th>Gratis</th><th>Prazo</th><th>Tipo</th><th>Status</th><th>Obs</th>" +
        "</tr></thead><tbody>";

      for (const row of rows) {
        html += "<tr>" +
          `<td>${escapeHtml(row.collected_at)}</td>` +
          `<td>${escapeHtml(row.product_id)}</td>` +
          `<td>${escapeHtml(row.title)}</td>` +
          `<td>${escapeHtml(row.platform)}</td>` +
          `<td>${escapeHtml(row.tested_zip_code)}</td>` +
          `<td>${escapeHtml(row.product_price)}</td>` +
          `<td>${escapeHtml(row.freight_value)}</td>` +
          `<td>${escapeHtml(row.free_shipping)}</td>` +
          `<td>${escapeHtml(row.delivery_time)}</td>` +
          `<td>${escapeHtml(row.delivery_type)}</td>` +
          `<td>${escapeHtml(row.status)}</td>` +
          `<td>${escapeHtml(row.notes)}</td>` +
          "</tr>";
      }

      html += "</tbody></table></div>";
      return html;
    }

    function renderRunResult(payload) {
      const summary = `
        <h3>Execucao concluida</h3>
        <p><strong>Run ID:</strong> <code>${escapeHtml(payload.run_id)}</code></p>
        <p><strong>Total:</strong> ${escapeHtml(payload.total)} |
           <strong>OK:</strong> ${escapeHtml(payload.ok)} |
           <strong>Falhas:</strong> ${escapeHtml(payload.failed)}</p>
        <div class="result-actions">
          <a class="download-btn" href="/download/${encodeURIComponent(payload.output_name)}">Baixar planilha</a>
        </div>
      `;

      runResultBox.innerHTML = summary + renderSimulationRows(payload.rows || []);
      runResultBox.classList.remove("hidden");
    }

    addCredentialButton.addEventListener("click", () => addCredentialRow());
    addProductButton.addEventListener("click", () => addProductRow());

    document.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof HTMLElement)) {
        return;
      }
      if (target.classList.contains("remove-row")) {
        const row = target.closest("tr");
        if (row) {
          row.remove();
        }
      }
    });

    runForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      setRunStatus("Executando simulacao...", true);
      runResultBox.classList.add("hidden");
      runResultBox.innerHTML = "";

      const credentials = collectRows(credentialsBody, ["platform", "email", "password"]);
      const products = collectRows(
        productsBody,
        ["product_id", "title", "platform", "url", "destination_zip_code", "quantity"]
      );

      const zipCodesRaw = String(document.getElementById("zip-codes-text").value || "");
      const zipCodes = zipCodesRaw
        .split(/\\r?\\n|,|;/)
        .map((item) => item.trim())
        .filter((item) => item.length > 0);

      const payload = {
        credentials,
        products,
        zip_codes: zipCodes,
        default_zip_code: String(document.getElementById("default-zip-code").value || "").trim(),
        db_name: String(document.getElementById("db-name").value || "").trim(),
        concurrency: String(document.getElementById("concurrency").value || "0").trim(),
        platform_rules_json: String(document.getElementById("platform-rules-json").value || "").trim(),
      };

      try {
        const response = await fetch("/run-direct", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const result = await response.json();

        if (!response.ok) {
          setRunStatus(result.detail || "Falha ao executar simulacao", true);
          return;
        }

        setRunStatus(`Simulacao finalizada: ${result.ok} OK de ${result.total}`, true);
        renderRunResult(result);
      } catch (error) {
        setRunStatus(`Erro de comunicacao: ${error}`, true);
      }
    });

    addCredentialRow({ platform: "", email: "", password: "" });
    addProductRow({ product_id: "", title: "", platform: "", url: "", destination_zip_code: "", quantity: "1" });

    const timelineForm = document.getElementById("timeline-form");
    const timelineStatusBox = document.getElementById("timeline-status");
    const timelineResultBox = document.getElementById("timeline-result");

    function setTimelineStatus(message, show) {
      timelineStatusBox.textContent = message || "";
      timelineStatusBox.classList.toggle("hidden", !show);
    }

    function renderTimelineRows(rows) {
      if (!rows.length) {
        timelineResultBox.innerHTML = "<p>Nenhum registro encontrado.</p>";
        timelineResultBox.classList.remove("hidden");
        return;
      }

      let html = '<div class="scroll-x"><table><thead><tr>' +
        "<th>Data</th><th>Produto</th><th>Plataforma</th><th>CEP</th><th>Frete</th><th>Gratis</th><th>Prazo</th><th>Status</th><th>Obs</th>" +
        "</tr></thead><tbody>";

      for (const row of rows) {
        html += "<tr>" +
          `<td>${escapeHtml(row.collected_at)}</td>` +
          `<td>${escapeHtml(row.product_id)}</td>` +
          `<td>${escapeHtml(row.platform)}</td>` +
          `<td>${escapeHtml(row.tested_zip_code)}</td>` +
          `<td>${escapeHtml(row.freight_value)}</td>` +
          `<td>${escapeHtml(row.free_shipping)}</td>` +
          `<td>${escapeHtml(row.delivery_time)}</td>` +
          `<td>${escapeHtml(row.status)}</td>` +
          `<td>${escapeHtml(row.notes)}</td>` +
          "</tr>";
      }

      html += "</tbody></table></div>";
      timelineResultBox.innerHTML = html;
      timelineResultBox.classList.remove("hidden");
    }

    timelineForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      setTimelineStatus("Consultando...", true);
      timelineResultBox.classList.add("hidden");
      timelineResultBox.innerHTML = "";

      const data = new FormData(timelineForm);
      const params = new URLSearchParams();
      for (const [key, value] of data.entries()) {
        if (String(value).trim() !== "") {
          params.append(key, String(value).trim());
        }
      }

      try {
        const response = await fetch(`/timeline?${params.toString()}`);
        const payload = await response.json();

        if (!response.ok) {
          setTimelineStatus(payload.detail || "Falha ao consultar historico", true);
          return;
        }

        setTimelineStatus(`Registros encontrados: ${payload.count}`, true);
        renderTimelineRows(payload.rows || []);
      } catch (error) {
        setTimelineStatus(`Erro de comunicacao: ${error}`, true);
      }
    });
  </script>
</body>
</html>
"""
    return html.replace("__TEMPLATE_LINKS__", _template_links_html())


def _result_html(run_id: str, total: int, ok: int, failed: int, output_name: str) -> str:
    template = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Resultado da Simulacao</title>
  <style>
    body { font-family: "Segoe UI", Tahoma, sans-serif; margin: 30px; background: #f5f8f6; }
    .box { max-width: 780px; border: 1px solid #dbe7df; border-radius: 14px; padding: 20px; background: #fff; }
    a.btn { display: inline-block; margin-top: 12px; background: #18794e; color: white; text-decoration: none; padding: 10px 14px; border-radius: 8px; }
    code { background: #f2f5f4; padding: 2px 4px; border-radius: 4px; }
  </style>
</head>
<body>
  <div class="box">
    <h2>Execucao concluida</h2>
    <p><strong>Run ID:</strong> <code>__RUN_ID__</code></p>
    <p><strong>Total:</strong> __TOTAL__ | <strong>OK:</strong> __OK__ | <strong>Falhas:</strong> __FAILED__</p>
    <a class="btn" href="/download/__OUTPUT_NAME__">Baixar planilha de saida</a>
    <p><a href="/">Voltar ao painel</a></p>
  </div>
</body>
</html>
"""
    return (
        template.replace("__RUN_ID__", run_id)
        .replace("__TOTAL__", str(total))
        .replace("__OK__", str(ok))
        .replace("__FAILED__", str(failed))
        .replace("__OUTPUT_NAME__", output_name)
    )


def _manual_html() -> str:
    if not MANUAL_PATH.exists():
        return """
<!doctype html>
<html lang="pt-BR">
<head><meta charset="utf-8" /><title>Manual</title></head>
<body>
  <h2>Manual nao encontrado</h2>
  <p>Arquivo esperado: <code>docs/manual_operacao.md</code>.</p>
  <p><a href="/">Voltar</a></p>
</body>
</html>
"""

    content = MANUAL_PATH.read_text(encoding="utf-8")
    escaped = escape(content)

    return f"""
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Manual de Operacao</title>
  <style>
    body {{ font-family: Consolas, "Courier New", monospace; margin: 20px; background: #f5f8f6; color: #1c2b24; }}
    .box {{ max-width: 980px; margin: auto; border: 1px solid #dbe7df; border-radius: 12px; background: #fff; padding: 18px; }}
    pre {{ white-space: pre-wrap; line-height: 1.45; margin: 0; }}
    a {{ color: #196a47; }}
  </style>
</head>
<body>
  <div class="box">
    <h2>Manual de Operacao</h2>
    <p><a href="/">Voltar ao painel</a></p>
    <pre>{escaped}</pre>
  </div>
</body>
</html>
"""


def create_app() -> FastAPI:
    _ensure_dirs()
    app = FastAPI(title="Freight Audit Web", version="0.3.0")

    @app.get("/", response_class=HTMLResponse)
    async def home() -> str:
        return _home_html()

    @app.get("/manual", response_class=HTMLResponse)
    async def manual() -> str:
        return _manual_html()

    @app.get("/template/{filename}")
    async def download_template(filename: str):
        target = TEMPLATE_FILES.get(filename)
        if target is None or not target.exists():
            raise HTTPException(status_code=404, detail=f"Template nao encontrado: {filename}")
        return FileResponse(path=target, filename=filename)

    @app.post("/run", response_class=HTMLResponse)
    async def run_job(
        input_file: UploadFile = File(...),
        zip_codes_file: Optional[UploadFile] = File(default=None),
        platform_config_file: Optional[UploadFile] = File(default=None),
        default_zip_code: Optional[str] = Form(default=None),
        db_name: Optional[str] = Form(default="freight_history.db"),
        concurrency: int = Form(default=0),
    ) -> str:
        if not input_file.filename:
            raise HTTPException(status_code=400, detail="Arquivo principal invalido")
        if concurrency < 0 or concurrency > 10:
            raise HTTPException(status_code=400, detail="Concorrencia deve estar entre 0 e 10")

        job_id = uuid.uuid4().hex
        safe_db_name = _safe_db_name(db_name)

        input_path = UPLOADS_DIR / f"{job_id}_input.xlsx"
        zip_path = UPLOADS_DIR / f"{job_id}_ceps.xlsx"
        rules_path = UPLOADS_DIR / f"{job_id}_rules.json"
        output_name = f"{job_id}_resultado.xlsx"
        output_path = OUTPUTS_DIR / output_name
        db_path = DB_DIR / safe_db_name

        _save_upload(input_file, input_path)
        use_zip_file = False
        use_rules_file = False

        if zip_codes_file and zip_codes_file.filename:
            _save_upload(zip_codes_file, zip_path)
            use_zip_file = True

        if platform_config_file and platform_config_file.filename:
            _save_upload(platform_config_file, rules_path)
            use_rules_file = True

        run_id, rows = await asyncio.to_thread(
            run_audit,
            input_file=input_path,
            output_file=output_path,
            db_path=db_path,
            platform_config_file=rules_path if use_rules_file else None,
            zip_codes_file=zip_path if use_zip_file else None,
            default_zip_code=default_zip_code.strip() if default_zip_code else None,
            headless=True,
            max_concurrency=concurrency,
        )

        total = len(rows)
        ok = sum(1 for row in rows if row.status == "ok")
        failed = total - ok

        return _result_html(run_id=run_id, total=total, ok=ok, failed=failed, output_name=output_name)

    @app.post("/run-direct")
    async def run_job_direct(payload: dict[str, Any]):
        parsed = _parse_direct_run_payload(payload)

        job_id = uuid.uuid4().hex
        output_name = f"{job_id}_resultado.xlsx"
        input_path = UPLOADS_DIR / f"{job_id}_input.xlsx"
        output_path = OUTPUTS_DIR / output_name
        db_path = DB_DIR / parsed["db_name"]

        _write_manual_input_workbook(
            path=input_path,
            credentials=parsed["credentials"],
            products=parsed["products"],
            zip_codes=parsed["zip_codes"],
        )

        rules_path: Optional[Path] = None
        if parsed["rules_content"]:
            rules_path = UPLOADS_DIR / f"{job_id}_rules.json"
            rules_path.write_text(parsed["rules_content"], encoding="utf-8")

        run_id, rows = await asyncio.to_thread(
            run_audit,
            input_file=input_path,
            output_file=output_path,
            db_path=db_path,
            platform_config_file=rules_path,
            zip_codes_file=None,
            default_zip_code=parsed["default_zip_code"],
            headless=True,
            max_concurrency=parsed["concurrency"],
        )

        total = len(rows)
        ok = sum(1 for row in rows if row.status == "ok")
        failed = total - ok

        return JSONResponse(
            content={
                "run_id": run_id,
                "total": total,
                "ok": ok,
                "failed": failed,
                "output_name": output_name,
                "rows": [_simulation_row_to_dict(row) for row in rows],
            }
        )

    @app.get("/download/{filename}")
    async def download_result(filename: str):
        if "/" in filename or "\\" in filename:
            raise HTTPException(status_code=400, detail="Nome de arquivo invalido")

        target = OUTPUTS_DIR / filename
        if not target.exists() or target.parent != OUTPUTS_DIR:
            raise HTTPException(status_code=404, detail="Arquivo nao encontrado")
        return FileResponse(path=target, filename=filename)

    @app.get("/timeline")
    async def timeline(
        db_name: str = "freight_history.db",
        product_id: Optional[str] = None,
        platform: Optional[str] = None,
        zip_code: Optional[str] = None,
        limit: int = 100,
    ):
        safe_db_name = _safe_db_name(db_name)

        if limit < 1 or limit > 1000:
            raise HTTPException(status_code=400, detail="O limite deve estar entre 1 e 1000")

        db_path = DB_DIR / safe_db_name
        if not db_path.exists():
            raise HTTPException(status_code=404, detail=f"Banco nao encontrado: {safe_db_name}")

        rows = query_timeline(
            db_path=db_path,
            product_id=product_id,
            platform=platform,
            zip_code=zip_code,
            limit=limit,
        )

        payload = [
            {
                "collected_at": row[0],
                "product_id": row[1],
                "platform": row[2],
                "tested_zip_code": row[3],
                "freight_value": row[4],
                "free_shipping": row[5],
                "delivery_time": row[6],
                "status": row[7],
                "notes": row[8],
            }
            for row in rows
        ]
        return JSONResponse(content={"count": len(payload), "rows": payload})

    return app


def run_server(host: str = "0.0.0.0", port: int = 8000, reload: bool = False) -> None:
    import uvicorn

    uvicorn.run("freight_audit.web:create_app", factory=True, host=host, port=port, reload=reload)



