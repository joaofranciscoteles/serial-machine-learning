"""Consolida o dicionário da aba Data sem acessar a base confidencial.

Entradas:
- CSV agregado de ausência, que preserva a ordem das colunas;
- planilha compartilhável com Codes, Profile Codes e Victim Codes;
- perfil agregado anterior, quando disponível, para preservar tipos e contagens.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


FIELDS = [
    "order",
    "column_name",
    "codebook_name",
    "description",
    "documentation_source",
    "match_status",
    "data_type",
    "allowed_values",
    "missing_code",
    "missing_count",
    "missing_percent",
    "unique_count",
    "unit_of_analysis",
    "notes",
]

ALIASES = {
    "ID Number": "Number",
    "country": "Country",
    "state": "State",
    "Height": "Height in Inches",
    "PhyDef": "Physical Disability",
    "SpchDef": "Speech Disability",
    "Teased": "Teased/Bullied",
    "VicAge": "Primary Victim Age",
    "VicAgeAdult": "Adult Victim",
    "Rape": "Sexual Assault",
    "SexDeath": "Necrophilia",
    "CutUp": "Dismembered",
    "WantAds": "Social Media",
    "MentalFac ": "MentalFac",
}

# Posições de Codes cujo nome está ausente ou incorreto. Índices começam em 1.
POSITION_OVERRIDES = {
    4: "Alias or AKA",
    36: "NumSibs",
    37: "SchoolProb",
    103: "NHPI",
    106: "Teen Victim",
    147: "Verdict",
}


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_codes(path: Path) -> list[tuple[int, str, str, str]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("Instale openpyxl para ler o dicionário XLSX.") from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        required = {"Codes", "Profile Codes", "Victim Codes"}
        missing = required - set(workbook.sheetnames)
        if missing:
            raise ValueError(f"Abas ausentes no dicionário: {sorted(missing)}")
        sheet = workbook["Codes"]
        result = []
        for position in range(1, sheet.max_column + 1):
            description = str(sheet.cell(1, position).value or "").strip()
            original = str(sheet.cell(2, position).value or "").strip()
            mapped = POSITION_OVERRIDES.get(position, ALIASES.get(original, original))
            result.append((position, original, mapped, description))
        return result
    finally:
        workbook.close()


def build_dictionary(
    missingness_path: Path,
    codebook_path: Path,
    previous_profile_path: Path | None = None,
) -> list[dict[str, str | int]]:
    missingness = read_csv_rows(missingness_path)
    previous = {}
    if previous_profile_path and previous_profile_path.is_file():
        previous = {
            row.get("column_name", ""): row
            for row in read_csv_rows(previous_profile_path)
            if row.get("column_name") and not row["column_name"].startswith("unnamed_")
        }

    code_entries = read_codes(codebook_path)
    by_column: dict[str, tuple[str, str, str]] = {}
    for position, original, mapped, description in code_entries:
        if not mapped:
            continue
        status = "exact"
        if original != mapped:
            status = "position_review" if position in POSITION_OVERRIDES else "renamed"
        by_column[mapped] = (original, description, status)

    rows: list[dict[str, str | int]] = []
    for order, item in enumerate(missingness, start=1):
        name = item["coluna"].strip()
        old = previous.get(name, {})
        original, description, status = by_column.get(name, ("", "", "not_documented"))
        source = "Codes" if description else ""
        notes = ""
        if name == "Victim Code":
            source = "Codes; Victim Codes"
            notes = "Interpretar a hierarquia na aba Victim Codes."
        elif name in {"Aamodt Code", "Aamodt Type"}:
            source = "Codes; Profile Codes"
            notes = "Interpretar a hierarquia na aba Profile Codes."
        elif status == "position_review":
            notes = "Correspondência inferida pela posição e descrição; requer revisão humana."
        elif status == "not_documented":
            notes = "Coluna presente em Data sem descrição direta em Codes."

        rows.append(
            {
                "order": order,
                "column_name": name,
                "codebook_name": original,
                "description": description,
                "documentation_source": source,
                "match_status": status,
                "data_type": old.get("data_type", ""),
                "allowed_values": old.get("allowed_values", ""),
                "missing_code": old.get("missing_code", ""),
                "missing_count": item.get("ausentes", old.get("missing_count", "")),
                "missing_percent": item.get("percentual_ausente", old.get("missing_percent", "")),
                "unique_count": old.get("unique_count", ""),
                "unit_of_analysis": old.get("unit_of_analysis", ""),
                "notes": notes,
            }
        )
    return rows


def write_dictionary(rows: list[dict[str, str | int]], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--missingness", type=Path, required=True)
    parser.add_argument("--codebook", type=Path, required=True)
    parser.add_argument("--previous-profile", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    rows = build_dictionary(
        args.missingness, args.codebook, args.previous_profile
    )
    write_dictionary(rows, args.output)
    documented = sum(row["match_status"] != "not_documented" for row in rows)
    print(f"Dicionário criado: {args.output}")
    print(f"Colunas: {len(rows)}; documentadas ou mapeadas: {documented}")


if __name__ == "__main__":
    main()
