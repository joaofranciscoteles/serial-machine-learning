"""Funções usadas pelos notebooks de análise (02 a 06) e pelo anonimizar.py.

Abordagem: agrupamento hierárquico com distância de Gower (variáveis mistas:
binárias, categóricas e numéricas), com K-medoids (PAM) como comparação.

Regras de privacidade (valem para tudo que sai daqui):
- nada de linhas individuais, nomes ou IDs em tabelas, figuras ou prints;
- só contagens, percentuais e métricas;
- contagens menores que MIN_CELULA aparecem como "<10".
Nenhuma função grava a base ou matrizes em disco: tudo fica na memória.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from sklearn.metrics import (adjusted_rand_score, normalized_mutual_info_score,
                             silhouette_score)

SEED = 42
MIN_CELULA = 10
NOME_BASE = "Serial Killer Data base (2026-02-21) - Data Only.xlsx"


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def raiz_projeto() -> Path:
    aqui = Path.cwd()
    return aqui.parent if aqui.name == "notebooks" else aqui


def mascarar(n):
    """Contagens pequenas não são mostradas (risco de identificar casos)."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return n
    return "<10" if 0 < n < MIN_CELULA else n


def _mapear(t: pd.DataFrame) -> pd.DataFrame:
    return t.map(mascarar) if hasattr(t, "map") else t.applymap(mascarar)


def carregar_base(caminho: str | Path | None = None) -> pd.DataFrame:
    """Lê a aba Data da base local. A base nunca é alterada."""
    if caminho is None:
        caminho = raiz_projeto() / "data" / "restricted" / NOME_BASE
    caminho = Path(caminho)
    if not caminho.is_file():
        raise FileNotFoundError(f"Base não encontrada em: {caminho}")
    df = pd.read_excel(caminho, sheet_name="Data")
    df.columns = [str(c).strip() for c in df.columns]
    return df.dropna(how="all")


def normalizar_rotulo(valor) -> str:
    if valor is None or (isinstance(valor, float) and np.isnan(valor)):
        return ""
    return re.sub(r"\s+", " ", str(valor)).strip().lower()


# ---------------------------------------------------------------------------
# População
# ---------------------------------------------------------------------------
_EXCLUIR_INCERTO = ["suspect", "accus", "acquit", "myth", "doubt",
                    "self-proclaimed", "self proclaimed", "dropped", "awaiting"]
_EXCLUIR_OUTROS = ["organiz", "spree", "ordered", "hired", "sold poison",
                   "euthanasia"]
_EQUIPE = ["team", "accomplice", "partner"]


def classificar_tipo(rotulo) -> str:
    """Devolve 'serial', 'serial_equipe' ou o motivo de exclusão."""
    r = normalizar_rotulo(rotulo)
    if not r:
        return "excluido_vazio"
    if any(t in r for t in _EXCLUIR_INCERTO):
        return "excluido_status_incerto"
    if any(t in r for t in _EXCLUIR_OUTROS):
        return "excluido_organizacional_spree_outros"
    equipe = any(t in r for t in _EQUIPE)
    serial = r.startswith(("serial", "two murders", "two events"))
    if not serial and not equipe:
        return "excluido_outro"
    return "serial_equipe" if equipe else "serial"


def tabela_tipos(df: pd.DataFrame) -> pd.DataFrame:
    t = (df["Type of Killer"].map(normalizar_rotulo).value_counts()
         .rename_axis("rotulo").reset_index(name="n"))
    t["classe"] = t["rotulo"].map(classificar_tipo)
    t["n"] = t["n"].map(mascarar)
    return t


def filtrar_populacao(df: pd.DataFrame, populacao: str = "principal") -> pd.DataFrame:
    """principal = só seriais que agiram sozinhos; com_equipes = inclui equipes."""
    classe = df["Type of Killer"].map(classificar_tipo)
    if populacao == "principal":
        manter = classe == "serial"
    elif populacao == "com_equipes":
        manter = classe.isin(["serial", "serial_equipe"])
    else:
        raise ValueError("populacao deve ser 'principal' ou 'com_equipes'")
    return df.loc[manter].copy()


# ---------------------------------------------------------------------------
# Recodificação
# ---------------------------------------------------------------------------
_SIM = {"1", "yes", "y", "sim", "s", "true"}
_NAO = {"0", "no", "n", "nao", "não", "false"}


def _tokens(valor) -> list[str]:
    """'2, 4' -> ['2', '4'];  2.0 -> ['2'];  vazio -> []."""
    s = normalizar_rotulo(valor)
    s = re.sub(r"(\d+)\.0\b", r"\1", s)
    return [t.strip() for t in re.split(r"[,;/]| and | e ", s) if t.strip()]


