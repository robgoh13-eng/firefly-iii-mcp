"""Local safe read/write-capable MCP server prototype for Firefly III.

This server exposes read tools plus a small set of named write tools. Live writes
fail closed unless FIREFLY_MCP_ENABLE_WRITES=1 and the individual tool call passes
confirm_write=True. Mock mode simulates writes for tests/smoke checks without
reading tokens or touching Firefly data.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SAFE_PATH_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
MAX_REPORT_RANGE_DAYS = 366
TRUE_VALUES = {"1", "true", "yes", "on"}
SAFE_RETRY_METHODS = {"GET"}
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
ALLOWED_WRITE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("POST", re.compile(r"^transactions$")),
    ("PUT", re.compile(r"^transactions/[^/]+$")),
    ("DELETE", re.compile(r"^transactions/[^/]+$")),
    ("POST", re.compile(r"^categories$")),
    ("POST", re.compile(r"^tags$")),
    ("POST", re.compile(r"^budgets$")),
    ("POST", re.compile(r"^budgets/[^/]+/limits$")),
)
AUTOCOMPLETE_KINDS = {
    "accounts",
    "bills",
    "budgets",
    "categories",
    "currencies",
    "currencies-with-code",
    "object-groups",
    "piggy-banks",
    "piggy-banks-with-balance",
    "recurring",
    "rule-groups",
    "rules",
    "subscriptions",
    "tags",
    "transaction-types",
    "transactions",
    "transactions-with-id",
}
ACCOUNT_CHART_PERIODS = {
    "1d": "1D",
    "1w": "1W",
    "1m": "1M",
    "3m": "3M",
    "6m": "6M",
    "1y": "1Y",
}
ACCOUNT_CHART_PRESELECTED = {
    "empty": "empty",
    "all": "all",
    "asset": "assets",
    "assets": "assets",
    "liability": "liabilities",
    "liabilities": "liabilities",
}
INSIGHT_TYPES = {"expense", "income", "transfer"}
SENSITIVE_CONFIG_KEY_RE = re.compile(r"(secret|token|password|credential|api[_-]?key)", re.I)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, str(default))
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def _env_int(name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except ValueError:
        return default
    if value < minimum or value > maximum:
        return default
    return value


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    base_url: str = "http://127.0.0.1:8082"
    pat: str | None = None
    pat_file: str | None = None
    mock: bool = False
    enable_writes: bool = False
    timeout_seconds: float = 20.0
    retry_attempts: int = 3
    retry_backoff_seconds: float = 0.25

    @classmethod
    def from_env(cls) -> Settings:
        base_url = os.environ.get("FIREFLY_BASE_URL", cls.base_url).rstrip("/")
        pat = os.environ.get("FIREFLY_PAT")
        pat_file = os.environ.get("FIREFLY_PAT_FILE")
        mock = os.environ.get("FIREFLY_MCP_MOCK", "").strip().lower() in TRUE_VALUES
        enable_writes = (
            os.environ.get("FIREFLY_MCP_ENABLE_WRITES", "").strip().lower() in TRUE_VALUES
        )
        return cls(
            base_url=base_url,
            pat=pat,
            pat_file=pat_file,
            mock=mock,
            enable_writes=enable_writes,
            timeout_seconds=_env_float("FIREFLY_TIMEOUT_SECONDS", cls.timeout_seconds),
            retry_attempts=_env_int(
                "FIREFLY_RETRY_ATTEMPTS", cls.retry_attempts, minimum=1, maximum=5
            ),
            retry_backoff_seconds=_env_float(
                "FIREFLY_RETRY_BACKOFF_SECONDS", cls.retry_backoff_seconds
            ),
        )

    def load_token(self) -> str | None:
        """Load the bearer token without logging or printing it."""

        if self.mock:
            return None
        if self.pat:
            return self.pat.strip()
        if self.pat_file:
            return Path(self.pat_file).expanduser().read_text(encoding="utf-8").strip()
        return None

    def public_status(self) -> dict[str, Any]:
        """Return non-secret configuration and capability status for diagnostics."""

        if self.mock:
            write_mode = "mock_simulated"
        elif self.enable_writes:
            write_mode = "enabled_requires_confirm"
        else:
            write_mode = "disabled"
        return {
            "base_url": self.base_url,
            "mock_mode": self.mock,
            "auth_configured": bool(self.pat or self.pat_file),
            "token_source": "FIREFLY_PAT_FILE" if self.pat_file else ("FIREFLY_PAT" if self.pat else None),
            "read_capable": True,
            "write_tools_available": True,
            "write_mode": write_mode,
            "live_writes_enabled": self.enable_writes and not self.mock,
            "write_confirmation_required": True,
            "write_enable_env_var": "FIREFLY_MCP_ENABLE_WRITES",
            "mock_writes_simulated": self.mock,
            "retry_policy": {
                "attempts": self.retry_attempts,
                "backoff_seconds": self.retry_backoff_seconds,
                "retry_methods": sorted(SAFE_RETRY_METHODS),
                "retry_status_codes": sorted(RETRYABLE_STATUS_CODES),
            },
            # Compatibility field: live mode is effectively read-only unless the
            # explicit write env var is enabled. Mock mode can simulate writes.
            "read_only": not self.mock and not self.enable_writes,
        }


@dataclass(frozen=True)
class RetryPolicy:
    """Small, explicit retry/backoff policy for transient read failures."""

    attempts: int = 3
    backoff_seconds: float = 0.25
    status_codes: frozenset[int] = frozenset(RETRYABLE_STATUS_CODES)

    @classmethod
    def from_settings(cls, settings: Settings) -> RetryPolicy:
        return cls(
            attempts=max(1, settings.retry_attempts),
            backoff_seconds=max(0.0, settings.retry_backoff_seconds),
        )

    def delay_for_attempt(self, attempt: int) -> float:
        """Return exponential backoff for a 1-indexed failed attempt."""

        return self.backoff_seconds * (2 ** max(0, attempt - 1))


@dataclass(frozen=True)
class ResourceSummary:
    """Typed helper for summarized Firefly JSON:API resources."""

    id: Any
    resource_type: Any
    fields: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        summary = {"id": self.id, "type": self.resource_type}
        summary.update(self.fields)
        return summary


@dataclass(frozen=True)
class TransactionSplitSummary:
    """Typed helper for a summarized transaction split."""

    fields: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dict(self.fields)


@dataclass(frozen=True)
class TransactionGroupSummary:
    """Typed helper for a summarized transaction group."""

    id: Any
    resource_type: Any
    group_title: Any
    transactions: list[TransactionSplitSummary]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.resource_type,
            "group_title": self.group_title,
            "transactions": [split.to_dict() for split in self.transactions],
        }


@dataclass(frozen=True)
class CollectionSummary:
    """Typed helper for a paginated Firefly collection summary."""

    items: list[dict[str, Any]]
    meta: dict[str, Any]
    links: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"items": self.items, "meta": self.meta, "links": self.links}


@dataclass(frozen=True)
class BasicSummaryRequest:
    """Typed request helper for Firefly's basic summary endpoint."""

    start: str
    end: str
    currency_code: str | None = None

    def params(self) -> dict[str, Any]:
        return _clean_params(
            {"start": self.start, "end": self.end, "currency_code": self.currency_code}
        )


