"""Carga da base e definição da população de estudo.

Usado pelos notebooks 01_eda e 02_preprocessamento. Nenhuma função aqui
exporta linhas individuais; quem chama é responsável por só publicar agregados.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

DATA_FILE = Path("data") / "restricted" / "Serial Killer Data base (2026-02-21) - Data Only.xlsx"
DICT_FILE = Path("data") / "dicionario" / "dicionario.xlsx"
MIN_N = 10

POPULACOES = ("principal", "com_equipes")

_INCERTO = ("suspected", "accused", "acquitted", "mythical", "status in doubt",
            "self-proclaimed", "charges dropped", "awaiting")
_NAO_EXECUTOR = ("ordered others", "hired others", "sold poison")


def project_root(start: Path | None = None) -> Path:
    """Raiz do projeto, aceitando cwd na raiz ou em uma subpasta (ex.: notebooks/)."""
    p = Path.cwd() if start is None else Path(start)
    for cand in (p, *p.parents):
        if (cand / "data").is_dir() and (cand / "src").is_dir():
            return cand
    raise FileNotFoundError("Raiz do projeto não encontrada a partir de " + str(p))


def load_raw(root: Path | None = None) -> pd.DataFrame:
    """Lê a aba Data, com nomes de colunas como texto e o rótulo normalizado em `tok_norm`."""
    root = project_root() if root is None else Path(root)
    df = pd.read_excel(root / DATA_FILE, sheet_name="Data")
    df.columns = [str(c) for c in df.columns]
    df = df.copy()
    df["tok_norm"] = df["Type of Killer"].map(norm_label)
    return df


def load_codebook(root: Path | None = None) -> dict[str, str]:
    """Aba Codes: linha 0 = descrição, linha 1 = nome curto da coluna."""
    root = project_root() if root is None else Path(root)
    codes = pd.read_excel(root / DICT_FILE, sheet_name="Codes", header=None)
    return {str(codes.iat[1, j]).strip(): str(codes.iat[0, j]).strip() for j in range(codes.shape[1])}


def norm_label(v) -> str:
    """Unifica espaços e maiúsculas de `Type of Killer`."""
    if pd.isna(v):
        return "(vazio)"
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def classify(label: str) -> dict:
    """Decompõe um rótulo normalizado em atributos usados no filtro."""
    l = label.lower()
    return {
        "base": "serial" if l.startswith("serial") else ("spree" if l.startswith("spree") else "outro"),
        "equipe": "team" in l or "accomplice" in l,
        "organizacional": "organizational" in l,
        "incerto": any(k in l for k in _INCERTO),
        "nao_executor": any(k in l for k in _NAO_EXECUTOR),
        "spree_misto": "spree" in l and l.startswith("serial"),
        "euthanasia": "euthanasia" in l,
        "dois_eventos": "two murders" in l or "two events" in l,
    }


def is_serial(label: str, com_equipes: bool = False) -> bool:
    c = classify(label)
    ok = (c["base"] == "serial" and not c["organizacional"] and not c["incerto"]
          and not c["nao_executor"] and not c["spree_misto"] and not c["euthanasia"])
    return ok and (com_equipes or not c["equipe"])


def exclusion_reason(label: str) -> str:
    c = classify(label)
    if c["base"] == "spree" or c["spree_misto"]:
        return "spree"
    if c["base"] == "outro":
        return "outro/vazio"
    if c["organizacional"]:
        return "organizacional"
    if c["incerto"]:
        return "status incerto"
    if c["nao_executor"] or c["euthanasia"]:
        return "não executor/eutanásia"
    if c["equipe"]:
        return "equipe (só na proposta principal)"
    return "incluído"


def label_table(df_raw: pd.DataFrame) -> pd.DataFrame:
    """Tabela agregada de rótulos normalizados com atributos e marcação das populações."""
    tok = df_raw["tok_norm"].value_counts().rename("n").rename_axis("rotulo_normalizado").reset_index()
    attrs = pd.DataFrame([classify(l) for l in tok["rotulo_normalizado"]])
    tok = pd.concat([tok, attrs], axis=1)
    tok["proposta_principal"] = tok["rotulo_normalizado"].map(lambda l: is_serial(l, False))
    tok["variante_com_equipe"] = tok["rotulo_normalizado"].map(lambda l: is_serial(l, True))
    tok["motivo"] = tok["rotulo_normalizado"].map(exclusion_reason)
    return tok


def serial_types(df_raw: pd.DataFrame, populacao: str = "principal") -> list[str]:
    """Rótulos normalizados que compõem a população (SERIAL_TYPES)."""
    if populacao not in POPULACOES:
        raise ValueError(f"populacao deve ser uma de {POPULACOES}")
    com = populacao == "com_equipes"
    return sorted(l for l in df_raw["tok_norm"].unique() if is_serial(l, com))


def filter_population(df_raw: pd.DataFrame, populacao: str = "principal") -> pd.DataFrame:
    return df_raw[df_raw["tok_norm"].isin(serial_types(df_raw, populacao))].copy()


def mask_small(s: pd.Series, min_n: int = MIN_N) -> pd.Series:
    """Substitui contagens 0 < n < min_n por '<min_n'."""
    return s.apply(lambda v: f"<{min_n}" if pd.notna(v) and 0 < v < min_n else v)


def to01(s: pd.Series) -> pd.Series:
    """Converte para 0/1; qualquer outro código (ex.: '?') vira ausente."""
    x = pd.to_numeric(s, errors="coerce")
    return x.where(x.isin([0, 1]))