def para_binario(serie: pd.Series) -> pd.Series:
    """1 = sim, 0 = não, NaN = ausente ou código não reconhecido (ex.: '?')."""
    def conv(v):
        t = _tokens(v)
        if len(t) != 1:
            return np.nan
        return 1.0 if t[0] in _SIM else 0.0 if t[0] in _NAO else np.nan
    return serie.map(conv).astype(float)


def valores_brutos(df: pd.DataFrame, colunas) -> pd.DataFrame:
    """Códigos observados por coluna (agregado) para conferir a recodificação."""
    linhas = []
    for c in colunas:
        if c not in df.columns:
            linhas.append({"coluna": c, "valor": "(coluna não existe)", "n": ""})
            continue
        vc = df[c].map(normalizar_rotulo).replace("", "(vazio)").value_counts()
        for valor, n in vc.items():
            linhas.append({"coluna": c, "valor": valor, "n": mascarar(n)})
    return pd.DataFrame(linhas)


def indicador_qualquer(df: pd.DataFrame, colunas) -> pd.Series:
    """1 se alguma coluna = 1; 0 se todas preenchidas e = 0; senão ausente."""
    cols = [c for c in colunas if c in df.columns]
    b = pd.concat([para_binario(df[c]) for c in cols], axis=1)
    out = pd.Series(np.nan, index=df.index)
    out[(b == 1).any(axis=1)] = 1.0
    out[(b == 0).all(axis=1)] = 0.0
    return out


def multicodigo(serie: pd.Series, grupos: dict, desconhecido=frozenset({"99"})) -> pd.DataFrame:
    """Coluna com vários códigos ('2, 4') -> uma coluna sim/não por grupo.

    Vazio ou só 'desconhecido' -> ausente em todas. Código fora dos grupos
    listados vai para 'outros' se esse grupo existir.
    """
    out = pd.DataFrame(np.nan, index=serie.index, columns=list(grupos))
    conhecidos = set().union(*grupos.values())
    for i, v in serie.items():
        t = [x for x in _tokens(v) if x not in desconhecido]
        if not t:
            continue
        for g, codigos in grupos.items():
            out.at[i, g] = 1.0 if any(x in codigos for x in t) else 0.0
        if "outros" in grupos and any(x not in conhecidos for x in t):
            out.at[i, "outros"] = 1.0
    return out


# Kill Method (dicionário): 1 espancamento, 2 arma de fogo, 3 veneno,
# 4 faca, 5 estrangulamento, 6 comprimidos, 7 bomba, 8 asfixia, 9 gás,
# 10 afogamento, 11 fogo, 12 fome/abandono, 13 sacudir, 14 machado,
# 15 enforcamento, 16 mandou matar, 17 acidente simulado, 18 atropelamento,
# 19 empurrou, 20 abandonou, 21 intox. alcoólica, 22 overdose,
# 23 eletrocussão, 24 quebrou o pescoço, 25 suspendeu tratamento,
# 26 enterrou vivo, 99 desconhecido.
METODO_GRUPOS = {
    "met_arma_fogo": {"2"},
    "met_faca_machado": {"4", "14"},
    "met_estrangulamento": {"5", "15", "24"},
    "met_espancamento": {"1", "13", "19"},
    "met_veneno_drogas": {"3", "6", "9", "21", "22", "25"},
    "met_asfixia_afogamento": {"8", "10", "26"},
    "outros": {"7", "11", "12", "16", "17", "18", "20", "23"},
}
# LocKilling: 1 casa da vítima, 2 casa do homicida, 3 rua, 4 mata, 5 veículo,
# 6 hospital, 7 hotel, 8 comércio, 9 prisão, 10 prédio abandonado, 11 escola,
# 12 parque, 13 condomínio, 14 cemitério, 15 terreno baldio, 16 campo
# esportivo, 17 praia, 18 casa de outra pessoa, 19 ferrovia, 20 base militar,
# 21 barco, 22 estrada remota, 23 igreja, 24 transporte público.
LOCAL_GRUPOS = {
    "loc_casa_vitima": {"1"},
    "loc_casa_homicida": {"2"},
    "loc_outra_residencia": {"13", "18"},
    "loc_via_publica": {"3", "12", "15", "16", "17", "19", "24"},
    "loc_area_isolada": {"4", "10", "14", "22"},
    "loc_veiculo": {"5", "21"},
    "loc_estabelecimento": {"6", "7", "8", "9", "11", "20", "23"},
}


def categoria_codigo(serie: pd.Series, mapa: dict | None = None) -> pd.Series:
    """Categórica de um só código. Vários códigos ou código desconhecido -> ausente."""
    def conv(v):
        t = _tokens(v)
        if len(t) != 1:
            return np.nan
        return mapa.get(t[0], np.nan) if mapa else t[0]
    return serie.map(conv).astype(object)


def victim_code_topo(serie: pd.Series) -> pd.Series:
    """Victim Code é hierárquico (ex.: '3.2'): usa só o nível de cima ('3')."""
    def conv(v):
        t = _tokens(v)
        if len(t) != 1:
            return np.nan
        return t[0].split(".")[0]
    return serie.map(conv).astype(object)