@dataclass(frozen=True)
class TransactionUpdatePreview:
    """Typed dry-run response helper for transaction update payloads."""

    transaction_group_id: str
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dry_run": True,
            "write_performed": False,
            "write_simulated": False,
            "method": "PUT",
            "path": f"transactions/{self.transaction_group_id}",
            "payload": self.payload,
        }


class FireflyClient:
    """Minimal Firefly III API client with an allow-listed write surface."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_policy: RetryPolicy | None = None,
        retry_sleep: Any | None = None,
    ):
        self.settings = settings or Settings.from_env()
        self.transport = transport
        self.retry_policy = retry_policy or RetryPolicy.from_settings(self.settings)
        self.retry_sleep = retry_sleep or asyncio.sleep

    async def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Perform a GET request or return a mock response."""

        params = _clean_params(params or {})
        if self.settings.mock:
            return mock_response(path, params)
        return await self._request("GET", path, params=params)

    async def post(
        self, path: str, json_body: dict[str, Any], *, confirm_write: bool = False
    ) -> dict[str, Any]:
        """Perform an allow-listed POST write with live-mode guardrails."""

        return await self._write("POST", path, json_body=json_body, confirm_write=confirm_write)

    async def put(
        self, path: str, json_body: dict[str, Any], *, confirm_write: bool = False
    ) -> dict[str, Any]:
        """Perform an allow-listed PUT write with live-mode guardrails."""

        return await self._write("PUT", path, json_body=json_body, confirm_write=confirm_write)

    async def delete(self, path: str, *, confirm_write: bool = False) -> dict[str, Any]:
        """Perform an allow-listed DELETE write with live-mode guardrails."""

        return await self._write("DELETE", path, json_body=None, confirm_write=confirm_write)

    async def _write(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None,
        confirm_write: bool,
    ) -> dict[str, Any]:
        method = method.upper()
        normalized = _normalize_path(path)
        _require_allowed_write(method, normalized)
        clean_body = _clean_body(json_body or {}) if json_body is not None else None

        if self.settings.mock:
            return mock_write_response(method, normalized, clean_body)

        if not self.settings.enable_writes:
            raise RuntimeError(
                "Live Firefly writes are disabled. Set FIREFLY_MCP_ENABLE_WRITES=1 "
                "and pass confirm_write=True on the individual named write tool."
            )
        if not confirm_write:
            raise RuntimeError(
                "Live Firefly writes require confirm_write=True on the individual named write tool."
            )

        raw = await self._request(method, normalized, json_body=clean_body)
        return {
            "write_performed": True,
            "write_simulated": False,
            "method": method,
            "path": normalized,
            "result": raw,
        }

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Perform a live Firefly request after callers have enforced guardrails."""

        token = self.settings.load_token()
        if not token:
            raise RuntimeError(
                "Firefly III token is not configured. Set FIREFLY_PAT_FILE (preferred) "
                "or FIREFLY_PAT, or set FIREFLY_MCP_MOCK=1 for synthetic smoke tests."
            )

        normalized = _normalize_path(path)
        url = f"{self.settings.base_url}/api/v1/{normalized}"
        headers = {
            "Accept": "application/vnd.api+json",
            "Authorization": f"Bearer {token}",
        }
        if method != "GET":
            headers["Content-Type"] = "application/json"
        retry_policy = (
            self.retry_policy
            if method.upper() in SAFE_RETRY_METHODS
            else RetryPolicy(attempts=1, backoff_seconds=0.0)
        )
        last_error: Exception | None = None
        for attempt in range(1, retry_policy.attempts + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=self.settings.timeout_seconds, transport=self.transport
                ) as client:
                    response = await client.request(
                        method,
                        url,
                        headers=headers,
                        params=params,
                        json=json_body if method != "GET" else None,
                    )
            except httpx.RequestError as exc:
                last_error = exc
                if attempt >= retry_policy.attempts:
                    break
                await self.retry_sleep(retry_policy.delay_for_attempt(attempt))
                continue

            if response.status_code in retry_policy.status_codes and attempt < retry_policy.attempts:
                await self.retry_sleep(retry_policy.delay_for_attempt(attempt))
                continue
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise RuntimeError(
                    f"Firefly III {method} {normalized!r} failed with HTTP "
                    f"{exc.response.status_code}"
                ) from exc
            if not response.content:
                return {}
            return response.json()

        raise RuntimeError(
            f"Firefly III {method} {normalized!r} request failed after "
            f"{retry_policy.attempts} attempt(s): {type(last_error).__name__}"
        ) from last_error


mcp = FastMCP(
    "firefly-iii-safe-rw",
    instructions=(
        "Local Firefly III MCP prototype with read tools and named write tools. "
        "Live writes are fail-closed unless FIREFLY_MCP_ENABLE_WRITES=1 and the "
        "individual tool call passes confirm_write=True. Mock mode simulates writes."
    ),
)


def _normalize_path(path: str) -> str:
    normalized = path.strip("/")
    if not normalized or any(char in normalized for char in "?#"):
        raise ValueError("Firefly API path must not be empty or include query/fragment characters")
    if any(ord(char) < 32 for char in normalized):
        raise ValueError("Firefly API path must not contain control characters")
    if any(segment in {"", ".", ".."} for segment in normalized.split("/")):
        raise ValueError("Firefly API path must not contain empty, dot, or dot-dot segments")
    return normalized


def _clean_params(params: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in params.items() if value not in (None, "")}


def _clean_body(value: Any) -> Any:
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if item in (None, ""):
                continue
            cleaned_item = _clean_body(item)
            if cleaned_item in ({}, []):
                continue
            cleaned[key] = cleaned_item
        return cleaned
    if isinstance(value, list):
        return [_clean_body(item) for item in value if item not in (None, "")]
    return value


def _require_allowed_write(method: str, path: str) -> None:
    for allowed_method, pattern in ALLOWED_WRITE_PATTERNS:
        if method == allowed_method and pattern.match(path):
            return
    raise ValueError(f"{method} {path!r} is not in the named Firefly write allow-list")


def _require_date(value: str | None, name: str) -> str | None:
    if value is None or value == "":
        return None
    if not DATE_RE.match(value):
        raise ValueError(f"{name} must be YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a valid YYYY-MM-DD date") from exc
    return value


def _require_bounded_date_range(
    start: str,
    end: str,
    *,
    maximum_days: int = MAX_REPORT_RANGE_DAYS,
) -> tuple[str, str]:
    start_text = _require_date(start, "start") or start
    end_text = _require_date(end, "end") or end
    start_date = date.fromisoformat(start_text)
    end_date = date.fromisoformat(end_text)
    if start_date > end_date:
        raise ValueError("start must be on or before end")
    span_days = (end_date - start_date).days + 1
    if span_days > maximum_days:
        raise ValueError(f"date range must be {maximum_days} days or fewer")
    return start_text, end_text


def _require_text(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required")
    return value.strip()


def _require_bounded_text(value: str, name: str, *, maximum: int = 200) -> str:
    text = _require_text(value, name)
    if len(text) > maximum:
        raise ValueError(f"{name} must be {maximum} characters or fewer")
    return text


def _require_path_id(value: str, name: str) -> str:
    text = _require_text(value, name)
    if not SAFE_PATH_ID_RE.fullmatch(text):
        raise ValueError(
            f"{name} must be a safe Firefly path ID containing only letters, numbers, "
            "underscores, or hyphens; query, fragment, slash, dot, percent, and control "
            "characters are not allowed"
        )
    return text


def _require_amount_string(value: str, name: str = "amount") -> str:
    text = _require_text(value, name)
    try:
        amount = Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a decimal string") from exc
    if amount <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return text


def _require_choice(value: str, name: str, allowed: set[str]) -> str:
    text = _require_text(value, name).lower()
    if text not in allowed:
        raise ValueError(f"{name} must be one of: {', '.join(sorted(allowed))}")
    return text


def _require_mapped_choice(value: str, name: str, allowed: dict[str, str]) -> str:
    text = _require_text(value, name).lower()
    if text not in allowed:
        raise ValueError(f"{name} must be one of: {', '.join(sorted(allowed))}")
    return allowed[text]


def _bounded_int(value: int, name: str, minimum: int, maximum: int) -> int:
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def _resource_summary(resource: dict[str, Any]) -> dict[str, Any]:
    attrs = resource.get("attributes", {})
    fields: dict[str, Any] = {}
    for key in (
        "name",
        "title",
        "tag",
        "type",
        "active",
        "currency_code",
        "currency_symbol",
        "current_balance",
        "current_balance_date",
        "amount",
        "amount_min",
        "amount_max",
        "spent",
        "earned",
        "date",
        "start",
        "end",
        "end_date",
        "extension_date",
        "description",
        "transaction_journal_id",
        "external_id",
        "notes",
        "object_type",
        "object_id",
        "filename",
        "mime",
        "size",
        "repeat_freq",
        "skip",
        "target_amount",
        "percentage",
        "order",
        "strict",
        "stop_processing",
        "code",
        "symbol",
        "decimal_places",
        "enabled",
        "default",
        "is_primary",
        "native",
    ):
        if key in attrs:
            fields[key] = attrs[key]
    return ResourceSummary(
        id=resource.get("id"), resource_type=resource.get("type"), fields=fields
    ).to_dict()


def _transaction_summary(resource: dict[str, Any]) -> dict[str, Any]:
    attrs = resource.get("attributes", {})
    txs = []
    for split in attrs.get("transactions", []) or []:
        txs.append(
            TransactionSplitSummary(
                {
                    key: split.get(key)
                    for key in (
                        "transaction_journal_id",
                        "type",
                        "date",
                        "description",
                        "amount",
                        "currency_code",
                        "source_name",
                        "source_id",
                        "destination_name",
                        "destination_id",
                        "category_name",
                        "budget_name",
                        "external_id",
                        "notes",
                    )
                    if key in split
                }
            )
        )
    return TransactionGroupSummary(
        id=resource.get("id"),
        resource_type=resource.get("type"),
        group_title=attrs.get("group_title"),
        transactions=txs,
    ).to_dict()


def _summarize_collection(raw: dict[str, Any], item_kind: str) -> dict[str, Any]:
    data = raw.get("data", [])
    if item_kind == "transactions":
        items = [_transaction_summary(item) for item in data]
    else:
        items = [_resource_summary(item) for item in data]
    return CollectionSummary(
        items=items, meta=raw.get("meta", {}), links=raw.get("links", {})
    ).to_dict()


def _summarize_currency(resource: dict[str, Any]) -> dict[str, Any]:
    attrs = resource.get("attributes", {})
    summary = {"id": resource.get("id"), "type": resource.get("type")}
    for key in (
        "code",
        "name",
        "symbol",
        "decimal_places",
        "enabled",
        "default",
        "is_primary",
        "native",
    ):
        if key in attrs:
            summary[key] = attrs[key]
    return summary


def _summarize_currencies(raw: dict[str, Any]) -> dict[str, Any]:
    return CollectionSummary(
        items=[_summarize_currency(item) for item in raw.get("data", [])],
        meta=raw.get("meta", {}),
        links=raw.get("links", {}),
    ).to_dict()


def _safe_autocomplete_item(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        return {"name": str(item)}
    attrs = item.get("attributes") if isinstance(item.get("attributes"), dict) else item
    result: dict[str, Any] = {}
    for key in (
        "id",
        "name",
        "title",
        "label",
        "value",
        "code",
        "currency_code",
        "symbol",
        "type",
        "transaction_journal_id",
        "amount",
        "current_amount",
        "balance",
    ):
        value = item.get(key, attrs.get(key) if isinstance(attrs, dict) else None)
        if value not in (None, ""):
            result[key] = value
    return result


def _summarize_autocomplete(raw: Any, kind: str, query: str) -> dict[str, Any]:
    data = raw.get("data", raw) if isinstance(raw, dict) else raw
    if isinstance(data, dict):
        data = [data]
    items = [_safe_autocomplete_item(item) for item in (data or [])]
    return {"kind": kind, "query": query, "items": items[:100]}


def _summarize_configuration(raw: dict[str, Any]) -> dict[str, Any]:
    data = raw.get("data", [])
    if isinstance(data, dict):
        data = [data]
    items = []
    for item in data:
        attrs = item.get("attributes", {}) if isinstance(item, dict) else {}
        title = attrs.get("title")
        value = attrs.get("value")
        item_id = item.get("id") if isinstance(item, dict) else None
        sensitivity_text = " ".join(str(part or "") for part in (item_id, title))
        if SENSITIVE_CONFIG_KEY_RE.search(sensitivity_text):
            value = "[REDACTED]"
        items.append(
            {
                key: value
                for key, value in {
                    "id": item_id,
                    "type": item.get("type") if isinstance(item, dict) else None,
                    "title": title,
                    "value": value,
                }.items()
                if value is not None
            }
        )
    return {"items": items[:100]}


def _summarize_chart(raw: dict[str, Any], chart_name: str) -> dict[str, Any]:
    data = raw.get("data", raw)
    series = []
    if isinstance(data, dict):
        iterable = data.items()
        for label, values in iterable:
            entries = values if isinstance(values, list) else [values]
            series.append({"label": str(label), "entries": entries[:100]})
    elif isinstance(data, list):
        for item in data[:100]:
            if not isinstance(item, dict):
                series.append({"label": str(item), "entries": []})
                continue
            label = item.get("label") or item.get("name") or item.get("key") or item.get("title")
            entries = item.get("entries") or item.get("data") or item.get("values") or []
            if not isinstance(entries, list):
                entries = [entries]
            series.append({"label": label, "entries": entries[:100]})
    return {"chart": chart_name, "series": series}


def _summarize_insight_total(raw: dict[str, Any], insight_type: str) -> dict[str, Any]:
    data = raw.get("data", [])
    if isinstance(data, dict):
        data = [data]
    totals = []
    for item in data[:100]:
        attrs = item.get("attributes", item) if isinstance(item, dict) else {}
        totals.append(
            {
                key: attrs[key]
                for key in (
                    "amount",
                    "difference",
                    "currency_code",
                    "currency_symbol",
                    "start",
                    "end",
                )
                if isinstance(attrs, dict) and key in attrs
            }
        )
    return {"insight": f"{insight_type}_total", "totals": totals}


@mcp.tool()
async def firefly_status() -> dict[str, Any]:
    """Show non-secret Firefly MCP configuration and guarded read/write status."""

    return Settings.from_env().public_status()


@mcp.tool()
async def list_accounts(account_type: str = "asset", limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly accounts, summarized. Common types: asset, expense, revenue, liability."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get(
        "accounts", {"type": account_type, "limit": limit, "page": page}
    )
    return _summarize_collection(raw, "accounts")


@mcp.tool()
async def get_account(account_id: str) -> dict[str, Any]:
    """Fetch one Firefly account by ID, summarized."""

    account_id = _require_path_id(account_id, "account_id")
    raw = await FireflyClient().get(f"accounts/{account_id}")
    return _resource_summary(raw.get("data", {}))


@mcp.tool()
async def list_transactions(
    start: str | None = None,
    end: str | None = None,
    transaction_type: str | None = None,
    account_id: str | None = None,
    limit: int = 25,
    page: int = 1,
) -> dict[str, Any]:
    """List transactions in a date range, optionally scoped to an account ID."""

    start = _require_date(start, "start")
    end = _require_date(end, "end")
    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    if account_id is not None:
        account_id = _require_path_id(account_id, "account_id")
    path = f"accounts/{account_id}/transactions" if account_id else "transactions"
    raw = await FireflyClient().get(
        path,
        {
            "start": start,
            "end": end,
            "type": transaction_type,
            "limit": limit,
            "page": page,
        },
    )
    return _summarize_collection(raw, "transactions")


@mcp.tool()
async def get_transaction(transaction_group_id: str) -> dict[str, Any]:
    """Fetch one Firefly transaction group by ID, summarized."""

    transaction_group_id = _require_path_id(transaction_group_id, "transaction_group_id")
    raw = await FireflyClient().get(f"transactions/{transaction_group_id}")
    return _transaction_summary(raw.get("data", {}))


@mcp.tool()
async def list_budgets(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly budgets, summarized."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("budgets", {"limit": limit, "page": page})
    return _summarize_collection(raw, "budgets")


@mcp.tool()
async def list_categories(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly categories, summarized."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("categories", {"limit": limit, "page": page})
    return _summarize_collection(raw, "categories")


@mcp.tool()
async def list_tags(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly tags, summarized."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("tags", {"limit": limit, "page": page})
    return _summarize_collection(raw, "tags")


@mcp.tool()
async def list_bills(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly bills, summarized from the read-only /bills collection."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("bills", {"limit": limit, "page": page})
    return _summarize_collection(raw, "bills")


@mcp.tool()
async def list_subscriptions(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly recurring transactions/subscriptions, summarized."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("recurring", {"limit": limit, "page": page})
    return _summarize_collection(raw, "subscriptions")


@mcp.tool()
async def list_piggy_banks(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly piggy banks, summarized from the read-only /piggy-banks collection."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("piggy-banks", {"limit": limit, "page": page})
    return _summarize_collection(raw, "piggy_banks")


@mcp.tool()
async def list_rules(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly rules, summarized from the read-only /rules collection."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("rules", {"limit": limit, "page": page})
    return _summarize_collection(raw, "rules")


@mcp.tool()
async def list_attachments(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly attachments, summarized from the read-only /attachments collection."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("attachments", {"limit": limit, "page": page})
    return _summarize_collection(raw, "attachments")


@mcp.tool()
async def basic_summary(
    start: str,
    end: str,
    currency_code: str | None = None,
) -> dict[str, Any]:
    """Fetch Firefly's basic summary for a date range."""

    request = BasicSummaryRequest(
        start=_require_date(start, "start") or start,
        end=_require_date(end, "end") or end,
        currency_code=currency_code,
    )
    raw = await FireflyClient().get("summary/basic", request.params())
    return raw


