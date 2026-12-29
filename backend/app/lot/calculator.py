"""Manual Lot and Auto Lot calculator strictly governed by actual MT5 broker symbol specifications."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class BrokerSymbolSpec:
    symbol: str
    digits: int
    point: float
    tick_size: float
    tick_value: float
    contract_size: float
    volume_min: float
    volume_max: float
    volume_step: float
    leverage: int = 100
    stops_level_points: int = 0
    currency_conversion_rate: float = 1.0
    margin_per_1_lot: float | None = None
    account_currency: str = "USD"

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> BrokerSymbolSpec | None:
        if not data:
            return None
        try:
            raw_mpl = data.get("margin_per_1_lot")
            mpl = float(raw_mpl) if raw_mpl is not None and float(raw_mpl) > 0 else None
            return cls(
                symbol=str(data["symbol"]),
                digits=int(data["digits"]),
                point=float(data["point"]),
                tick_size=float(data["tick_size"]),
                tick_value=float(data["tick_value"]),
                contract_size=float(data["contract_size"]),
                volume_min=float(data["volume_min"]),
                volume_max=float(data["volume_max"]),
                volume_step=float(data["volume_step"]),
                leverage=int(data.get("leverage", 100)),
                stops_level_points=int(data.get("stops_level_points", 0)),
                currency_conversion_rate=float(data.get("currency_conversion_rate", 1.0)),
                margin_per_1_lot=mpl,
                account_currency=str(data.get("account_currency") or "USD").upper(),
            )
        except (KeyError, TypeError, ValueError):
            return None

    def validate(self) -> list[str]:
        errs: list[str] = []
        if not math.isfinite(self.point) or self.point <= 0:
            errs.append("BROKER_SPEC_INVALID_POINT")
        if not math.isfinite(self.tick_size) or not math.isfinite(self.tick_value) or self.tick_size <= 0 or self.tick_value <= 0:
            errs.append("BROKER_SPEC_MISSING_TICK_SPEC")
        if not math.isfinite(self.contract_size) or self.contract_size <= 0:
            errs.append("BROKER_SPEC_INVALID_CONTRACT_SIZE")
        if (
            not math.isfinite(self.volume_min)
            or not math.isfinite(self.volume_max)
            or not math.isfinite(self.volume_step)
            or self.volume_min <= 0
            or self.volume_max < self.volume_min
            or self.volume_step <= 0
        ):
            errs.append("BROKER_SPEC_INVALID_VOLUME_LIMITS")
        if self.leverage <= 0:
            errs.append("BROKER_SPEC_INVALID_LEVERAGE")
        return errs


@dataclass
class LotCalculationResult:
    valid: bool
    lot_mode: str
    calculated_lot: float | None
    estimated_risk_amount: float | None
    estimated_risk_percent: float | None
    estimated_margin: float | None
    rejection_reasons: list[str] = field(default_factory=list)


def _is_valid_volume_step(volume: float, volume_min: float, volume_step: float) -> bool:
    steps = (volume - volume_min) / volume_step
    return abs(steps - round(steps)) <= 1e-6


def estimate_required_margin(entry_price: float, volume: float, spec: BrokerSymbolSpec) -> float:
    # Prefer exact MT5 OrderCalcMargin(1.0 lot) in deposit currency (handles USDcent/USC & non-USD accurately — TRD-001)
    if spec.margin_per_1_lot is not None and math.isfinite(spec.margin_per_1_lot) and spec.margin_per_1_lot > 0:
        return round(spec.margin_per_1_lot * volume, 2)
    # Fallback heuristic: scale USDcent (USC / CENT) accounts by 100 when EA has not yet synced margin_per_1_lot
    cent_scale = 100.0 if spec.account_currency in ("USC", "CENT", "USCENT") and spec.currency_conversion_rate == 1.0 else 1.0
    notional = entry_price * spec.contract_size * volume * spec.currency_conversion_rate * cent_scale
    return round(notional / max(spec.leverage, 1), 2)


def estimate_sl_risk_amount(entry_price: float, stop_loss: float, volume: float, spec: BrokerSymbolSpec) -> float:
    price_dist = abs(entry_price - stop_loss)
    ticks = price_dist / spec.tick_size
    return round(ticks * spec.tick_value * volume * spec.currency_conversion_rate, 2)


def calculate_and_validate_lot(
    *,
    lot_mode: str,
    manual_lot_size: float | None,
    auto_lot_basis: str,
    auto_risk_percent: float | None,
    balance: float,
    equity: float,
    free_margin: float,
    entry_price: float,
    stop_loss: float,
    broker_spec: BrokerSymbolSpec | None,
    existing_exposure_risk: float = 0.0,
) -> LotCalculationResult:
    """Validate Manual Lot (NO silent rounding) or compute Auto Lot from actual broker specs."""
    reasons: list[str] = []
    mode = lot_mode.upper()

    if broker_spec is None:
        return LotCalculationResult(
            valid=False,
            lot_mode=mode,
            calculated_lot=None,
            estimated_risk_amount=None,
            estimated_risk_percent=None,
            estimated_margin=None,
            rejection_reasons=["BROKER_SYMBOL_SPEC_MISSING"],
        )

    spec_errs = broker_spec.validate()
    if spec_errs:
        return LotCalculationResult(
            valid=False,
            lot_mode=mode,
            calculated_lot=None,
            estimated_risk_amount=None,
            estimated_risk_percent=None,
            estimated_margin=None,
            rejection_reasons=spec_errs,
        )

    sl_distance = abs(entry_price - stop_loss)
    if sl_distance <= 0:
        return LotCalculationResult(
            valid=False,
            lot_mode=mode,
            calculated_lot=None,
            estimated_risk_amount=None,
            estimated_risk_percent=None,
            estimated_margin=None,
            rejection_reasons=["INVALID_STOP_LOSS_DISTANCE"],
        )

    basis_capital = equity if auto_lot_basis.upper() == "EQUITY" else balance
    if basis_capital <= 0:
        return LotCalculationResult(
            valid=False,
            lot_mode=mode,
            calculated_lot=None,
            estimated_risk_amount=None,
            estimated_risk_percent=None,
            estimated_margin=None,
            rejection_reasons=["NON_POSITIVE_ACCOUNT_CAPITAL"],
        )

    if mode == "MANUAL":
        if manual_lot_size is None or manual_lot_size <= 0:
            return LotCalculationResult(
                valid=False,
                lot_mode="MANUAL",
                calculated_lot=None,
                estimated_risk_amount=None,
                estimated_risk_percent=None,
                estimated_margin=None,
                rejection_reasons=["MANUAL_LOT_NOT_CONFIGURED"],
            )
        # Strict validation: NEVER silently round or alter the user's manual lot!
        if manual_lot_size < broker_spec.volume_min:
            reasons.append(f"MANUAL_LOT_BELOW_MIN ({manual_lot_size} < {broker_spec.volume_min})")
        if manual_lot_size > broker_spec.volume_max:
            reasons.append(f"MANUAL_LOT_ABOVE_MAX ({manual_lot_size} > {broker_spec.volume_max})")
        if not _is_valid_volume_step(manual_lot_size, broker_spec.volume_min, broker_spec.volume_step):
            reasons.append(
                f"MANUAL_LOT_INVALID_STEP ({manual_lot_size} does not align with step {broker_spec.volume_step})"
            )

        risk_amt = estimate_sl_risk_amount(entry_price, stop_loss, manual_lot_size, broker_spec)
        risk_pct = round((risk_amt / basis_capital) * 100.0, 3)
        est_margin = estimate_required_margin(entry_price, manual_lot_size, broker_spec)
        if est_margin > free_margin:
            reasons.append(f"INSUFFICIENT_FREE_MARGIN (required={est_margin}, free={free_margin})")

        return LotCalculationResult(
            valid=len(reasons) == 0,
            lot_mode="MANUAL",
            calculated_lot=manual_lot_size if len(reasons) == 0 else None,
            estimated_risk_amount=risk_amt,
            estimated_risk_percent=risk_pct,
            estimated_margin=est_margin,
            rejection_reasons=reasons,
        )

    if mode == "AUTO":
        if auto_risk_percent is None or auto_risk_percent <= 0:
            return LotCalculationResult(
                valid=False,
                lot_mode="AUTO",
                calculated_lot=None,
                estimated_risk_amount=None,
                estimated_risk_percent=None,
                estimated_margin=None,
                rejection_reasons=["AUTO_RISK_PERCENT_NOT_CONFIGURED"],
            )
        target_risk_amt = (basis_capital * (auto_risk_percent / 100.0)) - existing_exposure_risk
        if target_risk_amt <= 0:
            return LotCalculationResult(
                valid=False,
                lot_mode="AUTO",
                calculated_lot=None,
                estimated_risk_amount=0.0,
                estimated_risk_percent=0.0,
                estimated_margin=0.0,
                rejection_reasons=["EXISTING_EXPOSURE_EXCEEDS_RISK_BUDGET"],
            )

        risk_per_1_lot = estimate_sl_risk_amount(entry_price, stop_loss, 1.0, broker_spec)
        if risk_per_1_lot <= 0:
            return LotCalculationResult(
                valid=False,
                lot_mode="AUTO",
                calculated_lot=None,
                estimated_risk_amount=None,
                estimated_risk_percent=None,
                estimated_margin=None,
                rejection_reasons=["INVALID_RISK_PER_LOT"],
            )

        raw_lot = target_risk_amt / risk_per_1_lot
        # Floor to broker volume step so actual risk NEVER exceeds target risk %
        steps = math.floor((raw_lot - broker_spec.volume_min) / broker_spec.volume_step + 1e-9)
        if raw_lot < broker_spec.volume_min or steps < 0:
            return LotCalculationResult(
                valid=False,
                lot_mode="AUTO",
                calculated_lot=None,
                estimated_risk_amount=round(target_risk_amt, 2),
                estimated_risk_percent=auto_risk_percent,
                estimated_margin=None,
                rejection_reasons=[
                    f"CALCULATED_AUTO_LOT_BELOW_BROKER_MIN ({raw_lot:.4f} < {broker_spec.volume_min})"
                ],
            )
        floored_lot = round(min(broker_spec.volume_min + steps * broker_spec.volume_step, broker_spec.volume_max), 8)
        actual_risk = estimate_sl_risk_amount(entry_price, stop_loss, floored_lot, broker_spec)
        actual_risk_pct = round((actual_risk / basis_capital) * 100.0, 3)
        est_margin = estimate_required_margin(entry_price, floored_lot, broker_spec)
        if est_margin > free_margin:
            reasons.append(f"INSUFFICIENT_FREE_MARGIN (required={est_margin}, free={free_margin})")

        return LotCalculationResult(
            valid=len(reasons) == 0,
            lot_mode="AUTO",
            calculated_lot=floored_lot if len(reasons) == 0 else None,
            estimated_risk_amount=actual_risk,
            estimated_risk_percent=actual_risk_pct,
            estimated_margin=est_margin,
            rejection_reasons=reasons,
        )

    return LotCalculationResult(
        valid=False,
        lot_mode=mode,
        calculated_lot=None,
        estimated_risk_amount=None,
        estimated_risk_percent=None,
        estimated_margin=None,
        rejection_reasons=[f"UNSUPPORTED_LOT_MODE:{mode}"],
    )