def numerico_log(serie: pd.Series, minimo=0) -> pd.Series:
    """Contagens muito assimétricas (ex.: nº de vítimas): log(1 + x)."""
    x = pd.to_numeric(serie, errors="coerce")
    return np.log1p(x.where(x >= minimo))


# ---------------------------------------------------------------------------
# Variáveis candidatas
# ---------------------------------------------------------------------------
# Tipos usados pela distância de Gower:
#   'bin' = binária assimétrica: só o "sim" aproxima; dois "não" não tornam
#           os casos parecidos (é exatamente o Jaccard da Aula 1)
#   'cat' = categórica (ou binária em que o "não" também informa): igual ou
#           diferente (é o Hamming da Aula 1)
#   'num' = numérica: |a - b| / amplitude (é o Manhattan normalizado)
CENA_BIN = ["Sexual Assault", "Torture", "Overkill", "Quick", "Blindfold",
            "Bound", "Mutilate"]
RITUAL = ["Necrophilia", "Posed", "TakenHome", "AteBody", "DrankBlood", "Body Totem"]
CORPO_BIN = ["BodyLeft", "LeftHidden", "LeftBuried", "Moved", "MovedHide",
             "MovedBuried", "Placed in body of water", "Body Burned", "Dismembered"]
DESTINO_CORPO = ["BodyLeft", "LeftHidden", "LeftBuried", "Moved", "MovedHide", "MovedBuried"]

DESCRITIVAS_BIN = ["Any Triad", "AnyAbuse", "PhysAbuse", "SexAbuse",
                   "Killer abuse alcohol", "Killer abuse drugs", "Military",
                   "Previous Arrests", "Mental", "Blindfold", "Necrophilia",
                   "Posed", "TakenHome", "AteBody", "DrankBlood", "Body Totem",
                   "Social Media"]
DESCRITIVAS_NUM = ["Age1stKill", "NumVics", "Years Between First and Last", "YearFirst"]


def montar_variaveis(df: pd.DataFrame, conjunto: str = "comportamento"):
    """Devolve (F, tipos). F tem as variáveis candidatas no formato nativo
    (0/1, categoria em texto, número) e tipos = {coluna: 'bin'|'cat'|'num'}.

    comportamento = cena do crime + destino do corpo + ritual + método de
                    matar + consistência do método
    ampliado      = comportamento + local do crime + abordagem + vítimas +
                    tamanho e duração da série
    """
    F, tipos = {}, {}
    for c in CENA_BIN + CORPO_BIN:
        if c in df.columns:
            F[c], tipos[c] = para_binario(df[c]), "bin"
    F["ritual_parafilia"], tipos["ritual_parafilia"] = indicador_qualquer(df, RITUAL), "bin"
    met = multicodigo(df["Kill Method"], METODO_GRUPOS).rename(columns={"outros": "met_outros"})
    for c in met.columns:
        F[c], tipos[c] = met[c], "bin"
    if "Same Killing Method" in df.columns:
        F["mesmo_metodo"], tipos["mesmo_metodo"] = para_binario(df["Same Killing Method"]), "cat"
    if conjunto == "ampliado":
        loc = multicodigo(df["LocKilling"], LOCAL_GRUPOS)
        for c in loc.columns:
            F[c], tipos[c] = loc[c], "bin"
        F["busca_ativa"] = categoria_codigo(df["Sought victim to kill"],
                                            {"0": "nao", "1": "sim", "2": "misto"})
        tipos["busca_ativa"] = "cat"
        if "Social Media" in df.columns:
            F["Social Media"], tipos["Social Media"] = para_binario(df["Social Media"]), "bin"
        for c in ["Adult Victim", "Teen Victim", "ChildVictim"]:
            F[c], tipos[c] = para_binario(df[c]), "bin"
        F["sexo_vitimas"] = categoria_codigo(df["VicSex"],
                                             {"1": "homens", "2": "mulheres", "3": "ambos"})
        tipos["sexo_vitimas"] = "cat"
        F["tipo_vitima"], tipos["tipo_vitima"] = victim_code_topo(df["Victim Code"]), "cat"
        F["log_num_vitimas"] = numerico_log(df["NumVics"], minimo=1)
        tipos["log_num_vitimas"] = "num"
        F["log_duracao_anos"] = numerico_log(df["Years Between First and Last"], minimo=0)
        tipos["log_duracao_anos"] = "num"
    elif conjunto != "comportamento":
        raise ValueError("conjunto deve ser 'comportamento' ou 'ampliado'")
    return pd.DataFrame(F, index=df.index), tipos


