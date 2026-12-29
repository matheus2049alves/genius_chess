# Documentação de Engenharia — Lotus Local Trainer

Este diretório centraliza os planos, decisões arquiteturais e relatórios de execução do projeto **Lotus Local Trainer**.

## Estrutura

```text
docs/
├── README.md                                  # Este índice
├── plans/                                     # Planos aprovados e escopos detalhados
│   ├── 00-master-sprint-plan.md               # Plano mestre completo (Sprints 0 a 5)
│   └── 01-sprint-05-frontend-plan.md          # Replanejamento da Sprint 5 (Genius Chess UI)
├── adr/                                       # Architecture Decision Records
│   ├── 0000-template.md                       # Template padrão para novos ADRs
│   ├── 0001-local-stack-and-database-schema.md
│   ├── 0002-phase-classification-and-stockfish-worker.md
│   ├── 0003-weakness-metrics-and-player-profile.md
│   ├── 0004-opening-recommender-and-srs.md
│   ├── 0005-frontend-design-system.md
│   └── 0006-automatic-continuous-analysis-pipeline.md
└── sprints/                                   # Relatórios de entrega e evidências por sprint
    ├── sprint-00-01-report.md
    ├── sprint-02-report.md
    ├── sprint-03-report.md
    ├── sprint-04-report.md
    └── sprint-05-report.md
```

## Fluxo de Engenharia

1. **Antes de cada sprint:** registrar ou atualizar o plano/escopo correspondente em `docs/plans/`.
2. **Decisões arquiteturais relevantes:** criar um novo ADR numerado em `docs/adr/` usando `0000-template.md` (status, contexto, decisão, consequências e alternativas consideradas).
3. **Ao concluir cada sprint:** gerar um relatório em `docs/sprints/` com:
   - Itens entregues e arquivos principais
   - Resultados exatos de testes automatizados e lint
   - Evidências de verificação manual / smoke tests reais
   - Checklist de prontidão para a próxima sprint
