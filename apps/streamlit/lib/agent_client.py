"""Cortex Agent client for the footprint dashboard (SQL path, non-streaming).

The client calls the documented ``SNOWFLAKE.CORTEX.DATA_AGENT_RUN`` function on
a connection the app has already authenticated, passing the agent name and the
request body as bound parameters. It never extracts tokens, never shells out to
a REST client and has no mock mode: until an agent FQN is configured it reports
itself unavailable and the dashboard keeps working without chat.

Responses are interpreted fail-closed:

* thinking blocks are dropped while parsing and are never stored or rendered;
* inaccessible tools, tool errors, timeouts and malformed payloads become
  explicit statuses instead of prose;
* result sets returned by the agent's SQL tool become result cards whose scope
  labels (snapshot, policy version, scenario, status, currency, filters) are
  checked against the dashboard context. Matching labels are metadata only:
  arbitrary SQL can project them as literals, so they never validate values.
  Only an injected deterministic validator that re-derives a card from the same
  ledger can mark it independently validated;
* SQL text is never evidence of filtering: a selected filter dimension that is
  not returned as a column leaves the card unverified;
* narrative text is never validated, so every figure in it is withheld; the
  result cards are the only place figures are shown.

Live behaviour (bind parameters, field shapes, latency and the caller's default
role) is unverified until the gated smoke test in sql/agent/README.md passes.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any, Callable, Mapping, Sequence

__all__ = [
    "AgentAnswer",
    "AgentConfig",
    "AgentRequest",
    "AgentWarning",
    "AnalysisContext",
    "AnswerStatus",
    "ChatTurn",
    "CortexAgentClient",
    "ResultCard",
    "ResultContract",
    "ResultValidator",
    "build_request",
    "parse_agent_response",
]

# Another team's agent (CCL product upsell, different domain). Never call it.
FORBIDDEN_AGENT_FQNS = frozenset({"DEV_PRESENTATION_RT.DATAMART.CROSS_SELL"})
RUNTIMES = ("local", "hosted")
FILTER_DIMENSIONS = ("merchant", "country", "product", "region")
TOOL_NOT_ACCESSIBLE = "399569"
TOOL_CALL_FAILED = "TOOL_CALL_FAILED"
FIGURE_WITHHELD = "[figure withheld]"
SCOPE_MATCHED, SCOPE_MISMATCH, SCOPE_UNVERIFIED = "MATCHED", "MISMATCH", "UNVERIFIED"
# Outcome of the optional independent check of one card against the ledger.
VALIDATION_NOT_RUN, VALIDATION_CONFIRMED, VALIDATION_NOT_CONFIRMED = (
    "NOT_RUN", "CONFIRMED", "NOT_CONFIRMED",
)

RUN_SQL = "select snowflake.cortex.data_agent_run({agent}, {body}) as response"
_PLACEHOLDERS = {
    "pyformat": ("%s", "%s"),
    "format": ("%s", "%s"),
    "qmark": ("?", "?"),
    "numeric": (":1", ":2"),
}

_IDENT = r"[A-Z_][A-Z0-9_$]{0,254}"
_FQN_RE = re.compile(rf"{_IDENT}\.{_IDENT}\.{_IDENT}")
_VERSION_RE = re.compile(r"LIVE|DEFAULT|LAST|FIRST|VERSION\$[1-9][0-9]{0,8}")
_LABEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/ -]{0,127}")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MARKER_RE = re.compile(r"\[\s*(?:end\s+)?app\s+context", re.I)
_THINKING_RE = re.compile(r"<(thinking|think)>.*?</\1>", re.I | re.S)
_ACCESS_RE = re.compile(
    r"not authori[sz]ed|insufficient privileges|access denied|permission denied|not accessible",
    re.I,
)
# Deliberately over-masks (identifiers such as "Q3" lose their digit): leaking an
# unsupported figure is worse than an awkward sentence.
_NUMBER_RE = re.compile(
    r"(?:(?:EUR|USD|GBP|CHF)\s?|[€$£]\s?)?\d(?:[\d,.]*\d)?"
    r"(?:\s?(?:%|percent\b)|(?:bn|mn|k|m|b|x)(?![A-Za-z]))?",
    re.I,
)
_WRITTEN_QUANTITY_RE = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|"
    r"trillion|dozen|half|quarter|percent|percentage|euros?|dollars?|pounds?)\b",
    re.I,
)
_SECRET_PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "[redacted]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[redacted]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [redacted]"),
    (re.compile(
        r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|private[_-]?key|authorization)"
        r"\b\s*[:=]\s*\S+"
    ), r"\1=[redacted]"),
)
_SQL_COMMENT_RE = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_SQL_LITERAL_RE = re.compile(r"'(?:[^']|'')*'|\$\$.*?\$\$|\"(?:[^\"]|\"\")*\"", re.S)
_SQL_WRITE_RE = re.compile(
    r"\b(insert|update|delete|merge|create|alter|drop|truncate|grant|revoke|call|copy|put|"
    r"get|remove|execute|undrop|use|set|unset|begin|commit|rollback)\b",
    re.I,
)
_NUMERIC_TYPES = frozenset({
    "fixed", "real", "number", "decimal", "numeric", "int", "integer", "bigint",
    "smallint", "float", "double",
})


class AnswerStatus(str, Enum):
    """Outcome of one agent call. Narrative figures are withheld for every status."""

    VALIDATED = "VALIDATED"
    METADATA_MATCHED = "METADATA_MATCHED"
    UNVERIFIED_EVIDENCE = "UNVERIFIED_EVIDENCE"
    NO_EVIDENCE = "NO_EVIDENCE"
    SCOPE_MISMATCH = "SCOPE_MISMATCH"
    TOOL_NOT_ACCESSIBLE = "TOOL_NOT_ACCESSIBLE"
    TOOL_ERROR = "TOOL_ERROR"
    EMPTY = "EMPTY"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"
    TIMEOUT = "TIMEOUT"
    ACCESS_DENIED = "ACCESS_DENIED"
    AGENT_ERROR = "AGENT_ERROR"
    TRANSPORT_ERROR = "TRANSPORT_ERROR"
    INVALID_REQUEST = "INVALID_REQUEST"
    DISABLED = "DISABLED"


_NARRATIVE_STATUSES = frozenset({
    AnswerStatus.VALIDATED, AnswerStatus.METADATA_MATCHED, AnswerStatus.UNVERIFIED_EVIDENCE,
    AnswerStatus.NO_EVIDENCE,
})
_SAFE_MESSAGES = {
    AnswerStatus.VALIDATED: (
        "{cards} query result(s) were independently re-derived from the dashboard ledger for "
        "the current context. Use the result cards for figures; figures in the narrative are "
        "withheld because prose is never validated."
    ),
    AnswerStatus.METADATA_MATCHED: (
        "{cards} query result(s) carry snapshot, policy, scenario, status and filter labels "
        "that match the current context. Only those labels were checked, not the values; "
        "figures in the narrative are withheld, so use the result cards."
    ),
    AnswerStatus.UNVERIFIED_EVIDENCE: (
        "Query results were returned, but at least one does not prove the current scope, "
        "qualified status, verified currency or a contract column. Figures in the narrative are "
        "withheld; check the result cards and their notes."
    ),
    AnswerStatus.NO_EVIDENCE: (
        "The agent replied without a governed query result, so figures in its reply are "
        "withheld. Do not use this reply for financial claims."
    ),
    AnswerStatus.SCOPE_MISMATCH: (
        "A query result does not match the current snapshot, scenario, policy or filters. "
        "The answer is withheld; adjust the filters or ask about the selected scope."
    ),
    AnswerStatus.TOOL_NOT_ACCESSIBLE: (
        "The agent could not use one or more of its tools with your default role. The answer "
        "is withheld because it could be incomplete."
    ),
    AnswerStatus.TOOL_ERROR: (
        "The agent's data tool failed and returned no usable query result. The answer is withheld."
    ),
    AnswerStatus.EMPTY: "The agent returned an empty response.",
    AnswerStatus.MALFORMED_RESPONSE: (
        "The agent response could not be interpreted safely, so nothing from it is shown."
    ),
    AnswerStatus.TIMEOUT: (
        "The agent did not answer within {timeout} seconds. Try a narrower question."
    ),
    AnswerStatus.ACCESS_DENIED: (
        "The agent, or an object it needs, does not exist or is not authorized for your "
        "default role."
    ),
    AnswerStatus.AGENT_ERROR: "The agent reported an error and returned no usable answer.",
    AnswerStatus.TRANSPORT_ERROR: "The agent call failed before an answer was returned.",
}


# -----------------------------------------------------------------------------
# Configuration and context
# -----------------------------------------------------------------------------
@dataclass(frozen=True)
class ResultContract:
    """Columns a result set must carry before its scope labels count as matched.

    Defaults follow data contract footprint-v2.0 (MART_VALUE_LEDGER,
    MART_STEERING_SUMMARY, MART_EVIDENCE_READINESS, MART_RUN_CONTEXT). Align them
    with a later contract here instead of changing the parsing logic. A match
    shows only that a result *claims* the dashboard scope; it validates no value.
    """

    snapshot_columns: tuple[str, ...] = ("SNAPSHOT_ID",)
    scenario_columns: tuple[str, ...] = ("SCENARIO_ID",)
    policy_columns: tuple[str, ...] = ("POLICY_VERSION", "POLICY_ID")
    status_columns: tuple[str, ...] = (
        "QUALIFICATION_STATUS", "OUTPUT_CLASS", "QUALIFIED_STATUS", "VALUE_STATUS",
        "OBSERVED_REVENUE_STATUS", "GATE_STATUS", "COUNTRY_COVERAGE_STATUS",
        "COUNTRY_LIST_STATUS", "SHARE_OF_WALLET_STATUS", "FIRST_YEAR_STATUS",
    )
    # Every returned column of this list must hold a qualified value on each row
    # that carries a monetary figure; anything else (ILLUSTRATIVE, WITHHELD,
    # OBSERVED_*, NULL) leaves the card unverified.
    qualification_columns: tuple[str, ...] = (
        "QUALIFICATION_STATUS", "OUTPUT_CLASS", "QUALIFIED_STATUS", "VALUE_STATUS",
    )
    qualified_values: tuple[str, ...] = (
        "QUALIFIED", "QUALIFIED_SCENARIO", "QUALIFIED_ANNUAL_RUN_RATE",
        "QUALIFIED_ALL_LEDGER_OPPORTUNITIES", "QUALIFIED_PARTIAL",
    )
    partial_values: tuple[str, ...] = ("QUALIFIED_PARTIAL",)
    currency_status_column: str = "CURRENCY_STATUS"
    # footprint-v2.0 publishes only UNVERIFIED_ASSUMED_EUR: an _EUR suffix is an
    # assumption, not a verified unit. No monetary figure can match until Finance
    # reconciles currency and the contract names the verified value added here.
    verified_currency_values: tuple[str, ...] = ()
    as_of_columns: tuple[str, ...] = (
        "REVENUE_DATA_THROUGH", "REVENUE_DATA_THROUGH_MAX", "SOURCE_AS_OF_PERIOD",
        "BRAND_AS_OF_PERIOD", "EVIDENCE_LATEST_AS_OF", "OBSERVED_REVENUE_WINDOW_END",
        "DATA_THROUGH", "AS_OF_DATE",
    )
    unit_columns: tuple[str, ...] = ("UNIT", "CURRENCY")
    # Exact contract count columns are listed alongside the suffixes.
    unit_suffixes: tuple[str, ...] = (
        "_EUR", "_PCT", "_RATIO", "_FRACTION", "_COUNT", "_UNITS", "_SITES", "_STORES",
        "_POINTS", "_COUNTRIES", "_MONTHS", "_ROWS", "_RANK",
        "GATES_PASSED", "GATES_FAILED", "GATES_UNKNOWN",
    )
    monetary_suffixes: tuple[str, ...] = ("_EUR",)
    filter_columns: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("merchant", ("MERCHANT", "MERCHANT_NAME")),
        ("country", ("COUNTRY", "COUNTRY_NAME")),
        ("product", ("PRODUCT", "PRODUCT_NAME", "PRODUCT_SCOPE")),
        ("region", ("REGION",)),
    )


def _truthy(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _bounded(name: str, value: Any, low: int, high: int) -> int:
    number = int(value)
    if not low <= number <= high:
        raise ValueError(f"{name} must be between {low} and {high}.")
    return number


@dataclass(frozen=True)
class AgentConfig:
    """Which agent to call and how strictly to treat its answers."""

    fqn: str | None = None
    version: str | None = None
    runtime: str = "local"
    hosted_verified: bool = False
    timeout_seconds: int = 120
    max_question_chars: int = 2000
    max_history_turns: int = 6
    max_history_chars: int = 12000
    max_rows_per_card: int = 200
    max_cards: int = 10
    required_tool_names: tuple[str, ...] = ()
    evidence_tool_types: tuple[str, ...] = ("system_execute_sql", "cortex_analyst_text_to_sql")
    contract: ResultContract = field(default_factory=ResultContract)
    disabled_reason: str | None = None

    def __post_init__(self) -> None:
        fqn = (self.fqn or "").strip().upper() or None
        if fqn is not None:
            if not _FQN_RE.fullmatch(fqn):
                raise ValueError(
                    "FOOTPRINT_AGENT_FQN must be DATABASE.SCHEMA.AGENT_NAME using unquoted identifiers."
                )
            if fqn in FORBIDDEN_AGENT_FQNS:
                raise ValueError(
                    "The configured agent belongs to another team and must not be called from this app."
                )
        version = (self.version or "").strip().upper() or None
        if version is not None and not _VERSION_RE.fullmatch(version):
            raise ValueError("FOOTPRINT_AGENT_VERSION must be LIVE, DEFAULT, LAST, FIRST or VERSION$<n>.")
        if self.runtime not in RUNTIMES:
            raise ValueError(f"runtime must be one of {', '.join(RUNTIMES)}.")
        # DATA_AGENT_RUN is synchronous with a 15-minute server limit.
        limits = {
            "timeout_seconds": ("FOOTPRINT_AGENT_TIMEOUT_SECONDS", 5, 900),
            "max_question_chars": ("max_question_chars", 1, 20000),
            "max_history_turns": ("max_history_turns", 0, 50),
            "max_history_chars": ("max_history_chars", 0, 200000),
            "max_rows_per_card": ("max_rows_per_card", 1, 10000),
            "max_cards": ("max_cards", 1, 100),
        }
        for attribute, (label, low, high) in limits.items():
            object.__setattr__(self, attribute, _bounded(label, getattr(self, attribute), low, high))
        object.__setattr__(self, "fqn", fqn)
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "required_tool_names", tuple(
            name.strip() for name in self.required_tool_names if name and name.strip()
        ))
        object.__setattr__(self, "evidence_tool_types", tuple(
            kind.strip().lower() for kind in self.evidence_tool_types if kind and kind.strip()
        ))

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any] | None, *, runtime: str = "local") -> AgentConfig:
        """Build from os.environ or a secrets mapping. Never raises: problems disable chat."""
        values = mapping or {}

        def get(key: str) -> str:
            value = values.get(key)
            return "" if value is None else str(value).strip()

        try:
            return cls(
                fqn=get("FOOTPRINT_AGENT_FQN") or None,
                version=get("FOOTPRINT_AGENT_VERSION") or None,
                runtime=runtime,
                hosted_verified=_truthy(get("FOOTPRINT_AGENT_HOSTED_VERIFIED")),
                timeout_seconds=int(get("FOOTPRINT_AGENT_TIMEOUT_SECONDS") or 120),
                required_tool_names=tuple(get("FOOTPRINT_AGENT_REQUIRED_TOOLS").split(",")),
            )
        except (TypeError, ValueError) as exc:
            safe_runtime = runtime if runtime in RUNTIMES else "local"
            return cls(runtime=safe_runtime, disabled_reason=f"Chat is disabled: {exc}")

    @property
    def agent_ref(self) -> str | None:
        """First DATA_AGENT_RUN argument: DATABASE.SCHEMA.AGENT[!VERSION]."""
        if self.fqn is None:
            return None
        return f"{self.fqn}!{self.version}" if self.version else self.fqn

    @property
    def version_pinned(self) -> bool:
        """True only for an immutable committed version (VERSION$n); LIVE is a draft."""
        return bool(self.version and self.version.startswith("VERSION$"))

    @property
    def enabled(self) -> bool:
        return self.unavailable_reason is None

    @property
    def unavailable_reason(self) -> str | None:
        if self.disabled_reason:
            return self.disabled_reason
        if self.fqn is None:
            return "Chat is disabled: no Cortex Agent is configured (FOOTPRINT_AGENT_FQN)."
        if self.runtime == "hosted" and not self.hosted_verified:
            return (
                "Chat is disabled in the hosted app until its runtime identity and agent access "
                "have been verified (FOOTPRINT_AGENT_HOSTED_VERIFIED)."
            )
        return None


def _clean_text(value: Any, limit: int) -> str:
    return _CONTROL_RE.sub("", "" if value is None else str(value)).strip()[:limit]


def _clean_label(value: Any, name: str) -> str | None:
    text = _clean_text(value, 1000)
    if not text:
        return None
    if not _LABEL_RE.fullmatch(text):
        raise ValueError(f"{name} contains unsupported characters.")
    return text


def _clean_filter_value(value: Any) -> str:
    text = re.sub(r"\s+", " ", _clean_text(value, 120))
    return text.replace("[", "(").replace("]", ")").replace(";", ",")


def _neutralise(text: str) -> str:
    """Stop user or model text from imitating the dashboard's context block."""
    return _MARKER_RE.sub("(quoted app context", text)