# ---------------------------------------------------------------------------
# Seleção de variáveis (método Filter, Aula 5, adaptado a dados sem rótulo)
# ---------------------------------------------------------------------------
def phi_par(a: pd.Series, b: pd.Series) -> float:
    """Correlação phi (Pearson entre duas 0/1) nos casos com ambas preenchidas."""
    m = a.notna() & b.notna()
    if m.sum() < MIN_CELULA or a[m].std() == 0 or b[m].std() == 0:
        return np.nan
    return float(np.corrcoef(a[m].astype(float), b[m].astype(float))[0, 1])


def filtro_variaveis(F: pd.DataFrame, tipos: dict, min_prev=0.05, max_prev=0.90,
                     max_ausencia=0.30, max_dominante=0.90, max_phi=0.70):
    """Qualidade, variância e redundância.

    - todas: sai se ausência > 30%;
    - binárias: sai se 'sim' < 5% ou > 90%;
    - categóricas: sai se uma categoria tem > 90% dos casos (quase constante);
    - redundância (binárias): entre pares com |phi| > 0,7, sai a de maior ausência.
    Devolve (lista_mantidas, tabela_de_decisao).
    """
    linhas, mantidas = [], []
    for c in F.columns:
        s, t = F[c], tipos[c]
        aus = s.isna().mean()
        motivo = f"ausência {aus:.0%} > {max_ausencia:.0%}" if aus > max_ausencia else ""
        if t == "bin":
            prev = s.mean(skipna=True)
            info = f"{100 * prev:.1f}% de sim"
            if not motivo and prev < min_prev:
                motivo = f"rara (< {min_prev:.0%} de sim)"
            elif not motivo and prev > max_prev:
                motivo = f"quase constante (> {max_prev:.0%} de sim)"
        elif t == "cat":
            freq = s.value_counts(normalize=True, dropna=True)
            dom = freq.iloc[0] if len(freq) else 1.0
            info = f"{len(freq)} categorias; a maior tem {100 * dom:.0f}%"
            if not motivo and dom > max_dominante:
                motivo = f"quase constante (uma categoria > {max_dominante:.0%})"
        else:
            info = f"mediana (escala log) {s.median():.2f}"
        if not motivo:
            mantidas.append(c)
        linhas.append({"variavel": c, "tipo": t, "ausencia_%": round(100 * aus, 1),
                       "resumo": info, "entra": not motivo,
                       "motivo": motivo or "passou nos filtros"})
    tabela = pd.DataFrame(linhas)
    removidas = set()
    bins = [c for c in mantidas if tipos[c] == "bin"]
    for i, a in enumerate(bins):
        for b in bins[i + 1:]:
            if a in removidas or b in removidas:
                continue
            j = phi_par(F[a], F[b])
            if not np.isnan(j) and abs(j) > max_phi:
                sai = a if F[a].isna().mean() >= F[b].isna().mean() else b
                fica = b if sai == a else a
                removidas.add(sai)
                tabela.loc[tabela.variavel == sai, ["entra", "motivo"]] = \
                    [False, f"redundante com {fica} (phi {j:.2f})"]
    return [c for c in mantidas if c not in removidas], tabela


def matriz_phi(F: pd.DataFrame) -> pd.DataFrame:
    cols = list(F.columns)
    M = pd.DataFrame(np.nan, index=cols, columns=cols)
    for a in cols:
        for b in cols:
            M.loc[a, b] = 1.0 if a == b else phi_par(F[a], F[b])
    return M


def tabela_2x2(df: pd.DataFrame, a: str, b: str) -> pd.DataFrame:
    t = pd.crosstab(para_binario(df[a]).map({0: "não", 1: "sim"}).fillna("vazio"),
                    para_binario(df[b]).map({0: "não", 1: "sim"}).fillna("vazio"))
    t.index.name, t.columns.name = a, b
    return _mapear(t)


def exclusividade_destino(df: pd.DataFrame) -> pd.DataFrame:
    """Quantos indicadores de destino do corpo estão ativos por caso."""
    cols = [c for c in DESTINO_CORPO if c in df.columns]
    b = pd.concat([para_binario(df[c]) for c in cols], axis=1).dropna()
    ativos = b.sum(axis=1).astype(int).clip(upper=3)
    t = ativos.value_counts().sort_index().rename_axis("indicadores_ativos").reset_index(name="n")
    t["percentual"] = (100 * t["n"] / max(len(b), 1)).round(1)
    t["n"] = t["n"].map(mascarar)
    return t


def frequencias(F: pd.DataFrame, colunas) -> pd.DataFrame:
    """Frequência agregada de cada valor (categóricas e grupos de códigos)."""
    linhas = []
    for c in colunas:
        vc = F[c].astype(object).where(F[c].notna(), "(ausente)").value_counts()
        for v, n in vc.items():
            linhas.append({"variavel": c, "valor": v, "n": mascarar(n),
                           "percentual": round(100 * n / len(F), 1)})
    return pd.DataFrame(linhas)


