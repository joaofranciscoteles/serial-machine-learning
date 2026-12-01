"""Validação do dicionário de dados compartilhável.

Este módulo opera somente sobre metadados de colunas. Ele não lê a base restrita.
"""

from __future__ import annotations

import csv
from pathlib import Path


REQUIRED_FIELDS = {
    "order",
    "column_name",
    "description",
    "documentation_source",
    "match_status",
    "data_type",
    "missing_percent",
}

VALID_MATCH_STATUS = {"exact", "renamed", "position_review", "not_documented"}


def audit_dictionary(path: str | Path) -> list[str]:
    """Retorna alertas sobre um dicionário de dados em CSV."""
    source = Path(path)
    alerts: list[str] = []

    with source.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = set(reader.fieldnames or [])
        missing_fields = REQUIRED_FIELDS - fields
        if missing_fields:
            return [f"Campos obrigatórios ausentes: {sorted(missing_fields)}"]

        for line_number, row in enumerate(reader, start=2):
            name = (row.get("column_name") or "").strip() or f"linha {line_number}"
            status = (row.get("match_status") or "").strip()
            if status not in VALID_MATCH_STATUS:
                alerts.append(f"{name}: status de correspondência inválido")
            if status == "not_documented":
                alerts.append(f"{name}: sem documentação em Codes")
            elif status == "position_review":
                alerts.append(f"{name}: correspondência inferida requer revisão")
            if status != "not_documented" and not (row.get("description") or "").strip():
                alerts.append(f"{name}: descrição ausente apesar da correspondência")
            try:
                missing_percent = float(row.get("missing_percent") or 0)
                if not 0 <= missing_percent <= 100:
                    alerts.append(f"{name}: percentual fora de 0 a 100")
            except ValueError:
                alerts.append(f"{name}: percentual de ausência inválido")

    return alerts


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Audita metadados das variáveis.")
    parser.add_argument("dictionary", type=Path)
    args = parser.parse_args()
    findings = audit_dictionary(args.dictionary)
    print("\n".join(findings) if findings else "Nenhum alerta básico encontrado.")
