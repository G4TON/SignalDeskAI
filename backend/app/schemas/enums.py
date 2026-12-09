"""Canonical domain enumerations matching the SignalDesk AI specification."""

from enum import StrEnum


class FactualStatus(StrEnum):
    VERIFIED = "VERIFIED"
    CONTRADICTED = "CONTRADICTED"
    UNVERIFIED = "UNVERIFIED"
    USER_CONFIRMED = "USER_CONFIRMED"


class FakeDisputeStatus(StrEnum):
    CONFIRMED_FALSE = "CONFIRMED_FALSE"
    OFFICIALLY_DENIED = "OFFICIALLY_DENIED"
    DISPUTED = "DISPUTED"
    NONE = "NONE"


class SecurityStatus(StrEnum):
    CLEAN = "CLEAN"
    INJECTION_DETECTED = "INJECTION_DETECTED"
    QUARANTINED = "QUARANTINED"
    BLOCKED = "BLOCKED"


class UserDecisionAction(StrEnum):
    RECHECK_LATER = "RECHECK_LATER"
    CONFIRM_ASSUMPTION = "CONFIRM_ASSUMPTION"
    USE_HYPOTHETICALLY = "USE_HYPOTHETICALLY"
    IGNORE = "IGNORE"


class SignalState(StrEnum):
    NO_SIGNAL = "NO_SIGNAL"
    WATCH = "WATCH"
    BUY_CONDITION_MET = "BUY_CONDITION_MET"
    HOLD = "HOLD"
    EXIT_CONDITION_MET = "EXIT_CONDITION_MET"
    CLOSED = "CLOSED"
    EXPIRED = "EXPIRED"
    RECHECK_REQUIRED = "RECHECK_REQUIRED"
    WAIT = "WAIT"


class RunScope(StrEnum):
    BASELINE = "BASELINE"
    SCENARIO = "SCENARIO"


class AgentRole(StrEnum):
    BULL = "BULL"
    BEAR = "BEAR"
    JUDGE = "JUDGE"
    RISK = "RISK"


class ReturnDefinition(StrEnum):
    PRICE_RETURN = "PRICE_RETURN"
    TOTAL_RETURN = "TOTAL_RETURN"


class MarketSessionStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    HOLIDAY = "HOLIDAY"
    PRE_OPEN = "PRE_OPEN"
    HALTED = "HALTED"
    SUSPENDED = "SUSPENDED"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"


class ScanOutcomeStatus(StrEnum):
    OPPORTUNITY_FOUND = "OPPORTUNITY_FOUND"
    NO_RELIABLE_OPPORTUNITY = "NO_RELIABLE_OPPORTUNITY"
    FAILED = "FAILED"


class TradeSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class TradeExecutionStatus(StrEnum):
    FILLED = "FILLED"
    PARTIAL_FILL = "PARTIAL_FILL"
    REJECTED = "REJECTED"


class ScenarioStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INVALIDATED = "INVALIDATED"
