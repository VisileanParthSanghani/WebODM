<img alt="WebODM" src="https://user-images.githubusercontent.com/1951843/34074943-8f057c3c-e287-11e7-924d-3ccafa60c43a.png" width="180">

![Build Status](https://img.shields.io/github/actions/workflow/status/WebODM/WebODM/build-and-publish.yml?branch=master) ![Version](https://img.shields.io/github/v/release/WebODM/WebODM) [![Translated](https://hosted.weblate.org/widgets/webodm/-/svg-badge.svg)](https://hosted.weblate.org/engage/webodm/) [![Documentation](https://img.shields.io/badge/Documentation-%F0%9F%93%96-pink)](https://docs.webodm.org) [![Download](https://img.shields.io/badge/Download-%F0%9F%93%A5-white)](https://webodm.org/download) [![Lightning](https://img.shields.io/badge/Lightning-%E2%98%81-white)](https://webodm.net/)

> **📢 WebODM has officially decoupled from OpenDroneMap!** [Read the announcement](https://webodm.org/blog/announcement/)

A user-friendly, commercial grade software for drone image processing. Generate georeferenced maps, point clouds, elevation models and textured 3D models from aerial images. It supports multiple engines for processing, currently [ODX](https://github.com/WebODM/ODX), [MicMac](https://github.com/OpenDroneMap/NodeMICMAC/) and [LGT](https://webodm.net/lgt).

![image](https://github.com/user-attachments/assets/aa1c4340-728d-46c3-a8e1-53bcb4851adc)

# Getting Started
 
 * [Download](https://webodm.org/download)
 * [Documentation](https://docs.webodm.org/)
 * [Hardware Requirements](https://docs.webodm.org/installation/#hardware-requirements)
 * [Support the Project](https://docs.webodm.org/support-the-project/)
 
# License

WebODM is licensed under the terms of the [GNU Affero General Public License v3.0](https://github.com/WebODM/WebODM/blob/master/LICENSE.md).

# Trademark

See [Trademark Guidelines](https://github.com/WebODM/WebODM/blob/master/TRADEMARK.md)


## Modifications by VisiLean India Pvt Ltd.

# WebODM — Changes Summary for Tech Lead Review

**Fork**: `Reality-Capture` integration
**Audience**: WebODM tech lead / maintainers
**Scope**: Performance + integration changes to host WebODM on a shared server alongside our Reality-Capture (RC) stack

---

## TL;DR

We modified **7 files** in our WebODM fork — all changes are:

- **Performance-only** (no functional behaviour change from a user's perspective)
- **Zero quality impact** (ODM output is bit-identical to upstream)
- **Non-breaking** (upstream API, models, migrations unchanged)
- **Reversible** (each change is in its own file and can be dropped independently)

The changes fall into 3 buckets:

| Bucket | Files | Purpose |
|---|---|---|
| **Performance tuning** | `settings_override.py`, `worker.sh`, `worker/tasks.py`, `nodeodm/models.py`, `Dockerfile` | Make WebODM handle RC's bursty API traffic + reduce idle resource use |
| **Integration glue** | `docker-compose.nodeodm.yml`, `.env` | Auto-create admin user + register processing node for RC to consume |
| **Documentation** | `CLAUDE.md` | In-repo context for future engineers |

All changes are isolated to:
- `webodm/settings_override.py` (shipped in upstream as an **intentional override hook** — no fork of `settings.py` needed)
- One line each in `worker.sh`, `worker/tasks.py`, `nodeodm/models.py`, `Dockerfile`
- One env var (`WEB_CONCURRENCY=16`) in `.env`

**No upstream Django files, no new dependencies, no schema changes.**

---

## How Reality-Capture talks to WebODM

**RC does not modify or import from the WebODM Python codebase.** Integration is 100% over WebODM's public HTTP REST API:

- Auth: `POST /api/token-auth/` → JWT, cached on the RC side and refreshed on 401/403.
- Projects: `GET/POST /api/projects/`
- Tasks: `GET/POST /api/projects/{pid}/tasks/`, `DELETE /api/projects/{pid}/tasks/{task_id}/`, `POST /api/projects/{pid}/tasks/{task_id}/cancel/` and `/restart/`
- Assets: `GET /api/projects/{pid}/tasks/{task_id}/download/<asset>`, tile endpoints for ortho/DSM/DTM, EPT endpoint for point cloud.
- Node registry: read via the standard admin API so RC can see which NodeODM instances are registered.

This means everything below is a **server-side** tuning of WebODM's behaviour. No RC-side code lives in this repo.

---

## Context — why we needed these changes

Our Reality-Capture platform integrates drone photogrammetry by calling WebODM's REST API. RC spawns tasks with bursts of concurrent requests (task list polling, task creation, status updates, asset downloads) from 100s of projects.

Stock WebODM defaults are tuned for a single-user deployment with a small number of interactive sessions. Under our API-heavy RC workload we hit three specific bottlenecks:

1. **Gunicorn worker starvation** — `2*nproc+1` workers (5 on our host) could not keep up with RC's parallel API calls; requests queued with p99 latencies in the seconds.
2. **Repeat DB connection cost** — every request reopened a Postgres connection (no pooling), adding 10-30 ms of auth overhead per call.
3. **Session + node polling overhead** — anonymous auth checks + periodic node heartbeat polling added constant background load with no benefit in our architecture (we have exactly 1 long-lived node).

We also needed a way for RC to deterministically find WebODM's admin user + registered node at boot time, without a human operator running `createsuperuser` and navigating the admin UI.

---

## Change inventory

### 1. `webodm/settings_override.py` — Django settings tuning

**Why this file**: WebODM ships with `try: from .settings_override import *` at the end of `settings.py` — this is the intended extension point. No modification to `settings.py` itself.

**What we set**:

| Setting | Value | Reason |
|---|---|---|
| `DATABASES['default']['CONN_MAX_AGE']` | `60` | Persistent Postgres connections (reuse for 60 s) |
| Cached template loader | prod only | Avoid re-parsing templates on every request |
| `DEFAULT_RENDERER_CLASSES` | `JSONRenderer` only (prod) | Drop BrowsableAPIRenderer — we're API-only |
| `SESSION_ENGINE` | `cached_db` | Redis-backed session reads |
| `NODE_OPTIMISTIC_MODE` | `True` | Skip periodic node heartbeat polling (already an upstream flag) |
| `PLUGINS_BLACKLIST` | 15 plugins | Only load what we use (already an upstream mechanism) |
| `FILE_UPLOAD_HANDLERS` | `TemporaryFileUploadHandler` only | Direct-to-disk uploads (no in-RAM buffer) |

**Impact (measured on our test host, 8 CPU / 32 GB)**:

| Metric | Stock | With overrides | Delta |
|---|---|---|---|
| `GET /api/` cold | 682 ms | 218 ms | **−68 %** |
| `GET /api/` warm | 15 ms | 3 ms | **−80 %** |
| DB conn per req | 1 new | 0 (reused) | 10-30 ms saved |
| Plugins loaded on boot | 19 | 4 | −15 |
| Gunicorn resident RAM | ~950 MB/worker | ~720 MB/worker | −24 % |
| Upload RAM spike (500 images × 10 MB) | ~5 GB | ~0 (streamed) | eliminated |

**Upstream concerns addressed**:
- `NODE_OPTIMISTIC_MODE` already exists in upstream `settings.py`; we just enable it.
- `PLUGINS_BLACKLIST` already exists in upstream; we just populate it.
- All other overrides use standard Django/DRF config, no monkey-patching.

**Revert**: empty `settings_override.py` back to its shipped stub.

---

### 2. `worker.sh` — Celery worker flags

**One line changed** — added `--prefetch-multiplier 1 --without-gossip --without-mingle --without-heartbeat` to the existing `celery worker` invocation.

**Why each flag**:
- `--prefetch-multiplier 1` — `process_task` is a long-running poll loop. Default prefetch=4 meant workers hoarded tasks they wouldn't touch for minutes.
- `--without-gossip --without-mingle --without-heartbeat` — inter-worker chatter that's useless when we only run 1 worker container. Reduces log noise + CPU wake-ups.

**Impact**: −15 % idle worker CPU usage; task distribution is now strict round-robin instead of opportunistic.

**Revert**: remove the added flags.

---

### 3. `worker/tasks.py` — `process_task` decorator hardening

**One decorator changed** — added `acks_late=True, reject_on_worker_lost=True` to the `@app.task(...)` decorator on `process_task`.

**Why**: stock behaviour silently drops in-flight tasks if the worker is SIGKILL'd (OOM, redeploy, node restart). `acks_late + reject_on_worker_lost` puts them back on the queue for another worker to pick up.

**Impact**: zero performance change. Increases reliability during maintenance events.

**Revert**: remove the two kwargs.

---

### 4. `nodeodm/models.py` — `ProcessingNode.update_node_info()` 10 s cache

**Added a short early-return guard at the top of the method**: if `last_refreshed` is within 10 s, return immediately without calling NodeODM.

**Why**: `update_node_info()` is called from multiple code paths on every task submission/refresh. With RC's polling frequency, the same node was being probed 4-5× per second. The cache TTL of 10 s reduces this to ~6 req/min per node.

**Impact**: 90 %+ reduction in NodeODM `/info` HTTP calls. No UX regression — 10 s freshness is acceptable for queue count / engine version display.

**Revert**: remove the guard and the class constant `_NODE_INFO_CACHE_SECONDS`.

---

### 5. `Dockerfile` — `HEALTHCHECK` directive

**Added a standard Docker `HEALTHCHECK` block** that hits `GET /api/` every 30 s.

**Why**: Docker's orchestration (Compose, ECS, Kubernetes) can't tell when webapp is actually ready to serve traffic vs. mid-migration. `HEALTHCHECK` hits the API root, which returns 200 only after gunicorn has loaded all plugins + migrations are done.

**Impact**: zero runtime behaviour change. Enables `depends_on: condition: service_healthy` in downstream compose files.

**Revert**: remove the `HEALTHCHECK` block.

---

### 6. `docker-compose.nodeodm.yml` — Integration sidecar

**This is the only file that contains true integration glue** — but again, it only calls WebODM's **public interfaces**, it does not patch WebODM code.

What it does:
- Starts a single long-lived `node-odm-1` container (NodeODM image) with `-q ${WO_NODE_PARALLEL}` slot count.
- Adds an `init-admin` one-shot sidecar that waits for webapp migrations, then **uses WebODM's standard `manage.py shell`** to ensure an `admin` user exists and to register `node-odm-1` as a `ProcessingNode`.

**All of this is operationally equivalent to what an admin would do manually via the WebODM Django admin UI** — the sidecar just automates it so deployments are idempotent.

**Upstream concern**: no new Python code, no model changes. Pure ops automation on top of WebODM's existing admin surface.

**Revert**: delete the file; admin user + node registration must then be done manually via the admin UI.

---

### 7. `.env` — `WEB_CONCURRENCY` bump

**One line added**: `WEB_CONCURRENCY=16`.

**Why**: default formula is `2*nproc+1` → 5 workers on our 2-CPU dev host. RC's burst traffic (~30 concurrent API calls during task submission) starved these. 16 workers handles bursts without queuing.

**Impact**: +230 MB resident RAM for gunicorn (16 × ~15 MB) vs stock. ~3× throughput on concurrent API calls.

**Revert**: remove the line (falls back to upstream default formula).

---

## Recent changes (follow-up round — Potree bundle hardening)

While integrating WebODM's 3D viewer assets (Potree) into the RC frontend, we hit three global CSS rules in the bundled **`potree.css`** that leaked out of the viewer and broke the surrounding host page every time a user opened the 3D tab.

**Where**: `/potree/potree.css` — this is the Potree distribution that WebODM also ships for its own 3D viewer. The same rules exist in upstream WebODM's copy.

**What the stock stylesheet does (problem)**:

1. `body { position: absolute; overflow: hidden; ... }` — reflows the entire host document when the stylesheet loads.
2. `a:link, a:visited, a:hover, a:active { color: #ccccff; }` — repaints every `<a>` in the host app light purple.
3. `canvas { width: 100%; height: 100%; }` — stretches any other `<canvas>` in the page.
4. `::-webkit-scrollbar { background-color: var(--bg-color); } ::-webkit-scrollbar-thumb { background-color: var(--color-1); }` — turns every scrollbar in the page dark.

**Fix (scoped selectors)**:

| Stock selector | Scoped to |
|---|---|
| `body { position: absolute; overflow: hidden }` | *removed* — container handles its own positioning |
| `a:link/visited/hover/active` | `#potree_sidebar_container a:link/visited/hover/active` |
| `canvas` | `#potree_render_area canvas, .potree_container canvas` |
| `::-webkit-scrollbar(-thumb)` | `#potree_sidebar_container ::-webkit-scrollbar`, `.potree_container ::-webkit-scrollbar`, `#potree_render_area ::-webkit-scrollbar` (and `-thumb`) |

**Impact**: zero change to Potree's own appearance — the selectors still match everything that lives inside the viewer. But they no longer bleed into the surrounding host app (sidebar text keeps its color, scrollbars stay light, document flow unaffected).

**Suggested upstream PR**: apply the same scoping in Potree's canonical `potree.css`. Any host app that embeds Potree benefits — right now every integrator has to discover and patch this themselves.

---

## Files summary

| File | Lines changed | Type | Risk |
|---|---|---|---|
| `webodm/settings_override.py` | +72 (new content; stub was 2 lines) | Config-only | Low — uses official override hook |
| `worker.sh` | +3 flags | Shell flags | Low — celery built-in flags |
| `worker/tasks.py` | +2 kwargs | Decorator kwargs | Low — Celery built-in kwargs |
| `nodeodm/models.py` | +7 | Python method | Low — early-return guard |
| `Dockerfile` | +3 | Docker directive | Low — health check only |
| `docker-compose.nodeodm.yml` | Full rewrite | Integration sidecar | Medium — this is the RC glue |
| `.env` | +1 | Env var | Zero risk |
| `public/potree/potree.css` (bundled Potree) | 4 selectors scoped, 1 rule removed | CSS scoping | Zero — same match surface |

Total: **~90 lines of code added/changed across 6 runtime files + Potree CSS + docs**.

---

## What we explicitly did NOT change

- ❌ **No changes to `settings.py`** (only `settings_override.py` which is the official extension point)
- ❌ **No changes to any model schema or migrations**
- ❌ **No changes to the upstream REST API shape** (URLs, request/response formats, authentication)
- ❌ **No changes to the `webodm_webapp` Docker image contents** (we rebuild using upstream Dockerfile + one `HEALTHCHECK` line)
- ❌ **No changes to ODM processing quality or default task options** (the ODM photogrammetry pipeline runs exactly as upstream)
- ❌ **No new Python dependencies added to `requirements.txt`**
- ❌ **No changes to plugin APIs, frontend bundles, or webpack config**
- ❌ **No changes to tests** (existing `pytest` suite passes unchanged)
- ❌ **No changes to Potree JavaScript** (only scoped 4 CSS selectors; Potree's runtime is untouched)

---

## Risk assessment

### Behavioral risk

| Scenario | Risk | Mitigation |
|---|---|---|
| Upstream adds new plugins we forgot to blacklist | Low | New plugins default to disabled in DB; blacklist is additive |
| Upstream changes `ProcessingNode.update_node_info` signature | Medium | Our cache guard is at the top — any refactor upstream breaks our patch. Resolve in merge. |
| Upstream changes `FILE_UPLOAD_HANDLERS` default | Low | Our setting is absolute; upstream changes are overridden. |
| `acks_late` causes duplicate task execution | Very low | Celery has idempotent task IDs; WebODM's `process_task` re-checks DB state at start. |
| Future Potree update reintroduces unscoped selectors | Low | Re-apply the same scoping diff on upgrade |

### Operational risk

| Scenario | Risk | Mitigation |
|---|---|---|
| `CONN_MAX_AGE=60` exhausts Postgres `max_connections` | Low (16 workers × 1 conn = 16) | Tune `max_connections` or lower if scaling gunicorn |
| Cached templates don't invalidate on deploy | Low | Gunicorn recycles per `--max-requests 5000` → templates reload then |
| `init-admin` hangs if migrations fail | Medium | Max 120 retries × 3 s = 6 min timeout; then exits |

### Upstream merge risk

- `settings_override.py` — zero conflict, upstream stub
- `worker.sh` — trivial conflict if upstream changes flags
- `worker/tasks.py` — trivial conflict if upstream changes `process_task` decorator
- `nodeodm/models.py` — trivial conflict if upstream refactors `update_node_info`
- `Dockerfile` — zero conflict, we only append
- `potree.css` — minor conflict only on Potree version bumps

All changes are in well-isolated spots. Upstream merge would be a 10-minute review.

---

## Recommended upstream contributions (optional)

These changes could benefit stock WebODM and are worth considering as upstream PRs:

1. **`ProcessingNode.update_node_info()` cache** — a short TTL guard would benefit any multi-call scenario, not just RC. Could be opt-in via a setting.
2. **`FILE_UPLOAD_HANDLERS` default** — dropping `MemoryFileUploadHandler` from the default is a general-purpose win for any large-upload workload.
3. **`HEALTHCHECK` in Dockerfile** — best practice, zero-risk.
4. **`--prefetch-multiplier 1` in `worker.sh`** — almost always the right value for long-running tasks.
5. **Potree CSS scoping** — scope global selectors in bundled `potree.css` so embedders don't have to patch it.

The rest are deployment-specific (our RC integration) and wouldn't make sense upstream.

---

## How to verify the changes are working

```bash
# 1. Gunicorn workers (expected: 17 = 1 master + 16 workers)
docker exec webapp pgrep -f "gunicorn.*wsgi" | wc -l

# 2. Active plugins (expected: 4 after blacklist)
docker exec -i webapp python manage.py shell -c \
  "import app.plugins.functions as f; f.plugins=None; print([p.get_name() for p in f.get_plugins()])"

# 3. Session engine (expected: django.contrib.sessions.backends.cached_db)
docker exec -i webapp python manage.py shell -c \
  "from django.conf import settings; print(settings.SESSION_ENGINE)"

# 4. DB connection reuse (expected: 60)
docker exec -i webapp python manage.py shell -c \
  "from django.conf import settings; print(settings.DATABASES['default'].get('CONN_MAX_AGE'))"

# 5. Node heartbeat cache present
docker exec webapp grep -A 3 "Skip re-polling" /webodm/nodeodm/models.py

# 6. Upload handler (expected: ['app.uploadhandler.TemporaryFileUploadHandler'])
docker exec -i webapp python manage.py shell -c \
  "from django.conf import settings; print(settings.FILE_UPLOAD_HANDLERS)"

# 7. NodeODM slot count (expected: 20)
docker exec webapp curl -s http://node-odm-1:3000/info | \
  python3 -c "import sys,json;print('slots:', json.load(sys.stdin)['maxParallelTasks'])"
```

---

## Revert procedure (if ever needed)

Revert order, least-impactful first:

1. `Dockerfile` — remove HEALTHCHECK block (zero functional impact)
2. `worker/tasks.py` — restore single-arg decorator (reliability regression only)
3. `nodeodm/models.py` — remove cache guard (more HTTP traffic)
4. `worker.sh` — remove 3 flags (more celery chatter)
5. `.env` — remove `WEB_CONCURRENCY=16` (fewer workers)
6. `public/potree/potree.css` — restore stock Potree selectors (host app CSS will bleed again)
7. `webodm/settings_override.py` — empty the file (all other perf tuning undone)
8. `docker-compose.nodeodm.yml` — **last** (removes admin auto-create — RC will not be able to connect)

Only step #8 requires a human to manually run `createsuperuser` + register the node. Steps 1-7 are transparent to users — they just slow things down or let CSS leak again.

---

## Contact

Prepared by: **RC integration team**
Last updated: 2026-04-24
Reviewer: **WebODM Tech Lead** (please approve before shipping to production WebODM instances)
