# FinPilot AI — Frontend Application

> **FinPilot AI — Agentic Financial Intelligence Platform**

This directory contains the React + TypeScript + Tailwind CSS + Vite frontend for **FinPilot AI**, reconstructed from the original [ActionMate](https://github.com/renviiisjay/actionmate-ai.git) prototype by **Renvi Vemuri**.

---

## ✨ Modules

- **Executive Financial Dashboard (`src/views/DashboardView.tsx`)**: KPI summary cards, dynamic cashflow and category charts via [Recharts](https://recharts.org), reserve runway, and Action Agent quick-approvals.
- **AI Financial Copilot (`src/views/CopilotChatView.tsx`)**: Conversational financial assistant with persisted session messages and cross-view action plan triggers.
- **Autonomous Action Agent (`src/views/ActionAgentView.tsx`)**: Goal-to-action-plan generator governed by a **Zero-Unilateral-Debit Guarantee**.
- **Transactions & Anomaly Audit (`src/views/TransactionsView.tsx`)**: Searchable, filterable multi-account ledger with anomaly flagging.
- **Savings Goals (`src/views/GoalsView.tsx`)**: Goal creation and validated vault allocations.
- **Smart Alerts (`src/views/AlertsView.tsx`)**: FinPilot AI Sentinel feed for spend anomalies and upcoming obligations.

---

## 🚀 Scripts

```bash
# Development server
npm.cmd run dev

# Type-check & production bundle
npm.cmd run build

# Lint with oxlint
npm.cmd run lint
```
