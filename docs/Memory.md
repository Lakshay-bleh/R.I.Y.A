# Memory

RIYA remembers things between sessions. A memory is a value plus enough
context to decide, later, whether it is still worth surfacing.

Memories live in `~/.riya/memory/memories.json`.

## The record

| Field | Meaning |
|---|---|
| `id` | `mem_` followed by 12 hex characters |
| `type` | one of the six memory types below |
| `value` | what is remembered; any JSON-serialisable value |
| `created_at` | ISO 8601 UTC, never changes |
| `updated_at` | ISO 8601 UTC, moves on every edit |
| `importance` | 0–10, defaults to 0 |
| `tags` | lowercase, de-duplicated, order preserved |
| `metadata` | free-form dictionary |
| `expires_at` | ISO 8601 UTC, or `None` to keep forever |

### Memory types

`fact`, `user_preference`, `conversation`, `task`, `workspace`, `system`.

`MemoryType.PREFERENCE` is an alias for `USER_PREFERENCE`, and
`MemoryType.coerce()` accepts either a member or a string, so
`"preference"`, `"preferences"` and `"user_preference"` all land in the
same place. An unrecognised type raises `ValueError` rather than being
silently stored.

## From the shell

```
memory add RIYA is my AI operating system
memory add I prefer dark mode --type user_preference
memory add deploy on friday --importance 8 --tag work
memory add build is green --expires-in 3600

memory list --tag work --importance 5
memory search riya
memory similar operating system
memory show mem_1a2b3c4d5e6f
memory tag mem_1a2b3c4d5e6f urgent
memory forget mem_1a2b3c4d5e6f
memory cleanup
```

`help memory` documents every action and option.

## From Python

```python
from riya.memory import MemoryManager, MemoryType

manager = MemoryManager()

memory = manager.remember(
    "I use Python every day.",
    MemoryType.FACT,
    importance=7,
    tags=["python"],
)

manager.search("python")          # substring match
manager.similar("python daily")   # wording match
manager.get(memory.id)
manager.update(memory.id, "I use Python and Rust.")
manager.delete(memory.id)
```

For code that does not want to hold a manager, `riya.memory.api`
exposes the same operations as flat functions over a shared instance.

## Searching versus similarity

`search()` is a case-insensitive substring match. It is exact,
predictable and finds nothing when the words differ.

`similar()` compares embeddings, so it matches on overlapping wording:
`"sessions remembers"` finds `"RIYA remembers things between
sessions."` even though that exact phrase never appears. Memories with
nothing in common score zero and are dropped.

Both accept `memory_type`, `tags` and `min_importance` filters, and
both ignore expired memories.

### Embeddings

The default embedder counts tokens, drops stop words and normalises the
result to unit length; similarity is the cosine between two such
vectors. It needs no model, no download and no network, which keeps
`riya.memory` importable anywhere.

It is **lexical, not semantic**: it matches shared words, not shared
meaning, so `car` and `automobile` score zero against each other. When
a real embedding model is available, register it once and every caller
upgrades:

```python
from riya.memory import embeddings

embeddings.set_embedder(my_model.encode)
```

An embedder takes text and returns either a `{token: weight}` mapping
or a sequence of floats.

## Ranking

`rank()` blends three signals into one 0.0–1.0 score:

| Signal | Weight | Meaning |
|---|---|---|
| similarity | 0.60 | how much the memory reads like the query |
| importance | 0.25 | `importance / 10` |
| recency | 0.15 | halves every 7 days since `updated_at` |

Called without a query, similarity has nothing to say, so its weight is
redistributed across the other two rather than dragging every score
toward zero.

`context(query, budget=1000)` uses that ranking to fill a character
budget greedily: it takes the best memory that still fits and keeps
going, so one very long memory cannot crowd out several short useful
ones.

## Expiry and limits

A memory can expire either at an instant (`expires_at`) or after a
delay (`expires_in`, in seconds). Passing both raises `ValueError`.

Expired memories disappear from `get`, `exists`, `list`, `count`,
`search`, `similar` and `tags` immediately, but stay on disk until
`cleanup()` removes them and reports how many went.

`MemoryManager(max_memories=n)` caps the store. When it overflows,
expired records are dropped first, then the lowest importance, with the
oldest `updated_at` losing ties.

## Compatibility

Records written by earlier versions load unchanged — missing
`importance`, `tags`, `metadata` and `expires_at` take their defaults.
A record that cannot be parsed at all is skipped rather than taking the
whole store down with it, and a corrupt or empty file reads as empty.