@mcp.tool()
async def search_transactions(query: str, limit: int = 25, page: int = 1) -> dict[str, Any]:
    """Search Firefly transactions with the read-only /search/transactions endpoint."""

    query = _require_bounded_text(query, "query")
    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get(
        "search/transactions", {"query": query, "limit": limit, "page": page}
    )
    summary = _summarize_collection(raw, "transactions")
    summary.setdefault("meta", {})["query"] = query
    return summary


@mcp.tool()
async def autocomplete_firefly(kind: str, query: str, limit: int = 10) -> dict[str, Any]:
    """Autocomplete safe Firefly object kinds using the read-only /autocomplete/{kind} API."""

    kind = _require_choice(kind, "kind", AUTOCOMPLETE_KINDS)
    query = _require_bounded_text(query, "query")
    limit = _bounded_int(limit, "limit", 1, 100)
    raw = await FireflyClient().get(f"autocomplete/{kind}", {"query": query, "limit": limit})
    return _summarize_autocomplete(raw, kind, query)


@mcp.tool()
async def get_configuration() -> dict[str, Any]:
    """Fetch Firefly's read-only configuration values, summarized without secrets."""

    raw = await FireflyClient().get("configuration")
    return _summarize_configuration(raw)


@mcp.tool()
async def list_currencies(limit: int = 50, page: int = 1) -> dict[str, Any]:
    """List Firefly currencies from the read-only /currencies endpoint."""

    limit = _bounded_int(limit, "limit", 1, 100)
    page = _bounded_int(page, "page", 1, 10_000)
    raw = await FireflyClient().get("currencies", {"limit": limit, "page": page})
    return _summarize_currencies(raw)


