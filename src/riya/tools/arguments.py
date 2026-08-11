"""
RIYA Tool Arguments.

v0.8.29 introduces structured arguments for RIYA tools.

This module is intentionally independent from Tool schemas.
Schemas are the v0.8.30 layer; arguments are the concrete
runtime values passed to a tool.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


_MISSING = object()


@dataclass
class ToolArgument:
    """
    Definition of one argument accepted by a RIYA tool.

    This describes an argument, but does not define a complete
    tool schema. That belongs to v0.8.30.
    """

    name: str

    type: type | tuple[type, ...] | None = None

    required: bool = True

    default: Any = None

    description: str = ""

    choices: list[Any] | None = None

    nullable: bool = False

    def __post_init__(self):
        self.validate()

    def validate(self) -> bool:
        """Validate the argument definition."""

        if not isinstance(self.name, str):
            raise TypeError(
                "Tool argument name must be a string."
            )

        if not self.name.strip():
            raise ValueError(
                "Tool argument name cannot be empty."
            )

        if not isinstance(self.required, bool):
            raise TypeError(
                "Tool argument required must be a boolean."
            )

        if not isinstance(self.description, str):
            raise TypeError(
                "Tool argument description must be a string."
            )

        if not isinstance(self.nullable, bool):
            raise TypeError(
                "Tool argument nullable must be a boolean."
            )

        if self.choices is not None:
            if not isinstance(self.choices, list):
                raise TypeError(
                    "Tool argument choices must be a list."
                )

        if (
            self.required
            and self.default is not None
            and not self.nullable
        ):
            raise ValueError(
                "A required tool argument cannot have a "
                "default value unless nullable is enabled."
            )

        if self.type is not None:
            if isinstance(self.type, tuple):
                if not self.type:
                    raise ValueError(
                        "Tool argument type tuple cannot be empty."
                    )

                if not all(
                    isinstance(item, type)
                    for item in self.type
                ):
                    raise TypeError(
                        "Tool argument type tuple must contain "
                        "only types."
                    )

            elif not isinstance(self.type, type):
                raise TypeError(
                    "Tool argument type must be a type, "
                    "tuple of types, or None."
                )

        return True

    def has_default(self) -> bool:
        """Return whether this argument has a usable default."""

        return self.default is not None

    def validate_value(
        self,
        value: Any,
    ) -> bool:
        """
        Validate one runtime value against this argument.

        Returns True when valid and raises otherwise.
        """

        if value is None:
            if self.nullable:
                return True

            raise TypeError(
                f"Tool argument '{self.name}' "
                "cannot be None."
            )

        if self.type is not None:
            if not isinstance(
                value,
                self.type,
            ):
                expected = self._type_name()

                raise TypeError(
                    f"Tool argument '{self.name}' "
                    f"must be of type {expected}; "
                    f"got {type(value).__name__}."
                )

        if (
            self.choices is not None
            and value not in self.choices
        ):
            raise ValueError(
                f"Tool argument '{self.name}' "
                f"must be one of {self.choices!r}; "
                f"got {value!r}."
            )

        return True

    def _type_name(self) -> str:
        if self.type is None:
            return "any type"

        if isinstance(self.type, tuple):
            return " or ".join(
                item.__name__
                for item in self.type
            )

        return self.type.__name__

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable description."""

        type_name = None

        if self.type is not None:
            if isinstance(self.type, tuple):
                type_name = [
                    item.__name__
                    for item in self.type
                ]

            else:
                type_name = self.type.__name__

        return {
            "name": self.name,
            "type": type_name,
            "required": self.required,
            "default": self.default,
            "description": self.description,
            "choices": (
                list(self.choices)
                if self.choices is not None
                else None
            ),
            "nullable": self.nullable,
        }

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
    ) -> "ToolArgument":
        """
        Create an argument from a dictionary.

        String type names are intentionally not resolved here.
        v0.8.30 schemas will own type-name resolution.
        """

        if not isinstance(data, dict):
            raise TypeError(
                "Tool argument must be a dictionary."
            )

        return cls(
            name=data.get("name", ""),
            type=None,
            required=data.get(
                "required",
                True,
            ),
            default=data.get(
                "default",
                None,
            ),
            description=data.get(
                "description",
                "",
            ),
            choices=(
                list(data["choices"])
                if data.get("choices") is not None
                else None
            ),
            nullable=data.get(
                "nullable",
                False,
            ),
        )

    def __repr__(self) -> str:
        return (
            "ToolArgument("
            f"name={self.name!r}, "
            f"type={self._type_name()!r}, "
            f"required={self.required!r})"
        )


