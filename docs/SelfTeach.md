# Self-teach: RIYA learns what it could not do

When RIYA fails at something, it does not just report the error. It learns how, by itself, on this computer, and
keeps what it learned. No cloud AI and no other agent are involved: only the local model, the web, the tool forge and
saved skills.

## What happens

1. **Trigger.** A request made by voice, the popup or `riya do` ends unsuccessfully (or the answer was "I can't, no tool fits").
   Declined or held approvals, blocked commands, stop requests and model crashes do not count: the internet cannot fix those.
2. **Say so.** The popup shows "I don't know how yet - let me learn (searching)...".
3. **Learn from the internet.** `web.search` for how to do it, then `web.read` the top two pages.
4. **Understand.** The local model reads the pages and writes ONE plan: a small Python tool (preferred) or a few shell steps.
5. **Make it.** A tool goes through the forge: syntax check, its own `test()` in the sandbox, then registered as `mine.<name>`.
   Shell steps are checked against the never-allowed list first.
6. **Try once.** It runs through the same safety and approvals as any other step. A new or system-changing tool still asks
   (or follows "work on your own" mode). Nothing destructive is run silently.
7. **Keep it.** On success: a skill `taught-<goal>` (see `riya skill list`), the forge tool, a memory note, and an entry in
   `~/.riya/taught.json`. "I learned how to ... - done, and I will remember it."
8. **Or keep the lesson.** On failure the approach and its error are saved as a lesson and the next try is told not to repeat it,
   with a different search. After three tries it says what it tried and what it would need.

## The cap

About 120 seconds and at most 3 tries (`BUDGET_SECONDS`, `MAX_TRIES` in `src/riya/agent/selfteach.py`). The clock is checked
between searches, page reads, model calls and tries; Esc / "Riya stop" ends it too. It runs inside the agent job, so past the
voice time budget it continues in the background and notifies, like any long task. After six dead ends for the same request
within a week it stops searching and just says what is needed.

## The second time

The same request (matched ignoring filler words and the chat context) is answered by the saved skill first: no web, no model, a
second or two. If a saved way fails twice it is forgotten and learned again. The forge tool also stays registered for every later
goal, so a differently worded request can use it too.

## Where things are

- `~/.riya/taught.json` abilities (goal -> skill) and lessons; `~/.riya/skills.json` the skills; `~/.riya/tools/` the tools.
- Delete a mistake: `riya skill delete taught-...`, `riya tools mine` / `forge.delete_tool`.