# ---------------------------------------------------------------------------
# Casos
# ---------------------------------------------------------------------------
def aplicar_cenario(F: pd.DataFrame, cenario: str = "parcial", max_aus_linha=0.30):
    """completos = só casos sem nenhum dado faltando;
    parcial = casos com até 30% das variáveis faltando (o Gower compara cada
    par só nas variáveis que os dois têm preenchidas)."""
    if cenario == "completos":
        return F.dropna()
    if cenario == "parcial":
        return F.loc[F.isna().mean(axis=1) <= max_aus_linha]
    raise ValueError("cenario deve ser 'completos' ou 'parcial'")


def destino_do_corpo(df: pd.DataFrame) -> pd.Series:
    """Seis colunas de destino do corpo -> uma categoria (mesma regra do notebook 02)."""
    D6 = pd.DataFrame({c: para_binario(df[c]) for c in DESTINO_CORPO})
    tem_info = D6.notna().any(axis=1)
    d = pd.Series(np.nan, index=D6.index, dtype=object)
    d[tem_info] = "exposto_no_local"
    d[(D6["LeftHidden"] == 1) | (D6["LeftBuried"] == 1)] = "escondido_no_local"
    d[D6["Moved"] == 1] = "movido"
    d[(D6["MovedHide"] == 1) | (D6["MovedBuried"] == 1)] = "movido_e_escondido"
    d[tem_info & ~D6.eq(1).any(axis=1)] = np.nan
    return d


def tratar_comportamento(df: pd.DataFrame, com_local: bool = False) -> tuple[pd.DataFrame, dict]:
    """Repete o tratamento do notebook 02 para as variáveis de comportamento
    (todas as candidatas, antes do filtro). Usada no notebook 05 para montar os
    cenários de sensibilidade com outros casos (ex.: homicidas em equipe).
    com_local=True acrescenta o local do crime (LocKilling) em grupos sim/não."""
    X = pd.DataFrame(index=df.index)
    for c in ["Sexual Assault", "Torture", "Overkill", "Quick", "Blindfold", "Bound", "Mutilate",
              "Placed in body of water", "Body Burned", "Dismembered"]:
        X[c] = para_binario(df[c])
    X["ritual_parafilia"] = indicador_qualquer(df, RITUAL)
    X["destino_corpo"] = destino_do_corpo(df)
    X = X.join(multicodigo(df["Kill Method"], METODO_GRUPOS).rename(columns={"outros": "met_outros"}))
    X["mesmo_metodo"] = para_binario(df["Same Killing Method"])
    if com_local:
        X = X.join(multicodigo(df["LocKilling"], LOCAL_GRUPOS))
    tipos = {c: "bin" for c in X.columns}
    tipos["destino_corpo"] = tipos["mesmo_metodo"] = "cat"
    return X, tipos


# ---------------------------------------------------------------------------
# Distância de Gower (Gower, 1971)
# ---------------------------------------------------------------------------
def _codificar(F: pd.DataFrame, tipos: dict, ref: pd.DataFrame):
    cols, amplitudes = {}, {}
    for c in F.columns:
        t = tipos[c]
        if t == "cat":
            cats = {v: i for i, v in enumerate(sorted(ref[c].dropna().astype(str).unique()))}
            cols[c] = F[c].map(lambda v: np.nan if pd.isna(v) else cats.get(str(v), -1)).astype(float).values
        else:
            cols[c] = F[c].astype(float).values
        if t == "num":
            r = np.nanmax(ref[c].astype(float)) - np.nanmin(ref[c].astype(float))
            amplitudes[c] = r if r > 0 else 1.0
    return cols, amplitudes


def gower(FA: pd.DataFrame, tipos: dict, FB: pd.DataFrame | None = None,
          pesos: dict | None = None, ref: pd.DataFrame | None = None) -> np.ndarray:
    """Matriz de distância de Gower entre as linhas de FA (e de FB, se dada).

    Para cada variável e cada par de casos:
      bin: só conta se pelo menos um dos dois é 'sim'; distância 0 ou 1
      cat: 0 se iguais, 1 se diferentes
      num: |a - b| / amplitude da variável
    Variável faltando em qualquer um dos dois não entra naquele par.
    Distância = média (ponderada) das variáveis que entraram. Se nenhuma
    entra (dois casos sem nenhum 'sim' e sem outras variáveis), distância 0.
    """
    FB_ = FA if FB is None else FB
    ref = pd.concat([FA, FB_]) if ref is None else ref
    ca, amp = _codificar(FA, tipos, ref)
    cb, _ = _codificar(FB_, tipos, ref)
    pesos = pesos or {}
    num = np.zeros((len(FA), len(FB_)), dtype=np.float32)
    den = np.zeros_like(num)
    for c in FA.columns:
        a = ca[c][:, None].astype(np.float32)
        b = cb[c][None, :].astype(np.float32)
        w = np.float32(pesos.get(c, 1.0))
        valido = ~np.isnan(a) & ~np.isnan(b)
        t = tipos[c]
        if t == "bin":
            valido &= (a == 1) | (b == 1)
            d = (a != b).astype(np.float32)
        elif t == "cat":
            d = (a != b).astype(np.float32)
        else:
            d = np.abs(a - b) / np.float32(amp[c])
        num += w * np.where(valido, d, np.float32(0))
        den += w * valido.astype(np.float32)
    with np.errstate(invalid="ignore", divide="ignore"):
        D = np.where(den > 0, num / den, 0.0).astype(np.float64)
    if FB is None:
        D = (D + D.T) / 2
        np.fill_diagonal(D, 0.0)
    return D


