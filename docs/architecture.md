# How it is built

## Contents

- [The shape](#the-shape)
- [The rules](#the-rules)
- [Safe by default](#safe-by-default)
- [Not built](#not-built)

## The shape

```
Seerr, Sonarr  <--  api.py  -->  cli.py  -->  core.py (decides)
                                    |
                                    +-->  notify.py  -->  your webhook
                                    +-->  content.py (content rules, pure)
                                    +-->  state.py   (which held requests you were told about; paused or not)
```

`core.py` never touches the network, the disk or the clock.

## The rules

- A movie is approved. 4K and unknown kinds are left waiting without an alert.
- A TV request is held when it asks for more than `MAX_SEASONS` seasons **or** its estimate is over `MAX_GB`.
  Exactly at a limit passes.
- No season list means every season except specials.
- Estimate: episodes x runtime (40 minutes if unknown) x Sonarr's preferred MB per minute for `QUALITY`, capped by
  its maximum. A quality with neither ("unlimited") uses `MB_PER_MIN`; a name Sonarr does not know approves no TV.
- A season Seerr does not list, or no episodes at all, means the size is unknown: held.
- If Seerr, Sonarr or one request cannot be read, that request is left waiting and tried again.
- Content rules (`content.py`, pure) come first: a decline (TMDB adult flag, a TV block list) declines the request,
  4K included, unless an admin made it (then it is held). A hold makes a non-4K request wait with one alert; a 4K one
  waits silently, as every 4K request does.
- Low-space pause: with `SPACE_PATH` set, a round below `MIN_FREE_GB` free approves and declines nothing. It resumes
  at `MIN_FREE_GB + RESUME_MARGIN_GB`. The paused flag is in the state file and is saved before its alert is sent, so a
  failed alert never undoes the pause. A path that cannot be read fails the round: nothing is approved.

## Safe by default

- `DRY_RUN` is true until set to false. `plan` and dry run approve nothing, alert nothing and write nothing.
- The only changes it can make are `POST /api/v1/request/{id}/approve` and `/decline`.
- Redirects are refused: urllib would turn the approving POST into a GET that "succeeds".
- A held request is remembered only after its alert was accepted, so a failed webhook is retried.
- Names in alerts cannot ping a chat (`@` is broken up).

## Not built

Size limits for movies. Taking auto-approve away from people while space is low (the doctor names who has it).
