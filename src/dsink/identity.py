"""DwarfStar Inkling's identity, and the identities of the two frozen products it must never touch.

Inkling is an independent product derived from a clean snapshot of DwarfStar Q4 v0.2.1 (PROVENANCE.md). Three products
run on the same Mac: production DwarfStar 1.1.1, DwarfStar Q4 and Inkling. Every operating-system, filesystem, network,
editor and agent name Inkling uses is defined here once, next to the values of the two frozen products it must differ
from. ``dsink.paths`` refuses any root that overlaps a frozen product's root (by path components, never by string
prefix), and the isolation tests (tests/test_isolation.py, tests/test_inkling_identity.py) check every pair below.

The frozen products' values are facts recorded for collision checks only. Inkling code may read them to *refuse*
things; it never writes to, executes or imports anything they name.
"""
from __future__ import annotations

import os
import pwd
from pathlib import Path

PRODUCT = "DwarfStar Inkling"
PRODUCT_ID = "dwarfstar-inkling"
VERSION_SCHEME = "independent (0.x); never compared with DwarfStar's version"

# Operating-system identity of the Workstation app
APP_NAME = "DwarfStar Inkling"
APP_BUNDLE = "DwarfStar Inkling.app"
BUNDLE_ID = "local.dwarfstar-inkling.workstation"
EXECUTABLE = "DwarfStarInkling"
WINDOW_AUTOSAVE = "DwarfStarInklingMain"

# Network (loopback only)
MODEL_PORT = 8230
# Reserved for a later loop-research lane (a separate runtime); never bound.
RESEARCH_PORT = 8231
# Inkling M8: the abliterated build, a second model (one model loads at a time; switching is transactional).
SECOND_MODEL_PORT = 8232
MODEL_PORTS = (MODEL_PORT, SECOND_MODEL_PORT)
SERVICE_PORT = 8238
TELEMETRY_PORT = 8239
PORTS = (MODEL_PORT, RESEARCH_PORT, SECOND_MODEL_PORT, SERVICE_PORT, TELEMETRY_PORT)

# Environment, editor, agent and backup namespaces
ENV_PREFIX = "DSINK_"
ZED_PREFIX = "Inkling · "
AGENT_STATE_PREFIX = ".omp-dsink-"     # <workspace>/.omp-dsink-<namespace>-agent
WORKSPACE_STATE_PREFIX = ".dsink-"     # <workspace>/.dsink-<namespace>-{tmp,root}
AGENT_STATE_GLOB = AGENT_STATE_PREFIX + "*-agent"
SERVED_MODEL_ID = "inkling-2-mini"
AGENT_PROVIDER = "dsink-local"
BACKUP_KIND = "DwarfStar Inkling backup"
BACKUP_PRODUCT = PRODUCT_ID
BACKUP_PREFIX = "DwarfStarInkling-Backup-"


def real_home() -> Path:
    """The account's home from the user database, not $HOME, so a redirected HOME cannot hide production roots."""
    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except KeyError:
        return Path.home()


def default_roots(home: Path | None = None) -> dict[str, Path]:
    home = home or Path.home()
    return {
        "code": home / "Developer/DwarfStar-Inkling",
        "assets": home / "AI/DwarfStar-Inkling",
        "data": home / "Library/Application Support/DwarfStar-Inkling",
        "cache": home / "Library/Caches/DwarfStar-Inkling",
        "logs": home / "Library/Logs/DwarfStar-Inkling",
        "app": home / "Applications" / APP_BUNDLE,
    }


