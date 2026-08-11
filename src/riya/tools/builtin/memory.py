"""
RIYA built-in Memory Tool.

v0.8.28 exposes the existing RIYA memory subsystem through
the RIYA Tool Framework.

This module is an adapter. It does not reimplement the memory
storage/search system.
"""

from __future__ import annotations

from typing import Any

from riya.tools.definition import Tool

from riya.memory.manager import MemoryManager
from riya.memory.models import MemoryType


class MemoryTool:
    """
    Public Tool Framework interface to RIYA memory.

    The underlying MemoryManager remains responsible for storage,
    retrieval, search, ranking and persistence.
    """

    def __init__(
        self,
        manager: MemoryManager | None = None,
    ):
        self.manager = (
            manager
            if manager is not None
            else MemoryManager()
        )

    # ============================================================
    # STORE
    # ============================================================

    def store(
        self,
        text: str,
        memory_type: MemoryType | str = MemoryType.FACT,
        importance: int = 0,
        tags: list[str] | None = None,
        expires_in=None,
    ):
        """
        Store a memory.
        """

        self._validate_text(text)

        return self.manager.remember(
            text,
            memory_type=memory_type,
            importance=importance,
            tags=tags,
            expires_in=expires_in,
        )

    # ============================================================
    # GET
    # ============================================================

    def get(
        self,
        memory_id: str,
    ):
        """
        Retrieve one memory by ID.
        """

        self._validate_id(memory_id)

        return self.manager.get(memory_id)

    # ============================================================
    # EXISTS
    # ============================================================

    def exists(
        self,
        memory_id: str,
    ) -> bool:
        """
        Check whether a memory exists.
        """

        self._validate_id(memory_id)

        return self.manager.get(memory_id) is not None

    # ============================================================
    # SEARCH
    # ============================================================

    def search(
        self,
        query: str,
        memory_type: MemoryType | str | None = None,
        tags: list[str] | None = None,
        min_importance: int | None = None,
    ):
        """
        Search memories.
        """

        self._validate_text(
            query,
            field="query",
        )

        return self.manager.search(
            query,
            memory_type=memory_type,
            tags=tags,
            min_importance=min_importance,
        )

    # ============================================================
    # SIMILAR
    # ============================================================

    def similar(
        self,
        text: str,
        memory_type: MemoryType | str | None = None,
        tags: list[str] | None = None,
    ):
        """
        Find memories similar to supplied text.
        """

        self._validate_text(
            text,
            field="text",
        )

        return self.manager.similar(
            text,
            memory_type=memory_type,
            tags=tags,
        )

    # ============================================================
    # LIST
    # ============================================================

    def list(
        self,
        memory_type: MemoryType | str | None = None,
        tags: list[str] | None = None,
        min_importance: int | None = None,
    ):
        """
        List memories with optional filters.
        """

        return self.manager.list(
            memory_type=memory_type,
            tags=tags,
            min_importance=min_importance,
        )

    # ============================================================
    # DELETE
    # ============================================================

    def delete(
        self,
        memory_id: str,
    ) -> bool:
        """
        Delete a memory.
        """

        self._validate_id(memory_id)

        return self.manager.delete(
            memory_id
        )

    # ============================================================
    # COUNT
    # ============================================================

    def count(
        self,
        memory_type: MemoryType | str | None = None,
    ) -> int:
        """
        Count memories.
        """

        return self.manager.count(
            memory_type=memory_type,
        )

    # ============================================================
    # CLEAR
    # ============================================================

    def clear(self) -> int:
        """
        Remove all memories.
        """

        return self.manager.clear()

    # ============================================================
    # TAGS
    # ============================================================

    def tags(self) -> list[str]:
        """
        Return all known memory tags.
        """

        return self.manager.tags()

    # ============================================================
    # ADD TAG
    # ============================================================

    def add_tag(
        self,
        memory_id: str,
        tag: str,
    ):
        """
        Add a tag to a memory.
        """

        self._validate_id(memory_id)
        self._validate_tag(tag)

        return self.manager.add_tag(
            memory_id,
            tag,
        )

    # ============================================================
    # REMOVE TAG
    # ============================================================

    def remove_tag(
        self,
        memory_id: str,
        tag: str,
    ):
        """
        Remove a tag from a memory.
        """

        self._validate_id(memory_id)
        self._validate_tag(tag)

        return self.manager.remove_tag(
            memory_id,
            tag,
        )

    # ============================================================
    # CLEANUP
    # ============================================================

    def cleanup(self) -> int:
        """
        Remove expired memories.
        """

        return self.manager.cleanup()

    # ============================================================
    # CONTEXT
    # ============================================================

    def context(
        self,
        query: str,
        token_budget: int,
        min_score: float = 0.0,
    ):
        """
        Build relevant memory context for an agent.
        """

        self._validate_text(
            query,
            field="query",
        )

        if isinstance(token_budget, bool):
            raise TypeError(
                "token_budget must be an integer."
            )

        if not isinstance(
            token_budget,
            int,
        ):
            raise TypeError(
                "token_budget must be an integer."
            )

        if token_budget < 0:
            raise ValueError(
                "token_budget cannot be negative."
            )

        return self.manager.context(
            query,
            token_budget=token_budget,
            min_score=min_score,
        )

    # ============================================================
    # METADATA
    # ============================================================

    def metadata(
        self,
        memory_id: str,
    ):
        """
        Return metadata associated with a memory.
        """

        memory = self.get(memory_id)

        if memory is None:
            return None

        return getattr(
            memory,
            "metadata",
            {},
        )

    # ============================================================
    # EXPORT
    # ============================================================

    def export(self):
        """
        Export memory data.

        Uses the manager's export method when available.
        """

        exporter = getattr(
            self.manager,
            "export",
            None,
        )

        if exporter is None:
            raise NotImplementedError(
                "MemoryManager does not provide export()."
            )

        return exporter()

    # ============================================================
    # IMPORT
    # ============================================================

    def import_data(
        self,
        data,
    ):
        """
        Import memory data.

        Uses the manager's import_data method when available.
        """

        importer = getattr(
            self.manager,
            "import_data",
            None,
        )

        if importer is None:
            raise NotImplementedError(
                "MemoryManager does not provide import_data()."
            )

        return importer(data)

    # ============================================================
    # INTERNAL VALIDATION
    # ============================================================

    @staticmethod
    def _validate_text(
        value: str,
        field: str = "text",
    ) -> None:
        if not isinstance(value, str):
            raise TypeError(
                f"{field} must be a string."
            )

        if not value.strip():
            raise ValueError(
                f"{field} cannot be empty."
            )

    @staticmethod
    def _validate_id(
        memory_id: str,
    ) -> None:
        if not isinstance(
            memory_id,
            str,
        ):
            raise TypeError(
                "memory_id must be a string."
            )

        if not memory_id.strip():
            raise ValueError(
                "memory_id cannot be empty."
            )

    @staticmethod
    def _validate_tag(
        tag: str,
    ) -> None:
        if not isinstance(
            tag,
            str,
        ):
            raise TypeError(
                "tag must be a string."
            )

        if not tag.strip():
            raise ValueError(
                "tag cannot be empty."
            )


