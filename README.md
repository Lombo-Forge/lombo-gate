<p align="center"><img src="assets/banner.svg" alt="LomboGate" width="100%"></p>

<p align="center">
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/github/license/Lombo-Forge/lombo-gate"></a>
  <a href="https://github.com/Lombo-Forge/lombo-gate/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/Lombo-Forge/lombo-gate/ci.yml?branch=main&label=CI"></a>
  <a href="https://github.com/Lombo-Forge/lombo-gate/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://img.shields.io/github/actions/workflow/status/Lombo-Forge/lombo-gate/codeql.yml?branch=main&label=CodeQL"></a>
  <a href="https://github.com/Lombo-Forge/lombo-gate/releases"><img alt="Release" src="https://img.shields.io/github/v/release/Lombo-Forge/lombo-gate?include_prereleases"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
  <a href="https://ko-fi.com/datlombardo"><img alt="Support on Ko-fi" src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white"></a>
</p>

# LomboGate

Approves small [Seerr](https://github.com/seerr-team/seerr) requests by itself and holds big TV requests for you (movies are not size-checked). Nobody waits for you to approve one season, and twenty seasons do not start downloading without you.

> **Status: early.** It has approved and held requests on a throwaway Seerr and Sonarr, and has run in dry run only on a server in use. The unit tests use fake Seerr and Sonarr servers (Sonarr 4's default quality sizes were checked on a real one). Keep it in dry-run mode until `plan` shows what you expect.

```text
$ lombo-gate plan
would approve request 41 (Alex, Short Show): 1 season(s), about 25 GB
holding request 42 (Sam, Long Show): 12 seasons (limit 5) and about 640 GB (limit 125)
left waiting request 43 (Kim, TMDB 603): 4K requests are the admin's to approve
```

## Contents

- [What it does and does not do](#what-it-does-and-does-not-do)
- [Install in a minute](#install-in-a-minute)
- [Commands](#commands)
- [Settings](#settings)
- [What stays the same in 1.x](#what-stays-the-same-in-1x)
- [What is not verified](#what-is-not-verified)
- [FAQ](#faq)
- [Go further](#go-further)
- [Contributing and licence](#contributing-and-licence)

## What it does and does not do

Every round (each minute by default) it looks at the requests waiting in Seerr:

| Request | What happens |
|---|---|
| TV within both limits | Approved |
| TV with more seasons than `MAX_SEASONS`, or an estimate over `MAX_GB` | Left waiting; you get one alert |
| TV whose size cannot be estimated | Left waiting; you get one alert |
| Movie | Approved (movies are not size-checked) |
| Anything 4K | Left waiting |
| A title TMDB marks adult, or a TV show on your block lists | Declined in Seerr; you get one alert (an admin's own request is held instead) |
| An NC-17 / X / XXX rating, an explicit TMDB keyword, or junk metadata | Left waiting; you get one alert |
| Anything, while the media disk has less than `MIN_FREE_GB` free | Left waiting; one alert when the pause starts and one when it ends |

You approve or decline held requests in Seerr as usual. It never deletes anything.

**Content rules** (`CONTENT_RULES`, on by default) read each title's details from Seerr. A hold needs a strong signal
(a rating above, an explicit keyword, no details at all) or two weak ones (a mild keyword, junk metadata, an almost unknown
title), so mainstream films pass. The keyword lists and thresholds are in `src/lombo_gate/content.py`. The TV block lists
(`BLOCK_TV_NAMES`, `BLOCK_TV_EXACT`, `BLOCK_TV_GENRES`) are empty unless you set them, for example to decline recurring
wrestling, daily game shows or news.

**Low-space pause** (off unless `SPACE_PATH` is set): mount the disk your media lands on read-only and point
`SPACE_PATH` at it. Below `MIN_FREE_GB` free nothing is approved or declined; approvals start again `RESUME_MARGIN_GB`
above it, so they do not switch on and off. Downloads already running are not touched.

The size is a rough guess: episodes x episode length x the preferred size per minute that Sonarr holds for one quality (or `MB_PER_MIN`, 60, if Sonarr sets none). It does not know which quality profile a request will use. An announced season with no episodes yet counts as nothing.

## Install in a minute

**First, in Seerr, turn off auto-approve** for the people the limits should apply to, and for new users. Seerr approves their requests instantly otherwise, before this app can see them.

1. Copy `.env.example` to `.env` and fill in the Seerr and Sonarr URLs and API keys.
2. Start it:
   ```sh
   docker compose -f compose.example.yaml up -d
   docker compose -f compose.example.yaml exec lombo-gate lombo-gate doctor
   ```

`doctor` names anyone who still has auto-approve. It starts in dry-run mode: run `lombo-gate plan`, then set `LOMBO_GATE_DRY_RUN=false` when you are happy. While it is stopped or in dry run, requests simply wait.

## Commands

| Command | What it does |
|---|---|
| `lombo-gate doctor` | Checks settings, Seerr, Sonarr and who bypasses the gate. Exit code 1 if anything fails. |
| `lombo-gate plan` | Shows what would happen to each waiting request. Never changes anything. |
| `lombo-gate run [--loop]` | Does it. `--loop` repeats every `LOMBO_GATE_INTERVAL_SECONDS`. |

## Settings

Everything is an environment variable, listed with defaults in [.env.example](.env.example).

## What stays the same in 1.x

The command names and their options, the `LOMBO_GATE_*` setting names and what they mean will not change in 1.x. New commands, settings and fields can be added, and a new setting has a default that
keeps the old behaviour. Something that has to go is named in the release notes of the release before it is removed.

## What is not verified

On a throwaway Seerr 3.5.1 with real Sonarr and Radarr it approved and held requests as designed. On the server in use it
has only run in dry run: for 10 requests its answer matched what happened (it would approve each one that was approved, and it
held the one show of 6 seasons over the limit of 5). Since 2026-12-01 it runs there for real (0.2.0, not dry run). On 2026-12-03 it declined a request for a show on
the TV block list and held an NC-17 film on the content rules, and both Discord alerts arrived. It has not yet approved a
request there.

- Approving for real on a server in use.
- 4K requests and Seerr versions other than 3.5.1.
- The content rules and the low-space pause (added in 0.2.0) are tested against the fake servers, with trimmed real
  Seerr title details as fixtures; the same rules decide requests on a server in use, in the app they come from. The decline call
  (`POST /api/v1/request/{id}/decline`, no body) has worked on that server.

## FAQ

**What if Sonarr is down?** TV requests wait and are tried again. Movies are still approved.

**Which key does it need?** Seerr's API key, which has full control of Seerr. Keep `.env` private.

**Can it approve something I would not want?** Yes: anything within the limits that the content rules pass, and
every non-4K movie they pass. The rules catch what TMDB tags; a title with no tags and an ordinary rating passes.

## Go further

The quick start above is the whole app; nothing here is needed to use it. When you want more:

- **Tune it:** every setting is in [Settings](#settings) and [.env.example](.env.example).
- **Change what it does:** open this repository in a coding agent and ask for the change; its `adapt` skill
  (`.claude/skills/adapt/`) keeps the safety checks in place. How the code is laid out: [docs/architecture.md](docs/architecture.md).
- **Wire it into a whole server**, next to the other Lombo-Forge apps, the way the author's is:
  [the map](https://github.com/Lombo-Forge/lombo/blob/main/docs/integrate.md).

## Contributing and licence

Contribution, security and conduct rules come from the [Lombo-Forge organisation](https://github.com/Lombo-Forge/.github). Licensed under [GPL-3.0](LICENSE). Credits are in [NOTICE.md](NOTICE.md). Not affiliated with or endorsed by the Seerr, Sonarr or Jellyfin projects.