@mcp.tool()
async def get_primary_currency() -> dict[str, Any]:
    """Fetch Firefly's primary currency from the read-only /currencies/primary endpoint."""

    raw = await FireflyClient().get("currencies/primary")
    return _summarize_currency(raw.get("data", {}))


@mcp.tool()
async def chart_account_overview(
    start: str,
    end: str,
    period: str | None = None,
    preselected: str | None = None,
) -> dict[str, Any]:
    """Fetch a bounded account overview chart for a date range."""

    start, end = _require_bounded_date_range(start, end)
    if period is not None:
        period = _require_mapped_choice(period, "period", ACCOUNT_CHART_PERIODS)
    if preselected is not None:
        preselected = _require_mapped_choice(preselected, "preselected", ACCOUNT_CHART_PRESELECTED)
    raw = await FireflyClient().get(
        "chart/account/overview",
        {"start": start, "end": end, "period": period, "preselected": preselected},
    )
    return _summarize_chart(raw, "account_overview")


@mcp.tool()
async def chart_budget_overview(start: str, end: str) -> dict[str, Any]:
    """Fetch a bounded budget overview chart for a date range."""

    start, end = _require_bounded_date_range(start, end)
    raw = await FireflyClient().get("chart/budget/overview", {"start": start, "end": end})
    return _summarize_chart(raw, "budget_overview")


