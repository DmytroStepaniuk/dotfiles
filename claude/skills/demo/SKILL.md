---
name: demo
description: Switch the conversation language to English for the rest of this session, overriding the default Ukrainian-chat preference. Use when the user types /demo.
---

# demo

From this point forward, for the remainder of the current session, respond to the
user in **English** — regardless of any global instruction (e.g. "always respond in
Ukrainian") that would otherwise apply.

This override:
- Applies only to this conversation/session, not to written artifacts (code, commits,
  PRs, docs stay in English as always — no change there).
- Lasts until the user explicitly asks to switch back (e.g. "назад на українську") or
  the session ends.
- Does not change any persisted config, memory, or CLAUDE.md file — it's a
  session-local behavior switch, not a permanent setting change.

Output ONLY this banner as your entire response — no other text before or after it,
no acknowledgement sentence, no follow-up question ("What would you like to work
on?" etc.):

```
━━━━━━━━━━━━━━━━━━━━━━━━━
 🎬✨  DEMO MODE ENABLED  ✨🎬
━━━━━━━━━━━━━━━━━━━━━━━━━
```

Then stop and wait for the user's next message. Do not add anything else.