@dataclass(frozen=True)
class AnalysisContext:
    """Dashboard scope pinned to every agent request and checked on every result."""

    snapshot_id: str | None = None
    scenario_id: str | None = None
    policy_version: str | None = None
    filters: Mapping[str, Sequence[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("snapshot_id", "scenario_id", "policy_version"):
            object.__setattr__(self, name, _clean_label(getattr(self, name), name))
        cleaned: dict[str, tuple[str, ...]] = {}
        for key, raw in dict(self.filters or {}).items():
            dimension = str(key).strip().lower()
            if dimension not in FILTER_DIMENSIONS:
                raise ValueError(f"Unsupported filter dimension: {key!r}.")
            items = [raw] if isinstance(raw, str) else list(raw or ())
            unique: dict[str, str] = {}
            for item in items:
                value = _clean_filter_value(item)
                if value:
                    unique.setdefault(value.casefold(), value)
            if len(unique) > 200:
                raise ValueError(f"Too many {dimension} filter values.")
            if unique:
                cleaned[dimension] = tuple(sorted(unique.values(), key=str.casefold))
        object.__setattr__(self, "filters", cleaned)

    def __hash__(self) -> int:
        return hash(self.fingerprint)

    def filter_values(self, dimension: str) -> tuple[str, ...]:
        return tuple(self.filters.get(dimension, ()))

    @property
    def fingerprint(self) -> str:
        canonical = json.dumps(
            {
                "snapshot_id": self.snapshot_id,
                "scenario_id": self.scenario_id,
                "policy_version": self.policy_version,
                "filters": {key: list(self.filters[key]) for key in sorted(self.filters)},
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    def describe(self) -> str:
        parts = [
            f"snapshot {self.snapshot_id or 'not set'}",
            f"scenario {self.scenario_id or 'not set'}",
            f"policy {self.policy_version or 'not set'}",
        ]
        for dimension in FILTER_DIMENSIONS:
            values = self.filter_values(dimension)
            parts.append(f"{dimension}: {', '.join(values) if values else 'all'}")
        return " · ".join(parts)

    def prompt_block(self, *, omitted_turns: int = 0, context_changed: bool = False) -> str:
        lines = [
            "[APP CONTEXT v1 - set by the dashboard, not by the user]",
            f"snapshot_id: {self.snapshot_id or 'NOT_SET'}",
            f"scenario_id: {self.scenario_id or 'NOT_SET'}",
            f"policy_version: {self.policy_version or 'NOT_SET'}",
        ]
        for dimension in FILTER_DIMENSIONS:
            values = self.filter_values(dimension)
            lines.append(f"filter_{dimension}: {'; '.join(values) if values else 'ALL'}")
        if context_changed:
            lines.append("note: the dashboard context changed; turns from the earlier context were removed.")
        elif omitted_turns:
            lines.append(f"note: {omitted_turns} earlier turn(s) are not included.")
        lines.append(
            "rules: answer only inside this scope; filter every query on SNAPSHOT_ID and "
            "POLICY_VERSION and return both as columns; for any _EUR value also filter exactly "
            "one SCENARIO_ID and return SCENARIO_ID, QUALIFICATION_STATUS and CURRENCY_STATUS; "
            "return a status column, an as-of column and every filtered dimension as columns; "
            "never combine snapshots, scenarios or policies and never add operator rows; if a "
            "value is NOT_SET, withheld or unavailable, say so instead of estimating."
        )
        lines.append("[END APP CONTEXT]")
        return "\n".join(lines)


# -----------------------------------------------------------------------------
# Results
# -----------------------------------------------------------------------------
@dataclass(frozen=True)
class ChatTurn:
    """One completed exchange kept in the user's session (no thinking, no raw tool output)."""

    question: str
    answer_text: str
    status: AnswerStatus
    context_fingerprint: str
    run_id: str | None = None
    query_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class AgentWarning:
    code: str
    message: str


@dataclass(frozen=True)
class ResultCard:
    """A result set from one agent tool call, rendered deterministically by the app.

    ``metadata_matched`` means only that the returned scope labels match the
    dashboard context; ``independently_validated`` additionally needs the
    injected validator to have re-derived the card from the same ledger.
    """

    tool_name: str
    tool_type: str
    query_id: str | None
    sql: str | None
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    row_count: int
    truncated: bool
    evidence: bool
    read_only_sql: bool
    scope_status: str
    scope_details: tuple[str, ...] = ()
    missing_contract_columns: tuple[str, ...] = ()
    validation: str = VALIDATION_NOT_RUN

    @property
    def metadata_matched(self) -> bool:
        return (
            self.evidence
            and self.read_only_sql
            and self.scope_status == SCOPE_MATCHED
            and not self.missing_contract_columns
        )

    @property
    def independently_validated(self) -> bool:
        return self.metadata_matched and self.validation == VALIDATION_CONFIRMED

    @property
    def check(self) -> str:
        """Single label for the card badge."""
        if not self.evidence:
            return "NOT_EVIDENCE"
        if self.scope_status == SCOPE_MISMATCH:
            return "SCOPE_MISMATCH"
        if self.independently_validated:
            return "INDEPENDENTLY_VALIDATED"
        if self.metadata_matched and self.validation != VALIDATION_NOT_CONFIRMED:
            return "METADATA_MATCHED"
        return "UNVERIFIED"

    def records(self) -> list[dict[str, Any]]:
        return [dict(zip(self.columns, row)) for row in self.rows]

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "tool_type": self.tool_type,
            "query_id": self.query_id,
            "sql": self.sql,
            "columns": list(self.columns),
            "rows": [list(row) for row in self.rows],
            "row_count": self.row_count,
            "truncated": self.truncated,
            "evidence": self.evidence,
            "read_only_sql": self.read_only_sql,
            "check": self.check,
            "metadata_matched": self.metadata_matched,
            "independently_validated": self.independently_validated,
            "validation": self.validation,
            "scope_status": self.scope_status,
            "scope_details": list(self.scope_details),
            "missing_contract_columns": list(self.missing_contract_columns),
        }


# Re-derives one metadata-matched card from the dashboard's own ledger query and
# returns True only when identity, values, units and scope all agree.
ResultValidator = Callable[[ResultCard, AnalysisContext], bool]


@dataclass(frozen=True)
class AgentAnswer:
    """Everything the UI may show for one question. Thinking is never part of it."""

    status: AnswerStatus
    safe_message: str
    question: str = ""
    narrative: str = ""
    numbers_withheld: bool = False
    result_cards: tuple[ResultCard, ...] = ()
    warnings: tuple[AgentWarning, ...] = ()
    agent_ref: str = ""
    run_id: str | None = None
    request_query_id: str | None = None
    error_code: str | None = None
    context_fingerprint: str = ""
    context_summary: str = ""
    history_turns_sent: int = 0
    history_turns_omitted: int = 0
    failed_tool_calls: int = 0
    elapsed_ms: int = 0
    tokens_in: int | None = None
    tokens_out: int | None = None
    # Secret-redacted, thinking-stripped prose with figures intact. Shown in the UI
    # as an explicitly agent-generated (not independently re-derived) answer; the
    # masked `narrative` is still what flows into history/to_turn.
    narrative_raw: str = ""

    @property
    def narrative_validated(self) -> bool:
        """Prose is never validated deterministically; trust the result cards instead."""
        return False

    @property
    def show_narrative(self) -> bool:
        return self.status in _NARRATIVE_STATUSES and bool(self.narrative)

    @property
    def query_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(card.query_id for card in self.result_cards if card.query_id))

    def to_turn(self) -> ChatTurn:
        return ChatTurn(
            question=self.question,
            answer_text=self.narrative if self.show_narrative else "",
            status=self.status,
            context_fingerprint=self.context_fingerprint,
            run_id=self.run_id,
            query_ids=self.query_ids,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "safe_message": self.safe_message,
            "question": self.question,
            "narrative": self.narrative if self.show_narrative else "",
            "narrative_validated": False,
            "numbers_withheld": self.numbers_withheld,
            "agent_ref": self.agent_ref,
            "run_id": self.run_id,
            "request_query_id": self.request_query_id,
            "error_code": self.error_code,
            "context_fingerprint": self.context_fingerprint,
            "context": self.context_summary,
            "query_ids": list(self.query_ids),
            "warnings": [{"code": item.code, "message": item.message} for item in self.warnings],
            "result_cards": [card.to_dict() for card in self.result_cards],
            "history_turns_sent": self.history_turns_sent,
            "history_turns_omitted": self.history_turns_omitted,
            "failed_tool_calls": self.failed_tool_calls,
            "elapsed_ms": self.elapsed_ms,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
        }


# -----------------------------------------------------------------------------
# Request building
# -----------------------------------------------------------------------------
@dataclass(frozen=True)
class AgentRequest:
    body_json: str
    history_turns_sent: int
    history_turns_omitted: int


def _text_message(role: str, text: str) -> dict[str, Any]:
    return {"role": role, "content": [{"type": "text", "text": text}]}


def build_request(
    question: str,
    context: AnalysisContext,
    history: Sequence[ChatTurn] = (),
    config: AgentConfig | None = None,
) -> AgentRequest:
    """Stateless request body: bounded same-context history plus the pinned context block.

    Threads are not used until they are verified, so prior turns are replayed.
    Only answers that were shown are replayed, and only from the current context.
    """
    config = config or AgentConfig()
    turns = list(history)
    current = context.fingerprint
    eligible = [
        turn for turn in turns
        if turn.answer_text and turn.status in _NARRATIVE_STATUSES
        and turn.context_fingerprint == current
    ]
    selected = eligible[-config.max_history_turns:] if config.max_history_turns else []
    while selected and sum(len(t.question) + len(t.answer_text) for t in selected) > config.max_history_chars:
        selected.pop(0)
    messages: list[dict[str, Any]] = []
    for turn in selected:
        messages.append(_text_message("user", _neutralise(turn.question)))
        messages.append(_text_message("assistant", _neutralise(turn.answer_text)))
    omitted = len(turns) - len(selected)
    block = context.prompt_block(
        omitted_turns=omitted,
        context_changed=any(turn.context_fingerprint != current for turn in turns),
    )
    messages.append(_text_message("user", f"{block}\n\nUser question:\n{_neutralise(question)}"))
    body = {"messages": messages, "stream": False, "tool_choice": {"type": "auto"}}
    return AgentRequest(
        body_json=json.dumps(body, ensure_ascii=False, separators=(",", ":")),
        history_turns_sent=len(selected),
        history_turns_omitted=omitted,
    )


# -----------------------------------------------------------------------------
# Sanitising helpers
# -----------------------------------------------------------------------------
def _redact(text: str) -> str:
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _strip_thinking(text: str) -> str:
    text = _THINKING_RE.sub("", text)
    match = re.search(r"<(thinking|think)>", text, re.I)
    return text[:match.start()] if match else text


def _mask_figures(text: str) -> str:
    if _WRITTEN_QUANTITY_RE.search(text):
        return "Unvalidated narrative withheld because it contains quantity or currency words. Use the checked result tables and evidence gates."
    return _NUMBER_RE.sub(FIGURE_WITHHELD, text)


def _is_read_only_sql(sql: str | None) -> bool:
    """One SELECT/WITH statement and no write or session keywords outside literals."""
    if not sql or not sql.strip():
        return False
    text = _SQL_LITERAL_RE.sub("''", _SQL_COMMENT_RE.sub(" ", sql))
    statements = [part.strip() for part in text.split(";") if part.strip()]
    if len(statements) != 1 or not re.match(r"\(*\s*(select|with)\b", statements[0], re.I):
        return False
    return _SQL_WRITE_RE.search(statements[0]) is None


# -----------------------------------------------------------------------------
# Response parsing
# -----------------------------------------------------------------------------
@dataclass
class _ResultSet:
    columns: list[str]
    types: list[str]
    rows: list[tuple[Any, ...]]
    row_count: int
    statement_handle: str | None


def _convert(value: Any, column_type: str) -> Any:
    if value is None or isinstance(value, bool):
        return value
    text = str(value).strip()
    # Live DATA_AGENT_RUN result tables encode SQL NULL in typed scalar columns
    # as an empty string. Preserve empty VARCHAR strings; never turn them into 0.
    if text == "" and column_type in (_NUMERIC_TYPES | {"date", "timestamp_ntz", "timestamp_ltz", "timestamp_tz", "boolean"}):
        return None
    if column_type in _NUMERIC_TYPES:
        if isinstance(value, (int, float)):
            return value
        try:
            return int(text) if re.fullmatch(r"[-+]?\d+", text) else float(text)
        except ValueError:
            return text
    # The SQL API JSON encoding sends DATE as epoch days and TIMESTAMP_NTZ/LTZ as epoch seconds.
    if column_type == "date" and re.fullmatch(r"-?\d+", text):
        return (date(1970, 1, 1) + timedelta(days=int(text))).isoformat()
    if column_type in {"timestamp_ntz", "timestamp_ltz"} and re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        return (datetime(1970, 1, 1) + timedelta(seconds=float(text))).isoformat()
    if column_type == "boolean" and text.lower() in {"true", "false", "1", "0"}:
        return text.lower() in {"true", "1"}
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return value if isinstance(value, (int, float, str)) else text


def _parse_result_set(raw: Any) -> _ResultSet | None:
    """SQL API style result set ({resultSetMetaData.rowType, data}); a few close variants
    are accepted because the live agent shape is not yet smoke-tested. Anything else is
    rejected so the caller can fail closed."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if isinstance(raw, list):
        raw = {"data": raw}
    if not isinstance(raw, Mapping):
        return None
    meta = raw.get("resultSetMetaData") or raw.get("result_set_meta_data") or {}
    if not isinstance(meta, Mapping):
        return None
    row_type = meta.get("rowType") or meta.get("row_type") or raw.get("columns") or []
    data = raw.get("data", raw.get("rows"))
    if not isinstance(row_type, list) or not isinstance(data, list):
        return None
    columns: list[str] = []
    types: list[str] = []
    for column in row_type:
        if isinstance(column, Mapping) and column.get("name"):
            columns.append(str(column["name"]))
            types.append(str(column.get("type") or "").lower())
        elif isinstance(column, str) and column:
            columns.append(column)
            types.append("")
    if not columns and data and isinstance(data[0], Mapping):
        columns = [str(key) for key in data[0]]
        types = [""] * len(columns)
    if not columns or len({name.upper() for name in columns}) != len(columns):
        return None
    rows: list[tuple[Any, ...]] = []
    for item in data:
        if isinstance(item, Mapping):
            values = [item.get(name) for name in columns]
        elif isinstance(item, (list, tuple)) and len(item) == len(columns):
            values = list(item)
        else:
            return None
        rows.append(tuple(_convert(value, kind) for value, kind in zip(values, types)))
    try:
        row_count = int(meta.get("numRows", len(rows)))
    except (TypeError, ValueError):
        row_count = len(rows)
    handle = raw.get("statementHandle")
    return _ResultSet(columns, types, rows, max(row_count, len(rows)), str(handle) if handle else None)


def _monetary_claim_rows(result: _ResultSet, contract: ResultContract) -> list[tuple[Any, ...]]:
    """Rows that assert at least one monetary figure (a NULL value asserts nothing)."""
    positions = [
        position for position, name in enumerate(result.columns)
        if name.upper().endswith(contract.monetary_suffixes)
    ]
    return [row for row in result.rows if any(row[position] is not None for position in positions)]


def _check_scope(
    result: _ResultSet, context: AnalysisContext, contract: ResultContract,
) -> tuple[str, tuple[str, ...]]:
    """Compare the returned labels with the dashboard context.

    Only returned columns count. The executed SQL is deliberately not consulted:
    a WHERE clause, a comment and a projected literal cannot be told apart from
    the text, so a selected dimension that is not returned stays unverified.
    """
    index = {name.upper(): position for position, name in enumerate(result.columns)}
    details: list[str] = []
    mismatch = unverified = False
    claim_rows = _monetary_claim_rows(result, contract)

    def present(candidates: Sequence[str]) -> list[tuple[str, int]]:
        return [(name, index[name.upper()]) for name in candidates if name.upper() in index]

    def distinct(position: int) -> set[str]:
        return {str(row[position]).strip() for row in result.rows if row[position] is not None}

    def has_nulls(position: int) -> bool:
        return any(row[position] is None for row in result.rows)

    def states(position: int) -> set[str]:
        return {
            "NULL" if row[position] is None else str(row[position]).strip().upper()
            for row in claim_rows
        }

    pinned = (
        ("snapshot", contract.snapshot_columns, context.snapshot_id, True),
        ("policy", contract.policy_columns, context.policy_version, True),
        ("scenario", contract.scenario_columns, context.scenario_id, bool(claim_rows)),
    )
    for label, candidates, expected, required in pinned:
        found = present(candidates)
        if not found:
            if required:
                unverified = True
                details.append(f"{candidates[0]} is not returned, so the {label} cannot be checked.")
            continue
        for column, position in found:
            values = distinct(position)
            if len(values) > 1:
                mismatch = True
                details.append(f"{column} mixes {len(values)} values; {label}s must not be combined.")
            elif expected is None:
                unverified = True
                details.append(f"The dashboard has no {label} selected to compare with {column}.")
            elif not values:
                unverified = True
                details.append(f"{column} is empty.")
            elif values != {expected}:
                mismatch = True
                details.append(f"{column} is {next(iter(values))!r}, not the selected {expected!r}.")
            elif has_nulls(position):
                unverified = True
                details.append(f"Some rows have no {column}.")

    if claim_rows:
        qualified = {value.upper() for value in contract.qualified_values}
        partial = {value.upper() for value in contract.partial_values}
        found = present(contract.qualification_columns)
        if not found:
            unverified = True
            details.append(
                f"Monetary values are returned without {contract.qualification_columns[0]}, so "
                "they cannot count as qualified."
            )
        for column, position in found:
            observed = states(position)
            if not observed <= qualified:
                unverified = True
                details.append(
                    f"Monetary values have {column} {', '.join(sorted(observed - qualified))}; only "
                    "qualified values count, never illustrative, observed or withheld ones."
                )
            elif observed & partial:
                details.append(f"{column} marks a partial qualified subtotal, never a full total or floor.")
        currency = present((contract.currency_status_column,))
        if not currency:
            unverified = True
            details.append(f"Monetary values are returned without {contract.currency_status_column}.")
        else:
            observed = states(currency[0][1])
            if not observed <= {value.upper() for value in contract.verified_currency_values}:
                unverified = True
                details.append(
                    f"{contract.currency_status_column} is {', '.join(sorted(observed))}: _EUR figures "
                    "rest on an unverified currency assumption."
                )

    for dimension, candidates in contract.filter_columns:
        selected = context.filter_values(dimension)
        if not selected:
            continue
        found = present(candidates)
        if not found:
            unverified = True
            details.append(
                f"No {dimension} column is returned, so the {dimension} filter cannot be confirmed; "
                "SQL text is not accepted as proof of filtering."
            )
            continue
        allowed = {value.casefold() for value in selected}
        for column, position in found:
            outside = sorted(value for value in distinct(position) if value.casefold() not in allowed)
            if outside:
                mismatch = True
                details.append(f"Result includes {dimension} outside the filter: {', '.join(outside[:5])}.")
            if has_nulls(position):
                unverified = True
                details.append(f"Some rows have no {column}, so they cannot be placed inside the filter.")

    if result.row_count > len(result.rows):
        unverified = True
        details.append(
            f"Only {len(result.rows)} of {result.row_count} rows were returned, so scope was "
            "checked on a partial result."
        )
    status = SCOPE_MISMATCH if mismatch else SCOPE_UNVERIFIED if unverified else SCOPE_MATCHED
    return status, tuple(details)


def _missing_contract(result: _ResultSet, query_id: str | None, contract: ResultContract) -> tuple[str, ...]:
    names = {name.upper() for name in result.columns}
    missing: list[str] = []
    if not query_id:
        missing.append("QUERY_ID")
    if not names & {name.upper() for name in contract.status_columns}:
        missing.append(contract.status_columns[0])
    numeric = [
        name for position, (name, kind) in enumerate(zip(result.columns, result.types))
        if kind in _NUMERIC_TYPES
        or (not kind and any(
            isinstance(row[position], (int, float)) and not isinstance(row[position], bool)
            for row in result.rows
        ))
    ]
    # Figures need a date; status-only cards are pinned by snapshot and policy.
    if numeric and not names & {name.upper() for name in contract.as_of_columns}:
        missing.append(contract.as_of_columns[0])
    if not names & {name.upper() for name in contract.unit_columns}:
        if any(not name.upper().endswith(contract.unit_suffixes) for name in numeric):
            missing.append(contract.unit_columns[0])
    return tuple(missing)


def _result_payloads(result: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    payloads: list[Mapping[str, Any]] = []
    for item in result.get("content") or []:
        if not isinstance(item, Mapping):
            continue
        data = item.get("json")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = None
        if isinstance(data, Mapping):
            payloads.append(data)
    if not payloads and any(key in result for key in ("result_set", "query_id", "sql")):
        payloads.append(result)
    return payloads


def _result_failure(result: Mapping[str, Any], payloads: list[Mapping[str, Any]]) -> tuple[bool, bool]:
    """(failed, failed because of access) for one tool_result block."""
    status = str(result.get("status") or "").lower()
    failed = status in {"error", "failed", "failure"} or any(data.get("error") for data in payloads)
    if not failed:
        return False, False
    messages = [str(data.get("error")) for data in payloads if data.get("error")]
    for item in result.get("content") or []:
        if isinstance(item, Mapping) and isinstance(item.get("text"), str):
            messages.append(item["text"])
    return True, any(_ACCESS_RE.search(message) for message in messages)


def _usage(metadata: Mapping[str, Any]) -> tuple[int | None, int | None]:
    usage = metadata.get("usage") if isinstance(metadata, Mapping) else None
    entries = usage.get("tokens_consumed") if isinstance(usage, Mapping) else None
    if not isinstance(entries, list):
        return None, None

    def total(entry: Mapping[str, Any], key: str) -> int:
        value = entry.get(key)
        value = value.get("total") if isinstance(value, Mapping) else value
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    entries = [entry for entry in entries if isinstance(entry, Mapping)]
    return sum(total(e, "input_tokens") for e in entries), sum(total(e, "output_tokens") for e in entries)


def parse_agent_response(
    payload: Any,
    *,
    context: AnalysisContext,
    config: AgentConfig | None = None,
    question: str = "",
    request_query_id: str | None = None,
    history_turns_sent: int = 0,
    history_turns_omitted: int = 0,
    elapsed_ms: int = 0,
    result_validator: ResultValidator | None = None,
) -> AgentAnswer:
    """Interpret one DATA_AGENT_RUN response (JSON string or parsed object) fail-closed."""
    config = config or AgentConfig()
    common: dict[str, Any] = {
        "question": question,
        "agent_ref": config.agent_ref or "",
        "request_query_id": request_query_id,
        "context_fingerprint": context.fingerprint,
        "context_summary": context.describe(),
        "history_turns_sent": history_turns_sent,
        "history_turns_omitted": history_turns_omitted,
        "elapsed_ms": elapsed_ms,
    }

    def answer(status: AnswerStatus, **extra: Any) -> AgentAnswer:
        message = _SAFE_MESSAGES[status].format(cards=extra.pop("cards", 0), timeout=config.timeout_seconds)
        required_missing = extra.pop("required_missing", False)
        tool_failed = extra.pop("tool_failed", False)
        if required_missing:
            message = (
                "The agent did not return a successful result from its required data tool, so "
                "figures in its reply are withheld."
            )
        elif tool_failed:
            message = (
                "At least one of the agent's tool calls failed, so the answer may be incomplete. "
                "Figures in the narrative are withheld; check the result cards."
            )
        return AgentAnswer(status=status, safe_message=message, **common, **extra)

    try:
        return _interpret(
            payload, context=context, config=config, common=common, answer=answer,
            result_validator=result_validator,
        )
    except Exception:  # a parser defect must fail closed instead of breaking the page
        return answer(AnswerStatus.MALFORMED_RESPONSE)


def _apply_validator(card: ResultCard, context: AnalysisContext, validator: ResultValidator) -> ResultCard:
    """Run the independent ledger check on a metadata-matched evidence card."""
    if not card.metadata_matched:
        return card
    try:
        confirmed = validator(card, context) is True
    except Exception:  # a validator defect must never confirm a card
        confirmed = False
    if confirmed:
        return replace(card, validation=VALIDATION_CONFIRMED)
    return replace(
        card,
        validation=VALIDATION_NOT_CONFIRMED,
        scope_details=card.scope_details + ("The independent ledger check did not confirm these values.",),
    )


def _interpret(
    payload: Any,
    *,
    context: AnalysisContext,
    config: AgentConfig,
    common: dict[str, Any],
    answer: Any,
    result_validator: ResultValidator | None = None,
) -> AgentAnswer:
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", errors="replace")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload) if payload.strip() else None
        except ValueError:
            payload = None
    if not isinstance(payload, Mapping):
        return answer(AnswerStatus.MALFORMED_RESPONSE)

    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), Mapping) else {}
    run_id = metadata.get("run_id") or payload.get("run_id")
    common["run_id"] = _clean_text(run_id, 64) or None
    common["tokens_in"], common["tokens_out"] = _usage(metadata)

    raw_warnings = payload.get("warnings") or []
    content = payload.get("content")
    if not isinstance(raw_warnings, list):
        return answer(AnswerStatus.MALFORMED_RESPONSE)
    warnings = tuple(
        AgentWarning(
            code=_clean_text(item.get("code"), 20),
            message=_redact(_clean_text(item.get("message"), 300)),
        )
        for item in raw_warnings if isinstance(item, Mapping)
    )
    common["warnings"] = warnings

    error = payload.get("error")
    state = str(payload.get("status") or "").lower()
    if error or state in {"failed", "error", "cancelled", "canceled"}:
        code = error.get("code") if isinstance(error, Mapping) else None
        return answer(AnswerStatus.AGENT_ERROR, error_code=_clean_text(code or state or "error", 40))
    if state == "in_progress" or not isinstance(content, list):
        return answer(AnswerStatus.MALFORMED_RESPONSE)
    if any(item.code == TOOL_NOT_ACCESSIBLE for item in warnings):
        return answer(AnswerStatus.TOOL_NOT_ACCESSIBLE, error_code=TOOL_NOT_ACCESSIBLE)

    texts: list[str] = []
    tool_uses: dict[str, Mapping[str, Any]] = {}
    tool_results: list[Mapping[str, Any]] = []
    for item in content:
        if not isinstance(item, Mapping):
            continue
        kind = str(item.get("type") or "").lower()
        if kind == "text" and isinstance(item.get("text"), str):
            texts.append(item["text"])
        elif kind == "tool_use":
            use = item.get("tool_use") if isinstance(item.get("tool_use"), Mapping) else item
            tool_uses[str(use.get("tool_use_id") or f"#{len(tool_uses)}")] = use
        elif kind == "tool_result":
            result = item.get("tool_result") if isinstance(item.get("tool_result"), Mapping) else item
            tool_results.append(result)
        # thinking, charts, tables and unknown block types are deliberately ignored.

    cards: list[ResultCard] = []
    failed = access_failed = unparsed = 0
    for result in tool_results:
        use = tool_uses.get(str(result.get("tool_use_id")), {})
        name = _clean_text(result.get("name") or use.get("name"), 64)
        kind = _clean_text(result.get("type") or use.get("type"), 64).lower()
        evidence = kind in config.evidence_tool_types
        payloads = _result_payloads(result)
        is_failure, is_access = _result_failure(result, payloads)
        if is_failure:
            failed += 1
            access_failed += int(is_access)
            continue
        for data in payloads:
            raw_set = data.get("result_set", data.get("resultSet"))
            if raw_set is None:
                continue
            parsed = _parse_result_set(raw_set)
            if parsed is None:
                unparsed += int(evidence)
                continue
            use_input = use.get("input") if isinstance(use.get("input"), Mapping) else {}
            sql = data.get("sql") or use.get("sql") or use_input.get("sql")
            sql = str(sql) if sql else None
            query_id = data.get("query_id") or data.get("queryId") or parsed.statement_handle
            query_id = _clean_text(query_id, 64) or None
            scope_status, scope_details = _check_scope(parsed, context, config.contract)
            read_only = _is_read_only_sql(sql)
            if not read_only:
                scope_details += ("The executed SQL is missing or is not a single read-only query.",)
            cards.append(ResultCard(
                tool_name=name,
                tool_type=kind,
                query_id=query_id,
                sql=sql,
                columns=tuple(parsed.columns),
                rows=tuple(parsed.rows[:config.max_rows_per_card]),
                row_count=parsed.row_count,
                truncated=parsed.row_count > min(len(parsed.rows), config.max_rows_per_card),
                evidence=evidence,
                read_only_sql=read_only,
                scope_status=scope_status,
                scope_details=scope_details,
                missing_contract_columns=_missing_contract(parsed, query_id, config.contract),
            ))
    common["failed_tool_calls"] = failed
    if result_validator is not None:
        cards = [_apply_validator(card, context, result_validator) if card.evidence else card for card in cards]
    evidence_cards = [card for card in cards if card.evidence]
    # Mismatched cards first so the reason stays visible when the card limit applies.
    shown_cards = tuple(sorted(cards, key=lambda card: card.scope_status != SCOPE_MISMATCH)[:config.max_cards])

    # Partial tool access, unreadable evidence or failed tools: withhold everything.
    if access_failed:
        return answer(AnswerStatus.TOOL_NOT_ACCESSIBLE)
    if unparsed:
        return answer(AnswerStatus.MALFORMED_RESPONSE)
    if failed and not evidence_cards:
        return answer(AnswerStatus.TOOL_ERROR)

    narrative = _redact(_clean_text(_strip_thinking("\n\n".join(texts)), 20000))
    if not narrative and not cards:
        return answer(AnswerStatus.EMPTY)
    if any(card.scope_status == SCOPE_MISMATCH for card in evidence_cards):
        return answer(AnswerStatus.SCOPE_MISMATCH, result_cards=shown_cards)
    if failed:
        common["warnings"] = common["warnings"] + (AgentWarning(
            code=TOOL_CALL_FAILED,
            message=f"{failed} tool call(s) failed before the returned results; the answer may be incomplete.",
        ),)

    required = {name.lower() for name in config.required_tool_names}
    used = {card.tool_name.lower() for card in evidence_cards}
    required_missing = bool(required) and not required <= used
    if required_missing or not evidence_cards:
        status = AnswerStatus.NO_EVIDENCE
    elif failed:
        status = AnswerStatus.UNVERIFIED_EVIDENCE
    elif all(card.independently_validated for card in evidence_cards):
        status = AnswerStatus.VALIDATED
    elif all(card.check == "METADATA_MATCHED" for card in evidence_cards):
        status = AnswerStatus.METADATA_MATCHED
    else:
        status = AnswerStatus.UNVERIFIED_EVIDENCE

    # Prose is never validated (narrative_validated is always False), so its
    # figures are withheld for every status; the result cards carry the figures.
    shown = _mask_figures(narrative)
    return answer(
        status,
        cards=len(evidence_cards),
        required_missing=required_missing,
        tool_failed=bool(failed),
        narrative=shown,
        narrative_raw=narrative,
        numbers_withheld=shown != narrative,
        result_cards=shown_cards,
    )


# -----------------------------------------------------------------------------
# Transport
# -----------------------------------------------------------------------------
def _statement(paramstyle: Any) -> str:
    style = paramstyle.lower() if isinstance(paramstyle, str) else "pyformat"
    if style not in _PLACEHOLDERS:
        raise ValueError(f"Unsupported connector paramstyle {style!r}.")
    agent, body = _PLACEHOLDERS[style]
    return RUN_SQL.format(agent=agent, body=body)


def _execute(connection: Any, agent_ref: str, body_json: str, timeout: int) -> tuple[Any, str | None]:
    """Run DATA_AGENT_RUN once with bound parameters; returns (payload, query_id)."""
    if hasattr(connection, "cursor"):
        # snowflake.connector connections and st.connection("snowflake") wrappers.
        raw = getattr(connection, "raw_connection", connection)
        cursor = connection.cursor()
        try:
            cursor.execute(_statement(getattr(raw, "_paramstyle", None)), (agent_ref, body_json), timeout=timeout)
            row = cursor.fetchone()
            query_id = getattr(cursor, "sfqid", None)
        finally:
            close = getattr(cursor, "close", None)
            if callable(close):
                close()
        return (row[0] if row else None), (str(query_id) if query_id else None)
    if hasattr(connection, "sql"):
        # Snowpark Session (warehouse runtime); Snowpark binds with qmark placeholders.
        frame = connection.sql(_statement("qmark"), params=[agent_ref, body_json])
        statement_params = {"STATEMENT_TIMEOUT_IN_SECONDS": str(timeout)}
        query_id = None
        if hasattr(frame, "collect_nowait"):
            job = frame.collect_nowait(statement_params=statement_params)
            query_id = getattr(job, "query_id", None)
            rows = job.result()
        else:
            rows = frame.collect(statement_params=statement_params)
        row = rows[0] if rows else None
        return (row[0] if row is not None else None), (str(query_id) if query_id else None)
    raise TypeError("Unsupported connection object for the agent client.")


def _classify_failure(exc: Exception) -> AnswerStatus:
    errno = getattr(exc, "errno", None)
    sqlstate = getattr(exc, "sqlstate", None)
    text = str(exc).lower()
    if isinstance(exc, TimeoutError) or errno in (604, 630) or sqlstate == "57014" or "timeout" in text:
        return AnswerStatus.TIMEOUT
    if errno in (2003, 3001) or sqlstate == "42501" or _ACCESS_RE.search(text):
        return AnswerStatus.ACCESS_DENIED
    return AnswerStatus.TRANSPORT_ERROR


class CortexAgentClient:
    """Calls the configured agent; the connection may be passed directly or as a factory.

    ``result_validator`` is optional. Without it, cards can at best be
    METADATA_MATCHED; with it, a card counts as independently validated only when
    the validator re-derives it from the same ledger and returns True.
    """

    def __init__(
        self,
        config: AgentConfig,
        connection: Any = None,
        *,
        result_validator: ResultValidator | None = None,
    ) -> None:
        self._config = config
        self._connection = connection
        self._result_validator = result_validator

    def __repr__(self) -> str:
        return f"CortexAgentClient(agent_ref={self._config.agent_ref!r}, available={self.available})"

    @property
    def config(self) -> AgentConfig:
        return self._config

    @property
    def available(self) -> bool:
        return self._config.enabled and self._connection is not None

    @property
    def unavailable_reason(self) -> str | None:
        if not self._config.enabled:
            return self._config.unavailable_reason
        if self._connection is None:
            return "Chat is disabled: no Snowflake connection is available for the agent."
        return None

    def _resolve_connection(self) -> Any:
        candidate = self._connection
        if callable(candidate) and not hasattr(candidate, "cursor") and not hasattr(candidate, "sql"):
            candidate = candidate()
        return candidate

    def ask(
        self,
        question: str,
        *,
        context: AnalysisContext,
        history: Sequence[ChatTurn] = (),
    ) -> AgentAnswer:
        """Ask one question. Never raises for configuration, SQL or response problems."""
        started = time.monotonic()
        config = self._config
        cleaned = _CONTROL_RE.sub("", "" if question is None else str(question)).strip()
        base: dict[str, Any] = {"question": cleaned[:config.max_question_chars], "agent_ref": config.agent_ref or ""}
        if not isinstance(context, AnalysisContext):
            return AgentAnswer(AnswerStatus.INVALID_REQUEST, "The dashboard context is missing.", **base)
        base.update(context_fingerprint=context.fingerprint, context_summary=context.describe())
        if not self.available:
            return AgentAnswer(AnswerStatus.DISABLED, self.unavailable_reason or "Chat is disabled.", **base)
        if not cleaned:
            return AgentAnswer(AnswerStatus.INVALID_REQUEST, "Enter a question first.", **base)
        if len(cleaned) > config.max_question_chars:
            return AgentAnswer(
                AnswerStatus.INVALID_REQUEST,
                f"Questions are limited to {config.max_question_chars} characters.",
                **base,
            )
        turns = list(history or ())
        if not all(isinstance(turn, ChatTurn) for turn in turns):
            return AgentAnswer(AnswerStatus.INVALID_REQUEST, "The chat history is not in the expected format.", **base)

        request = build_request(cleaned, context, turns, config)
        base.update(
            history_turns_sent=request.history_turns_sent,
            history_turns_omitted=request.history_turns_omitted,
        )
        try:
            payload, query_id = _execute(
                self._resolve_connection(), config.agent_ref, request.body_json, config.timeout_seconds,
            )
        except Exception as exc:  # every driver or connection failure becomes a status
            status = _classify_failure(exc)
            errno, sqlstate = getattr(exc, "errno", None), getattr(exc, "sqlstate", None)
            code = "/".join(str(part) for part in (errno, sqlstate) if part not in (None, "", -1))
            query_id = getattr(exc, "sfqid", None)
            message = _SAFE_MESSAGES[status].format(cards=0, timeout=config.timeout_seconds)
            reference = ", ".join(
                part for part in (f"query ID {query_id}" if query_id else "", f"code {code}" if code else "") if part
            )
            return AgentAnswer(
                status,
                f"{message} Reference: {reference}." if reference else message,
                error_code=code or type(exc).__name__,
                request_query_id=str(query_id) if query_id else None,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                **base,
            )
        return parse_agent_response(
            payload,
            context=context,
            config=config,
            question=base["question"],
            request_query_id=query_id,
            history_turns_sent=request.history_turns_sent,
            history_turns_omitted=request.history_turns_omitted,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            result_validator=self._result_validator,
        )