@dataclass
class ToolArguments:
    """
    Collection of arguments belonging to one tool.

    It provides deterministic definition-time ordering and
    runtime argument validation.
    """

    arguments: list[ToolArgument] = field(
        default_factory=list
    )

    def __post_init__(self):
        self.validate()

    def validate(self) -> bool:
        """Validate the collection."""

        if not isinstance(
            self.arguments,
            list,
        ):
            raise TypeError(
                "Tool arguments must be a list."
            )

        seen = set()

        for argument in self.arguments:
            if not isinstance(
                argument,
                ToolArgument,
            ):
                raise TypeError(
                    "Tool arguments must contain "
                    "ToolArgument instances."
                )

            if argument.name in seen:
                raise ValueError(
                    f"Duplicate tool argument: "
                    f"'{argument.name}'."
                )

            seen.add(argument.name)

        return True

    def add(
        self,
        argument: ToolArgument,
    ) -> ToolArgument:
        """Add one argument."""

        if not isinstance(
            argument,
            ToolArgument,
        ):
            raise TypeError(
                "Expected a ToolArgument instance."
            )

        if self.has(argument.name):
            raise ValueError(
                f"Tool argument '{argument.name}' "
                "is already defined."
            )

        self.arguments.append(argument)

        return argument

    def remove(
        self,
        name: str,
    ) -> bool:
        """Remove an argument by name."""

        for index, argument in enumerate(
            self.arguments
        ):
            if argument.name == name:
                del self.arguments[index]
                return True

        return False

    def get(
        self,
        name: str,
    ) -> ToolArgument | None:
        """Return an argument by name."""

        for argument in self.arguments:
            if argument.name == name:
                return argument

        return None

    def require(
        self,
        name: str,
    ) -> ToolArgument:
        """Return an argument or raise KeyError."""

        argument = self.get(name)

        if argument is None:
            raise KeyError(
                f"Tool argument '{name}' is not defined."
            )

        return argument

    def has(
        self,
        name: str,
    ) -> bool:
        return self.get(name) is not None

    def names(self) -> list[str]:
        """Return argument names in definition order."""

        return [
            argument.name
            for argument in self.arguments
        ]

    def required(self) -> list[ToolArgument]:
        """Return required arguments."""

        return [
            argument
            for argument in self.arguments
            if argument.required
        ]

    def optional(self) -> list[ToolArgument]:
        """Return optional arguments."""

        return [
            argument
            for argument in self.arguments
            if not argument.required
        ]

    def count(self) -> int:
        return len(self.arguments)

    def validate_values(
        self,
        values: dict[str, Any] | None = None,
        *,
        reject_unknown: bool = True,
    ) -> dict[str, Any]:
        """
        Validate runtime keyword arguments.

        Returns a normalized dictionary containing defaults.
        """

        if values is None:
            values = {}

        if not isinstance(values, dict):
            raise TypeError(
                "Tool argument values must be a dictionary."
            )

        known = set(self.names())

        if reject_unknown:
            unknown = set(values) - known

            if unknown:
                names = ", ".join(
                    sorted(unknown)
                )

                raise TypeError(
                    f"Unknown tool argument(s): {names}."
                )

        normalized = {}

        for argument in self.arguments:
            if argument.name in values:
                value = values[argument.name]

                argument.validate_value(
                    value
                )

                normalized[argument.name] = value

                continue

            if argument.required:
                raise TypeError(
                    f"Missing required tool argument "
                    f"'{argument.name}'."
                )

            if argument.has_default():
                normalized[
                    argument.name
                ] = argument.default

        return normalized

    def validate_positional(
        self,
        args: tuple[Any, ...] | list[Any],
        kwargs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Convert positional + keyword values into a normalized
        argument dictionary.

        Arguments are assigned in definition order.
        """

        if not isinstance(
            args,
            (tuple, list),
        ):
            raise TypeError(
                "Positional tool arguments must be a "
                "tuple or list."
            )

        kwargs = {} if kwargs is None else kwargs

        if not isinstance(kwargs, dict):
            raise TypeError(
                "Tool keyword arguments must be a dictionary."
            )

        if len(args) > len(self.arguments):
            raise TypeError(
                f"Tool received {len(args)} positional "
                f"arguments but accepts at most "
                f"{len(self.arguments)}."
            )

        values = dict(kwargs)

        for index, value in enumerate(args):
            argument = self.arguments[index]

            if argument.name in values:
                raise TypeError(
                    f"Tool argument '{argument.name}' "
                    "was provided more than once."
                )

            values[argument.name] = value

        return self.validate_values(values)

    def to_dict(self) -> list[dict[str, Any]]:
        """Serialize all argument definitions."""

        return [
            argument.to_dict()
            for argument in self.arguments
        ]

    @classmethod
    def from_dict(
        cls,
        data: list[dict[str, Any]],
    ) -> "ToolArguments":
        """Create a collection from dictionaries."""

        if not isinstance(data, list):
            raise TypeError(
                "Tool arguments must be a list."
            )

        return cls(
            arguments=[
                ToolArgument.from_dict(item)
                for item in data
            ]
        )

    def __len__(self) -> int:
        return len(self.arguments)

    def __iter__(self):
        return iter(self.arguments)

    def __contains__(
        self,
        name: str,
    ) -> bool:
        return self.has(name)

    def __getitem__(
        self,
        name: str | int,
    ) -> ToolArgument:
        if isinstance(name, int):
            return self.arguments[name]

        return self.require(name)

    def __repr__(self) -> str:
        return (
            f"ToolArguments("
            f"arguments={self.names()!r})"
        )