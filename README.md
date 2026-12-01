# Estabilidade de padrões comportamentais em homicidas seriais

Trabalho de Aprendizado de Máquina (CEFET-MG). Agrupamento não supervisionado
da base Radford/FGCU para ver se existem padrões de comportamento na cena do
crime e se eles se mantêm em épocas e regiões diferentes.

## Estrutura

```text
config/project.yaml        semente (42) e regras de privacidade
data/restricted/           base original. Confidencial: não abrir fora daqui, não compartilhar
data/anonimizada/          cópia anonimizada (gerada por src/anonimizar.py). É o que a análise usa
data/intermediario/        resultados que um notebook passa para o próximo
data/dicionario/           dicionario.xlsx (manual dos códigos da base)
docs/data_dictionary.csv   dicionário das 196 colunas (tipo, % vazio, descrição)
docs/perfil_agregado/      perfil só com contagens, usado para montar o dicionário
docs/fluxograma/           fluxograma do pipeline
docs/artigo/               material do artigo
materiais_de_apoio/        aulas, enunciados das etapas e exemplos da disciplina
notebooks/                 análise, um notebook por etapa
reports/figures, tables    figuras e tabelas para o artigo
src/                       scripts e funções
```

## Ordem para reproduzir tudo

1. **Dicionário de colunas** (já feito; só precisa refazer se a base mudar)
   ```powershell
   python src/profile_dataset.py "data/restricted/<base>.xlsx" docs/perfil_agregado/ausencia_por_coluna.csv --sheet Data
   python src/build_dictionary.py --missingness docs/perfil_agregado/ausencia_por_coluna.csv --codebook data/dicionario/dicionario.xlsx --previous-profile docs/data_dictionary.csv --output docs/data_dictionary.csv
   python src/schema_audit.py docs/data_dictionary.csv
   ```
2. **Anonimização**: `python src/anonimizar.py`
3. **Notebooks**, nesta ordem:
   - `01_eda` – análise exploratória (lê a base original)
   - `02_tratamento_e_filtro` – limpeza, codificação e filtro de variáveis
   - `03_agrupamento` – distância de Gower, Ward e K-medoids, escolha de k
   - `04_importancia` – importância das variáveis (wrapper)
   - `05_validacao` – baseline, bootstrap, época, região e sensibilidade
   - `06_interpretacao` – perfil dos grupos, árvore de decisão e comparação com organizado/desorganizado

## Privacidade

Nada que sai daqui tem linhas individuais, nomes ou IDs. Tabelas mostram só
contagens, percentuais e métricas; contagens menores que 10 aparecem como "<10".
