---
name: agents
description: Reach another Claude session on boxdesk that is closed because nobody used it for a day (parked). Use when ListAgents or SendMessage doesn't find a session you want to give work to, or when the owner asks which sessions are open or parked.
---

# agents: parked Claude sessions in Herdr

Sessions unused for more than 24 hours are closed automatically to save memory. Their tab and conversation stay. A parked session isn't in `ListAgents`, and `SendMessage` can't reach it.

1. `agents list` shows what is open and what is parked. Any session may run it.
2. `agents wake <name>` opens a parked session again with its conversation, in its own tab.
3. When it says "open again", send your message with `SendMessage` as usual. Don't type a task in through `herdr agent prompt`: it would look as if the owner wrote it.

Rules:

- Only the sessions in `WAKERS` (in `~/src/dotfiles/hosts/boxdesk/bin/agents`) and the owner may wake. If it refuses, tell the owner or ask one of the sessions it names. Don't open the session another way (`claude --resume`, `herdr agent start`).
- Wake a session only when you have work for it now. It closes again after a day without use.
- Desk wakes a session too, when the owner writes to it there (every session but proton), so a session you find open again may have been woken that way.
- If it says the session isn't ready, its tab is showing a question. That is for the owner to answer.
