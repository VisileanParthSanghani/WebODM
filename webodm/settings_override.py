# Do not touch. This file can be bind-mount replaced
# by docker-compose for customized settings

from webodm.settings import DATABASES, TEMPLATES, DEBUG, REST_FRAMEWORK

# ── Step 1: Persistent DB connections ──────────────────────────────
# Reuse each Postgres connection for up to 60 seconds instead of
# reconnecting on every request. Saves ~10-30 ms per request and
# reduces load on the db container during bursts from RC backend.
DATABASES['default']['CONN_MAX_AGE'] = 60

# ── Step 2: Template cached loader ─────────────────────────────────
# Wraps the default loaders in a cached wrapper so each template is
# parsed once per process lifetime instead of on every render.
# Disabled in DEBUG so devs still see template edits live.
if not DEBUG and TEMPLATES:
    _t = TEMPLATES[0]
    _t['APP_DIRS'] = False
    _t['OPTIONS']['loaders'] = [
        ('django.template.loaders.cached.Loader', [
            'django.template.loaders.filesystem.Loader',
            'django.template.loaders.app_directories.Loader',
        ]),
    ]

# ── Step 3: DRF — drop BrowsableAPIRenderer in prod ────────────────
# BrowsableAPIRenderer renders a full HTML debug page for every API
# response. Not needed in prod, adds ~100 ms + big HTML payload.
if not DEBUG:
    REST_FRAMEWORK['DEFAULT_RENDERER_CLASSES'] = (
        'rest_framework.renderers.JSONRenderer',
    )

# ── Step 4: Session engine → cached_db ─────────────────────────────
# Writes go to Postgres (durable); reads go through Redis (cache miss
# falls back to DB). Eliminates a DB hit on every auth'd request.
SESSION_ENGINE = 'django.contrib.sessions.backends.cached_db'

# ── Step 5: Node optimistic mode ───────────────────────────────────
# Skip periodic "is this node online?" polling. With our single
# registered shared node, there's no need to HTTP-probe it constantly.
NODE_OPTIMISTIC_MODE = True

# ── Step 9: Plugin blacklist (faster boot, less memory) ────────────
PLUGINS_BLACKLIST = [
    'cesiumion',       # 3D viewer (we use Potree in RC)
    'dronedb',         # DroneDB integration (not used)
    'editshortlinks',  # Shortlinks admin (not used)
    'gpslocation',     # GPS picker (not used)
    'hello-world',     # Demo plugin
    'lightning',       # WebODM.net paid processing
    'osm-quickedit',   # OSM editor (not used)
    'posm-gcpi',       # GCP interface (not used)
    'shortlinks',      # Public share links (not used)
    'snapshot',        # Snapshot plugin (not used)
    'tasknotification',# Task notifications (RC has its own)
    'projects-charts', # Admin charts (not used)
    'align-service',   # Alignment service (not used)
    'test',            # Test plugin
    'diagnostic',      # Diagnostic info (rarely used)
]

# ── Opt 3: Direct-to-disk uploads ──────────────────────────────────
# Default handlers include MemoryFileUploadHandler which buffers whole
# uploads in RAM before flushing to disk. For big drone surveys
# (500 images × 10 MB = 5 GB) this doubles RAM per gunicorn worker.
# Use ONLY TemporaryFileUploadHandler — streams directly to disk.
FILE_UPLOAD_HANDLERS = [
    'app.uploadhandler.TemporaryFileUploadHandler',
]
