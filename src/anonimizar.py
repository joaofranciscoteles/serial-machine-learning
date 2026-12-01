"""Gera uma cópia ANONIMIZADA da base, o mais parecida possível com a original.

Como rodar (no terminal, dentro da pasta do projeto):

    python src/anonimizar.py

Saída: data/anonimizada/base_anonimizada.xlsx  e  data/anonimizada/relatorio.txt
Abra os dois e confira antes de mandar para alguém.

O que faz:
  1. Lê a base original em data/restricted/ (ela NÃO é alterada).
  2. Mantém só os casos de homicida serial (sozinho ou em equipe).
  3. Copia as colunas da lista MANTER exatamente como estão na original
     (mesmo nome, mesmos códigos, inclusive "?" e 99).
  4. Muda só o que identifica uma pessoa:
       - nome, número, IDs, apelidos, datas exatas, cidade/estado/condado e
         textos livres SAEM;
       - o ano do 1º crime vira DÉCADA (coluna "Decade First") e
         "antes/depois de 1990" (coluna "Period");
       - país e região com menos de 30 casos viram "Other".
  5. Embaralha as linhas e troca o número do caso por um código novo.
  6. Proteção contra reidentificação: se uma combinação de
     país + década + sexo + faixa de vítimas aparece em menos de 5 casos,
     apaga primeiro NumVics, depois a década e por fim o país SÓ nessas linhas.
  7. Copia as outras abas da planilha original (códigos/dicionário), que não
     têm dados de pessoas. Confira a lista no relatório.
"""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from funcoes import NOME_BASE, carregar_base, classificar_tipo  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ORIGINAL = RAIZ / "data" / "restricted" / NOME_BASE
SAIDA = RAIZ / "data" / "anonimizada"
K_MINIMO = 5
MIN_POR_LUGAR = 30

# Colunas copiadas SEM mudança (nome e códigos iguais à original)
MANTER = [
    # quem é (sem identificar) e população
    "Type of Killer", "Sex", "Race", "US",
    # carreira
    "NumVics", "Years Between First and Last", "Age1stKill", "AgeLastKill",
    "Killed Prior to Series", "Partner",
    # cena do crime
    "Kill Method", "Kill with Hands", "Weapon", "Gun", "Same Killing Method",
    "Single Killing Method",
    "Sexual Assault", "Torture", "Overkill", "Quick", "Blindfold", "Bound", "Mutilate",
    "Totem", "Necrophilia", "AteBody", "DrankBlood", "Posed", "Body Totem", "Item Totem",
    "BodyLeft", "LeftHidden", "LeftBuried", "Moved", "MovedHide", "MovedBuried",
    "Placed in body of water", "Body Burned", "Dismembered", "TakenHome",
    "Sought victim to kill", "Social Media", "LocKilling", "LocAbduct", "GetToCrime",
    # vítimas
    "Victim Code", "VicSex", "# Male", "# Female", "Race of Victim",
    "Same Race & Sex", "Same race, sex, age",
    "Adult Victim", "Teen Victim", "ChildVictim", "Primary Victim Age",
    # biografia (só descreve os grupos)
    "Any Triad", "All Triad", "Animal", "Fire", "BedWet",
    "PsychAbuse", "PhysAbuse", "SexAbuse", "AnyAbuse",
    "Killer abuse alcohol", "Killer abuse drugs", "Military", "Combat",
    "Previous Arrests", "Previous jail or prison time", "Mental", "MentalFac",
    "Married?", "Sexual Orientation", "Educ", "IQ1", "HeadInj",
    # desfecho do processo
    "Confessed", "NGRI", "Verdict", "Exec",
    # classificações já existentes (comparação no final)
    "OrgDis", "DisorPoints", "Aamodt Code", "Aamodt Type", "Organizational",
    "FrequencyCategory",
    # biografia e outras com muito vazio: ficam na cópia, a seleção decide
    "Height in Inches", "Raised", "Rasied2", "FamEvent", "AgeEvent", "BirthRank",
    "BirthCat", "NumSibs", "SchoolProb", "Teased/Bullied", "Degree",
    "Educ Level at time of first kill", "IQ2", "VerbalIQ", "PerfIQ", "Branch", "Killed",
    "AppliedCop", "WorkedCop", "Fired", "Attrac", "Physical Disability",
    "Speech Disability", "XYY", "BrainAb", "Chem", "Police Groupie", "ParMarSta",
    "DadStable", "MomStable", "DadSA", "MomSA", "Marital Status", "Number of Children",
    "LivChild", "LiveWith", "Broad Occupation", "SOC Code", "AgeKill", "AgeSeries",
    "Age Group", "WhiteMale", "WhiteMale20s", "Mid to Late 20s",
    "Partner Relation", "PartSex", "News", "Killed inmate or guard in Prison",
    "Suicide", "DeathMeth", "Current Status",
    "# White", "# Black", "# Hisp", "#Asian", "NatAm", "# Mid East/Nor Afr", "NHPI",
    "Suspected Deaths", "Confessed Deaths", "Convicted Deaths",
]

# Contagens de vítimas: somadas dão o NumVics, então somem junto com ele
CONTAGENS = ["NumVics", "# Male", "# Female", "# White", "# Black", "# Hisp", "#Asian",
             "NatAm", "# Mid East/Nor Afr", "NHPI", "Suspected Deaths",
             "Confessed Deaths", "Convicted Deaths"]