class Production:
    """Production DwarfStar 1.1.1: what Inkling must never write, execute, delete or share."""

    NAME = "production DwarfStar"
    VERSION = "1.1.1"
    COMMIT = "7645db7d36692ff119c4e077fab3e3f8944735ba"
    REPOSITORY_SLUGS = ("ethanchenhyland/dwarfstar",)
    BUNDLE_ID = "local.dwarfstar.Workstation"
    APP_BUNDLE = "DwarfStar Workstation.app"
    EXECUTABLE = "DwarfStarWorkstation"
    WINDOW_AUTOSAVE = "DwarfStarWorkstationMain"
    MODEL_PORTS = (8030, 8031, 8032)
    SERVICE_PORT = 8038
    TELEMETRY_PORT = 8039
    PORTS = (*MODEL_PORTS, SERVICE_PORT, TELEMETRY_PORT)
    ENV_PREFIX = "DWARFSTAR_"
    ZED_PREFIX = "DwarfStar "
    AGENT_STATE_GLOB = ".omp-dwarfstar-*-agent"
    WORKSPACE_STATE_PREFIX = ".dwarfstar-"
    BACKUP_KIND = "DwarfStar backup"
    BACKUP_PREFIX = "DwarfStar-Backup-"
    SERVED_MODEL_IDS = ("qwen3.8-flash-next",)
    # The global Oh My Pi install production patched and pinned by hash (acp/omp-patch.json in 1.1.1).
    GLOBAL_AGENT = (".bun/install/global", ".bun/bin/omp")

    @staticmethod
    def roots(home: Path | None = None) -> dict[str, Path]:
        home = home or real_home()
        return {
            "code": home / "Developer/DwarfStar",
            "assets": home / "AI/DwarfStar",
            "data": home / "Library/Application Support/DwarfStar",
            "cache": home / "Library/Caches/DwarfStar",
            "logs": home / "Library/Logs/DwarfStar",
            "app": home / "Applications" / Production.APP_BUNDLE,
            "legacy_app_support": home / "Library/Application Support/DwarfStar Workstation",
            "global_agent": home / Production.GLOBAL_AGENT[0],
            "global_agent_bin": home / Production.GLOBAL_AGENT[1],
        }

    @staticmethod
    def all_roots() -> list[Path]:
        """Production roots under the real home and, when HOME is redirected, under $HOME too."""
        homes = {real_home(), Path.home()}
        return sorted({root for home in homes for root in Production.roots(home).values()})


class Q4:
    """DwarfStar Q4 v0.2.1 (commit 2ac6793), Inkling's source snapshot and a frozen product in its own right: what
    Inkling must never write, execute, delete or share. Values recorded from Q4's own src/dsq4/identity.py and catalog."""

    NAME = "DwarfStar Q4"
    VERSION = "0.2.1"
    COMMIT = "2ac67938b5aadb57bccc290b016cb8035e840f37"
    REPOSITORY_SLUGS = ("ethanchenhyland/dwarfstar-q4",)
    BUNDLE_ID = "local.dwarfstar-q4.workstation"
    APP_BUNDLE = "DwarfStar Q4.app"
    EXECUTABLE = "DwarfStarQ4"
    WINDOW_AUTOSAVE = "DwarfStarQ4Main"
    MODEL_PORTS = (8130, 8131)
    SERVICE_PORT = 8138
    TELEMETRY_PORT = 8139
    PORTS = (*MODEL_PORTS, SERVICE_PORT, TELEMETRY_PORT)
    ENV_PREFIX = "DSQ4_"
    ZED_PREFIX = "Q4 \u00b7 "
    AGENT_STATE_GLOB = ".omp-dsq4-*-agent"
    WORKSPACE_STATE_PREFIX = ".dsq4-"
    BACKUP_KIND = "DwarfStar Q4 backup"
    BACKUP_PRODUCT = "dwarfstar-q4"
    BACKUP_PREFIX = "DwarfStarQ4-Backup-"
    SERVED_MODEL_IDS = ("qwen4-35b-a3b", "qwen4-35b-a3b-abliterated")

    @staticmethod
    def roots(home: Path | None = None) -> dict[str, Path]:
        home = home or real_home()
        return {
            "code": home / "Developer/DwarfStar-Q4",
            "assets": home / "AI/DwarfStar-Q4",
            "data": home / "Library/Application Support/DwarfStar-Q4",
            "cache": home / "Library/Caches/DwarfStar-Q4",
            "logs": home / "Library/Logs/DwarfStar-Q4",
            "app": home / "Applications" / Q4.APP_BUNDLE,
            "webkit_cache": home / "Library/Caches" / Q4.BUNDLE_ID,
        }

    @staticmethod
    def all_roots() -> list[Path]:
        homes = {real_home(), Path.home()}
        return sorted({root for home in homes for root in Q4.roots(home).values()})


