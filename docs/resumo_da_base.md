# Resumo da base de dados

## Visão geral

- Base: Radford/FGCU Serial Killer Database.
- Aba principal analisada: `Data`.
- Registros: **5.986**.
- Colunas nomeadas: **196**.
- Identificadores `Number` duplicados: **0**.
- Unidade de análise provisória: um ofensor e sua série criminal considerada de
  forma agregada.

## Abas explicativas

O arquivo compartilhável `data/dicionario/dicionario.xlsx` contém três abas:

### Codes

- Dimensão: 2 linhas por 157 colunas.
- Primeira linha: explicação ou codificação da variável.
- Segunda linha: nome usado originalmente para a variável.
- Finalidade: explicar as principais colunas da aba `Data`.
- Limitação: a ordem não coincide perfeitamente com `Data`; existem lacunas,
  nomes antigos e um nome duplicado.

### Profile Codes

- Dimensão: 66 linhas por 5 colunas.
- Contém códigos hierárquicos de motivação e tipos de perfil.
- Complementa as variáveis `Aamodt Code` e `Aamodt Type`.
- Possui categorias principais e subcategorias, por exemplo ganho financeiro,
  prazer, poder, raiva e doença mental.

### Victim Codes

- Dimensão: 107 linhas por 2 colunas.
- Contém códigos hierárquicos de tipos de vítimas.
- Complementa a variável `Victim Code`.
- Inclui categorias como familiares, pacientes, pessoas em situação de rua,
  conhecidos, trabalhadores, vítimas de invasão domiciliar e outros grupos.

## Documentação das colunas

Das 196 colunas da aba `Data`:

- **137** possuem correspondência exata com `Codes`;
- **13** foram associadas após padronização do nome;
- **6** tiveram correspondência inferida e precisam de revisão;
- **40** não possuem descrição direta em `Codes`.

A lista completa, na ordem da aba `Data`, está em `docs/data_dictionary.csv`.
Esse arquivo apresenta para cada coluna:

- posição;
- nome em `Data`;
- nome correspondente em `Codes`;
- descrição;
- origem da documentação;
- situação da correspondência;
- tipo de dado;
- quantidade e percentual de ausência;
- quantidade de valores distintos;
- observações.

## Ausência de dados

Distribuição das 196 colunas por percentual de ausência:

| Faixa de ausência | Quantidade de colunas |
|---|---:|
| 0% | 6 |
| Mais de 0% até 25% | 98 |
| Mais de 25% até 50% | 17 |
| Mais de 50% até 75% | 19 |
| Mais de 75% até 100% | 56 |

A base possui muitas colunas com boa cobertura, mas também um grupo considerável
de campos raramente preenchidos. Célula vazia não deve ser interpretada
automaticamente como resposta negativa. Alguns campos usam códigos específicos
para `desconhecido` ou `não aplicável`.

## Resumo de variáveis numéricas

| Variável | Preenchidos | Mínimo | Q1 | Mediana | Q3 | Máximo |
|---|---:|---:|---:|---:|---:|---:|
| NumVics | 5.920 | 2 | 2 | 3 | 6 | 1.000 |
| Age1stKill | 5.481 | 6 | 21 | 26 | 33 | 73 |
| AgeLastKill | 5.514 | 8 | 25 | 32 | 40 | 83 |
| Years Between First and Last | 5.785 | -10 | 0 | 2 | 8 | 59 |
| YearFirst | 5.806 | 1167 | 1973 | 1987 | 1999 | 2025 |
| YearFinal | 5.898 | 1218 | 1979 | 1992 | 2004 | 2025 |

Os valores extremos são descritos, não corrigidos. Anos muito antigos, duração
negativa e idades extremas precisam ser conferidos antes de qualquer decisão.

## Verificações iniciais de consistência

- Três registros apresentam `AgeLastKill` menor que `Age1stKill`.
- Dois registros apresentam `YearFinal` menor que `YearFirst`.
- Não foram encontrados identificadores `Number` duplicados.

Essas ocorrências devem ser verificadas na base original. Nenhuma correção deve ser
feita diretamente no arquivo original; alterações devem ser registradas em uma
cópia de trabalho.

## Arquivos de referência

- `docs/data_dictionary.csv`: lista completa das 196 colunas.
- `data/dicionario/dicionario.xlsx`: abas explicativas originais.
- `reports/private/eda_20261013_2/relatorio_exploratorio.md`: relatório automático.
- `reports/private/eda_20261013_2/01_resumo_colunas.csv`: completude e tipo de
  cada coluna.
