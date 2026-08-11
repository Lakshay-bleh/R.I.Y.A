from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolSchema:
    arguments: dict[str, Any] = field(default_factory=dict)

    def add(
        self,
        name: str,
        argument_type: Any = str,
        required: bool = True,
        default: Any = None,
    ):
        if not isinstance(name, str):
            raise TypeError("Schema argument name must be a string.")

        name = name.strip()

        if not name:
            raise ValueError(
                "Schema argument name cannot be empty."
            )

        self.arguments[name] = {
            "type": argument_type,
            "required": required,
            "default": default,
        }

        return self

    def get(self, name: str):
        return self.arguments.get(name)

    def has(self, name: str) -> bool:
        return name in self.arguments

    def names(self) -> list[str]:
        return list(self.arguments.keys())

    def validate(self, values: dict[str, Any]) -> list[str]:
        if not isinstance(values, dict):
            return ["Arguments must be a dictionary."]

        errors = []

        for name, definition in self.arguments.items():
            if (
                definition["required"]
                and name not in values
            ):
                errors.append(
                    f"Missing required argument: {name}"
                )
                continue

            if name not in values:
                continue

            value = values[name]
            expected = definition["type"]

            if (
                expected is not Any
                and not isinstance(value, expected)
            ):
                errors.append(
                    f"Argument '{name}' must be "
                    f"{getattr(expected, '__name__', str(expected))}."
                )

        return errors

    def serialize(self) -> dict:
        result = {}

        for name, definition in self.arguments.items():
            argument_type = definition["type"]

            result[name] = {
                "type": getattr(
                    argument_type,
                    "__name__",
                    str(argument_type),
                ),
                "required": definition["required"],
                "default": definition["default"],
            }

        return result