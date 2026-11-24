# Agent Registry

All 23 roles are defined in [`config/agents/`](../config/agents), one file per role, merged with `_defaults.yaml`. Each file holds every §7 field. AI-enabled roles have system prompts in [`prompts/`](../prompts) (a shared preamble plus one file per role). The orchestrator enforces the permissions declared in each file. List the roles with `python -m trading_system agents`; current statuses are in [STATUS.md](STATUS.md).

| ID | Role | Department | Built as | AI | Stage |
|---|---|---|---|---|---|
| 01 | Chief investment officer / orchestrator | Executive | Hybrid | Primary | 1 |
| 02 | Fundamental analyst | Market intelligence | Hybrid | Primary | 1 |
| 03 | News and catalyst analyst | Market intelligence | Hybrid | Primary | 1 |
| 04 | Sentiment analyst | Market intelligence | Hybrid | Primary | 1 (data in 2) |
| 05 | Macroeconomic analyst | Market intelligence | Hybrid | Primary | 1 (data in 2) |
| 06 | Behavioral finance analyst | Market intelligence | Hybrid | On demand | 2 |
| 07 | Derivatives and positioning analyst | Market intelligence | Statistical | None | Deferred |
| 08 | Market scanner | Quant research | Deterministic | None | 1 |
| 09 | Technical analyst | Quant research | Deterministic | None | 1 |
| 10 | Order flow analyst | Quant research | Deterministic | None | 2 |
| 11 | Quantitative strategist | Quant research | Hybrid | Primary | 1 (tools in 3) |
| 12 | Market regime analyst | Quant research | Statistical | None | 3 |
| 13 | Bull researcher | Investment research | AI | On demand | 1 (via TradingAgents) |
| 14 | Bear researcher | Investment research | AI | On demand | 1 (via TradingAgents) |
| 15 | Portfolio manager | Investment management | Hybrid | On demand | 1 (deep research), 4 (proposals) |
| 16 | Independent risk manager | Risk | Deterministic | None | 4 |
| 17 | Execution trader | Trading ops | Deterministic | None | 5 |
| 18 | Position manager | Trading ops | Deterministic | None | 5 |
| 19 | Performance analyst | Performance | Hybrid | On demand | 6 |
| 20 | Model validation analyst | Validation | Hybrid | On demand | 3 |
| 21 | Data integrity analyst | Data and infrastructure | Deterministic | None | 1 |
| 22 | Systems supervisor | Data and infrastructure | Deterministic | None | 1 (partial) |
| 23 | Compliance and audit analyst | Governance | Deterministic | None | 1 (partial) |

## Permission model
- **Messages.** Each role declares the message types it may send (`may_send`) and to whom (`may_message`). Research roles may only talk to the orchestrator (01). Only the risk engine (16) may send `order_instruction`, and only to execution (17). The human owner can send anything.
- **Governance flags.** Only 17 has `can_execute_orders` (paper or simulated only). No role can modify risk limits, activate live trading or expand permissions. Registry validation rejects any configuration that breaks these rules.
- **Tools and memory.** `authorized_tools` and `memory_access` (read and write scopes) are checked with `AgentRegistry.check_tool` and `check_memory`.
- **Recursion and volume.** At most 3 levels of task depth, 200 tasks and 2,000 messages per run, plus per-role time limits and AI budgets.

## AI module contract
An AI module receives code-computed METRICS and untrusted DOCUMENTS. It returns JSON that matches `AIFindingOutput`: a direction, evidence with labels, assumptions, limitations, invalidation conditions, and a research action (no_action, monitor, research_further or avoid). The orchestrator then:
1. validates the output against the schema, and treats invalid output as unavailable,
2. downgrades any metric claim that doesn't cite a computed metric to an unverified claim, and takes values from code,
3. records tokens and cost, and enforces the monthly budget.

Without a configured provider, a module returns its deterministic part plus "AI interpretation unavailable: reason", or a fully unavailable finding. It never returns invented analysis.

## Reused components
| Component | Used by | Boundary |
|---|---|---|
| trader-news | 03 | Separate process, `--json`, the agent's own state file, SEC skipped until an identity is set |
| trader-analyst | 02 | Separate process, needs the owner's SEC identity |
| TradingAgents | 13, 14, 15 (deep path) | Separate process through `bin/tradingagents`. Report text is untrusted. Its rating can veto but not approve. Its sizing is ignored |
| trader-broker | Not wrapped | Manual orders only, with the owner's typed yes (ADR-010) |
