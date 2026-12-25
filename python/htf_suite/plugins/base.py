"""Plugin base classes, decorator, and registry.

Third-party packages can expose extensions through the ``htf.plugins`` entry
point group, or users can register decorators directly::

    from htf_suite.plugins import plugin, IndicatorPlugin

    @plugin
    class VwapDeviation(IndicatorPlugin):
        name = "vwap_deviation"
        def compute(self, df, config):
            ...
"""

from __future__ import annotations

import logging
from importlib import metadata
from typing import Any, Dict, List, Optional, Type, Union

import pandas as pd

from ..backtest import Backtest
from ..confluence import ConfluenceScorer
from ..config import Config

logger = logging.getLogger("htf_suite.plugins")


class BasePlugin:
    """Common metadata for every plugin."""

    name: str = "unnamed"
    version: str = "0.1.0"
    description: str = ""

    def __init__(self, **options: Any) -> None:
        self.options = dict(options)

    @classmethod
    def plugin_info(cls) -> Dict[str, str]:
        return {"name": cls.name, "version": cls.version, "description": cls.description, "kind": cls.__name__}


class IndicatorPlugin(BasePlugin):
    """Custom indicator that adds one or more columns to a feature frame."""

    name = "indicator"

    def compute(self, df: pd.DataFrame, config: Config) -> pd.DataFrame:
        """Return a Series/DataFrame aligned to ``df.index`` with new columns."""

        raise NotImplementedError

    def apply(self, df: pd.DataFrame, config: Optional[Config] = None) -> pd.DataFrame:
        cfg = config or Config()
        values = self.compute(df, cfg)
        out = df.copy()
        if isinstance(values, pd.Series):
            out[values.name or self.name] = values.reindex(out.index)
        else:
            for col in values.columns:
                out[col] = values[col].reindex(out.index)
        return out


class ScorerPlugin(ConfluenceScorer):
    """Custom confluence scorer. Override ``compute_factors`` or ``score``."""

    name: str = "scorer"
    version: str = "0.1.0"
    description: str = ""

    @classmethod
    def plugin_info(cls) -> Dict[str, str]:
        return {"name": cls.name, "version": cls.version, "description": cls.description, "kind": "ScorerPlugin"}


class BacktestPlugin(Backtest):
    """Custom backtest engine; override ``run`` while keeping the result shape."""

    name: str = "backtest"
    version: str = "0.1.0"
    description: str = ""

    @classmethod
    def plugin_info(cls) -> Dict[str, str]:
        return {"name": cls.name, "version": cls.version, "description": cls.description, "kind": "BacktestPlugin"}


PluginType = Type[Any]


class PluginRegistry:
    """In-process registry mapping plugin names to classes."""

    def __init__(self) -> None:
        self._plugins: Dict[str, PluginType] = {}
        self._loaded_entry_points = False

    def register(self, plugin_cls: PluginType, name: Optional[str] = None) -> PluginType:
        if not isinstance(plugin_cls, type):
            raise TypeError("only plugin classes can be registered")
        plugin_name = str(name or getattr(plugin_cls, "name", None) or plugin_cls.__name__)
        if not plugin_name or plugin_name == "unnamed":
            plugin_name = plugin_cls.__name__
        # Keep explicit names consistent with the registry key.
        try:
            setattr(plugin_cls, "name", plugin_name)
        except Exception:  # pragma: no cover
            pass
        self._plugins[plugin_name] = plugin_cls
        logger.debug("Registered plugin %s -> %s", plugin_name, plugin_cls)
        return plugin_cls

    def unregister(self, name: str) -> bool:
        return self._plugins.pop(name, None) is not None

    def get(self, name: str) -> PluginType:
        self.load_entry_points()
        if name not in self._plugins:
            raise KeyError(f"plugin {name!r} is not registered; available: {sorted(self._plugins)}")
        return self._plugins[name]

    def all(self) -> Dict[str, PluginType]:
        self.load_entry_points()
        return dict(self._plugins)

    def list(self) -> List[Dict[str, str]]:
        out = []
        for plugin_cls in self.all().values():
            if hasattr(plugin_cls, "plugin_info"):
                out.append(plugin_cls.plugin_info())
            else:
                out.append({"name": getattr(plugin_cls, "name", plugin_cls.__name__), "kind": plugin_cls.__name__})
        return out

    def clear(self) -> None:
        self._plugins.clear()

    def load_entry_points(self, group: str = "htf.plugins", force: bool = False) -> int:
        if self._loaded_entry_points and not force:
            return 0
        self._loaded_entry_points = True
        loaded = 0
        try:
            eps = metadata.entry_points()
            selected = eps.select(group=group) if hasattr(eps, "select") else eps.get(group, [])  # type: ignore[union-attr]
        except Exception as exc:  # pragma: no cover
            logger.debug("entry point discovery failed: %s", exc)
            return 0
        for ep in selected:
            try:
                obj = ep.load()
                target = obj
                if hasattr(obj, "plugin") and not isinstance(obj, type):
                    target = obj.plugin
                if isinstance(target, type):
                    self.register(target)
                    loaded += 1
            except Exception as exc:  # pragma: no cover - depends on third-party packages
                logger.warning("Failed to load plugin entry point %s: %s", getattr(ep, "name", ep), exc)
        return loaded


registry = PluginRegistry()


def plugin(cls: Optional[PluginType] = None, *, name: Optional[str] = None, **options: Any):
    """Class decorator registering a plugin.

    Works as ``@plugin`` or ``@plugin(name="my_scorer")``.
    """

    def decorate(target: PluginType) -> PluginType:
        return registry.register(target, name=name)

    if cls is not None:
        return decorate(cls)
    return decorate


def load_plugins(group: str = "htf.plugins", force: bool = False) -> int:
    return registry.load_entry_points(group=group, force=force)


def get_plugin(name: str) -> PluginType:
    return registry.get(name)


def list_plugins() -> List[Dict[str, str]]:
    return registry.list()


__all__ = [
    "BasePlugin",
    "IndicatorPlugin",
    "ScorerPlugin",
    "BacktestPlugin",
    "PluginRegistry",
    "registry",
    "plugin",
    "load_plugins",
    "get_plugin",
    "list_plugins",
]