# ======================================================================
# TOOL METADATA
# ======================================================================


def _make_tool(
    name: str,
    description: str,
    handler,
    capabilities: list[str],
    tags: list[str],
    risk: str = "safe",
) -> Tool:
    """
    Construct a RIYA Tool with consistent memory metadata.
    """

    return Tool(
        name=name,
        description=description,
        handler=handler,
        metadata={
            "version": "1.0.0",
            "author": "RIYA",
            "category": "memory",
            "tags": [
                "builtin",
                "memory",
                *tags,
            ],
            "capabilities": capabilities,
            "risk": risk,
        },
    )


# ======================================================================
# TOOL FACTORY
# ======================================================================


def create_memory_tools(
    manager: MemoryManager | None = None,
) -> list[Tool]:
    """
    Create the complete public v0.8.28 Memory Tool surface.
    """

    memory = MemoryTool(
        manager=manager,
    )

    return [
        # ============================================================
        # STORE
        # ============================================================

        _make_tool(
            "memory.store",
            "Store a memory.",
            memory.store,
            ["write"],
            ["store"],
            "moderate",
        ),

        # ============================================================
        # GET
        # ============================================================

        _make_tool(
            "memory.get",
            "Retrieve a memory by ID.",
            memory.get,
            ["read", "inspect"],
            ["get"],
        ),

        # ============================================================
        # EXISTS
        # ============================================================

        _make_tool(
            "memory.exists",
            "Check whether a memory exists.",
            memory.exists,
            ["read", "inspect"],
            ["exists"],
        ),

        # ============================================================
        # SEARCH
        # ============================================================

        _make_tool(
            "memory.search",
            "Search stored memories.",
            memory.search,
            ["read", "search"],
            ["search"],
        ),

        # ============================================================
        # SIMILAR
        # ============================================================

        _make_tool(
            "memory.similar",
            "Find memories similar to supplied text.",
            memory.similar,
            ["read", "search"],
            ["similar"],
        ),

        # ============================================================
        # LIST
        # ============================================================

        _make_tool(
            "memory.list",
            "List stored memories.",
            memory.list,
            ["read", "list"],
            ["list"],
        ),

        # ============================================================
        # DELETE
        # ============================================================

        _make_tool(
            "memory.delete",
            "Delete a stored memory.",
            memory.delete,
            ["delete", "write"],
            ["delete"],
            "dangerous",
        ),

        # ============================================================
        # COUNT
        # ============================================================

        _make_tool(
            "memory.count",
            "Count stored memories.",
            memory.count,
            ["read", "inspect"],
            ["count"],
        ),

        # ============================================================
        # CLEAR
        # ============================================================

        _make_tool(
            "memory.clear",
            "Clear all stored memories.",
            memory.clear,
            ["delete", "write"],
            ["clear"],
            "dangerous",
        ),

        # ============================================================
        # TAGS
        # ============================================================

        _make_tool(
            "memory.tags",
            "List known memory tags.",
            memory.tags,
            ["read", "list"],
            ["tags"],
        ),

        # ============================================================
        # ADD TAG
        # ============================================================

        _make_tool(
            "memory.add_tag",
            "Add a tag to a memory.",
            memory.add_tag,
            ["write"],
            ["tags"],
            "low",
        ),

        # ============================================================
        # REMOVE TAG
        # ============================================================

        _make_tool(
            "memory.remove_tag",
            "Remove a tag from a memory.",
            memory.remove_tag,
            ["write"],
            ["tags"],
            "low",
        ),

        # ============================================================
        # CLEANUP
        # ============================================================

        _make_tool(
            "memory.cleanup",
            "Remove expired memories.",
            memory.cleanup,
            ["delete", "write"],
            ["cleanup"],
            "moderate",
        ),

        # ============================================================
        # CONTEXT
        # ============================================================

        _make_tool(
            "memory.context",
            "Build relevant memory context for an agent.",
            memory.context,
            ["read", "search"],
            ["context", "agent"],
        ),

        # ============================================================
        # METADATA
        # ============================================================

        _make_tool(
            "memory.metadata",
            "Get metadata for a memory.",
            memory.metadata,
            ["read", "inspect"],
            ["metadata"],
        ),

        # ============================================================
        # EXPORT
        # ============================================================

        _make_tool(
            "memory.export",
            "Export stored memories.",
            memory.export,
            ["read"],
            ["export"],
        ),

        # ============================================================
        # IMPORT
        # ============================================================

        _make_tool(
            "memory.import",
            "Import memory data.",
            memory.import_data,
            ["write"],
            ["import"],
            "moderate",
        ),
    ]