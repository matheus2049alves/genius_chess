# Documentação de Engenharia — Lotus Local Trainer

Este diretório centraliza os planos, decisões arquiteturais e relatórios de execução do projeto **Lotus Local Trainer**.

Para o próximo ciclo do Genius Chess, consulte a [análise das 17 melhorias](analise-melhorias.md) e a [proposta de implementação das sprints 21 a 24](plans/07-sprints-21-24-treino-e-evolucao.md).

## Estrutura

```text
docs/
├── README.md                                  # Este índice
├── analise-melhorias.md                       # Diagnóstico de uso e prioridades para 2000 em rapid
├── plans/                                     # Planos aprovados e escopos detalhados
│   ├── 00-master-sprint-plan.md               # Plano mestre completo (Sprints 0 a 5)
│   ├── 01-sprint-05-frontend-plan.md          # Replanejamento da Sprint 5 (Genius Chess UI)
│   ├── 02-evolution-sprints-06-08-plan.md     # Plano de evolução (Sprints 6 a 8)
│   ├── 03-evolution-sprints-09-11-plan.md     # Plano de evolução (Sprints 9 a 11)
│   ├── 04-evolution-sprints-12-15-openings-redesign.md  # Redesenho da aba 03 Aberturas (Sprints 12 a 15)
│   ├── 05-evolution-sprints-16-19-openings-mastery.md   # Domínio profundo de aberturas (Sprints 16 a 19)
│   ├── 06-sprint-20-openings-analysis-quiescence-badges.md  # Quiescência, análise livre e selos (Sprint 20)
│   └── 07-sprints-21-24-treino-e-evolucao.md  # Proposta mensal e sprints posteriores condicionais
├── adr/                                       # Architecture Decision Records
│   ├── 0000-template.md                       # Template padrão para novos ADRs
│   ├── 0001-local-stack-and-database-schema.md
│   ├── 0002-phase-classification-and-stockfish-worker.md
│   ├── 0003-weakness-metrics-and-player-profile.md
│   ├── 0004-opening-recommender-and-srs.md
│   ├── 0005-frontend-design-system.md
│   ├── 0006-automatic-continuous-analysis-pipeline.md
│   ├── 0007-win-probability-accuracy-and-refutation-pv.md
│   ├── 0008-game-review-drawer-and-clock-analytics.md
│   ├── 0009-curated-daily-workout-and-line-trainer.md
│   ├── 0010-dedicated-games-review-screen.md
│   ├── 0011-position-opening-classification-statistics-and-lichess-explorer.md
│   ├── 0012-practical-score-multipv-and-crushing-lines.md
│   ├── 0013-contextual-explained-drills-alternatives-and-ingame-credit.md
│   ├── 0014-opening-data-guards-player-systems-and-dedup.md
│   ├── 0015-opening-courses-trails-tests-and-srs-integration.md
│   ├── 0016-pawn-structure-archetypes-and-dynamic-elo.md
│   ├── 0017-hybrid-branching-repertoire-and-unlocked-mastery.md
│   ├── 0018-repertoire-coverage-gap-audit.md
│   ├── 0019-active-recall-interleaved-branches-and-sparring.md
│   ├── 0020-openings-quiescence-free-analysis-and-move-judgments.md
│   └── 0021-durable-drill-attempts.md
└── sprints/                                   # Relatórios de entrega e evidências por sprint
    ├── sprint-00-01-report.md
    ├── sprint-02-report.md
    ├── sprint-03-report.md
    ├── sprint-04-report.md
    ├── sprint-05-report.md
    ├── sprint-06-report.md
    ├── sprint-07-report.md
    ├── sprint-08-report.md
    ├── sprint-09-report.md
    ├── sprint-10-report.md
    ├── sprint-11-report.md
    ├── sprint-12-report.md
    ├── sprint-13-report.md
    ├── sprint-14-report.md
    ├── sprint-15-report.md
    ├── sprint-16-report.md
    ├── sprint-17-report.md
    ├── sprint-18-report.md
    ├── sprint-19-report.md
    ├── sprint-20-report.md
    ├── sprint-21-report.md
    └── sprint-22-report.md
```

## Fluxo de Engenharia

1. **Antes de cada sprint:** registrar ou atualizar o plano/escopo correspondente em `docs/plans/`.
2. **Decisões arquiteturais relevantes:** criar um novo ADR numerado em `docs/adr/` usando `0000-template.md` (status, contexto, decisão, consequências e alternativas consideradas).
3. **Ao concluir cada sprint:** gerar um relatório em `docs/sprints/` com:
   - Itens entregues e arquivos principais
   - Resultados exatos de testes automatizados e lint
   - Evidências de verificação manual / smoke tests reais
   - Checklist de prontidão para a próxima sprint
