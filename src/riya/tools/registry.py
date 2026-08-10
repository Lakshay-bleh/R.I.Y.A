from riya.tools.definition import Tool


class ToolRegistry:
    """
    Registry containing all available RIYA tools.

    Registration is strict on purpose: registering the same name twice
    is a mistake worth hearing about, so it raises unless replace=True
    is passed deliberately.
    """

    def __init__(self):
        self._tools: dict[str, Tool] = {}

    # ========================================================
    # REGISTRATION
    # ========================================================

    def register(self, tool: Tool, replace: bool = False) -> Tool:
        """Add a tool. Raises if the name is taken and replace is False."""

        if not isinstance(tool, Tool):
            raise TypeError(
                "Expected a Tool instance."
            )

        if tool.name in self._tools and not replace:
            raise ValueError(
                f"Tool '{tool.name}' is already registered."
            )

        self._tools[tool.name] = tool

        return tool

    def register_all(self, tools, replace: bool = False) -> list:
        """Register several tools, all or nothing.

        Validating first means a bad tool halfway through a batch does
        not leave the registry half-populated.
        """

        candidates = list(tools)

        for tool in candidates:
            if not isinstance(tool, Tool):
                raise TypeError(
                    "Expected a Tool instance."
                )

            if tool.name in self._tools and not replace:
                raise ValueError(
                    f"Tool '{tool.name}' is already registered."
                )

        seen = set()

        for tool in candidates:
            if tool.name in seen:
                raise ValueError(
                    f"Duplicate tool name in batch: '{tool.name}'."
                )

            seen.add(tool.name)

        for tool in candidates:
            self._tools[tool.name] = tool

        return candidates

    # ========================================================
    # LOOKUP
    # ========================================================

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def require(self, name: str) -> Tool:
        """Return a tool, or raise KeyError naming what is available."""

        tool = self._tools.get(name)

        if tool is None:
            known = ", ".join(sorted(self._tools)) or "none"

            raise KeyError(
                f"Tool '{name}' is not registered. Registered: {known}"
            )

        return tool

    def exists(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list:
        """Return every registered name, sorted."""

        return sorted(self._tools)

    def list(self, enabled_only: bool = False) -> list:
        """Return every tool, optionally only the enabled ones."""

        tools = list(self._tools.values())

        if enabled_only:
            return [tool for tool in tools if tool.enabled]

        return tools

    def count(self) -> int:
        return len(self._tools)

    # ========================================================
    # DISCOVERY
    # ========================================================

    def find(
        self,
        category=None,
        tag=None,
        capability=None,
        enabled_only: bool = False,
    ) -> list:
        """Find tools by metadata. Filters combine.

        A tool must satisfy every filter given, not just one of them.
        """

        matches = self.list(enabled_only=enabled_only)

        if category is not None:
            matches = [
                tool
                for tool in matches
                if tool.metadata.category == category
            ]

        if tag is not None:
            matches = [
                tool
                for tool in matches
                if tool.metadata.has_tag(tag)
            ]

        if capability is not None:
            matches = [
                tool
                for tool in matches
                if tool.metadata.has_capability(capability)
            ]

        return matches

    def search(self, query: str) -> list:
        """Find tools whose name or description contains query."""

        if not isinstance(query, str):
            raise TypeError(
                "Search queries must be strings."
            )

        needle = query.strip().lower()

        if not needle:
            return []

        return [
            tool
            for tool in self._tools.values()
            if needle in tool.name.lower()
            or needle in tool.description.lower()
        ]

    def categories(self) -> list:
        """Return every category in use, sorted."""

        return sorted(
            {
                tool.metadata.category
                for tool in self._tools.values()
            }
        )

    def tags(self) -> list:
        """Return every tag in use, sorted."""

        seen = set()

        for tool in self._tools.values():
            seen.update(tool.metadata.tags)

        return sorted(seen)

    def capabilities(self) -> list:
        """Return every capability in use, sorted."""

        seen = set()

        for tool in self._tools.values():
            seen.update(tool.metadata.capabilities)

        return sorted(seen)

    # ========================================================
    # REMOVAL
    # ========================================================

    def remove(self, name: str) -> bool:
        if name not in self._tools:
            return False

        del self._tools[name]

        return True

    def clear(self) -> int:
        """Remove every tool. Returns how many went."""

        removed = len(self._tools)

        self._tools = {}

        return removed

    # ========================================================
    # DUNDERS
    # ========================================================

    def __contains__(self, name) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)

    def __iter__(self):
        return iter(self._tools.values())

    def __repr__(self) -> str:
        return f"ToolRegistry(tools={self.count()})"
