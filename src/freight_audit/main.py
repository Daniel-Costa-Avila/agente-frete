from __future__ import annotations

import argparse
from pathlib import Path

from .db import query_timeline
from .runner import run_audit
from .web import run_server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Freight Audit CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_cmd = subparsers.add_parser("run", help="Executa simulacao e gera saida em planilha")
    run_cmd.add_argument("--input", required=True, help="Planilha de entrada")
    run_cmd.add_argument("--output", required=True, help="Planilha de saida")
    run_cmd.add_argument("--db", required=True, help="Arquivo sqlite para historico")
    run_cmd.add_argument("--platform-config", required=False, help="JSON de regras por plataforma")
    run_cmd.add_argument("--zip-codes-file", required=False, help="Planilha de CEPs (aba 'ceps')")
    run_cmd.add_argument("--default-zip-code", required=False, help="CEP padrao para simulacao")
    run_cmd.add_argument(
        "--concurrency",
        type=int,
        default=0,
        help="Numero maximo de simulacoes paralelas (0 = automatico por plataforma)",
    )
    run_cmd.add_argument("--headful", action="store_true", help="Abre browser visivel")

    timeline_cmd = subparsers.add_parser("timeline", help="Consulta historica de frete")
    timeline_cmd.add_argument("--db", required=True, help="Arquivo sqlite")
    timeline_cmd.add_argument("--product-id", required=False, help="Filtra por ID do produto")
    timeline_cmd.add_argument("--platform", required=False, help="Filtra por plataforma")
    timeline_cmd.add_argument("--zip-code", required=False, help="Filtra por CEP")
    timeline_cmd.add_argument("--limit", type=int, default=100, help="Maximo de linhas")

    serve_cmd = subparsers.add_parser("serve", help="Sobe interface web")
    serve_cmd.add_argument("--host", default="0.0.0.0", help="Host HTTP")
    serve_cmd.add_argument("--port", type=int, default=8000, help="Porta HTTP")
    serve_cmd.add_argument("--reload", action="store_true", help="Modo desenvolvimento com autoreload")

    return parser


def command_run(args: argparse.Namespace) -> int:
    run_id, rows = run_audit(
        input_file=Path(args.input),
        output_file=Path(args.output),
        db_path=Path(args.db),
        platform_config_file=Path(args.platform_config) if args.platform_config else None,
        zip_codes_file=Path(args.zip_codes_file) if args.zip_codes_file else None,
        default_zip_code=args.default_zip_code,
        headless=not args.headful,
        max_concurrency=args.concurrency,
    )

    total = len(rows)
    ok = sum(1 for row in rows if row.status == "ok")
    failed = total - ok

    print(f"Run: {run_id}")
    print(f"Total: {total} | OK: {ok} | Falhas: {failed}")
    print(f"Planilha gerada: {Path(args.output)}")
    print(f"Historico atualizado em: {Path(args.db)}")
    return 0


def command_timeline(args: argparse.Namespace) -> int:
    rows = query_timeline(
        db_path=Path(args.db),
        product_id=args.product_id,
        platform=args.platform,
        zip_code=args.zip_code,
        limit=args.limit,
    )

    if not rows:
        print("Sem registros para os filtros informados")
        return 0

    print("collected_at | product_id | platform | tested_zip_code | freight_value | free_shipping | delivery_time | status | notes")
    for row in rows:
        print(" | ".join(str(item) for item in row))
    return 0


def command_serve(args: argparse.Namespace) -> int:
    run_server(host=args.host, port=args.port, reload=args.reload)
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "run":
        return command_run(args)
    if args.command == "timeline":
        return command_timeline(args)
    if args.command == "serve":
        return command_serve(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