# Every frozen product Inkling isolates itself from, in a fixed order.
FROZEN_PRODUCTS = (Production, Q4)
FROZEN_PORTS = tuple(sorted({port for product in FROZEN_PRODUCTS for port in product.PORTS}))
FROZEN_ENV_PREFIXES = tuple(product.ENV_PREFIX for product in FROZEN_PRODUCTS)
FROZEN_ZED_PREFIXES = tuple(product.ZED_PREFIX for product in FROZEN_PRODUCTS)
FROZEN_SERVED_MODEL_IDS = tuple(i for product in FROZEN_PRODUCTS for i in product.SERVED_MODEL_IDS)
FROZEN_BACKUP_KINDS = tuple(product.BACKUP_KIND for product in FROZEN_PRODUCTS)
FROZEN_BACKUP_PREFIXES = tuple(product.BACKUP_PREFIX for product in FROZEN_PRODUCTS)


def frozen_roots() -> list[Path]:
    """Every root of every frozen product, under the real home and under $HOME."""
    return sorted({root for product in FROZEN_PRODUCTS for root in product.all_roots()})


def product_name(product) -> str:
    return getattr(product, "NAME", "production DwarfStar")


class IsolationError(RuntimeError):
    """An Inkling path, port or name would overlap production DwarfStar or DwarfStar Q4."""


def _absolute(path: Path) -> Path:
    path = Path(os.path.abspath(Path(path).expanduser()))
    try:
        return path.resolve()
    except OSError:
        return path


def overlaps_frozen(path: Path) -> Path | None:
    """The frozen-product root (production DwarfStar or DwarfStar Q4) that ``path`` is inside of, or that is inside
    ``path`` (an ancestor such as ~/Library would let writes reach it), else None. Compared by path components after
    resolving symlinks, never by string prefix: ~/AI/DwarfStar-Inkling is a sibling of ~/AI/DwarfStar, not inside it."""
    candidate = _absolute(path)
    for root in frozen_roots():
        target = _absolute(root)
        if candidate == target or candidate.is_relative_to(target) or target.is_relative_to(candidate):
            return root
    return None


def owner_of(root: Path) -> str:
    """Which frozen product a root returned by ``overlaps_frozen`` belongs to."""
    target = _absolute(root)
    for product in FROZEN_PRODUCTS:
        if any(_absolute(r) == target for r in product.all_roots()):
            return product_name(product)
    return "a frozen product"


def require_isolated(path: Path, what: str) -> Path:
    found = overlaps_frozen(path)
    if found is not None:
        raise IsolationError(f"{what} {path} overlaps {owner_of(found)} ({found}); DwarfStar Inkling refuses to use it")
    return Path(path).expanduser()


def require_inkling_port(port: int, what: str = "port") -> int:
    for product in FROZEN_PRODUCTS:
        if int(port) in product.PORTS:
            raise IsolationError(f"{what} {port} is {product_name(product)}'s; DwarfStar Inkling uses "
                                 f"{'/'.join(map(str, MODEL_PORTS))}/{SERVICE_PORT}/{TELEMETRY_PORT}")
    return int(port)


def is_frozen_remote(url: str) -> bool:
    """Whether a Git remote URL names production DwarfStar's or DwarfStar Q4's repository (on GitHub or as a local
    checkout). Inkling never pushes to either."""
    low = url.lower().rstrip("/")
    if low.endswith(".git"):
        low = low[:-4]
    for product in FROZEN_PRODUCTS:
        if any(low.endswith(slug) or (slug + "/") in low for slug in product.REPOSITORY_SLUGS):
            return True
        local = str(_absolute(product.roots()["code"])).lower()
        if low.removeprefix("file://") in (local, local + "/.git"):
            return True
    return False
