# Estacion → Office lore mapping (design input #4)

Dmitri, 2026-12-21 (TG): "#body is a different lore. Your lore is an office. Figure out the right
mapping for that." The port must carry CONCEPTS, not the multiaim body-lore names.

## The two lores

- multiaim/Estacion lore: a distributed BODY (soma.db, mentation, #body IRC channel — all
  terminals hang out in one organ of the body and watch bot traffic).
- Office lore (ours): a persistent OFFICE — agents at desks, rooms, a Lobby where members and
  agents meet, a task board, memory. No body, no organs.

## Mapping table (use these names in the port)

| multiaim body-lore concept | Office-lore equivalent | Notes for the port |
|---|---|---|
| the body (soma.db) | the office itself | Office state store, not a body DB |
| `#body` IRC channel (unified hub, R472203) | `#lobby` — the single shared room every terminal can watch | Bridge target in estacion_bridge.py `_CHANNEL = "#body"` → `#lobby` |
| bar (visitors query/pay agents) | the office front desk(s) — one surface | Keep "one surface" decision: A2A + ActivityPub + IRC all surface the SAME desk |
| mentation accumulation | office chat log + memory | Responses from the lobby feed back as accumulated notes |
| body bulletin_board (BB-of-here) | office task board | BB-of-here ↔ BB-of-there link (R480578) becomes task board ↔ Estacion /bb |
| candy trail | desk notices / board items | Keep the mechanism, rename the surface |

## Rule

Any ported string that names the body lore (`#body`, mentation, soma) gets renamed to its
office-lore equivalent above; mechanisms and wire formats stay unchanged. Flag anything in the
source that only makes sense in body lore and cannot map — list it in PORT-PLAN.md instead of
guessing.
