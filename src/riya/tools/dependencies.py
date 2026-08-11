from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolDependencies:
    values: dict[str, Any] = field(
        default_factory=dict
    )

    def set(self, name: str, value: Any):
        if not isinstance(name, str):
            raise TypeError(
                "Dependency name must be a string."
            )

        name = name.strip()

        if not name:
            raise ValueError(
                "Dependency name cannot be empty."
            )

        self.values[name] = value
        return self

    def get(
        self,
        name: str,
        default: Any = None,
    ):
        return self.values.get(
            name,
            default,
        )

    def require(self, name: str):
        if name not in self.values:
            raise KeyError(
                f"Dependency '{name}' is not registered."
            )

        return self.values[name]

    def has(self, name: str) -> bool:
        return name in self.values

    def remove(self, name: str):
        self.values.pop(name, None)
        return self

    def clear(self):
        self.values.clear()
        return self

    def copy(self):
        return ToolDependencies(
            values=dict(self.values)
        )


class DependencyContainer:
    def __init__(
        self,
        dependencies: ToolDependencies | None = None,
    ):
        self.dependencies = (
            dependencies
            if dependencies is not None
            else ToolDependencies()
        )

    def register(
        self,
        name: str,
        value: Any,
    ):
        self.dependencies.set(
            name,
            value,
        )

        return self

    def resolve(self, name: str):
        return self.dependencies.require(
            name
        )

    def optional(
        self,
        name: str,
        default: Any = None,
    ):
        return self.dependencies.get(
            name,
            default,
        )

    def contains(self, name: str):
        return self.dependencies.has(name)

    def remove(self, name: str):
        self.dependencies.remove(name)
        return self

    def clear(self):
        self.dependencies.clear()
        return self


def inject(
    function: Callable,
    dependencies: DependencyContainer,
):
    if not callable(function):
        raise TypeError(
            "Injected target must be callable."
        )

    def wrapper(*args, **kwargs):
        return function(
            *args,
            **dependencies.dependencies.values,
            **kwargs,
        )

    return wrapper