"""Cost register and AI spend tracking with monthly budget enforcement (R20)."""

from __future__ import annotations

from datetime import datetime, timezone

from .config import AIPricing, CostRegister
from .storage.ops_db import OpsDB

CATEGORIES = ("ai_inference", "market_data", "historical_data", "infrastructure", "brokerage", "storage_monitoring")


class BudgetExceeded(RuntimeError):
    pass


def _month_bounds(now: datetime) -> tuple[str, str]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)
    return start.isoformat(), end.isoformat()


class CostTracker:
    def __init__(self, db: OpsDB, register: CostRegister, pricing: AIPricing, ai_monthly_budget_usd: float):
        self.db = db
        self.register = register
        self.pricing = pricing
        self.ai_monthly_budget_usd = ai_monthly_budget_usd

    def price_call(self, model: str, input_tokens: int, output_tokens: int) -> float | None:
        p = self.pricing.models.get(model)
        if p is None:
            return None
        return round(input_tokens * p.input / 1e6 + output_tokens * p.output / 1e6, 6)

    def record(self, category: str, usd: float | None, *, provider: str | None = None, model: str | None = None,
               agent_id: str | None = None, run_id: str | None = None, task_id: str | None = None,
               strategy_id: str | None = None, opportunity_id: str | None = None,
               input_tokens: int | None = None, output_tokens: int | None = None, note: str | None = None) -> None:
        if category not in CATEGORIES:
            raise ValueError(f"unknown cost category {category!r}")
        self.db.insert_cost(category=category, usd=usd, provider=provider, model=model, agent_id=agent_id,
                            run_id=run_id, task_id=task_id, strategy_id=strategy_id, opportunity_id=opportunity_id,
                            input_tokens=input_tokens, output_tokens=output_tokens, note=note)

    def spend_by_category(self, now: datetime | None = None) -> dict[str, float]:
        start, end = _month_bounds(now or datetime.now(timezone.utc))
        rows = self.db.query("SELECT category, COALESCE(SUM(usd), 0) AS usd FROM cost_events "
                             "WHERE ts >= ? AND ts < ? GROUP BY category", (start, end))
        out = {c: 0.0 for c in CATEGORIES}
        out.update({r["category"]: float(r["usd"]) for r in rows})
        return out

    def ai_spend_month(self, now: datetime | None = None) -> float:
        return self.spend_by_category(now)["ai_inference"]

    def ai_budget_remaining(self, now: datetime | None = None) -> float:
        return round(self.ai_monthly_budget_usd - self.ai_spend_month(now), 6)

    def can_spend_ai(self, estimated_usd: float = 0.0, now: datetime | None = None) -> bool:
        return self.ai_budget_remaining(now) - estimated_usd > 0

    def by_agent(self, now: datetime | None = None) -> list[dict]:
        start, end = _month_bounds(now or datetime.now(timezone.utc))
        return self.db.query(
            "SELECT agent_id, provider, model, COUNT(*) AS calls, COALESCE(SUM(input_tokens),0) AS input_tokens, "
            "COALESCE(SUM(output_tokens),0) AS output_tokens, COALESCE(SUM(usd),0) AS usd FROM cost_events "
            "WHERE category='ai_inference' AND ts >= ? AND ts < ? GROUP BY agent_id, provider, model "
            "ORDER BY usd DESC", (start, end))

    def monthly_report(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        variable = self.spend_by_category(now)
        committed = {c: 0.0 for c in CATEGORIES}
        for item in self.register.recurring:
            if item.status == "active":
                committed[item.category] += item.usd_month
        return {
            "month": now.strftime("%Y-%m"),
            "variable_spend": variable,
            "committed_recurring": committed,
            "total_usd": round(sum(variable.values()) + sum(committed.values()), 4),
            "ai_budget_usd": self.ai_monthly_budget_usd,
            "ai_budget_remaining_usd": self.ai_budget_remaining(now),
            "by_agent": self.by_agent(now),
            "pending_approval": [i.model_dump() for i in self.register.recurring if not i.approved],
        }
