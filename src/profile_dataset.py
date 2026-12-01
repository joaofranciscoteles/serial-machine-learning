"""Gera um dicionário agregado sem exportar linhas da base confidencial.

Aceita CSV ou XLSX. A saída contém somente metadados por coluna: nome, tabela,
tipo inferido, contagens e percentual de ausência. Descrições e decisões
metodológicas continuam sendo preenchidas pelo pesquisador.
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator


OUTPUT_FIELDS = [
    "column_name",
    "table_or_file",
    "description",
    "unit_of_analysis",
    "data_type",
    "allowed_values",
    "missing_code",
    "missing_count",
    "missing_percent",
    "unique_count",
    "sensitive",
    "available_at_investigation_time",
    "potential_target_leakage",
    "notes",
]

DEFAULT_MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "missing"}


@dataclass
class ColumnProfile:
    total: int = 0
    missing: int = 0
    values: Counter[str] | None = None
    observed_types: set[str] | None = None

    def __post_init__(self) -> None:
        self.values = Counter()
        self.observed_types = set()


def is_missing(value: Any, missing_tokens: set[str]) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and value.strip().lower() in missing_tokens


def value_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (datetime, date)):
        return "date"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "numeric"
    text = str(value).strip()
    if text.lower() in {"true", "false", "yes", "no", "sim", "não", "nao"}:
        return "boolean"
    try:
        int(text)
        return "integer"
    except ValueError:
        pass
    try:
        float(text.replace(",", "."))
        return "numeric"
    except ValueError:
        return "text"


def infer_type(observed: set[str]) -> str:
    if not observed:
        return "unknown"
    if observed <= {"integer"}:
        return "integer"
    if observed <= {"integer", "numeric"}:
        return "numeric"
    if observed <= {"boolean"}:
        return "boolean"
    if observed <= {"date"}:
        return "date"
    return "text"


def iter_csv(path: Path, encoding: str) -> tuple[list[str], Iterator[dict[str, Any]]]:
    stream = path.open("r", encoding=encoding, newline="")
    sample = stream.read(8192)
    stream.seek(0)
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(stream, dialect=dialect)
    headers = list(reader.fieldnames or [])

    def rows() -> Iterator[dict[str, Any]]:
        try:
            yield from reader
        finally:
            stream.close()

    return headers, rows()


def normalize_headers(values: tuple[Any, ...] | list[Any]) -> tuple[list[str], int]:
    """Remove colunas vazias à direita e nomeia lacunas internas."""
    last_named = 0
    for index, value in enumerate(values, start=1):
        if value is not None and str(value).strip():
            last_named = index
    trimmed = list(values[:last_named])
    headers = [
        str(value).strip() if value is not None and str(value).strip() else f"unnamed_{i}"
        for i, value in enumerate(trimmed, start=1)
    ]
    return headers, last_named


def iter_xlsx(path: Path, sheet_name: str | None) -> tuple[str, list[str], Iterable[dict[str, Any]]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("XLSX requer o pacote openpyxl.") from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
    selected = sheet_name or workbook.sheetnames[0]
    if selected not in workbook.sheetnames:
        raise ValueError(f"Planilha inexistente: {selected}. Opções: {workbook.sheetnames}")
    worksheet = workbook[selected]
    iterator = worksheet.iter_rows(values_only=True)
    first = next(iterator, None)
    if first is None:
        return selected, [], []
    headers, width = normalize_headers(first)

    def rows() -> Iterator[dict[str, Any]]:
        try:
            for values in iterator:
                yield dict(zip(headers, values[:width]))
        finally:
            workbook.close()

    return selected, headers, rows()


def profile_rows(
    headers: list[str], rows: Iterable[dict[str, Any]], missing_tokens: set[str]
) -> dict[str, ColumnProfile]:
    profiles = {header: ColumnProfile() for header in headers}
    for row in rows:
        for header in headers:
            profile = profiles[header]
            value = row.get(header)
            profile.total += 1
            if is_missing(value, missing_tokens):
                profile.missing += 1
                continue
            # Guardamos apenas contagens durante a execução; valores nunca vão para a saída.
            profile.values[str(value)] += 1
            profile.observed_types.add(value_type(value))
    return profiles


def write_dictionary(
    profiles: dict[str, ColumnProfile], table_name: str, output: Path
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        for name, profile in profiles.items():
            percent = (100 * profile.missing / profile.total) if profile.total else 0
            writer.writerow(
                {
                    "column_name": name,
                    "table_or_file": table_name,
                    "description": "",
                    "unit_of_analysis": "",
                    "data_type": infer_type(profile.observed_types),
                    "allowed_values": "",
                    "missing_code": "",
                    "missing_count": profile.missing,
                    "missing_percent": f"{percent:.2f}",
                    "unique_count": len(profile.values),
                    "sensitive": "review",
                    "available_at_investigation_time": "review",
                    "potential_target_leakage": "review",
                    "notes": "Preencher manualmente; nenhum valor real foi exportado.",
                }
            )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cria um dicionário agregado de uma base CSV ou XLSX."
    )
    parser.add_argument("input", type=Path, help="Arquivo confidencial local")
    parser.add_argument("output", type=Path, help="CSV agregado de saída")
    parser.add_argument("--sheet", help="Nome da aba do XLSX; padrão: primeira aba")
    parser.add_argument("--encoding", default="utf-8-sig", help="Codificação do CSV")
    parser.add_argument(
        "--missing-token",
        action="append",
        default=[],
        help="Código adicional que significa ausência; pode ser repetido",
    )
    args = parser.parse_args()

    if not args.input.exists():
        raise SystemExit(f"Arquivo não encontrado: {args.input}")
    missing_tokens = DEFAULT_MISSING_TOKENS | {
        token.strip().lower() for token in args.missing_token
    }

    suffix = args.input.suffix.lower()
    if suffix == ".csv":
        headers, rows = iter_csv(args.input, args.encoding)
        table_name = args.input.stem
    elif suffix == ".xlsx":
        table_name, headers, rows = iter_xlsx(args.input, args.sheet)
    else:
        raise SystemExit("Formato não suportado. Use CSV ou XLSX.")

    profiles = profile_rows(headers, rows, missing_tokens)
    write_dictionary(profiles, table_name, args.output)
    print(f"Dicionário agregado criado em: {args.output}")
    print(f"Colunas analisadas: {len(profiles)}")
    print("Nenhuma linha ou valor individual foi gravado na saída.")


if __name__ == "__main__":
    main()