PROIBIDAS = {"Number", "Name", "Prison ID", "Alias or AKA", "Nickname", "City", "State",
             "County", "DateFirst", "DateFinal", "BirthDate", "PartName", "Birth Place",
             "Date Arrested", "DateDeath", "Method Description", "Occupation",
             "Other information", "Parole Comment", "Psychological Diagnosis",
             "Actual Ages", "YearFirst", "YearFinal"}


def _lugar(serie: pd.Series) -> pd.Series:
    v = serie.astype(object).where(serie.notna())
    v = v.map(lambda x: str(x).strip() if pd.notna(x) else x)
    cont = v.value_counts()
    return v.where(v.isna() | (v.map(cont) >= MIN_POR_LUGAR), "Other")


def anonimizar(df: pd.DataFrame) -> pd.DataFrame:
    tipo = df["Type of Killer"].map(classificar_tipo)
    df = df[tipo.isin(["serial", "serial_equipe"])].copy()
    A = df[[c for c in MANTER if c in df.columns]].copy()

    # rótulo de tipo raro (< 5 casos) vira o nome genérico
    cont = A["Type of Killer"].map(A["Type of Killer"].value_counts())
    generico = tipo.loc[A.index].map({"serial": "Serial", "serial_equipe": "Serial - team"})
    A["Type of Killer"] = A["Type of Killer"].where(cont >= K_MINIMO, generico)

    ano = pd.to_numeric(df["YearFirst"], errors="coerce")
    dec = (ano // 10 * 10).map(lambda d: f"{int(d)}s" if pd.notna(d) else None)
    A["Decade First"] = dec.where(~(ano < 1900), "before 1900")
    A["Period"] = np.select([ano < 1990, ano >= 1990], ["before 1990", "1990 or later"],
                            default=None)
    for c in ["Country", "Region"]:
        if c in df.columns:
            A[c] = _lugar(df[c])

    rng = np.random.default_rng(secrets.randbits(64))
    A = A.iloc[rng.permutation(len(A))].reset_index(drop=True)
    A.insert(0, "Case", [f"case_{i:04d}" for i in range(1, len(A) + 1)])
    return A


QUASE_ID = ["Country", "Decade First", "Sex", "_vit_faixa"]


def _chave(A: pd.DataFrame) -> pd.Series:
    Q = A[QUASE_ID].astype(object)
    Q = Q.where(Q.notna(), "NA")
    return Q.apply(lambda r: "|".join(str(x) for x in r), axis=1)


def proteger(A: pd.DataFrame, linhas: list) -> pd.DataFrame:
    n = pd.to_numeric(A["NumVics"], errors="coerce")
    A["_vit_faixa"] = pd.cut(n, [0, 3, 4, 6, 10, 10_000], right=False).astype(str)
    passos = [[c for c in CONTAGENS if c in A.columns] + ["_vit_faixa"], ["Decade First"], ["Country", "Region"]]
    chave = _chave(A)
    raros = chave.map(chave.value_counts()) < K_MINIMO
    linhas.append(f"  Casos com combinação rara (< {K_MINIMO}): {int(raros.sum())}")
    for cols in passos:
        if not raros.any():
            break
        A.loc[raros, cols] = "Other" if cols[0] == "Country" else None
        chave = _chave(A)
        raros = chave.map(chave.value_counts()) < K_MINIMO
        linhas.append(f"    depois de apagar {cols[0]} nesses casos: restam {int(raros.sum())}")
    return A.drop(columns="_vit_faixa")


def main():
    base = carregar_base(ORIGINAL)
    A = anonimizar(base)
    linhas = ["RELATÓRIO DA ANONIMIZAÇÃO",
              f"Casos na base original: {len(base)}",
              f"Casos mantidos (serial sozinho ou em equipe): {len(A)}",
              f"Colunas na original: {base.shape[1]} | na cópia: {A.shape[1]}", "",
              "Proteção contra reidentificação (país + década + sexo + faixa de vítimas):"]
    A = proteger(A, linhas)
    assert not PROIBIDAS & set(A.columns), "coluna proibida na saída!"

    saiu = [c for c in base.columns if c not in A.columns]
    linhas += ["", "Colunas que SAÍRAM:", *[f"  - {c}" for c in saiu],
               "", "Colunas da cópia:", *[f"  - {c}" for c in A.columns]]

    outras = [s for s in pd.ExcelFile(ORIGINAL).sheet_names if s != "Data"]
    linhas += ["", "Outras abas copiadas da original (confira se não têm dados de pessoas):",
               *[f"  - {s}" for s in outras]]

    SAIDA.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(SAIDA / "base_anonimizada.xlsx") as xw:
        A.to_excel(xw, sheet_name="Data", index=False)
        for s in outras:
            pd.read_excel(ORIGINAL, sheet_name=s, header=None).to_excel(
                xw, sheet_name=s, index=False, header=False)
    (SAIDA / "relatorio.txt").write_text("\n".join(linhas), encoding="utf-8")
    print("\n".join(linhas))
    print(f"\nArquivos gravados em: {SAIDA}")


if __name__ == "__main__":
    main()
