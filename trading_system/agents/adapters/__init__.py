class AdapterUnavailable(RuntimeError):
    """An external component cannot run (missing configuration, missing install, owner action needed)."""


class AdapterError(RuntimeError):
    """An external component ran and failed."""
