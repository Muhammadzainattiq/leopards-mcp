"""Configuration for the Leopards Courier MCP server."""

import os

PRODUCTION_URL = "https://merchantapi.leopardscourier.com/api"
STAGING_URL = "https://merchantapistaging.leopardscourier.com/api"

# LEOPARDS_ENV=staging points at the staging API; LEOPARDS_BASE_URL overrides
# both. Production is the default.
_env = os.environ.get("LEOPARDS_ENV", "production").strip().lower()
BASE_URL = os.environ.get(
    "LEOPARDS_BASE_URL", STAGING_URL if _env == "staging" else PRODUCTION_URL
).rstrip("/")
IS_STAGING = "staging" in BASE_URL.lower()

# This server is bring-your-own-credentials: each caller supplies their own
# Leopards API key and password per request, and they are forwarded to
# Leopards unchanged. Nothing is stored server-side.
#
# LEOPARDS_API_KEY / LEOPARDS_API_PASSWORD are an optional fallback for a
# private, single-merchant deployment. Leave them unset on a shared deployment.
DEFAULT_API_KEY = os.environ.get("LEOPARDS_API_KEY", "").strip()
DEFAULT_API_PASSWORD = os.environ.get("LEOPARDS_API_PASSWORD", "").strip()

REQUEST_TIMEOUT = float(os.environ.get("LEOPARDS_TIMEOUT", "30"))

# The guide documents `batchBookPacketsv2` (staging) and `batchBookPacketv2`
# (production), but both return 404 on the live hosts. `batchBookPackets` is
# the route that exists on both (verified 2026-11-28).
BATCH_BOOK_PATH = "batchBookPackets"

# Shipper advice statuses accepted by updateShipperAdvice.
SHIPPER_ADVICE_STATUS = {"RA": "Re-Attempt", "RT": "Return"}