# ---------------------------------------------------------------------------
# Agrupamento
# ---------------------------------------------------------------------------
def hierarquico(D: np.ndarray, ligacao: str = "average"):
    """average = ligação média; ward = Ward (Aula 6) sobre a raiz da distância
    de Gower, que a torna compatível com a geometria que o Ward supõe;
    complete = ligação máxima (costuma falhar quando há muitos empates em 1)."""
    if ligacao == "ward":
        return linkage(squareform(np.sqrt(D), checks=False), method="ward")
    return linkage(squareform(D, checks=False), method=ligacao)


def cortar(Z, k: int) -> np.ndarray:
    return fcluster(Z, k, criterion="maxclust")


def _trocas_pam(D: np.ndarray, med: np.ndarray, max_trocas: int = 500) -> np.ndarray:
    """Fase de troca (swap) do PAM, na versão rápida de Schubert & Rousseeuw (2019).
    A cada passo testa trocar um medoide por um caso qualquer e faz a troca que
    mais reduz o custo; para quando nenhuma troca melhora."""
    med = np.array(med)
    n = len(D)
    lin = np.arange(n)
    for _ in range(max_trocas):
        dm = D[:, med]
        ordem = np.argsort(dm, axis=1)
        n1 = ordem[:, 0]
        d1 = dm[lin, n1]
        d2 = dm[lin, ordem[:, 1]]
        # ganho de usar x como medoide novo, sem tirar nenhum
        T = (np.minimum(D, d1[None, :]) - d1[None, :]).sum(axis=1)
        melhor, bx, bi = -1e-9, None, None
        for i in range(len(med)):
            m = n1 == i
            # correção para quem perde o medoide i
            R = (np.minimum(D[:, m], d2[m]) - np.minimum(D[:, m], d1[m])).sum(axis=1)
            delta = T + R
            delta[med] = 0
            x = int(delta.argmin())
            if delta[x] < melhor:
                melhor, bx, bi = delta[x], x, i
        if bx is None:
            break
        med[bi] = bx
    return med


def kmedoids(D: np.ndarray, k: int, seed: int = SEED, n_init: int = 10, max_iter: int = 100):
    """K-medoids (PAM; Kaufman & Rousseeuw, 1990) sobre uma matriz de distâncias.
    Igual ao K-Means da Aula 6, mas o 'centro' de cada grupo é um caso real
    (o medoide) em vez de uma média, o que permite usar a distância de Gower.
    Início: k-medoids++ com n_init sorteios e ajuste alternado; depois, fase de
    troca do PAM sobre o melhor início.
    Devolve (rótulos 1..k, índices dos medoides, custo total)."""
    rng = np.random.default_rng(seed)
    n = len(D)
    melhor = (None, None, np.inf)
    for _ in range(n_init):
        med = [int(rng.integers(n))]
        for _ in range(1, k):          # inicialização k-medoids++ (como o K-Means++)
            dmin = D[:, med].min(axis=1) ** 2
            p = dmin / dmin.sum() if dmin.sum() > 0 else None
            med.append(int(rng.choice(n, p=p)))
        med = np.array(med)
        for _ in range(max_iter):
            rot = D[:, med].argmin(axis=1)
            novo = med.copy()
            for g in range(k):
                membros = np.where(rot == g)[0]
                if len(membros):
                    novo[g] = membros[D[np.ix_(membros, membros)].sum(axis=1).argmin()]
            if np.array_equal(np.sort(novo), np.sort(med)):
                break
            med = novo
        rot = D[:, med].argmin(axis=1)
        custo = D[np.arange(n), med[rot]].sum()
        if custo < melhor[2]:
            melhor = (rot + 1, med, custo)
    med = _trocas_pam(D, melhor[1])
    rot = D[:, med].argmin(axis=1)
    return rot + 1, med, float(D[np.arange(n), med[rot]].sum())


def ajustar(D: np.ndarray, k: int, algoritmo: str = "hier_average", seed: int = SEED):
    """algoritmo: 'hier_average', 'hier_ward', 'hier_complete' ou 'kmedoids'."""
    if algoritmo.startswith("hier_"):
        return cortar(hierarquico(D, algoritmo.split("_", 1)[1]), k)
    if algoritmo == "kmedoids":
        return kmedoids(D, k, seed)[0]
    raise ValueError(algoritmo)


