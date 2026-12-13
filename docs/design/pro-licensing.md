# Snipux Pro: licensing and gating

Snipux stays free. A few features need a Snipux Pro key, sold through Lemon
Squeezy. There is no trial: a feature is free or it needs a key. All of it
sits behind one switch that is **off**, so nothing changes for anyone until
launch.

## The switch

`snipux/pro/switch.py`: `ENFORCED = False`. While it is off:

- every feature is unlocked (`pro.is_unlocked` is always true);
- no "Pro" badge is drawn and no locked card is shown;
- Settings has no Pro page;
- no request is made: the resident starts no timer, and nothing calls
  `pro/lemonsqueezy.py`.

`SNIPUX_PRO_ENFORCE=1` turns it on for one run, to try the locked side
before launch. The test suite unsets it in `tests/conftest.py`.

## At launch

1. Create the product in Lemon Squeezy, with license keys on and the
   activation limit at **3**. The limit lives there, not in Snipux; the app
   reads "activation limit" in the error and says how to free a computer.
   (The Pro page says "One key works on 3 computers": change that sentence
   too if the limit changes.)
2. Fill in the placeholders in `snipux/pro/shop.py`:
   - `STORE_ID` -- the store's id (Lemon Squeezy, Settings → Stores);
   - `PRODUCT_ID` -- the Pro product's id;
   - `STORE_URL` -- where Buy Pro goes (the checkout link). Today it is the
     GitHub repository.
   With the ids at 0 no key matches, so a build switched on with them unfilled
   refuses every key rather than accepting any product's.
3. Try it with `SNIPUX_PRO_ENFORCE=1` and a real test-mode key: activate,
   Check now, Deactivate, the limit message on a fourth computer.
4. Set `ENFORCED = True`, add the CHANGELOG line, release.

## How a feature is gated

`snipux/pro/features.py` is the registry: feature id -> the name the locked
card says ("<name> is part of Snipux Pro"). A feature not listed is free.
**Moving a feature between Free and Pro is adding or deleting its line
there**; nothing else changes, because every gate asks by id.

| id | Where it is stopped |
|---|---|
| `ai_tool` | `mcp/tools/__init__.py`: every tool call (`ToolBox` `refusal`). Tools are still listed |
| `record_steps` | `app/steps/flow.py` `StepsFlow._start`; tray item and shortcut row badged |
| `close_ups` | `player/closeups/adding.py` (by hand, and Zoom in on clicks), the Zoom effect (`player/effects/editing.py`) |
| `cut_silence` | `player/silence/cutting.py` `CuttingSilence.run` |
| `speed_up` | `player/trimming.py` `mark_faster` (F, Faster from here), the Speed up effect, and a slow stretch set faster than 1x |
| `hide_sensitive_recordings` | `player/hiding/adding.py` `HidingSensitive.start`. Hide sensitive on screenshots stays free |
| `backdrop` | `review/backdropping.py`: the Backdrop button and its options; "Add a backdrop to every new capture" quietly does nothing while locked |
| `instant_replay` | `app/replay/`: Turn on in the tray and Save replay show the card; the buffer itself (`Buffering.start`, at login or from Settings) quietly does not start while locked. Tray item, Settings toggle and shortcut row badged |

A gate is one line where the feature starts:

```python
from snipux.pro import gate

if not gate.allow("instant_replay", some_widget):
    return
```

`allow` is true when the feature is unlocked. When it is locked it shows the
card -- Buy Pro and Enter key -- and returns false. For a badge:
`pro.badge_text(id)` ("Pro" or empty) for a menu row's shortcut column or a
settings row's `badge=`; `pro.badges.attach_badge(button, id)` for a button;
`pro.badges.paint_badge` for a widget that paints itself.

## The key

`pro_licence` in `config.json` (docs/STORAGE.md): the key, the instance id
Lemon Squeezy gave this computer, the computer's name, when Lemon Squeezy last
answered a check, and what it said the last time it said no.

- **Activate** (Settings → Pro): POST `/v1/licenses/activate` with the key and
  the computer's name. The answer's `meta.store_id` and `meta.product_id` must
  match `shop.py`, or the activation is given back (deactivated) and refused.
- **Check**: POST `/v1/licenses/validate` with the key and instance id, at most
  once every 30 days, from the resident in the background -- the first look a
  minute after starting, then every 6 hours whether one is due. Never at
  startup, never blocking.
- **Offline**: an unanswered check changes nothing. The key stays unlocked
  until 60 days after the last answered check, then locks with a notice and a
  line on the card and the Pro page. The next answered check unlocks it.
- **Refused**: a key Lemon Squeezy says is disabled (refunded), expired, not
  found, or for another product locks at the next answered check, with what it
  said. Only an answer locks; a failed request never does.
- **Deactivate** (Settings → Pro): POST `/v1/licenses/deactivate`, freeing this
  computer's place on the key. Kept if Lemon Squeezy cannot be reached, so the
  place is not lost.

`snipux mcp` reads the stored key and never asks the network itself; while
locked every tool call returns an MCP error saying the AI tool needs Snipux Pro.

## Verified, and not

The request and answer shapes are coded to Lemon Squeezy's License API docs
(read 2026-12-12): form-encoded, `Accept: application/json`, `activated` /
`valid` / `deactivated` and `error`, `license_key.status`
(`inactive`/`active`/`expired`/`disabled`), `instance.id`, `meta.store_id` /
`meta.product_id`, 4xx with `error` for failures. The exact HTTP status of each
failure is not documented per endpoint, so the code reads the body first and
treats 404 as "not found". None of it has been tried against the real API.

**Lemon Squeezy's docs say it no longer accepts new sign-ups and shuts down on
March 31, 2027.** Everything that talks to it is `pro/lemonsqueezy.py` (three
functions returning an `Answer`); a different seller needs that file and
`shop.py` replaced, and nothing else.
