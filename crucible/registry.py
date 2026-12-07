"""Thread-safe plugin registries for suites, backends, charts, and reasoning toggles."""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from crucible.schema import Suite

T = TypeVar("T")

_LOCK = threading.RLock()
_SUITES: dict[str, Suite | type[Any] | Callable[[], Any]] = {}
_BACKENDS: dict[str, Any] = {}
_CHARTS: dict[str, Any] = {}
_REASONING_TOGGLES: dict[str, Any] = {}


def _instantiate_or_return(entry: Any) -> Any:
    if isinstance(entry, type):
        return entry()
    return entry


def register_suite(name: str) -> Callable[[T], T]:
    """Decorator registering a Suite class or instance under `name`."""

    def decorator(obj: T) -> T:
        with _LOCK:
            _SUITES[name] = obj  # type: ignore[assignment]
        return obj

    return decorator


def register_backend(name: str) -> Callable[[T], T]:
    """Decorator registering a Backend class or factory under `name`."""

    def decorator(obj: T) -> T:
        with _LOCK:
            _BACKENDS[name] = obj
        return obj

    return decorator


def register_chart(name: str) -> Callable[[T], T]:
    """Decorator registering an analysis chart renderer under `name`."""

    def decorator(obj: T) -> T:
        with _LOCK:
            _CHARTS[name] = obj
        return obj

    return decorator


def register_reasoning_toggle(name: str) -> Callable[[T], T]:
    """Decorator registering a reasoning toggle handler under `name`."""

    def decorator(obj: T) -> T:
        with _LOCK:
            _REASONING_TOGGLES[name] = obj
        return obj

    return decorator


def get_suite(name: str) -> Suite:
    """Return a registered Suite instance by name, or raise KeyError."""
    with _LOCK:
        if name not in _SUITES:
            known = ", ".join(sorted(_SUITES)) or "<none>"
            raise KeyError(f"Unknown suite {name!r}. Registered suites: {known}")
        entry = _SUITES[name]
    instance = _instantiate_or_return(entry)
    return instance  # type: ignore[no-any-return]


def list_suites() -> list[str]:
    """Return sorted names of all registered suites."""
    with _LOCK:
        return sorted(_SUITES)


def get_backend(name: str) -> Any:
    """Return a registered Backend instance by name, or raise KeyError."""
    with _LOCK:
        if name not in _BACKENDS:
            known = ", ".join(sorted(_BACKENDS)) or "<none>"
            raise KeyError(f"Unknown backend {name!r}. Registered backends: {known}")
        entry = _BACKENDS[name]
    return _instantiate_or_return(entry)


def list_backends() -> list[str]:
    """Return sorted names of all registered backends."""
    with _LOCK:
        return sorted(_BACKENDS)


def get_chart(name: str) -> Any:
    """Return a registered chart renderer by name, or raise KeyError."""
    with _LOCK:
        if name not in _CHARTS:
            known = ", ".join(sorted(_CHARTS)) or "<none>"
            raise KeyError(f"Unknown chart {name!r}. Registered charts: {known}")
        return _CHARTS[name]


def list_charts() -> list[str]:
    """Return sorted names of all registered charts."""
    with _LOCK:
        return sorted(_CHARTS)


def get_reasoning_toggle(name: str) -> Any:
    """Return a registered reasoning toggle handler by name, or raise KeyError."""
    with _LOCK:
        if name not in _REASONING_TOGGLES:
            known = ", ".join(sorted(_REASONING_TOGGLES)) or "<none>"
            raise KeyError(f"Unknown reasoning toggle {name!r}. Registered toggles: {known}")
        return _REASONING_TOGGLES[name]


def list_reasoning_toggles() -> list[str]:
    """Return sorted names of all registered reasoning toggles."""
    with _LOCK:
        return sorted(_REASONING_TOGGLES)


def load_plugins(root: Path | None = None) -> list[str]:
    """Discover and import suite/backend/toggle plugins from `suites/*/suite.py`."""
    loaded: list[str] = []
    # Ensure built-in plugins are registered
    for builtin in ("crucible.smoke_suite", "crucible.backends", "crucible.reasoning"):
        if builtin not in sys.modules:
            importlib.import_module(builtin)
    importlib.import_module("analysis.charts")

    base = (root or Path.cwd()) / "suites"
    if base.is_dir():
        for suite_file in sorted(base.glob("*/suite.py")):
            mod_name = f"crucible_ext_suite_{suite_file.parent.name}"
            if mod_name in sys.modules:
                continue
            spec = importlib.util.spec_from_file_location(mod_name, suite_file)
            if spec is not None and spec.loader is not None:
                mod = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = mod
                spec.loader.exec_module(mod)
                loaded.append(mod_name)

    try:
        eps = importlib.metadata.entry_points(group="crucible.suites")
        for ep in eps:
            ep.load()
            loaded.append(ep.name)
    except Exception:
        pass
    return loaded


__all__ = [
    "Suite",
    "get_backend",
    "get_chart",
    "get_reasoning_toggle",
    "get_suite",
    "list_backends",
    "list_charts",
    "list_reasoning_toggles",
    "list_suites",
    "load_plugins",
    "register_backend",
    "register_chart",
    "register_reasoning_toggle",
    "register_suite",
]