def menor_grupo(rotulos) -> int:
    return int(pd.Series(rotulos).value_counts().min())


def silhueta(D, rotulos) -> float:
    if len(np.unique(rotulos)) < 2:
        return np.nan
    return float(silhouette_score(D, rotulos, metric="precomputed"))


def varrer_k(D: np.ndarray, ks=range(2, 9),
             algoritmos=("hier_average", "hier_ward", "kmedoids")) -> pd.DataFrame:
    n = len(D)
    linhas = []
    for alg in algoritmos:
        Z = hierarquico(D, alg.split("_", 1)[1]) if alg.startswith("hier_") else None
        for k in ks:
            if Z is not None:
                r, custo = cortar(Z, k), np.nan
            else:
                r, _, custo = kmedoids(D, k)
            linhas.append({"algoritmo": alg, "k": k, "grupos_obtidos": len(np.unique(r)),
                           "silhueta": silhueta(D, r), "custo_kmedoids": custo,
                           "menor_grupo_%": round(100 * menor_grupo(r) / n, 1)})
    return pd.DataFrame(linhas)


def escolher_k(varredura: pd.DataFrame, prefixo="", min_grupo_pct=5.0):
    """Maior silhueta entre as soluções cujo menor grupo tem >= 5% dos casos
    (prefixo='' considera todos os algoritmos; 'hier_' só os hierárquicos)."""
    v = varredura[varredura.algoritmo.str.startswith(prefixo)]
    v = v[(v["menor_grupo_%"] >= min_grupo_pct) & (v["grupos_obtidos"] == v["k"])
          & v["silhueta"].notna()]
    if v.empty:
        return None, None
    m = v.loc[v.silhueta.idxmax()]
    return int(m.k), m.algoritmo


def baseline_embaralhado(F, tipos, k, algoritmo="hier_average", repeticoes=10, seed=SEED):
    """Embaralha cada coluna separadamente: cada variável mantém sua
    distribuição, mas some qualquer associação entre elas (dados sem estrutura)."""
    rng = np.random.default_rng(seed)
    sil = []
    for _ in range(repeticoes):
        P = F.apply(lambda s: pd.Series(rng.permutation(s.values), index=s.index))
        Dp = gower(P, tipos)
        sil.append(silhueta(Dp, ajustar(Dp, k, algoritmo, int(rng.integers(1e9)))))
    sil = [s for s in sil if not np.isnan(s)]
    return float(np.mean(sil)), float(np.std(sil)), len(sil)


def perfis(F: pd.DataFrame, tipos: dict, rotulos) -> pd.DataFrame:
    """Perfil de cada grupo e do total: % de 'sim' (binárias), % de cada
    categoria (categóricas) e mediana (numéricas). Grupos < 10 casos são suprimidos."""
    g = pd.Series(np.asarray(rotulos), index=F.index, name="grupo")
    partes, total = {"n": g.value_counts().sort_index()}, {"n": len(F)}
    for c in F.columns:
        t = tipos.get(c, "bin")
        if t == "bin":
            partes[c] = (100 * F[c].groupby(g).mean()).round(1)
            total[c] = round(100 * F[c].mean(), 1)
        elif t == "cat":
            for v in sorted(F[c].dropna().astype(str).unique()):
                ind = (F[c].astype(str) == v).astype(float).where(F[c].notna())
                partes[f"{c}={v}"] = (100 * ind.groupby(g).mean()).round(1)
                total[f"{c}={v}"] = round(100 * ind.mean(), 1)
        else:
            partes[c] = F[c].groupby(g).median().round(2)
            total[c] = round(F[c].median(), 2)
    t = pd.DataFrame(partes)
    t.loc["total"] = pd.Series(total)
    pequenos = t["n"] < MIN_CELULA
    t.loc[pequenos, t.columns[1:]] = np.nan
    t["n"] = t["n"].map(mascarar)
    return t


def medoides_de(D: np.ndarray, rotulos) -> dict:
    """Caso mais central de cada grupo (índice interno, nunca exibido)."""
    out = {}
    for g in np.unique(rotulos):
        m = np.where(rotulos == g)[0]
        out[g] = m[D[np.ix_(m, m)].sum(axis=1).argmin()]
    return out


