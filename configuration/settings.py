"""Typed configuration loaded from YAML + environment overrides."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
import yaml


class AppSettings(BaseModel):
    name: str = "GODSWILL"
    environment: Literal["demo", "backtest", "live"] = "demo"
    data_dir: Path = Path("./data")
    log_level: str = "INFO"


class DatabaseSettings(BaseModel):
    path: Path = Path("./data/godswill.db")


class MT5Settings(BaseModel):
    terminal_path: str | None = None
    login: int | None = None
    password: str | None = None
    server: str | None = None
    timeout_ms: int = 15_000   # was 60_000 — must stay below --poll interval


class RiskSettings(BaseModel):
    # KEY FIX: allow None so fixed_risk_amount can be used instead
    risk_per_trade_pct: float | None = Field(None, gt=0, le=5)
    fixed_risk_amount: float | None = None
    max_open_positions: int = Field(5, ge=1)
    max_daily_loss_pct: float = Field(2.0, gt=0)
    max_weekly_loss_pct: float = Field(5.0, gt=0)
    max_drawdown_pct: float = Field(15.0, gt=0)
    min_reward_risk: float = Field(1.5, ge=1.0)


class RegimeSettings(BaseModel):
    """Thresholds for the market-regime filter in execution.trailing_lock.

    Applied to SYMBOL_PROFILES / DEFAULT_PROFILE at startup by
    execution.trailing_lock.apply_regime_config(settings.regime.model_dump()).
    Defaults match the hardcoded SymbolProfile defaults, so adding this block
    to config.yaml with these values is behavior-neutral.
    """
    min_atr_ratio: float = Field(0.85, gt=0, le=5.0)
    min_momentum_ker: float = Field(0.20, ge=0.0, le=1.0)
    # Directional thresholds - if missing in old config.yaml, trailing_lock falls back to min_momentum_ker
    min_momentum_long: float = Field(0.15, ge=0.0, le=1.0)
    min_momentum_short: float = Field(0.15, ge=0.0, le=1.0)
    max_rsi_long: float = Field(70.0, ge=0.0, le=100.0)
    min_rsi_short: float = Field(30.0, ge=0.0, le=100.0)
    min_score: float = Field(60.0, ge=0.0, le=100.0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GODSWILL_", env_nested_delimiter="__", extra="ignore"
    )

    app: AppSettings = AppSettings()
    database: DatabaseSettings = DatabaseSettings()
    mt5: MT5Settings = MT5Settings()
    risk: RiskSettings = RiskSettings()
    regime: RegimeSettings = RegimeSettings()

    @classmethod
    def load(cls, config_path: Path | None = None) -> "Settings":
        """Load YAML (if present) then apply env overrides."""
        data: dict = {}
        if config_path and config_path.exists():
            data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        return cls(**data)


def resolve_config_path(explicit: Path | None = None) -> Path | None:
    if explicit is not None:
        return explicit
    local = Path("configuration/config.yaml")
    if local.exists():
        return local
    example = Path("configuration/config.example.yaml")
    return example if example.exists() else None