@mcp.tool()
async def chart_category_overview(start: str, end: str) -> dict[str, Any]:
    """Fetch a bounded category overview chart for a date range."""

    start, end = _require_bounded_date_range(start, end)
    raw = await FireflyClient().get("chart/category/overview", {"start": start, "end": end})
    return _summarize_chart(raw, "category_overview")


@mcp.tool()
async def insight_total(
    insight_type: str,
    start: str,
    end: str,
    accounts: list[str] | None = None,
) -> dict[str, Any]:
    """Fetch read-only total insight values for expense, income, or transfer."""

    insight_type = _require_choice(insight_type, "insight_type", INSIGHT_TYPES)
    start, end = _require_bounded_date_range(start, end)
    account_ids = [_require_path_id(account, "account_id") for account in (accounts or [])]
    raw = await FireflyClient().get(
        f"insight/{insight_type}/total",
        {"start": start, "end": end, "accounts[]": account_ids or None},
    )
    return _summarize_insight_total(raw, insight_type)


def _build_transaction_update_payload(
    *,
    transaction_journal_id: str | None = None,
    transaction_type: str | None = None,
    date: str | None = None,
    description: str | None = None,
    amount: str | None = None,
    source_id: str | None = None,
    destination_id: str | None = None,
    source_name: str | None = None,
    destination_name: str | None = None,
    currency_code: str | None = None,
    category_name: str | None = None,
    budget_name: str | None = None,
    tags: list[str] | None = None,
    external_id: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    if transaction_type is not None:
        transaction_type = _require_choice(
            transaction_type, "transaction_type", {"withdrawal", "deposit", "transfer"}
        )
    if date is not None:
        date = _require_date(date, "date")
    if amount is not None:
        amount = _require_amount_string(amount)
    split = _clean_body(
        {
            "transaction_journal_id": transaction_journal_id,
            "type": transaction_type,
            "date": date,
            "description": description.strip() if isinstance(description, str) else description,
            "amount": amount,
            "source_id": source_id,
            "destination_id": destination_id,
            "source_name": source_name,
            "destination_name": destination_name,
            "currency_code": currency_code,
            "category_name": category_name,
            "budget_name": budget_name,
            "tags": tags,
            "external_id": external_id,
            "notes": notes,
        }
    )
    if not split:
        raise ValueError("at least one transaction field must be provided")
    return {"transactions": [split]}


@mcp.tool()
async def create_transaction(
    transaction_type: str,
    date: str,
    description: str,
    amount: str,
    source_id: str | None = None,
    destination_id: str | None = None,
    source_name: str | None = None,
    destination_name: str | None = None,
    currency_code: str | None = None,
    category_name: str | None = None,
    budget_name: str | None = None,
    tags: list[str] | None = None,
    external_id: str | None = None,
    notes: str | None = None,
    confirm_write: bool = False,
) -> dict[str, Any]:
    """Create a Firefly transaction group using the named /transactions endpoint.

    Live mode requires FIREFLY_MCP_ENABLE_WRITES=1 and confirm_write=True. Mock
    mode simulates success and never reads a Firefly token.
    """

    transaction_type = _require_choice(
        transaction_type, "transaction_type", {"withdrawal", "deposit", "transfer"}
    )
    date = _require_date(date, "date") or date
    description = _require_text(description, "description")
    amount = _require_amount_string(amount)
    if not (source_id or source_name):
        raise ValueError("source_id or source_name is required")
    if not (destination_id or destination_name):
        raise ValueError("destination_id or destination_name is required")
    split = _clean_body(
        {
            "type": transaction_type,
            "date": date,
            "description": description,
            "amount": amount,
            "source_id": source_id,
            "destination_id": destination_id,
            "source_name": source_name,
            "destination_name": destination_name,
            "currency_code": currency_code,
            "category_name": category_name,
            "budget_name": budget_name,
            "tags": tags,
            "external_id": external_id,
            "notes": notes,
        }
    )
    return await FireflyClient().post(
        "transactions", {"transactions": [split]}, confirm_write=confirm_write
    )


@mcp.tool()
async def preview_update_transaction(
    transaction_group_id: str,
    transaction_journal_id: str | None = None,
    transaction_type: str | None = None,
    date: str | None = None,
    description: str | None = None,
    amount: str | None = None,
    source_id: str | None = None,
    destination_id: str | None = None,
    source_name: str | None = None,
    destination_name: str | None = None,
    currency_code: str | None = None,
    category_name: str | None = None,
    budget_name: str | None = None,
    tags: list[str] | None = None,
    external_id: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Preview the /transactions/{id} update target and payload without any HTTP write."""

    transaction_group_id = _require_path_id(transaction_group_id, "transaction_group_id")
    payload = _build_transaction_update_payload(
        transaction_journal_id=transaction_journal_id,
        transaction_type=transaction_type,
        date=date,
        description=description,
        amount=amount,
        source_id=source_id,
        destination_id=destination_id,
        source_name=source_name,
        destination_name=destination_name,
        currency_code=currency_code,
        category_name=category_name,
        budget_name=budget_name,
        tags=tags,
        external_id=external_id,
        notes=notes,
    )
    return TransactionUpdatePreview(transaction_group_id, payload).to_dict()


@mcp.tool()
async def update_transaction(
    transaction_group_id: str,
    transaction_journal_id: str | None = None,
    transaction_type: str | None = None,
    date: str | None = None,
    description: str | None = None,
    amount: str | None = None,
    source_id: str | None = None,
    destination_id: str | None = None,
    source_name: str | None = None,
    destination_name: str | None = None,
    currency_code: str | None = None,
    category_name: str | None = None,
    budget_name: str | None = None,
    tags: list[str] | None = None,
    external_id: str | None = None,
    notes: str | None = None,
    confirm_write: bool = False,
) -> dict[str, Any]:
    """Update a Firefly transaction group through the named /transactions/{id} endpoint."""

    transaction_group_id = _require_path_id(transaction_group_id, "transaction_group_id")
    payload = _build_transaction_update_payload(
        transaction_journal_id=transaction_journal_id,
        transaction_type=transaction_type,
        date=date,
        description=description,
        amount=amount,
        source_id=source_id,
        destination_id=destination_id,
        source_name=source_name,
        destination_name=destination_name,
        currency_code=currency_code,
        category_name=category_name,
        budget_name=budget_name,
        tags=tags,
        external_id=external_id,
        notes=notes,
    )
    return await FireflyClient().put(
        f"transactions/{transaction_group_id}",
        payload,
        confirm_write=confirm_write,
    )


@mcp.tool()
async def delete_transaction(transaction_group_id: str, confirm_write: bool = False) -> dict[str, Any]:
    """Delete a Firefly transaction group through the named /transactions/{id} endpoint."""

    transaction_group_id = _require_path_id(transaction_group_id, "transaction_group_id")
    return await FireflyClient().delete(
        f"transactions/{transaction_group_id}", confirm_write=confirm_write
    )


@mcp.tool()
async def create_category(
    name: str,
    notes: str | None = None,
    confirm_write: bool = False,
) -> dict[str, Any]:
    """Create a Firefly category. Live mode requires explicit env and confirm_write."""

    body = _clean_body({"name": _require_text(name, "name"), "notes": notes})
    return await FireflyClient().post("categories", body, confirm_write=confirm_write)


@mcp.tool()
async def create_tag(
    tag: str,
    date: str | None = None,
    description: str | None = None,
    latitude: str | None = None,
    longitude: str | None = None,
    zoom_level: int | None = None,
    confirm_write: bool = False,
) -> dict[str, Any]:
    """Create a Firefly tag. Live mode requires explicit env and confirm_write."""

    if date is not None:
        date = _require_date(date, "date")
    body = _clean_body(
        {
            "tag": _require_text(tag, "tag"),
            "date": date,
            "description": description,
            "latitude": latitude,
            "longitude": longitude,
            "zoom_level": zoom_level,
        }
    )
    return await FireflyClient().post("tags", body, confirm_write=confirm_write)


@mcp.tool()
async def create_budget(
    name: str,
    active: bool = True,
    order: int | None = None,
    notes: str | None = None,
    confirm_write: bool = False,
) -> dict[str, Any]:
    """Create a Firefly budget. Live mode requires explicit env and confirm_write."""

    body = _clean_body(
        {"name": _require_text(name, "name"), "active": active, "order": order, "notes": notes}
    )
    return await FireflyClient().post("budgets", body, confirm_write=confirm_write)


@mcp.tool()
async def create_budget_limit(
    budget_id: str,
    start: str,
    end: str,
    amount: str,
    currency_code: str | None = None,
    currency_id: str | None = None,
    confirm_write: bool = False,
) -> dict[str, Any]:
    """Create a Firefly budget limit for a budget ID. Live mode requires explicit confirmation."""

    budget_id = _require_path_id(budget_id, "budget_id")
    body = _clean_body(
        {
            "start": _require_date(start, "start"),
            "end": _require_date(end, "end"),
            "amount": _require_amount_string(amount),
            "currency_code": currency_code,
            "currency_id": currency_id,
        }
    )
    return await FireflyClient().post(
        f"budgets/{budget_id}/limits", body, confirm_write=confirm_write
    )


def _mock_page_meta(params: dict[str, Any], total: int = 1) -> dict[str, Any]:
    limit = int(params.get("limit") or 50)
    page = int(params.get("page") or 1)
    pages = max(1, (total + limit - 1) // limit)
    return {
        "pagination": {
            "total": total,
            "count": min(limit, total),
            "per_page": limit,
            "current_page": page,
            "total_pages": pages,
        }
    }


def _mock_page_links(path: str, params: dict[str, Any], total: int = 1) -> dict[str, str | None]:
    limit = int(params.get("limit") or 50)
    page = int(params.get("page") or 1)
    pages = max(1, (total + limit - 1) // limit)
    return {
        "self": f"/{path}?page={page}&limit={limit}",
        "first": f"/{path}?page=1&limit={limit}",
        "prev": f"/{path}?page={page - 1}&limit={limit}" if page > 1 else None,
        "next": f"/{path}?page={page + 1}&limit={limit}" if page < pages else None,
        "last": f"/{path}?page={pages}&limit={limit}",
    }


def mock_response(path: str, params: dict[str, Any]) -> dict[str, Any]:
    """Synthetic Firefly-like responses used by tests and smoke checks."""

    normalized = path.strip("/")
    if normalized == "accounts":
        return {
            "data": [
                {
                    "id": "1",
                    "type": "accounts",
                    "attributes": {
                        "name": "Mock Everyday Account",
                        "type": params.get("type", "asset"),
                        "active": True,
                        "currency_code": "AUD",
                        "current_balance": "1234.56",
                        "current_balance_date": "2026-06-03",
                    },
                }
            ],
            "meta": _mock_page_meta(params),
            "links": _mock_page_links("accounts", params),
        }
    if normalized == "accounts/1":
        return {
            "data": {
                "id": "1",
                "type": "accounts",
                "attributes": {
                    "name": "Mock Everyday Account",
                    "type": "asset",
                    "active": True,
                    "currency_code": "AUD",
                    "current_balance": "1234.56",
                },
            }
        }
    if normalized in {"transactions", "accounts/1/transactions"}:
        return {
            "data": [
                {
                    "id": "99",
                    "type": "transactions",
                    "attributes": {
                        "group_title": None,
                        "transactions": [
                            {
                                "transaction_journal_id": "199",
                                "type": params.get("type", "withdrawal"),
                                "date": params.get("start", "2026-06-01") + "T12:00:00+10:00",
                                "description": "Mock cafe purchase",
                                "amount": "12.34",
                                "currency_code": "AUD",
                                "source_name": "Mock Everyday Account",
                                "destination_name": "Mock Cafe",
                                "category_name": "Food & Drink",
                                "budget_name": "Recommendation 1 — Food & Drink cap A$1,000 per period",
                                "external_id": "mock-external-id-1",
                            }
                        ],
                    },
                }
            ],
            "meta": _mock_page_meta(params),
            "links": _mock_page_links(normalized, params),
        }
    if normalized == "transactions/99":
        return mock_response("transactions", params)
    if normalized == "budgets":
        return {
            "data": [
                {
                    "id": "1",
                    "type": "budgets",
                    "attributes": {"name": "Mock Food Budget", "active": True},
                }
            ]
        }
    if normalized == "categories":
        return {
            "data": [
                {"id": "1", "type": "categories", "attributes": {"name": "Food & Drink"}}
            ]
        }
    if normalized == "tags":
        return {
            "data": [
                {"id": "1", "type": "tags", "attributes": {"tag": "banksync-import-mock"}}
            ]
        }
    if normalized == "search/transactions":
        raw = mock_response("transactions", {**params, "type": params.get("type", "withdrawal")})
        raw.setdefault("meta", {})["query"] = params.get("query")
        return raw
    if normalized.startswith("autocomplete/"):
        kind = normalized.split("/", 1)[1]
        fixtures: dict[str, list[dict[str, Any]]] = {
            "accounts": [{"id": "1", "name": "Mock Everyday Account", "type": "asset"}],
            "bills": [{"id": "1", "name": "Mock Internet Bill"}],
            "budgets": [{"id": "1", "name": "Mock Food Budget"}],
            "categories": [{"id": "1", "name": "Food & Drink"}],
            "currencies": [{"id": "1", "name": "Australian Dollar", "code": "AUD"}],
            "currencies-with-code": [{"id": "1", "name": "Australian Dollar", "code": "AUD"}],
            "object-groups": [{"id": "1", "title": "Mock Object Group"}],
            "piggy-banks": [{"id": "1", "name": "Mock Emergency Fund"}],
            "piggy-banks-with-balance": [
                {"id": "1", "name": "Mock Emergency Fund", "amount": "250.00"}
            ],
            "recurring": [{"id": "1", "name": "Mock Salary"}],
            "rule-groups": [{"id": "1", "title": "Mock Rule Group"}],
            "rules": [{"id": "1", "title": "Mock Categorize Cafe"}],
            "subscriptions": [{"id": "1", "name": "Mock Streaming"}],
            "tags": [{"id": "1", "tag": "banksync-import-mock", "name": "banksync-import-mock"}],
            "transaction-types": [{"id": "withdrawal", "name": "withdrawal"}],
            "transactions": [{"id": "99", "name": "Mock cafe purchase"}],
            "transactions-with-id": [
                {"id": "199", "name": "Mock cafe purchase", "transaction_journal_id": "199"}
            ],
        }
        return {"data": fixtures.get(kind, [])}
    if normalized == "configuration":
        return {
            "data": [
                {
                    "id": "configuration.is_demo_site",
                    "type": "configuration",
                    "attributes": {"title": "configuration.is_demo_site", "value": False},
                },
                {
                    "id": "configuration.api_secret",
                    "type": "configuration",
                    "attributes": {"title": "configuration.api_secret", "value": "mock-secret-value"},
                },
            ]
        }
    if normalized == "currencies":
        return {
            "data": [
                {
                    "id": "1",
                    "type": "currencies",
                    "attributes": {
                        "code": "AUD",
                        "name": "Australian Dollar",
                        "symbol": "A$",
                        "decimal_places": 2,
                        "enabled": True,
                        "default": True,
                    },
                }
            ],
            "meta": _mock_page_meta(params),
            "links": _mock_page_links("currencies", params),
        }
    if normalized == "currencies/primary":
        return {
            "data": {
                "id": "1",
                "type": "currencies",
                "attributes": {
                    "code": "AUD",
                    "name": "Australian Dollar",
                    "symbol": "A$",
                    "decimal_places": 2,
                    "enabled": True,
                    "default": True,
                    "is_primary": True,
                },
            }
        }
    if normalized == "chart/account/overview":
        return {
            "data": [
                {
                    "label": "Mock Everyday Account",
                    "entries": [{"date": params.get("end"), "value": "1234.56", "currency_code": "AUD"}],
                }
            ]
        }
    if normalized == "chart/budget/overview":
        return {
            "data": [
                {
                    "label": "Mock Food Budget",
                    "entries": [{"date": params.get("end"), "spent": "12.34", "currency_code": "AUD"}],
                }
            ]
        }
    if normalized == "chart/category/overview":
        return {
            "data": [
                {
                    "label": "Food & Drink",
                    "entries": [{"date": params.get("end"), "spent": "12.34", "currency_code": "AUD"}],
                }
            ]
        }
    if normalized in {
        "insight/expense/total",
        "insight/income/total",
        "insight/transfer/total",
    }:
        amount = "12.34" if "expense" in normalized else "0.00"
        return {
            "data": [
                {
                    "amount": amount,
                    "currency_code": "AUD",
                    "currency_symbol": "A$",
                    "start": params.get("start"),
                    "end": params.get("end"),
                }
            ]
        }
    if normalized == "summary/basic":
        return {
            "data": {
                "spent": {"amount": "12.34", "currency_code": params.get("currency_code", "AUD")},
                "earned": {"amount": "0.00", "currency_code": params.get("currency_code", "AUD")},
                "start": params.get("start"),
                "end": params.get("end"),
            }
        }
    return {"data": []}


def mock_write_response(
    method: str, path: str, json_body: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Synthetic write response that never touches live Firefly data."""

    body = json_body or {}
    data: dict[str, Any] | None
    if method == "POST" and path == "transactions":
        transactions = body.get("transactions", [])
        mocked_splits = []
        for index, split in enumerate(transactions, start=1):
            mocked = dict(split)
            mocked.setdefault("transaction_journal_id", f"mock-journal-{index}")
            mocked_splits.append(mocked)
        data = {
            "id": "mock-transaction-group-1",
            "type": "transactions",
            "attributes": {"group_title": None, "transactions": mocked_splits},
        }
    elif method == "PUT" and path.startswith("transactions/"):
        data = {
            "id": path.rsplit("/", 1)[-1],
            "type": "transactions",
            "attributes": {"group_title": None, "transactions": body.get("transactions", [])},
        }
    elif method == "DELETE" and path.startswith("transactions/"):
        data = None
    elif method == "POST" and path == "categories":
        data = {"id": "mock-category-1", "type": "categories", "attributes": body}
    elif method == "POST" and path == "tags":
        data = {"id": "mock-tag-1", "type": "tags", "attributes": body}
    elif method == "POST" and path == "budgets":
        data = {"id": "mock-budget-1", "type": "budgets", "attributes": body}
    elif method == "POST" and path.startswith("budgets/") and path.endswith("/limits"):
        data = {
            "id": "mock-budget-limit-1",
            "type": "budget-limits",
            "attributes": {**body, "budget_id": path.split("/")[1]},
        }
    else:
        data = {"id": "mock-write-1", "type": "mock-writes", "attributes": body}
    return {
        "write_performed": False,
        "write_simulated": True,
        "method": method,
        "path": path,
        "result": {"data": data},
    }


async def run_smoke() -> dict[str, Any]:
    """Run a no-secret mock smoke check without starting stdio transport."""

    os.environ["FIREFLY_MCP_MOCK"] = "1"
    return {
        "status": await firefly_status(),
        "accounts": await list_accounts(limit=2),
        "transactions": await list_transactions(start="2026-06-01", end="2026-06-30", limit=2),
        "transaction_search": await search_transactions(query="cafe", limit=2),
        "autocomplete_accounts": await autocomplete_firefly(kind="accounts", query="every", limit=2),
        "configuration": await get_configuration(),
        "currencies": await list_currencies(limit=2),
        "primary_currency": await get_primary_currency(),
        "account_chart": await chart_account_overview(
            start="2026-06-01", end="2026-06-30", period="1m", preselected="all"
        ),
        "expense_insight": await insight_total(
            insight_type="expense", start="2026-06-01", end="2026-06-30", accounts=["1"]
        ),
        "summary": await basic_summary(start="2026-06-01", end="2026-06-30", currency_code="AUD"),
        "bills": await list_bills(limit=2),
        "update_preview": await preview_update_transaction(
            transaction_group_id="99", description="Previewed mock update"
        ),
        "mock_write": await create_category(name="Mock Smoke Category"),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Safe Firefly III MCP server")
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="run a synthetic mock-mode smoke check instead of starting MCP stdio",
    )
    args = parser.parse_args(argv)
    if args.smoke:
        result = asyncio.run(run_smoke())
        print(json.dumps(result, indent=2, sort_keys=True))
        return
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