# ---------------------------------------------------------------------------
# Estabilidade
# ---------------------------------------------------------------------------
def estabilidade_bootstrap(D: np.ndarray, k: int, algoritmo="hier_average", B=100, seed=SEED):
    """Reamostra os casos B vezes, reagrupa e compara com a partição original.
    Devolve (lista de ARI, tabela com o Jaccard médio de cada grupo original:
    > 0,75 estável; 0,6-0,75 razoável; < 0,5 o grupo se desfaz)."""
    rng = np.random.default_rng(seed)
    n = len(D)
    ref = ajustar(D, k, algoritmo, seed)
    aris, jac = [], {g: [] for g in np.unique(ref)}
    for _ in range(B):
        idx = np.unique(rng.choice(n, size=n, replace=True))
        r = ajustar(D[np.ix_(idx, idx)], k, algoritmo, int(rng.integers(1e9)))
        aris.append(adjusted_rand_score(ref[idx], r))
        for g in jac:
            C = set(np.where(ref[idx] == g)[0])
            if C:
                jac[g].append(max(len(C & set(np.where(r == h)[0])) /
                                  len(C | set(np.where(r == h)[0])) for h in np.unique(r)))
    tab = pd.DataFrame({"grupo": list(jac),
                        "jaccard_medio": [np.mean(v) for v in jac.values()],
                        "jaccard_dp": [np.std(v) for v in jac.values()]})
    return aris, tab


def replicacao(FA, FB, tipos, k, algoritmo="hier_average", seed=SEED) -> float:
    """Agrupa A, leva o caso mais central de cada grupo de A (medoide) para B,
    atribui cada caso de B ao medoide mais próximo e compara (ARI) com o
    agrupamento feito direto em B. Alto = a estrutura de A se reproduz em B."""
    ref = pd.concat([FA, FB])
    DA = gower(FA, tipos, ref=ref)
    ra = ajustar(DA, k, algoritmo, seed)
    meds = medoides_de(DA, ra)
    DBM = gower(FB, tipos, FA.iloc[list(meds.values())], ref=ref)
    atrib = np.array(list(meds.keys()))[DBM.argmin(axis=1)]
    rb = ajustar(gower(FB, tipos, ref=ref), k, algoritmo, seed)
    return adjusted_rand_score(atrib, rb)


def comparacao_externa(rotulos, externo: pd.Series) -> dict:
    m = externo.notna().values & (externo.astype(str).str.strip() != "").values
    if m.sum() < MIN_CELULA:
        return {"n": mascarar(m.sum()), "ARI": np.nan, "NMI": np.nan}
    r = np.asarray(rotulos)[m]
    e = externo[m].astype(str).str.strip().str.lower().values
    return {"n": int(m.sum()), "ARI": adjusted_rand_score(e, r),
            "NMI": normalized_mutual_info_score(e, r)}


def tabela_cruzada(rotulos, externo: pd.Series) -> pd.DataFrame:
    return _mapear(pd.crosstab(np.asarray(rotulos), externo.astype(str).str.strip().values))


# ---------------------------------------------------------------------------
# Gráficos: estilo único para todas as figuras do trabalho
# ---------------------------------------------------------------------------
AZUL = "#2a78d6"      # cor principal (o que entra / o que importa)
LARANJA = "#eb6834"   # segunda cor, para contraste
CINZA = "#a3a29c"     # o que sai / referência
TEXTO = "#2b2a27"
TEXTO_CLARO = "#6b6a65"

NOMES = {
    "Sexual Assault": "Agressão sexual", "Torture": "Tortura", "Overkill": "Violência excessiva",
    "Quick": "Morte rápida", "Blindfold": "Vendou a vítima", "Bound": "Amarrou a vítima",
    "Mutilate": "Mutilou", "Placed in body of water": "Corpo na água",
    "Body Burned": "Queimou o corpo", "Dismembered": "Esquartejou",
    "ritual_parafilia": "Ritual / parafilia", "destino_corpo": "Destino do corpo",
    "met_arma_fogo": "Arma de fogo", "met_faca_machado": "Faca ou machado",
    "met_estrangulamento": "Estrangulamento", "met_espancamento": "Espancamento",
    "met_veneno_drogas": "Veneno ou drogas", "met_asfixia_afogamento": "Asfixia ou afogamento",
    "met_outros": "Outros métodos", "mesmo_metodo": "Sempre o mesmo método",
    "sexo_vitimas": "Sexo das vítimas", "tipo_vitima": "Tipo de vítima",
    "Adult Victim": "Vítima adulta", "Teen Victim": "Vítima adolescente",
    "ChildVictim": "Vítima criança",
}


def nome(c):
    """Nome em português para usar nos gráficos."""
    return NOMES.get(c, c)


def estilo_graficos():
    """Aplica o visual padrão: fundo branco, poucas linhas, texto cinza escuro."""
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.dpi": 120, "savefig.dpi": 200, "savefig.bbox": "tight",
        "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold",
        "axes.titlelocation": "left", "axes.titlepad": 12,
        "axes.labelcolor": TEXTO_CLARO, "axes.edgecolor": "#d6d5cf",
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": False, "grid.color": "#ecebe6", "grid.linewidth": 0.8,
        "xtick.color": TEXTO_CLARO, "ytick.color": TEXTO, "text.color": TEXTO,
        "legend.frameon": False,
    })
