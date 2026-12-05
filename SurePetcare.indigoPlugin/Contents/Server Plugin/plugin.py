#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Sure Petcare Plugin for Indigo Domotics

Talks to Sure Petcare hubs, cat flaps, pets, Pet Feeder Connect and Felaqua
devices through the SurePy library (https://github.com/benleb/surepy).

Design notes
------------
* Everything goes through SurePy's public API (Surepy / SureAPIClient). The
  plugin does not build its own HTTP requests, does not touch SurePy's private
  attributes and does not patch SurePy. The single exception is the hub LED,
  which SurePy has no helper for; it is sent with SureAPIClient.call() so it
  still gets SurePy's authentication, token refresh and timeout handling.
* /me/start is cached by SurePy unless refresh=True is passed, so every poll
  asks for a refresh. Without that the plugin would keep showing the data
  from its very first fetch.
* All SurePy coroutines are run through _api(), which serialises access to the
  shared client and retries transient failures.

Requirements
------------
* Indigo 2024.2.0+ (Server API 3.4) so requirements.txt is installed
  automatically.
"""

import asyncio
import json
import logging
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import indigo

# SurePy is installed by Indigo from requirements.txt. A broken install can show
# up as an ImportError (not installed) or a SyntaxError (a SurePy release that
# needs a newer Python than Indigo ships), so catch both and explain.
try:
    import surepy
    from surepy import Surepy
    from surepy.const import BASE_RESOURCE, PROFILE_INDOOR, PROFILE_OUTDOOR
    from surepy.entities.devices import Feeder, Felaqua, Flap, Hub
    from surepy.entities.pet import Pet
    from surepy.enums import Location
    from surepy.exceptions import (
        SurePetcareAuthenticationError,
        SurePetcareConnectionError,
        SurePetcareError,
    )
    SUREPY_AVAILABLE = True
    SUREPY_ERROR = ""
    SUREPY_VERSION = str(getattr(surepy, "__version__", "unknown"))
except (ImportError, SyntaxError) as _import_error:
    SUREPY_AVAILABLE = False
    SUREPY_ERROR = f"{type(_import_error).__name__}: {_import_error}"
    SUREPY_VERSION = "not available"


# Lock modes (values used by the Sure Petcare API)
LOCK_MODE_UNLOCKED = 0
LOCK_MODE_LOCKED_IN = 1   # pets can come in, but not go out
LOCK_MODE_LOCKED_OUT = 2  # pets can go out, but not come in
LOCK_MODE_LOCKED_ALL = 3  # locked both ways
LOCK_MODE_CURFEW = 4      # flap follows its curfew schedule

LOCK_MODE_NAMES = {
    LOCK_MODE_UNLOCKED: "Unlocked",
    LOCK_MODE_LOCKED_IN: "Locked In",
    LOCK_MODE_LOCKED_OUT: "Locked Out",
    LOCK_MODE_LOCKED_ALL: "Locked Both Ways",
    LOCK_MODE_CURFEW: "Curfew",
}

# Pet location values exposed as the numeric "location" state
PET_LOCATION_UNKNOWN = 0
PET_LOCATION_INSIDE = 1
PET_LOCATION_OUTSIDE = 2

# Hub LED modes (values used by the Sure Petcare API): name, equivalent dimmer %
HUB_LED_MODES = {
    0: ("None", 0),
    4: ("Dim", 50),
    1: ("Bright", 100),
}

# How long after a successful write a poll may not overwrite the same field
# (covers the short window where the server may still return the old value)
WRITE_SETTLE_SECONDS = 5

# Minimum allowed polling interval
MIN_UPDATE_FREQUENCY = 15

# After a rejected login, wait this long before trying again (avoids hammering
# the login endpoint with bad credentials)
AUTH_RETRY_BACKOFF = 300

# Changes requested while a flap is offline are remembered and re-applied when it is seen online again
PENDING_RETRY_SECONDS = 120    # minimum gap between re-send attempts
PENDING_MAX_TRIES = 5          # give up after this many re-sends
PENDING_MAX_AGE = 14 * 86400   # forget a request after two weeks
PENDING_GRACE_SECONDS = 60     # allow for the server lagging behind a write we just made


class ChangeQueued(Exception):
    """Sure Petcare accepted a change but the (offline) flap has not applied it yet."""


# Device type -> (plugin property holding the Sure Petcare id, label)
DEVICE_ID_PROPS = {
    "hubDevice": ("hubId", "hub"),
    "flapDevice": ("flapId", "cat flap"),
    "petDevice": ("petId", "pet"),
    "feederDevice": ("feederId", "feeder"),
    "felaquaDevice": ("felaquaId", "Felaqua"),
    "petHomeDevice": ("petId", "pet"),
}


def _is_network_error(exc: BaseException) -> bool:
    """Return True for transient network/DNS/connection errors.

    These are expected during brief outages (router reboot, ISP blip,
    sleep/wake) and don't warrant a full traceback in the log. SurePy often
    wraps the real network error in its own generic error, so the exception
    chain is followed. aiohttp/aiodns errors are matched by class name so
    there is no hard import of them here.
    """
    network_names = {
        "ClientConnectorError",
        "ClientConnectorDNSError",
        "ClientConnectionError",
        "ClientOSError",
        "ServerDisconnectedError",
        "ServerTimeoutError",
        "DNSError",
    }
    for _ in range(4):
        if exc is None:
            return False
        if SUREPY_AVAILABLE and isinstance(exc, SurePetcareConnectionError):
            return True
        if isinstance(exc, (OSError, asyncio.TimeoutError, ConnectionError)):
            return True
        if type(exc).__name__ in network_names:
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def _describe(exc: BaseException) -> str:
    """Readable one-line description of an exception (SurePy errors often have no message)."""
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _parse_timestamp(value: Any) -> Optional[datetime]:
    """Parse an ISO timestamp from the API into an aware datetime (naive values are taken as UTC)."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


class Plugin(indigo.PluginBase):

    def __init__(self, pluginId, pluginDisplayName, pluginVersion, pluginPrefs):
        super(Plugin, self).__init__(pluginId, pluginDisplayName, pluginVersion, pluginPrefs)

        # self.debug gates indigo.PluginBase.debugLog(); the logger level gates
        # self.logger.debug(). Both follow the "Enable debug logging" preference.
        self._apply_debug(bool(pluginPrefs.get("showDebugInfo", False)))

        try:
            self.update_frequency = max(float(pluginPrefs.get("updateFrequency", 60)), MIN_UPDATE_FREQUENCY)
        except (TypeError, ValueError):
            self.update_frequency = 60.0

        # SurePy client (one account) and its authentication state
        self.surepy_client: Optional["Surepy"] = None
        self._client_account_id: Optional[int] = None
        self.authenticated = False
        self._auth_retry_at = 0.0

        # SurePy keeps shared state (token, caches); only one coroutine at a time
        self._api_lock = threading.RLock()

        # Indigo device registries, keyed by Indigo device id
        self.hub_devices: Dict[int, indigo.Device] = {}
        self.flap_devices: Dict[int, indigo.Device] = {}
        self.pet_devices: Dict[int, indigo.Device] = {}
        self.feeder_devices: Dict[int, indigo.Device] = {}
        self.felaqua_devices: Dict[int, indigo.Device] = {}
        self.pet_home_devices: Dict[int, indigo.Device] = {}

        # (Indigo device id, field) -> time until which polls must not overwrite
        # that field because we have a write in flight / just completed
        self._write_guard: Dict[Tuple[int, str], float] = {}

        # When set (epoch seconds), the poll loop runs early at that time
        self._refresh_at = 0.0

        # Log "network down" / "network back" once on transition, not every poll
        self.network_down = False
        self._poll_failing = False

        # Changes waiting for an offline flap, kept across restarts in the plugin prefs
        self._pending: Dict[str, Dict[str, Any]] = {}
        try:
            loaded = json.loads(pluginPrefs.get("pendingChanges") or "{}")
            if isinstance(loaded, dict):
                self._pending = loaded
        except (TypeError, ValueError):
            self._pending = {}

        # Warn about an unknown hub LED mode only once per value
        self._warned_led_modes = set()

        if SUREPY_AVAILABLE:
            self.logger.info(
                f"{pluginDisplayName} initialized (SurePy {SUREPY_VERSION}, "
                f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro})"
            )
        else:
            self._log_surepy_missing()

    def _log_surepy_missing(self):
        py = f"{sys.version_info.major}.{sys.version_info.minor}"
        self.logger.error("=" * 70)
        self.logger.error("The SurePy library could not be loaded.")
        self.logger.error(f"Details: {SUREPY_ERROR}")
        self.logger.error(f"Indigo is running this plugin with Python {py}.")
        if "SyntaxError" in SUREPY_ERROR:
            self.logger.error(
                "The installed SurePy needs a newer Python than Indigo provides "
                "(SurePy 0.10.0+ needs Python 3.14.2+)."
            )
            self.logger.error(
                "Reinstall the plugin so requirements.txt is processed again; it selects "
                "a SurePy version that matches Indigo's Python."
            )
        else:
            self.logger.error(
                "Dependencies are installed automatically from requirements.txt the first time "
                "the plugin loads (needs internet access; can take a minute or two). "
                "Wait for that to finish, then restart the plugin."
            )
        self.logger.error("=" * 70)

    # ------------------------------------------------------------------
    # Plugin lifecycle
    # ------------------------------------------------------------------

    def startup(self):
        self.logger.info("Sure Petcare plugin starting up")
        if not SUREPY_AVAILABLE:
            self.logger.error("Cannot start: SurePy library not available (see messages above)")

    def shutdown(self):
        self.logger.info("Sure Petcare plugin shutting down")

    def validatePrefsConfigUi(self, valuesDict):
        errors = indigo.Dict()
        try:
            if float(valuesDict.get("updateFrequency", "")) < MIN_UPDATE_FREQUENCY:
                raise ValueError
        except (TypeError, ValueError):
            errors["updateFrequency"] = f"Enter a number of seconds, {MIN_UPDATE_FREQUENCY} or more."
        if len(errors) > 0:
            return (False, valuesDict, errors)
        return (True, valuesDict)

    def closedPrefsConfigUi(self, valuesDict, userCancelled):
        if not userCancelled:
            self.set_debug_logging(bool(valuesDict.get("showDebugInfo", False)))
            try:
                self.update_frequency = max(float(valuesDict.get("updateFrequency", 60)), MIN_UPDATE_FREQUENCY)
            except (TypeError, ValueError):
                pass
        return valuesDict

    def runConcurrentThread(self):
        """Main loop: authenticate if needed, poll, then wait for the next cycle."""
        if not SUREPY_AVAILABLE:
            self.logger.error("Polling thread cannot run: SurePy library not available")
            self.sleep(300)
            return

        try:
            while True:
                if self.surepy_client:
                    if not self.authenticated and time.time() >= self._auth_retry_at:
                        self._authenticate(quiet=True)
                    if self.authenticated:
                        self.update_all_devices()

                # Wait for the next poll, or until an early refresh is requested
                deadline = time.time() + self.update_frequency
                while time.time() < deadline:
                    if self._refresh_at and time.time() >= self._refresh_at:
                        self._refresh_at = 0.0
                        break
                    self.sleep(1)
        except self.StopThread:
            pass

    def _request_refresh(self, delay: float = 3.0):
        """Ask the poll loop to run again soon (e.g. to confirm a write)."""
        self._refresh_at = time.time() + delay

    # ------------------------------------------------------------------
    # SurePy access
    # ------------------------------------------------------------------

    def _api(self, factory: Callable[[], Any], what: str, attempts: int = 1) -> Any:
        """Run a SurePy coroutine from a plain thread and return its result.

        factory is a zero-argument callable that builds a *new* coroutine each
        time, so the call can be retried. Only transient failures (network
        errors and SurePy's generic non-2xx error) are retried, with a short
        back-off. A rejected token is retried once: SurePy has already
        discarded it, so the second try logs in again.
        """
        attempt = 0
        auth_retried = False
        while True:
            attempt += 1
            try:
                with self._api_lock:
                    return asyncio.run(factory())
            except SurePetcareAuthenticationError:
                if auth_retried:
                    raise
                auth_retried = True
                self.logger.debug(f"{what}: token rejected, logging in again")
                attempt -= 1
                continue
            except Exception as exc:  # noqa: BLE001 - classified below
                transient = _is_network_error(exc) or isinstance(exc, SurePetcareError)
                if transient and attempt < attempts:
                    delay = 2 * attempt
                    self.logger.debug(
                        f"{what}: {_describe(exc)} - retrying in {delay}s ({attempt}/{attempts - 1})"
                    )
                    time.sleep(delay)
                    continue
                raise

    def _new_client(self, email: str, password: str, account_id: Optional[int]):
        self.surepy_client = Surepy(email=email, password=password)
        self._client_account_id = account_id
        self.authenticated = False
        self._auth_retry_at = 0.0

    def _authenticate(self, quiet: bool = False) -> bool:
        """Log in with the current client. Updates self.authenticated and the account devices."""
        if not self.surepy_client:
            return False
        try:
            token = self._api(lambda: self.surepy_client.sac.get_token(), "authentication")
            if not token:
                raise SurePetcareAuthenticationError()
            self.authenticated = True
            self.network_down = False
            self.logger.info("Authenticated with Sure Petcare")
            self._set_account_state(True)
            return True
        except SurePetcareAuthenticationError:
            self.authenticated = False
            self._auth_retry_at = time.time() + AUTH_RETRY_BACKOFF
            self.logger.error(
                "Sure Petcare rejected the login. Check the email and password on the Account device "
                f"(will retry in {AUTH_RETRY_BACKOFF // 60} minutes)."
            )
        except Exception as exc:  # noqa: BLE001
            self.authenticated = False
            if _is_network_error(exc):
                if not quiet or not self.network_down:
                    self.logger.warning(
                        f"Could not reach Sure Petcare to log in ({type(exc).__name__}); will retry on the next poll"
                    )
                self.network_down = True
            else:
                self.logger.error(f"Authentication failed: {_describe(exc)}",
                                  exc_info=not isinstance(exc, SurePetcareError))
        self._set_account_state(False)
        return False

    def _set_account_state(self, authenticated: bool):
        for dev in indigo.devices.iter("self.accountDevice"):
            try:
                dev.updateStateOnServer("authenticated", authenticated)
                dev.updateStateImageOnServer(
                    indigo.kStateImageSel.SensorOn if authenticated else indigo.kStateImageSel.SensorOff
                )
            except Exception as exc:  # noqa: BLE001
                self.logger.debug(f"Could not update account device {dev.name}: {exc}")

    def _client_from_account_device(self, account_device_id: Any) -> bool:
        """Make sure self.surepy_client uses the credentials of the given Account device."""
        try:
            account_id = int(account_device_id)
            account_dev = indigo.devices[account_id]
        except (TypeError, ValueError, KeyError):
            return False
        email = account_dev.pluginProps.get("email", "")
        password = account_dev.pluginProps.get("password", "")
        if not email or not password:
            return False
        if self.surepy_client is None or self._client_account_id != account_id:
            self._new_client(email, password, account_id)
        return True

    # ------------------------------------------------------------------
    # Local-write guard (stops a poll from overwriting an optimistic update)
    # ------------------------------------------------------------------

    def _guard_start(self, dev_id: int, field: str):
        self._write_guard[(dev_id, field)] = float("inf")

    def _guard_success(self, dev_id: int, field: str):
        self._write_guard[(dev_id, field)] = time.time() + WRITE_SETTLE_SECONDS

    def _guard_clear(self, dev_id: int, field: str):
        self._write_guard.pop((dev_id, field), None)

    @staticmethod
    def _loc_guard(pet_id: int) -> Tuple[int, str]:
        """Guard key for a pet's location, shared by the pet's lock and Home devices."""
        return (0, f"location:{pet_id}")

    def _guarded(self, dev_id: int, field: str) -> bool:
        return time.time() < self._write_guard.get((dev_id, field), 0.0)

    # ------------------------------------------------------------------
    # Changes waiting for an offline flap
    # ------------------------------------------------------------------

    def _save_pending(self):
        try:
            self.pluginPrefs["pendingChanges"] = json.dumps(self._pending)
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"Could not save pending changes: {exc}")

    def _pending_set(self, key: str, want: Any, label: str, saw_offline: bool = False):
        now = time.time()
        self._pending[key] = {"want": want, "label": label, "since": now, "last": now,
                              "tries": 0, "saw_offline": saw_offline}
        self._save_pending()
        self._refresh_pending_states()

    def _pending_clear(self, key: str, reason: str = ""):
        if self._pending.pop(key, None) is not None:
            if reason:
                self.logger.info(reason)
            self._save_pending()
            self._refresh_pending_states()

    def _refresh_pending_states(self):
        """Show what is waiting for an offline flap in each device's pendingChange state."""
        def text(key):
            item = self._pending.get(key)
            return f"Waiting for flap to come online: {item['label']}" if item and item.get("saw_offline") else ""
        def apply(dev, key):
            new = text(key)
            if dev.states.get("pendingChange") != new:
                dev.updateStateOnServer("pendingChange", new)
            waiting = bool(new)
            if dev.states.get("pendingChangeState") != waiting:
                dev.updateStateOnServer("pendingChangeState", waiting)
        for dev in list(self.pet_devices.values()):
            apply(dev, f"indoor:{self._as_id(dev.pluginProps.get('petId'))}")
        for dev in list(self.flap_devices.values()):
            apply(dev, f"lock:{self._as_id(dev.pluginProps.get('flapId'))}")

    def clear_all_pending(self) -> int:
        """Forget every queued change. Returns how many there were."""
        count = len(self._pending)
        self._pending.clear()
        self._save_pending()
        self._refresh_pending_states()
        return count

    def _process_pending(self, entities):
        """Called after each poll: re-apply queued changes whose flap is back online."""
        now = time.time()
        for key, item in list(self._pending.items()):
            try:
                if now - float(item.get("since", now)) > PENDING_MAX_AGE:
                    self._pending_clear(key)
                    self.logger.warning(f"Dropped the queued change '{item.get('label')}': it was never applied "
                                        f"within {PENDING_MAX_AGE // 86400} days")
                    continue
                kind, _, ident = key.partition(":")
                if kind == "lock":
                    self._pending_lock(key, item, entities, now)
                elif kind == "indoor":
                    self._pending_indoor(key, item, entities, now)
            except Exception as exc:  # noqa: BLE001
                if _is_network_error(exc):
                    self.logger.debug(f"Queued change {key}: network error, will retry: {exc}")
                else:
                    self.logger.error(f"Queued change {key}: {_describe(exc)}", exc_info=not isinstance(exc, SurePetcareError))
        self._save_pending()
        self._refresh_pending_states()

    def _pending_ready(self, key: str, item, now: float, offline: bool, online_mismatch: bool, what: str) -> bool:
        """Common rules: when may a queued change be re-sent?"""
        if offline:
            item["saw_offline"] = True
        if not online_mismatch:
            return False
        if not item.get("saw_offline"):
            # Mismatch on a flap we never saw offline: the setting was changed by someone else
            # (or the server is lagging). Do not fight it.
            if now - float(item["since"]) > PENDING_GRACE_SECONDS:
                self._pending_clear(key, f"No longer waiting to set {what}: it now differs and the flap was online, "
                                         f"so it was probably changed elsewhere")
            return False
        if now - float(item["last"]) < PENDING_RETRY_SECONDS:
            return False
        if int(item["tries"]) >= PENDING_MAX_TRIES:
            self._pending_clear(key)
            self.logger.error(f"Gave up setting {what}: Sure Petcare did not apply it after {PENDING_MAX_TRIES} tries "
                              f"although the flap is online")
            return False
        item["tries"] = int(item["tries"]) + 1
        item["last"] = now
        return True

    def _pending_lock(self, key, item, entities, now):
        flap = entities.get(self._as_id(key.split(":", 1)[1]))
        if not isinstance(flap, Flap):
            self._pending_clear(key)
            return
        want, mode = int(item["want"]), self._flap_lock_mode(flap)
        what = f"{flap.name} to {LOCK_MODE_NAMES.get(want, want)}"
        if mode == want:
            self._pending_clear(key, f"{flap.name} is now {LOCK_MODE_NAMES.get(want, want)} (queued change applied)"
                                if item.get("saw_offline") else "")
            return
        offline = self._status(flap).get("online") is False
        if self._pending_ready(key, item, now, offline, not offline, what):
            self.logger.info(f"{flap.name} is back online - applying the queued change to {LOCK_MODE_NAMES.get(want, want)}")
            self._api(lambda: self._lock_coro(flap.id, want), f"queued lock {flap.name}", attempts=2)

    def _pending_indoor(self, key, item, entities, now):
        pet = entities.get(self._as_id(key.split(":", 1)[1]))
        if not isinstance(pet, Pet) or pet.tag_id is None:
            self._pending_clear(key)
            return
        want_indoor = bool(item["want"])
        profile = PROFILE_INDOOR if want_indoor else PROFILE_OUTDOOR
        label = "indoor only" if want_indoor else "allowed outside"
        wrong = [fid for fid, current in self._tag_profiles(entities).get(pet.tag_id, []) if current != profile]
        if not wrong:
            self._pending_clear(key, f"{pet.name} is now {label} (queued change applied)" if item.get("saw_offline") else "")
            return
        offline = [fid for fid in wrong if self._status(entities[fid]).get("online") is False]
        online = [fid for fid in wrong if fid not in offline]
        if self._pending_ready(key, item, now, bool(offline), bool(online), f"{pet.name} to {label}"):
            names = ", ".join(entities[fid].name for fid in online)
            self.logger.info(f"{names} back online - applying the queued change for {pet.name} ({label})")
            for fid in online:
                self._api(lambda f=fid: self.surepy_client.sac.set_device_tag_profile(f, pet.tag_id, profile),
                          f"queued tag profile {pet.name}@{fid}", attempts=2)

    # ------------------------------------------------------------------
    # Polling
    # ------------------------------------------------------------------

    @staticmethod
    def _raw(entity) -> Dict[str, Any]:
        """The entity's raw API data (SurePy's public raw_data())."""
        try:
            return entity.raw_data() or {}
        except Exception:  # noqa: BLE001
            return {}

    @classmethod
    def _status(cls, entity) -> Dict[str, Any]:
        status = cls._raw(entity).get("status")
        return status if isinstance(status, dict) else {}

    @staticmethod
    def _signal_strength(status: Dict[str, Any]) -> Optional[float]:
        signal = status.get("signal")
        if isinstance(signal, dict):
            try:
                return float(signal.get("device_rssi"))
            except (TypeError, ValueError):
                return None
        return None

    @staticmethod
    def _as_id(value: Any) -> Optional[int]:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def update_all_devices(self, manual: bool = False):
        """Fetch fresh data from Sure Petcare and update every Indigo device."""
        if not self.surepy_client:
            return
        self.logger.debug(f"Polling Sure Petcare ({'manual' if manual else 'scheduled'})")
        try:
            # refresh=True is essential: without it SurePy returns the data from
            # its first fetch for the lifetime of the client.
            entities = self._api(lambda: self.surepy_client.get_entities(refresh=True), "update")
            if not entities:
                raise SurePetcareError("Sure Petcare returned no data")

            for dev in list(self.hub_devices.values()):
                entity = entities.get(self._as_id(dev.pluginProps.get("hubId")))
                if isinstance(entity, Hub):
                    self._update_hub(dev, entity)
            for dev in list(self.flap_devices.values()):
                entity = entities.get(self._as_id(dev.pluginProps.get("flapId")))
                if isinstance(entity, Flap):
                    self._update_flap(dev, entity)
            tag_profiles = self._tag_profiles(entities)
            for dev in list(self.pet_devices.values()):
                entity = entities.get(self._as_id(dev.pluginProps.get("petId")))
                if isinstance(entity, Pet):
                    self._update_pet(dev, entity, tag_profiles)
            for dev in list(self.pet_home_devices.values()):
                entity = entities.get(self._as_id(dev.pluginProps.get("petId")))
                if isinstance(entity, Pet):
                    self._update_pet_home(dev, entity)
            for dev in list(self.feeder_devices.values()):
                entity = entities.get(self._as_id(dev.pluginProps.get("feederId")))
                if isinstance(entity, Feeder):
                    self._update_feeder(dev, entity)
            for dev in list(self.felaqua_devices.values()):
                entity = entities.get(self._as_id(dev.pluginProps.get("felaquaId")))
                if isinstance(entity, Felaqua):
                    self._update_felaqua(dev, entity)

            if self._pending:
                self._process_pending(entities)

            if self.network_down or self._poll_failing:
                self.logger.info("Sure Petcare API reachable again, resuming normal updates")
                self.network_down = False
                self._poll_failing = False
            if not self.authenticated:
                self.authenticated = True
                self._set_account_state(True)

        except SurePetcareAuthenticationError:
            self.authenticated = False
            self._auth_retry_at = time.time() + AUTH_RETRY_BACKOFF
            self._set_account_state(False)
            self.logger.error(
                "Sure Petcare rejected the login. Check the email and password on the Account device."
            )
        except Exception as exc:  # noqa: BLE001
            if _is_network_error(exc):
                # Log once on the transition to "down" and stay quiet until recovery
                if not self.network_down:
                    self.logger.warning(
                        f"Sure Petcare API unreachable ({type(exc).__name__}); will keep retrying every "
                        f"{self.update_frequency:.0f}s. Further messages suppressed until it recovers."
                    )
                    self.network_down = True
                self.logger.debug(f"Network error detail: {exc}")
            elif isinstance(exc, SurePetcareError):
                # The API answered but not with usable data (e.g. a 5xx): quiet after the first message
                if not self._poll_failing:
                    self.logger.warning(
                        f"Sure Petcare did not return usable data ({_describe(exc)}); will keep retrying every "
                        f"{self.update_frequency:.0f}s. Further messages suppressed until it recovers."
                    )
                    self._poll_failing = True
                self.logger.debug(f"Poll failure detail: {_describe(exc)}")
            else:
                self.logger.error(f"Error updating devices: {_describe(exc)}", exc_info=True)

    # -- hub ------------------------------------------------------------

    def _update_hub(self, dev, hub):
        try:
            status = self._status(hub)
            led_mode_num = self._as_id(status.get("led_mode"))
            if led_mode_num in HUB_LED_MODES:
                led_name, brightness = HUB_LED_MODES[led_mode_num]
            else:
                led_name, brightness = "None", 0
                if led_mode_num not in self._warned_led_modes:
                    self._warned_led_modes.add(led_mode_num)
                    self.logger.warning(f"Hub {dev.name} reports unknown LED mode {led_mode_num}; showing it as off")

            updates = [
                {"key": "online", "value": bool(hub.online)},
                {"key": "ledMode", "value": led_name},
            ]
            if not self._guarded(dev.id, "led"):
                updates.append({"key": "brightnessLevel", "value": brightness})
                dev.updateStateOnServer("onOffState", brightness > 0)
                if hub.online:
                    dev.updateStateImageOnServer(
                        indigo.kStateImageSel.DimmerOn if brightness > 0 else indigo.kStateImageSel.DimmerOff
                    )
            if not hub.online:
                dev.updateStateImageOnServer(indigo.kStateImageSel.SensorOff)
            dev.updateStatesOnServer(updates)
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"Error updating hub {dev.name}: {_describe(exc)}", exc_info=True)

    # -- flap -----------------------------------------------------------

    @staticmethod
    def _flap_lock_mode(flap) -> Optional[int]:
        """Current lock mode of a flap (0-4) or None if the API did not report one."""
        locking = (flap.raw_data().get("status") or {}).get("locking")
        if isinstance(locking, dict):
            try:
                return int(locking.get("mode"))
            except (TypeError, ValueError):
                return None
        return None

    @staticmethod
    def _is_locked(dev, mode: int) -> bool:
        """Does this lock mode count as 'locked' for the Indigo lock device?

        The two modes the user mapped to the Lock and Unlock buttons win; any
        other mode counts as locked if it restricts movement.
        """
        try:
            lock_mode = int(dev.pluginProps.get("lockModeForLock", LOCK_MODE_LOCKED_IN))
            unlock_mode = int(dev.pluginProps.get("lockModeForUnlock", LOCK_MODE_UNLOCKED))
        except (TypeError, ValueError):
            lock_mode, unlock_mode = LOCK_MODE_LOCKED_IN, LOCK_MODE_UNLOCKED
        if mode == lock_mode:
            return True
        if mode == unlock_mode:
            return False
        return mode in (LOCK_MODE_LOCKED_IN, LOCK_MODE_LOCKED_OUT, LOCK_MODE_LOCKED_ALL)

    def _apply_flap_lock_states(self, dev, mode: int):
        is_locked = self._is_locked(dev, mode)
        dev.updateStatesOnServer([
            {"key": "lockMode", "value": mode},
            {"key": "lockModeText", "value": LOCK_MODE_NAMES.get(mode, f"Mode {mode}")},
        ])
        dev.updateStateOnServer("onOffState", is_locked)
        dev.updateStateImageOnServer(indigo.kStateImageSel.Locked if is_locked else indigo.kStateImageSel.Unlocked)

    def _update_flap(self, dev, flap):
        try:
            status = self._status(flap)
            updates = []
            if "online" in status:
                updates.append({"key": "online", "value": bool(status["online"])})
            battery = flap.battery_level
            if battery is not None:
                updates.append({"key": "batteryLevel", "value": battery})
            signal = self._signal_strength(status)
            if signal is not None:
                updates.append({"key": "signalStrength", "value": signal})
            if updates:
                dev.updateStatesOnServer(updates)

            mode = self._flap_lock_mode(flap)
            if mode is None:
                self.logger.debug(f"Flap {dev.name}: no lock mode in API data")
            elif not self._guarded(dev.id, "lock"):
                self._apply_flap_lock_states(dev, mode)
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"Error updating flap {dev.name}: {_describe(exc)}", exc_info=True)

    # -- pet ------------------------------------------------------------

    def _tag_profiles(self, entities) -> Dict[int, List[Tuple[int, int]]]:
        """Map pet tag id -> [(flap id, profile)] for every flap the tag is registered on."""
        result: Dict[int, List[Tuple[int, int]]] = {}
        for entity in entities.values():
            if not isinstance(entity, Flap):
                continue
            for tag in self._raw(entity).get("tags") or []:
                tag_id = self._as_id(tag.get("id"))
                profile = self._as_id(tag.get("profile"))
                if tag_id is not None and profile is not None:
                    result.setdefault(tag_id, []).append((entity.id, profile))
        return result

    @staticmethod
    def _local_day_text(local_dt: datetime) -> str:
        days_ago = (datetime.now().astimezone().date() - local_dt.date()).days
        if days_ago == 0:
            return "Today"
        if days_ago == 1:
            return "Yesterday"
        if 1 < days_ago <= 6:
            return local_dt.strftime("%A")
        return local_dt.strftime("%d/%m/%Y")

    def _update_pet(self, dev, pet, tag_profiles):
        try:
            updates = []

            try:
                position = pet.location  # surepy PetLocation(where=Location, since=str)
                where, since = position.where, position.since
            except ValueError:  # a position value SurePy does not know
                where, since = Location.UNKNOWN, None
            if where == Location.INSIDE:
                location, location_text = PET_LOCATION_INSIDE, "Inside"
            elif where == Location.OUTSIDE:
                location, location_text = PET_LOCATION_OUTSIDE, "Outside"
            else:
                location, location_text = PET_LOCATION_UNKNOWN, "Unknown"

            if not self._guarded(*self._loc_guard(pet.id)):
                updates.append({"key": "location", "value": location})
                updates.append({"key": "locationText", "value": location_text})

                updates.append({"key": "lastSeen", "value": str(since) if since else ""})
                seen = _parse_timestamp(since)
                if seen is not None:
                    local = seen.astimezone()  # the Indigo server's own time zone
                    updates.append({"key": "lastSeenDay", "value": self._local_day_text(local)})
                    updates.append({"key": "lastSeenTime", "value": local.strftime("%H:%M")})
                else:
                    updates.append({"key": "lastSeenDay", "value": "Unknown"})
                    updates.append({"key": "lastSeenTime", "value": "Unknown"})

            if not self._guarded(dev.id, "indoor") and pet.tag_id is not None:
                profiles = tag_profiles.get(pet.tag_id, [])
                indoor_only = any(profile == PROFILE_INDOOR for _flap, profile in profiles)
                updates.append({"key": "indoorOnly", "value": indoor_only})
                dev.updateStateOnServer("onOffState", indoor_only)
                dev.updateStateImageOnServer(
                    indigo.kStateImageSel.Locked if indoor_only else indigo.kStateImageSel.Unlocked
                )

            if updates:
                dev.updateStatesOnServer(updates)
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"Error updating pet {dev.name}: {_describe(exc)}", exc_info=True)

    def _update_pet_home(self, dev, pet):
        """The pet's Home device: on = at home (Inside), off = away (Outside)."""
        try:
            if self._guarded(*self._loc_guard(pet.id)):
                return
            try:
                position = pet.location
                where, since = position.where, position.since
            except ValueError:
                return
            if where == Location.INSIDE:
                self._show_home(dev, True)
                self._set_status(dev, True, since)
            elif where == Location.OUTSIDE:
                self._show_home(dev, False)
                self._set_status(dev, False, since)
            else:
                self._set_status(dev, None, None)
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"Error updating {dev.name}: {_describe(exc)}", exc_info=True)

    @classmethod
    def _status_parts(cls, inside: Optional[bool], since: Any) -> Tuple[str, str, str]:
        """(StatusText, StatusTime, StatusDay) for a pet that went in/out at `since`.

        Text examples: "In at 09:15", "Out yesterday at 22:10", "In on Monday at 09:15",
        "Out on 31/01/2026 at 12:30". Times are in the Indigo server's time zone.
        """
        if inside is None:
            return "Unknown", "Unknown", "Unknown"
        word = "In" if inside else "Out"
        seen = _parse_timestamp(since)
        if seen is None:
            return word, "Unknown", "Unknown"
        local = seen.astimezone()
        day = cls._local_day_text(local)
        at = local.strftime("%H:%M")
        if day == "Today":
            text = f"{word} at {at}"
        elif day == "Yesterday":
            text = f"{word} yesterday at {at}"
        else:
            text = f"{word} on {day} at {at}"
        return text, at, day

    def _set_status(self, dev, inside: Optional[bool], since: Any):
        """Update StatusText / StatusTime / StatusDay, writing only what changed."""
        text, at, day = self._status_parts(inside, since)
        changed = [
            {"key": key, "value": value}
            for key, value in (("StatusText", text), ("StatusTime", at), ("StatusDay", day))
            if dev.states.get(key) != value
        ]
        if changed:
            dev.updateStatesOnServer(changed)

    @staticmethod
    def _show_home(dev, home: bool):
        dev.updateStateOnServer("onOffState", home)
        dev.updateStateImageOnServer(indigo.kStateImageSel.PowerOn if home else indigo.kStateImageSel.PowerOff)

    # -- feeder ---------------------------------------------------------

    def _update_feeder(self, dev, feeder):
        try:
            status = self._status(feeder)
            updates = []
            if "online" in status:
                updates.append({"key": "online", "value": bool(status["online"])})
            if feeder.battery_level is not None:
                updates.append({"key": "batteryLevel", "value": feeder.battery_level})
            signal = self._signal_strength(status)
            if signal is not None:
                updates.append({"key": "signalStrength", "value": signal})

            updates.append({"key": "bowlCount", "value": feeder.bowl_count})
            for index, prefix in ((0, "bowl1"), (1, "bowl2")):
                bowl = feeder.bowls.get(index)
                if bowl is None:
                    continue
                for attr, suffix in (("weight", "Weight"), ("change", "Change")):
                    try:
                        updates.append({"key": prefix + suffix, "value": round(float(getattr(bowl, attr)), 1)})
                    except (KeyError, TypeError, ValueError):
                        pass

            total = round(feeder.total_weight, 1)
            updates.append({"key": "totalWeight", "value": total})
            dev.updateStatesOnServer(updates)
            dev.updateStateOnServer("sensorValue", total, uiValue=f"{total:.0f} g", decimalPlaces=1)
            dev.updateStateImageOnServer(indigo.kStateImageSel.SensorOn)
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"Error updating feeder {dev.name}: {_describe(exc)}", exc_info=True)

    # -- Felaqua --------------------------------------------------------

    def _update_felaqua(self, dev, felaqua):
        try:
            status = self._status(felaqua)
            updates = []
            if "online" in status:
                updates.append({"key": "online", "value": bool(status["online"])})
            if felaqua.battery_level is not None:
                updates.append({"key": "batteryLevel", "value": felaqua.battery_level})
            signal = self._signal_strength(status)
            if signal is not None:
                updates.append({"key": "signalStrength", "value": signal})

            remaining = felaqua.water_remaining
            change = felaqua.water_change
            if change is not None:
                updates.append({"key": "waterChange", "value": round(change, 1)})
            if updates:
                dev.updateStatesOnServer(updates)
            if remaining is not None:
                remaining = round(remaining, 1)
                dev.updateStateOnServer("waterRemaining", remaining)
                dev.updateStateOnServer("sensorValue", remaining, uiValue=f"{remaining:.0f} ml", decimalPlaces=1)
            dev.updateStateImageOnServer(indigo.kStateImageSel.SensorOn)
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"Error updating Felaqua {dev.name}: {_describe(exc)}", exc_info=True)

    # ------------------------------------------------------------------
    # Indigo device lifecycle
    # ------------------------------------------------------------------

    def _registry_for(self, device):
        return {
            "hubDevice": self.hub_devices,
            "flapDevice": self.flap_devices,
            "petDevice": self.pet_devices,
            "feederDevice": self.feeder_devices,
            "felaquaDevice": self.felaqua_devices,
            "petHomeDevice": self.pet_home_devices,
        }.get(device.deviceTypeId)

    def deviceStartComm(self, device):
        self.logger.debug(f"Starting device: {device.name}")
        # Make sure states added in newer plugin versions appear on existing devices
        device.stateListOrDisplayStateIdChanged()

        if device.deviceTypeId == "accountDevice":
            if not SUREPY_AVAILABLE:
                return
            email = device.pluginProps.get("email", "")
            password = device.pluginProps.get("password", "")
            if email and password:
                self._new_client(email, password, device.id)
                self._authenticate()
            else:
                self.logger.warning(f"Account device {device.name} has no email/password configured")
                device.updateStateOnServer("authenticated", False)
            return

        registry = self._registry_for(device)
        if registry is not None:
            registry[device.id] = device
            if device.deviceTypeId == "petDevice":
                self._ensure_home_device(device)
            # Show data right away rather than after the next poll
            if self.authenticated:
                self._request_refresh(delay=1.0)

    def _ensure_home_device(self, pet_dev):
        """Make sure every pet lock device has a linked Home (in/out) device; create it if missing."""
        pet_id = str(pet_dev.pluginProps.get("petId", ""))
        if pet_id in ("", "0"):
            return
        for dev in indigo.devices.iter("self.petHomeDevice"):
            if str(dev.pluginProps.get("petId", "")) == pet_id:
                return  # already exists
        try:
            home = indigo.device.create(
                protocol=indigo.kProtocol.Plugin,
                name=f"{pet_dev.name} Home",
                description=f"At home (on) / away (off) for {pet_dev.name}. Linked to the lock device '{pet_dev.name}'.",
                pluginId=self.pluginId,
                deviceTypeId="petHomeDevice",
                props={
                    "accountDevice": str(pet_dev.pluginProps.get("accountDevice", "")),
                    "petId": pet_id,
                    "linkedPetDeviceId": str(pet_dev.id),
                },
                folder=pet_dev.folderId,
            )
            self.logger.info(f"Created Home device '{home.name}' for {pet_dev.name}")
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"Could not create a Home device for {pet_dev.name}: {_describe(exc)}")

    def deviceStopComm(self, device):
        self.logger.debug(f"Stopping device: {device.name}")
        registry = self._registry_for(device)
        if registry is not None:
            registry.pop(device.id, None)
        for key in [k for k in self._write_guard if k[0] == device.id]:
            del self._write_guard[key]

    def validateDeviceConfigUi(self, valuesDict, typeId, devId):
        errors = indigo.Dict()
        if typeId == "accountDevice":
            if not valuesDict.get("email", "").strip():
                errors["email"] = "Enter the email address of your Sure Petcare account"
            if not valuesDict.get("password", ""):
                errors["password"] = "Enter your Sure Petcare password"
        elif typeId in DEVICE_ID_PROPS:
            prop, label = DEVICE_ID_PROPS[typeId]
            if valuesDict.get(prop, "") in ("", "0"):
                errors[prop] = f"Choose a {label} (select the Account device, then click Refresh Device List)"
        if len(errors) > 0:
            return (False, valuesDict, errors)
        return (True, valuesDict)

    def closedDeviceConfigUi(self, valuesDict, userCancelled, typeId, devId):
        if not userCancelled and self.surepy_client and self.authenticated:
            self._request_refresh(delay=1.0)
        return valuesDict

    # ------------------------------------------------------------------
    # Running a write in the background (optimistic update + confirm)
    # ------------------------------------------------------------------

    def _write_in_background(self, name: str, guard: Tuple[int, str], work: Callable[[], Any],
                             success_message: str, failure_label: str):
        """Run work() on a thread. Guards the field while it runs; refreshes afterwards.

        On success the new state is confirmed by a refresh once the settle window has
        passed. On failure the guard is dropped and a refresh runs straight away, which
        replaces the optimistic state with the real one.
        """
        self._guard_start(*guard)

        def runner():
            try:
                work()
                self._guard_success(*guard)
                if success_message:
                    self.logger.info(success_message)
                # Confirm just after the settle window closes, so the poll may update this field
                self._request_refresh(delay=WRITE_SETTLE_SECONDS + 1)
            except Exception as exc:  # noqa: BLE001
                self._guard_clear(*guard)
                self._log_action_error(failure_label, exc)
                # Replace the optimistic state with the real one right away
                self._request_refresh(delay=1.0)

        threading.Thread(target=runner, name=name, daemon=True).start()

    def _log_action_error(self, what: str, exc: BaseException) -> None:
        """Network errors get a one-line warning; anything else a full error with traceback."""
        if _is_network_error(exc):
            self.logger.warning(
                f"{what} failed: {type(exc).__name__} (network unreachable - the change may not have been applied)"
            )
            self.logger.debug(f"{what} network error detail: {exc}")
        elif isinstance(exc, ChangeQueued):
            self.logger.warning(str(exc))
        elif isinstance(exc, SurePetcareAuthenticationError):
            self.logger.error(f"{what} failed: Sure Petcare rejected the login (check the Account device)")
        else:
            self.logger.error(f"{what} failed: {_describe(exc)}", exc_info=not isinstance(exc, SurePetcareError))

    def _require_client(self, what: str) -> bool:
        if not SUREPY_AVAILABLE or not self.surepy_client:
            self.logger.error(f"{what}: not connected to Sure Petcare (is the Account device enabled?)")
            return False
        return True

    # ------------------------------------------------------------------
    # Indigo actions
    # ------------------------------------------------------------------

    def actionControlDevice(self, action, device):
        act = action.deviceAction
        self.logger.debug(f"actionControlDevice {device.name}: {act}")

        if device.deviceTypeId == "flapDevice":
            if act == indigo.kDeviceAction.Lock:
                self.set_flap_lock_mode(device, self._configured_mode(device, "lockModeForLock", LOCK_MODE_LOCKED_IN))
            elif act == indigo.kDeviceAction.Unlock:
                self.set_flap_lock_mode(device, self._configured_mode(device, "lockModeForUnlock", LOCK_MODE_UNLOCKED))
            elif act == indigo.kDeviceAction.Toggle:
                if device.states.get("onOffState", False):
                    self.set_flap_lock_mode(device, self._configured_mode(device, "lockModeForUnlock", LOCK_MODE_UNLOCKED))
                else:
                    self.set_flap_lock_mode(device, self._configured_mode(device, "lockModeForLock", LOCK_MODE_LOCKED_IN))

        elif device.deviceTypeId == "petDevice":
            if act == indigo.kDeviceAction.Lock:
                self.set_pet_indoor_only(device, True)
            elif act == indigo.kDeviceAction.Unlock:
                self.set_pet_indoor_only(device, False)
            elif act == indigo.kDeviceAction.Toggle:
                self.set_pet_indoor_only(device, not device.states.get("indoorOnly", False))

        elif device.deviceTypeId == "petHomeDevice":
            if act == indigo.kDeviceAction.TurnOn:
                self._set_pet_location(device, PET_LOCATION_INSIDE)
            elif act == indigo.kDeviceAction.TurnOff:
                self._set_pet_location(device, PET_LOCATION_OUTSIDE)
            elif act == indigo.kDeviceAction.Toggle:
                self._set_pet_location(device, PET_LOCATION_OUTSIDE if device.states.get("onOffState", False)
                                       else PET_LOCATION_INSIDE)

        elif device.deviceTypeId == "hubDevice":
            if act == indigo.kDeviceAction.SetBrightness:
                self.set_hub_brightness(device, action.actionValue)
            elif act == indigo.kDeviceAction.TurnOn:
                self.set_hub_brightness(device, self._hub_on_brightness(device))
            elif act == indigo.kDeviceAction.TurnOff:
                self.set_hub_brightness(device, 0)
            elif act == indigo.kDeviceAction.Toggle:
                self.set_hub_brightness(device, 0 if device.states.get("onOffState", False)
                                        else self._hub_on_brightness(device))

    def actionControlDimmerRelay(self, action, device):
        """Dimmer/relay actions - used for the Hub (a dimmer) and the pet Home device (a relay)."""
        if device.deviceTypeId == "petHomeDevice":
            act = action.deviceAction
            if act == indigo.kDimmerRelayAction.TurnOn:
                self._set_pet_location(device, PET_LOCATION_INSIDE)
            elif act == indigo.kDimmerRelayAction.TurnOff:
                self._set_pet_location(device, PET_LOCATION_OUTSIDE)
            elif act == indigo.kDimmerRelayAction.Toggle:
                self._set_pet_location(device, PET_LOCATION_OUTSIDE if device.states.get("onOffState", False)
                                       else PET_LOCATION_INSIDE)
            return
        if device.deviceTypeId != "hubDevice":
            self.logger.debug(f"actionControlDimmerRelay ignored for {device.name}")
            return
        act = action.deviceAction
        if act == indigo.kDimmerRelayAction.TurnOn:
            self.set_hub_brightness(device, self._hub_on_brightness(device))
        elif act == indigo.kDimmerRelayAction.TurnOff:
            self.set_hub_brightness(device, 0)
        elif act == indigo.kDimmerRelayAction.Toggle:
            self.set_hub_brightness(device, 0 if device.states.get("onOffState", False)
                                    else self._hub_on_brightness(device))
        elif act == indigo.kDimmerRelayAction.SetBrightness:
            self.set_hub_brightness(device, action.actionValue)

    def actionControlUniversal(self, action, device):
        if action.deviceAction == indigo.kUniversalAction.RequestStatus:
            self.logger.debug(f"Status request for {device.name}")
            self.update_all_devices(manual=True)

    @staticmethod
    def _configured_mode(device, prop: str, default: int) -> int:
        try:
            return int(device.pluginProps.get(prop, default))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _hub_on_brightness(device) -> int:
        """Brightness to use for 'turn on': the last non-zero level, else Dim."""
        level = device.states.get("brightnessLevel", 50)
        return level if level else 50

    def clear_pending_changes_action(self, action, device=None):
        """Action: forget all changes waiting for an offline flap."""
        self._report_cleared(self.clear_all_pending())

    def _report_cleared(self, count: int):
        if count:
            self.logger.info(f"Cleared {count} pending change{'s' if count != 1 else ''}. Nothing further will be "
                             f"re-applied by the plugin (a request already queued inside Sure Petcare is not affected).")
        else:
            self.logger.info("There were no pending changes to clear")

    def refresh_now_action(self, action, device=None):
        """Action: poll Sure Petcare immediately."""
        if self._require_client("Refresh"):
            self.update_all_devices(manual=True)

    # -- flap -----------------------------------------------------------

    async def _lock_coro(self, flap_id: int, mode: int):
        """Set a flap's lock mode (0-3) through SurePy's lock helpers."""
        sac = self.surepy_client.sac
        if mode == LOCK_MODE_UNLOCKED:
            return await sac.unlock(flap_id)
        if mode == LOCK_MODE_LOCKED_IN:
            return await sac.lock_in(flap_id)
        if mode == LOCK_MODE_LOCKED_OUT:
            return await sac.lock_out(flap_id)
        return await sac.lock(flap_id)

    def set_flap_lock_mode(self, device, lock_mode: int):
        """Set a flap's lock mode (0-3) through SurePy's lock helpers."""
        if not self._require_client(f"Setting {device.name} lock mode"):
            return
        flap_id = self._as_id(device.pluginProps.get("flapId"))
        if flap_id is None or lock_mode not in (0, 1, 2, 3):
            self.logger.error(f"Cannot set lock mode {lock_mode} on {device.name}: not configured correctly")
            return

        offline_now = device.states.get("online") is False
        if offline_now:
            self.logger.warning(
                f"{device.name} reports itself offline in Sure Petcare; the change is remembered and will be "
                f"applied when the flap is seen online again"
            )
        # Remember the request until a poll sees the flap in this mode
        self._pending_set(f"lock:{flap_id}", lock_mode, LOCK_MODE_NAMES[lock_mode], saw_offline=offline_now)

        # Optimistic update so the UI reacts immediately
        self._apply_flap_lock_states(device, lock_mode)

        text = LOCK_MODE_NAMES[lock_mode]
        self._write_in_background(
            f"SurePetcare-lock-{flap_id}", (device.id, "lock"),
            lambda: self._api(lambda: self._lock_coro(flap_id, lock_mode), f"lock {device.name}", attempts=3),
            (f"Asked Sure Petcare to set {device.name} to {text}; the flap is offline, so the plugin will "
             f"apply it when the flap is back online" if offline_now else f"Set {device.name} to {text}"),
            f"Setting {device.name} to {text}",
        )

    def set_flap_lock_mode_action(self, action, device):
        self.set_flap_lock_mode(device, int(action.props.get("lockMode", LOCK_MODE_UNLOCKED)))

    # -- hub ------------------------------------------------------------

    def set_hub_brightness(self, device, target_brightness):
        """Dimmer percentage -> LED mode: 0-33% off, 34-66% dim, 67-100% bright."""
        try:
            target = int(target_brightness)
        except (TypeError, ValueError):
            target = 0
        if target <= 33:
            mode = 0
        elif target <= 66:
            mode = 4
        else:
            mode = 1
        self._set_hub_led_mode(device, mode)

    def set_hub_led_brightness(self, action, device):
        """Action: Set Hub LED Brightness.

        The action menu offers Off / Dim / Bright (API values 0 / 4 / 1). Actions saved by
        earlier versions used a 0-5 scale that was sent to the API unchanged, so 1 and 4
        keep their meaning and the other old values are mapped to the nearest mode.
        """
        try:
            value = int(action.props.get("brightness", 4))
        except (TypeError, ValueError):
            value = 4
        legacy = {2: 4, 3: 4, 5: 1}
        self._set_hub_led_mode(device, legacy.get(value, value))

    def _set_hub_led_mode(self, device, mode: int):
        if not self._require_client(f"Setting {device.name} LED"):
            return
        hub_id = self._as_id(device.pluginProps.get("hubId"))
        if hub_id is None or mode not in HUB_LED_MODES:
            self.logger.error(f"Cannot set LED mode {mode} on {device.name}: not configured correctly")
            return
        name, brightness = HUB_LED_MODES[mode]

        # Optimistic update
        device.updateStatesOnServer([
            {"key": "brightnessLevel", "value": brightness},
            {"key": "ledMode", "value": name},
        ])
        device.updateStateOnServer("onOffState", brightness > 0)
        device.updateStateImageOnServer(
            indigo.kStateImageSel.DimmerOn if brightness > 0 else indigo.kStateImageSel.DimmerOff
        )

        async def led_call():
            # SurePy has no helper for the hub LED, so use its authenticated client directly.
            response = await self.surepy_client.sac.call(
                method="PUT",
                resource=f"{BASE_RESOURCE}/device/{hub_id}/control",
                data={"led_mode": mode},
            )
            if not response:
                raise SurePetcareError("Sure Petcare did not accept the LED change")
            return response

        self._write_in_background(
            f"SurePetcare-led-{hub_id}", (device.id, "led"),
            lambda: self._api(led_call, f"LED {device.name}", attempts=3),
            f"Set {device.name} LED to {name}",
            f"Setting {device.name} LED to {name}",
        )

    # -- pet location ---------------------------------------------------

    def _set_pet_location(self, device, new_location: int):
        """Set a pet's location. `device` is either the pet's lock device or its Home device."""
        if not self._require_client(f"Setting {device.name} location"):
            return
        pet_id = self._as_id(device.pluginProps.get("petId"))
        if pet_id is None:
            self.logger.error(f"Cannot set location on {device.name}: no pet selected")
            return
        text = "Inside" if new_location == PET_LOCATION_INSIDE else "Outside"
        target = Location.INSIDE if new_location == PET_LOCATION_INSIDE else Location.OUTSIDE

        # Optimistic update of every Indigo device for this pet
        for dev in list(self.pet_devices.values()):
            if self._as_id(dev.pluginProps.get("petId")) == pet_id:
                dev.updateStatesOnServer([
                    {"key": "location", "value": new_location},
                    {"key": "locationText", "value": text},
                ])
        for dev in list(self.pet_home_devices.values()):
            if self._as_id(dev.pluginProps.get("petId")) == pet_id:
                self._show_home(dev, new_location == PET_LOCATION_INSIDE)
                self._set_status(dev, new_location == PET_LOCATION_INSIDE, datetime.now(timezone.utc))

        async def location_call():
            return await self.surepy_client.sac.set_pet_location(pet_id, target)

        self._write_in_background(
            f"SurePetcare-location-{pet_id}", self._loc_guard(pet_id),
            lambda: self._api(location_call, f"location {device.name}", attempts=3),
            f"Set pet {device.name} location to {text}",
            f"Setting pet {device.name} location to {text}",
        )

    def set_pet_location_inside(self, action, device):
        self._set_pet_location(device, PET_LOCATION_INSIDE)

    def set_pet_location_outside(self, action, device):
        self._set_pet_location(device, PET_LOCATION_OUTSIDE)

    def toggle_pet_location(self, action, device):
        current = device.states.get("location", PET_LOCATION_INSIDE)
        self._set_pet_location(
            device, PET_LOCATION_OUTSIDE if current == PET_LOCATION_INSIDE else PET_LOCATION_INSIDE
        )

    # -- pet indoor-only ------------------------------------------------

    def set_pet_indoor_only(self, device, indoor_only: bool):
        """Restrict a pet to the house (or allow outdoors) by changing its tag profile on the flaps.

        Only flaps the pet's tag is already registered on are changed. Writing a profile to a
        flap that does not know the tag would add the pet to that flap.
        """
        if not self._require_client(f"Setting {device.name} indoor-only"):
            return
        pet_id = self._as_id(device.pluginProps.get("petId"))
        if pet_id is None:
            self.logger.error(f"Cannot change {device.name}: no pet selected")
            return
        profile = PROFILE_INDOOR if indoor_only else PROFILE_OUTDOOR
        label = "indoor only" if indoor_only else "allowed outside"
        key = f"indoor:{pet_id}"
        self._pending_set(key, indoor_only, label)

        device.updateStateOnServer("indoorOnly", indoor_only)
        device.updateStateOnServer("onOffState", indoor_only)
        device.updateStateImageOnServer(indigo.kStateImageSel.Locked if indoor_only else indigo.kStateImageSel.Unlocked)

        def work():
            try:
                _work()
            except ChangeQueued:
                raise
            except Exception:
                self._pending_clear(key)   # a real failure: do not keep retrying it
                raise
            self._pending_clear(key)

        def _work():
            # Fresh data: which flaps know this pet's tag right now?
            entities = self._api(lambda: self.surepy_client.get_entities(refresh=True),
                                 f"lookup {device.name}", attempts=2)
            pet = entities.get(pet_id) if entities else None
            if not isinstance(pet, Pet) or pet.tag_id is None:
                raise SurePetcareError(f"Could not find the tag for pet {device.name}")
            flaps = self._tag_profiles(entities).get(pet.tag_id, [])
            if not flaps:
                raise SurePetcareError(
                    f"{device.name}'s tag is not registered on any cat flap, so there is nothing to change"
                )
            sac = self.surepy_client.sac
            failures = []
            request_status = {}  # flap id -> status Sure Petcare returned for the request
            for flap_id, _current in flaps:
                try:
                    response = self._api(
                        lambda fid=flap_id: sac.set_device_tag_profile(fid, pet.tag_id, profile),
                        f"tag profile {device.name}@{flap_id}", attempts=3,
                    )
                    self.logger.debug(f"Tag profile reply for {device.name} on flap {flap_id}: {response}")
                    for result in (response.get("results") or []) if isinstance(response, dict) else []:
                        if isinstance(result, dict) and "status" in result:
                            request_status[flap_id] = result["status"]
                    answered = ((response or {}).get("data") or {}).get("profile") if isinstance(response, dict) else None
                    if answered is not None and self._as_id(answered) != profile:
                        raise SurePetcareError(f"Sure Petcare answered with profile {answered}, not {profile}")
                except Exception as exc:  # noqa: BLE001
                    failures.append((flap_id, exc))
                    self._log_action_error(f"Updating {device.name} on flap {flap_id}", exc)
            if failures and len(failures) == len(flaps):
                raise SurePetcareError(f"Could not update any flap for {device.name}")

            # HTTP 200 only means the request was accepted. Look again and check it really took effect.
            time.sleep(2)
            fresh = self._api(lambda: self.surepy_client.get_entities(refresh=True),
                              f"verify {device.name}", attempts=2) or {}
            stuck = []
            stuck_offline = []
            for flap_id, _current in flaps:
                flap = fresh.get(flap_id)
                for tag in (self._raw(flap).get("tags") or []) if flap is not None else []:
                    if self._as_id(tag.get("id")) == pet.tag_id and self._as_id(tag.get("profile")) != profile:
                        online = self._status(flap).get("online")
                        note = f", request status {request_status[flap_id]}" if flap_id in request_status else ""
                        stuck.append(f"'{flap.name}' (profile {tag.get('profile')}, flap online: {online}{note})")
                        if online is False:
                            stuck_offline.append(flap.name)
            if stuck and len(stuck_offline) == len(stuck):
                item = self._pending.get(key)
                if item is not None:
                    item["saw_offline"] = True
                    self._save_pending()
                    self._refresh_pending_states()
                raise ChangeQueued(
                    f"{device.name} will be set to {label} when " + ", ".join(stuck_offline) +
                    " is back online: Sure Petcare accepted the change but the flap is offline, so it has not "
                    "been applied yet. The plugin will re-apply it automatically."
                )
            if stuck:
                raise SurePetcareError(
                    f"Sure Petcare accepted the change but has not applied it: it still reports the old setting for "
                    f"{device.name} on " + ", ".join(stuck) + ". If the flap is offline the change is probably "
                    f"waiting for it to reconnect; otherwise check the account has control permission."
                )

        self._write_in_background(
            f"SurePetcare-indoor-{pet_id}", (device.id, "indoor"), work,
            f"Set pet {device.name} to {label}",
            f"Setting pet {device.name} to {label}",
        )

    def set_pet_indoor_only_action(self, action, device):
        self.set_pet_indoor_only(device, True)

    def allow_pet_outside_action(self, action, device):
        self.set_pet_indoor_only(device, False)

    def toggle_pet_indoor_outdoor(self, action, device):
        self.set_pet_indoor_only(device, not device.states.get("indoorOnly", False))

    # ------------------------------------------------------------------
    # Config UI helpers (dropdowns / refresh button)
    # ------------------------------------------------------------------

    def refreshDeviceList(self, valuesDict, typeId, devId):
        """Button callback: reconnect and reload the device lists from Sure Petcare."""
        errors = indigo.Dict()
        account_device_id = valuesDict.get("accountDevice")
        if not account_device_id or account_device_id == "0":
            errors["accountDevice"] = "Please select an Account device first"
            return (valuesDict, errors)
        if not SUREPY_AVAILABLE:
            errors["refreshButton"] = "The SurePy library is not available - see the Indigo log"
            return (valuesDict, errors)

        try:
            account_dev = indigo.devices[int(account_device_id)]
            email = account_dev.pluginProps.get("email", "")
            password = account_dev.pluginProps.get("password", "")
            if not email or not password:
                errors["accountDevice"] = "Selected Account device has no credentials configured"
                return (valuesDict, errors)

            # A new client means the next list is fetched from the API, not from the cache
            self._new_client(email, password, int(account_device_id))
            if self._authenticate():
                self.logger.info("Connected to Sure Petcare - device lists will refresh")
            else:
                errors["refreshButton"] = "Could not log in to Sure Petcare - see the Indigo log"
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"Error refreshing device list: {_describe(exc)}", exc_info=True)
            errors["refreshButton"] = f"Error connecting: {_describe(exc)}"
        return (valuesDict, errors)

    def getAccountDeviceList(self, filter="", valuesDict=None, typeId="", targetId=0):
        accounts = [(str(dev.id), dev.name) for dev in indigo.devices.iter("self.accountDevice")]
        return accounts or [("0", "-- No Account Devices --")]

    def _entities_for_lists(self, valuesDict):
        """Entities for the dropdowns: the client's cache when it has data, else a fetch."""
        if not SUREPY_AVAILABLE:
            return {}
        if valuesDict and valuesDict.get("accountDevice"):
            self._client_from_account_device(valuesDict.get("accountDevice"))
        if not self.surepy_client:
            return {}
        if not self.authenticated:
            if time.time() < self._auth_retry_at or not self._authenticate(quiet=True):
                return {}
        cached = getattr(self.surepy_client, "entities", None)
        if cached:
            return cached
        try:
            return self._api(lambda: self.surepy_client.get_entities(), "device list") or {}
        except Exception as exc:  # noqa: BLE001
            if _is_network_error(exc):
                self.logger.warning(f"Fetching the device list failed: {type(exc).__name__} (network unreachable)")
            else:
                self.logger.error(f"Error getting device list: {_describe(exc)}", exc_info=True)
            return {}

    def getDeviceList(self, filter="", valuesDict=None, typeId="", targetId=0):
        """Dropdown of Sure Petcare devices; filter is hub, flap, feeder or felaqua."""
        wanted = {"hub": Hub, "flap": Flap, "feeder": Feeder, "felaqua": Felaqua}.get(filter) if SUREPY_AVAILABLE else None
        items = []
        if wanted is not None:
            for entity in self._entities_for_lists(valuesDict).values():
                if isinstance(entity, wanted):
                    items.append((str(entity.id), entity.name))
        return items or [("0", "-- No Devices Found (click Refresh) --")]

    def getPetList(self, filter="", valuesDict=None, typeId="", targetId=0):
        items = []
        if SUREPY_AVAILABLE:
            for entity in self._entities_for_lists(valuesDict).values():
                if isinstance(entity, Pet):
                    items.append((str(entity.id), entity.name))
        return items or [("0", "-- No Pets Found (click Refresh) --")]

    # ------------------------------------------------------------------
    # Menu items
    # ------------------------------------------------------------------

    def menuRefreshDevices(self):
        if not self._require_client("Refresh"):
            return
        self.logger.info("Refreshing all devices...")
        self.update_all_devices(manual=True)
        self.logger.info("Device refresh complete")

    def menuClearPending(self):
        self._report_cleared(self.clear_all_pending())

    def _apply_debug(self, enabled: bool):
        """Set every level that decides whether debug lines reach the Indigo log."""
        level = logging.DEBUG if enabled else logging.INFO
        self.debug = enabled
        self.logger.setLevel(level)
        handler = getattr(self, "indigo_log_handler", None)   # Indigo's handler for this plugin
        if handler is not None:
            handler.setLevel(level)

    def set_debug_logging(self, enabled: bool):
        self._apply_debug(enabled)
        self.pluginPrefs["showDebugInfo"] = enabled
        handler = getattr(self, "indigo_log_handler", None)
        handler_level = logging.getLevelName(handler.level) if handler is not None else "n/a"
        self.logger.info(
            f"Debug logging {'enabled' if enabled else 'disabled'} "
            f"(logger level {logging.getLevelName(self.logger.level)}, Indigo log handler level {handler_level})"
        )

    def menuEnableDebug(self):
        self.set_debug_logging(True)

    def menuDisableDebug(self):
        self.set_debug_logging(False)

    def menuDumpData(self):
        """Write everything Sure Petcare reports to the log, for troubleshooting.

        The output contains the names and ids of your devices and pets.
        """
        if not self._require_client("Dump data"):
            return
        try:
            entities = self._api(lambda: self.surepy_client.get_entities(refresh=True), "dump")
        except Exception as exc:  # noqa: BLE001
            self._log_action_error("Fetching data from Sure Petcare", exc)
            return
        self.logger.info(
            f"SurePy {SUREPY_VERSION}, Python {sys.version.split()[0]}: {len(entities)} entities from Sure Petcare"
        )
        for entity in entities.values():
            self.logger.info(
                f"{type(entity).__name__} '{entity.name}' (id {entity.id}):\n"
                + json.dumps(self._raw(entity), indent=2, default=str, sort_keys=True)
            )
