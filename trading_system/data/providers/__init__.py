from .base import (BarProvider, Classification, ProviderInfo, ProviderUnavailable, TIER_ORDER, label_sessions,
                   safe_request_end, standardize)


def get_provider(name: str, **kwargs):
    """Factory for bar providers (provider abstraction, R13.2)."""
    if name == "yahoo":
        from .yahoo import YahooChartProvider
        return YahooChartProvider(**kwargs)
    if name in ("alpaca_iex", "alpaca_sip"):
        from .alpaca import AlpacaBarsProvider
        return AlpacaBarsProvider(feed=name.split("_", 1)[1], **kwargs)
    if name == "synthetic":
        from .synthetic import SyntheticProvider
        return SyntheticProvider(**kwargs)
    raise ValueError(f"unknown provider {name!r}")


__all__ = ["BarProvider", "Classification", "ProviderInfo", "ProviderUnavailable", "TIER_ORDER", "standardize",
           "label_sessions", "safe_request_end",
           "get_provider"]
