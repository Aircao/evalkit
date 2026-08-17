"""Unified component registry.

Borrowed (in simplified form) from Cordis's coeffect model — see
"A Programming Paradigm for Spatiotemporal Composability" (Section 3.2,
Section 5.1). Every pluggable piece of evalkit — a transform, a reference
kind, and in the future a reader / scorer / LayerResolver — is a *component*
with a stable name and a declared *spec*:

  * provides — the capability tags this component installs into the system;
  * requires — the capability tags this component needs a provider for.

The payoff over the old ad-hoc module-level dicts (``TRANSFORM_REGISTRY``,
``REFERENCE_CONSTRUCTORS``) is that a manifest naming something that does
not exist now fails with a typed :class:`ComponentNotFound` at *load time*,
rather than a bare ``KeyError`` deep inside ``build_example`` when the first
row is normalized. The ``provides``/``requires`` tags also give the future
scorer / LayerResolver the same structural contract instead of docstring
back-references.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


class RegistryError(LookupError):
    """Base for component-resolution failures."""


class ComponentNotFound(RegistryError):
    """A named component does not exist in its registry."""


@dataclass(frozen=True)
class Spec:
    """Declared capability contract of a component."""

    provides: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()


@dataclass(frozen=True)
class Component:
    name: str
    fn: Callable
    spec: Spec = field(default_factory=Spec)


class Registry:
    """A name → Component table for one capability namespace."""

    def __init__(self, what: str):
        self._what = what  # human label for error messages, e.g. "transform"
        self._components: dict[str, Component] = {}

    def register(
        self,
        name: str,
        fn: Callable,
        *,
        provides: tuple[str, ...] = (),
        requires: tuple[str, ...] = (),
    ) -> Callable:
        """Register ``fn`` under ``name`` and return it (usable as a decorator)."""
        self._components[name] = Component(name, fn, Spec(tuple(provides), tuple(requires)))
        return fn

    def get(self, name: str) -> Component:
        try:
            return self._components[name]
        except KeyError:
            raise ComponentNotFound(f"unknown {self._what}: {name!r}") from None

    def resolve(self, name: str) -> Callable:
        """Return the callable for ``name``, or a typed error if absent."""
        return self.get(name).fn

    def __contains__(self, name: str) -> bool:
        return name in self._components

    def names(self) -> list[str]:
        return sorted(self._components)

    def providing(self, capability: str) -> list[str]:
        """Names of the components that ``provides`` the given capability tag."""
        return [
            name
            for name, comp in self._components.items()
            if capability in comp.spec.provides
        ]
