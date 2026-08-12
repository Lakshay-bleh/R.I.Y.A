from dataclasses import asdict
from pathlib import Path

from riya.ai.api import (
    get_model_service,
    get_registry,
    get_storage,
    get_cache,
    get_manager,
)


def _resolve_model(name, registry, storage):
    try:
        return registry.get(name)
    except KeyError:
        return storage.get(name)


def _register_storage_model(name, registry, storage):
    try:
        model = storage.get(name)
    except Exception:
        return None

    if model is None:
        return None

    try:
        registry.register(model)
    except ValueError:
        pass

    return model


def _show_usage():
    print(
        """
Usage:
  model list
  model search <query>
  model info <name>
  model load <name>
  model unload
  model use <name>
  model remove <name>
  model store <path> [name]
  model download <url> [name]
  model cache <path> <name>
"""
    )


def _search_models(storage, registry, query: str):
    query = query.lower()
    candidates = {model.name: model for model in storage.list_models()}

    for model in registry.list():
        candidates.setdefault(model.name, model)

    return [m for m in candidates.values() if query in m.name.lower()]


def model_command(args):
    service = get_model_service()
    registry = get_registry()
    storage = get_storage()
    cache = get_cache()

    if not args:
        _show_usage()
        return

    action = args[0].lower()

    if action == "list":
        models = storage.list_models()

        if not models:
            print("No models found.")
            return

        for model in models:
            loaded = " (loaded)" if registry.exists(model.name) else ""
            print(f"{model.name}{loaded} - {model.path}")

        return

    if action == "search":
        if len(args) != 2:
            print("Usage: model search <query>")
            return

        results = _search_models(storage, registry, args[1])

        if not results:
            print("No models found.")
            return

        for model in results:
            loaded = " (loaded)" if registry.exists(model.name) else ""
            print(f"{model.name}{loaded} - {model.path}")

        return

    if action == "info":
        if len(args) != 2:
            print("Usage: model info <name>")
            return

        name = args[1]
        model = _resolve_model(name, registry, storage)

        if model is None:
            print(f"Model not found: {name}")
            return

        try:
            metadata = service.get_model_metadata(name)
        except Exception:
            metadata = None

        print(f"Name: {model.name}")
        print(f"Path: {model.path}")
        print(f"Backend: {model.backend}")
        print(f"Context length: {model.context_length}")
        print("Metadata:")

        if metadata:
            for key, value in asdict(metadata).items():
                print(f"  {key}: {value}")
        else:
            print("  (none)")

        return

    if action in ("load", "use"):
        if len(args) != 2:
            print(f"Usage: model {action} <name>")
            return

        name = args[1]
        model = _resolve_model(name, registry, storage)

        if model is None:
            print(f"Model not found: {name}")
            return

        if not registry.exists(name):
            _register_storage_model(name, registry, storage)

        try:
            get_manager().load(name)
            print(f"Loaded model: {name}")
        except Exception as exc:
            print(f"Could not load model: {exc}")

        return

    if action == "unload":
        if len(args) != 1:
            print("Usage: model unload")
            return

        try:
            get_manager().unload()
            print("Model unloaded.")
        except Exception as exc:
            print(f"Could not unload model: {exc}")

        return

    if action == "remove":
        if len(args) != 2:
            print("Usage: model remove <name>")
            return

        try:
            service.remove(args[1])
            print(f"Removed model {args[1]}")
        except Exception as exc:
            print(f"Could not remove model: {exc}")

        return

    if action == "store":
        if len(args) not in (2, 3):
            print("Usage: model store <path> [name]")
            return

        source = Path(args[1]).expanduser()
        if not source.exists():
            print(f"Source not found: {source}")
            return

        name = args[2] if len(args) == 3 else None

        try:
            model = service.store_model(source, name=name)
            print(f"Stored model: {model.name}")
        except Exception as exc:
            print(f"Could not store model: {exc}")

        return

    if action == "download":
        if len(args) not in (2, 3):
            print("Usage: model download <url> [name]")
            return

        url = args[1]
        name = args[2] if len(args) == 3 else None

        try:
            model = storage.store_from_url(url, name=name)
            print(f"Downloaded model: {model.name}")
        except Exception as exc:
            print(f"Could not download model: {exc}")

        return

    if action == "cache":
        if len(args) != 3:
            print("Usage: model cache <path> <name>")
            return

        source = Path(args[1]).expanduser()
        if not source.exists():
            print(f"Source not found: {source}")
            return

        name = args[2]

        try:
            dest = service.cache_model(name, source)
            print(f"Cached model: {dest}")
        except Exception as exc:
            print(f"Could not cache model: {exc}")

        return

    print(f"Unknown model command: {action}")
    _show_usage()
