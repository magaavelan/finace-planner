"""
Portfolio recommendation engine.

The view layer passes validated user intent into this module, and this module
owns the allocation math plus market-data retrieval. Keeping these concerns
out of views and models makes the recommendation strategy easier to test,
replace, and discuss in an interview or production review.
"""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_FLOOR
import logging

from django.db.models import Q
from django.utils import timezone

from .models import MarketConfig, PortfolioAllocationResult, StockAsset


logger = logging.getLogger(__name__)

CURRENCY_QUANT = Decimal("0.01")
PRICE_QUANT = Decimal("0.0001")
SHARE_QUANT = Decimal("0.000001")
BACKTEST_POINT_COUNT = 53
BACKTEST_PERIOD = "1y"
BACKTEST_INTERVAL = "1wk"


ALLOCATION_WEIGHTS = {
    StockAsset.RiskCategory.LOW: {
        StockAsset.RiskCategory.LOW: Decimal("0.70"),
        StockAsset.RiskCategory.MEDIUM: Decimal("0.25"),
        StockAsset.RiskCategory.HIGH: Decimal("0.05"),
    },
    StockAsset.RiskCategory.MEDIUM: {
        StockAsset.RiskCategory.LOW: Decimal("0.40"),
        StockAsset.RiskCategory.MEDIUM: Decimal("0.45"),
        StockAsset.RiskCategory.HIGH: Decimal("0.15"),
    },
    StockAsset.RiskCategory.HIGH: {
        StockAsset.RiskCategory.LOW: Decimal("0.20"),
        StockAsset.RiskCategory.MEDIUM: Decimal("0.35"),
        StockAsset.RiskCategory.HIGH: Decimal("0.45"),
    },
}


REINVESTMENT_PRIORITY = {
    StockAsset.RiskCategory.LOW: [
        StockAsset.RiskCategory.LOW,
        StockAsset.RiskCategory.MEDIUM,
        StockAsset.RiskCategory.HIGH,
    ],
    StockAsset.RiskCategory.MEDIUM: [
        StockAsset.RiskCategory.MEDIUM,
        StockAsset.RiskCategory.LOW,
        StockAsset.RiskCategory.HIGH,
    ],
    StockAsset.RiskCategory.HIGH: [
        StockAsset.RiskCategory.HIGH,
        StockAsset.RiskCategory.MEDIUM,
        StockAsset.RiskCategory.LOW,
    ],
}


RISK_ALIASES = {
    "conservative": StockAsset.RiskCategory.LOW,
    "low": StockAsset.RiskCategory.LOW,
    "moderate": StockAsset.RiskCategory.MEDIUM,
    "medium": StockAsset.RiskCategory.MEDIUM,
    "aggressive": StockAsset.RiskCategory.HIGH,
    "high": StockAsset.RiskCategory.HIGH,
}


class PriceUnavailableError(Exception):
    """Raised when neither live yfinance data nor cached data is available."""


@dataclass(frozen=True)
class PriceQuote:
    asset: StockAsset
    price: Decimal
    source: str


def generate_portfolio_allocation(
    amount,
    risk_tolerance,
    market,
    allow_fractional_shares=False,
):
    """
    Return a complete allocation plan for the requested market and risk.

    Allocation strategy
    -------------------
    This uses a simple Core-Satellite model:

    * Conservative/Low risk keeps 70% in low-risk core stocks, 25% in
      medium-risk stocks, and only 5% in higher-risk satellite stocks.
    * Moderate/Medium risk keeps a balanced 40/45/15 split.
    * Aggressive/High risk increases the satellite allocation to 45%.

    Inside each risk bucket, that bucket's budget is split equally across the
    configured active assets. If whole shares are required, the engine floors
    the share count so it never recommends an unaffordable stock. This is what
    prevents a small INR budget from buying a single expensive share.

    After the first pass, a whole-share cleanup pass tries to deploy remaining
    cash into affordable assets in the user's preferred risk order. Any amount
    that still cannot buy a share remains as a cash buffer and is returned to
    the view for display.
    """

    investment_amount = _normalize_amount(amount)
    normalized_risk = _normalize_risk_tolerance(risk_tolerance)
    market_config = _resolve_market(market)

    active_assets = list(
        StockAsset.objects.select_related("market")
        .filter(market=market_config, is_active=True)
        .order_by("risk_category", "ticker_symbol")
    )

    if not active_assets:
        raise ValueError(
            f"No active stocks are configured for {market_config.name}."
        )

    skipped_assets = []
    price_quotes_by_asset_id = {}
    allocation_positions = {}
    total_invested = Decimal("0.00")
    target_weights = ALLOCATION_WEIGHTS[normalized_risk]

    for risk_category, target_weight in target_weights.items():
        category_assets = [
            asset
            for asset in active_assets
            if asset.risk_category == risk_category
        ]

        if not category_assets:
            continue

        category_budget = _quantize_money(
            investment_amount * target_weight
        )
        per_asset_budget = _quantize_money(
            category_budget / Decimal(len(category_assets))
        )

        for asset in category_assets:
            price_quote = _get_or_fetch_price_quote(
                asset,
                price_quotes_by_asset_id,
                skipped_assets,
            )

            if price_quote is None:
                continue

            shares, invested_amount = _calculate_position_size(
                per_asset_budget,
                price_quote.price,
                allow_fractional_shares,
            )

            if shares <= Decimal("0.000000"):
                skipped_assets.append(
                    {
                        "symbol": asset.yfinance_symbol,
                        "reason": "Price exceeds the bucket budget.",
                    }
                )
                continue

            _merge_position(
                allocation_positions,
                price_quote,
                shares,
                invested_amount,
            )
            total_invested += invested_amount

    if not allow_fractional_shares:
        cleanup_invested = _deploy_remaining_cash_to_whole_shares(
            investment_amount,
            total_invested,
            normalized_risk,
            price_quotes_by_asset_id,
            allocation_positions,
        )
        total_invested += cleanup_invested

    allocation_rows = sorted(
        allocation_positions.values(),
        key=lambda row: row["stock_asset"].ticker_symbol,
    )
    cash_buffer = _quantize_money(investment_amount - total_invested)

    return {
        "market": market_config,
        "currency_code": market_config.currency_code,
        "currency_symbol": market_config.currency_symbol,
        "risk_tolerance": normalized_risk,
        "total_amount": investment_amount,
        "invested_amount": _quantize_money(total_invested),
        "cash_buffer": max(cash_buffer, Decimal("0.00")),
        "positions": allocation_rows,
        "skipped_assets": skipped_assets,
        "fractional_shares": allow_fractional_shares,
    }


def build_portfolio_backtest(
    allocation_results,
    cash_buffer=Decimal("0.00"),
    period=BACKTEST_PERIOD,
    interval=BACKTEST_INTERVAL,
):
    """
    Build a 12-month portfolio value curve for saved allocation rows.

    The chart is calculated from persisted allocation results because the
    dashboard redirects after a recommendation is created. For each stock, the
    engine fetches weekly closing prices from yfinance and multiplies each
    close by the allocated share count. The per-stock series are aligned,
    filled across a shared date index, summed, and then combined with the cash
    buffer as a constant value.

    If one or more history calls fail, the missing series are replaced with a
    deterministic simulated curve based on database baseline prices. If every
    live call fails, the returned chart still renders and is marked simulated.
    """

    allocations = list(allocation_results)
    normalized_cash_buffer = _normalize_cash_buffer(cash_buffer)

    if not allocations:
        return {
            "labels": [],
            "data_points": [],
            "source": "EMPTY",
        }

    live_value_series = []
    simulated_allocations = []

    for allocation in allocations:
        historical_series = _fetch_historical_value_series(
            allocation,
            period=period,
            interval=interval,
        )

        if historical_series is None:
            simulated_allocations.append(allocation)
            continue

        live_value_series.append(historical_series)

    if live_value_series:
        payload = _build_live_backtest_payload(
            live_value_series=live_value_series,
            simulated_allocations=simulated_allocations,
            cash_buffer=normalized_cash_buffer,
        )

        if payload is not None:
            return payload

    return _build_simulated_backtest_payload(
        allocations=allocations,
        cash_buffer=normalized_cash_buffer,
    )


def _resolve_market(market):
    if isinstance(market, MarketConfig):
        return market

    if isinstance(market, int):
        return MarketConfig.objects.get(pk=market)

    market_value = str(market).strip()

    if market_value.isdigit():
        return MarketConfig.objects.get(pk=int(market_value))

    try:
        return MarketConfig.objects.get(
            Q(code__iexact=market_value) | Q(name__iexact=market_value)
        )
    except MarketConfig.DoesNotExist as exc:
        raise ValueError(f"Unknown market: {market_value}") from exc


def _normalize_amount(amount):
    try:
        decimal_amount = Decimal(str(amount)).quantize(CURRENCY_QUANT)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Investment amount must be a valid number.") from exc

    if not decimal_amount.is_finite() or decimal_amount <= Decimal("0.00"):
        raise ValueError("Investment amount must be greater than zero.")

    return decimal_amount


def _normalize_cash_buffer(cash_buffer):
    try:
        normalized_value = Decimal(str(cash_buffer)).quantize(CURRENCY_QUANT)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0.00")

    if not normalized_value.is_finite() or normalized_value < Decimal("0.00"):
        return Decimal("0.00")

    return normalized_value


def _normalize_risk_tolerance(risk_tolerance):
    risk_key = str(risk_tolerance).strip().lower()
    normalized_risk = RISK_ALIASES.get(risk_key)

    if normalized_risk is None:
        allowed_values = ", ".join(sorted(RISK_ALIASES))
        raise ValueError(f"Risk tolerance must be one of: {allowed_values}.")

    return normalized_risk


def _get_or_fetch_price_quote(asset, price_quotes_by_asset_id, skipped_assets):
    if asset.pk in price_quotes_by_asset_id:
        return price_quotes_by_asset_id[asset.pk]

    try:
        price_quote = get_current_price(asset)
    except PriceUnavailableError as exc:
        logger.warning("Skipping %s: %s", asset.yfinance_symbol, exc)
        skipped_assets.append(
            {
                "symbol": asset.yfinance_symbol,
                "reason": "No live or cached price was available.",
            }
        )
        return None

    price_quotes_by_asset_id[asset.pk] = price_quote
    return price_quote


def get_current_price(asset):
    """
    Fetch a live price with yfinance and fall back to the cached model price.

    yfinance can fail because of network downtime, throttling, delisted
    symbols, or temporary exchange data gaps. The engine treats all of those
    failures the same way: log the event, then use `last_known_price` if it is
    available and positive.
    """

    live_price = _fetch_live_price(asset.yfinance_symbol)

    if live_price is not None:
        _update_cached_price(asset, live_price)
        return PriceQuote(
            asset=asset,
            price=live_price,
            source=PortfolioAllocationResult.PriceSource.LIVE,
        )

    cached_price = _decimal_from_price(asset.last_known_price)

    if cached_price is not None:
        return PriceQuote(
            asset=asset,
            price=cached_price,
            source=PortfolioAllocationResult.PriceSource.CACHE,
        )

    raise PriceUnavailableError(
        f"{asset.yfinance_symbol} has no usable price data."
    )


def _fetch_live_price(yfinance_symbol):
    try:
        import yfinance as yf
    except ImportError:
        logger.warning("yfinance is not installed; using cached prices.")
        return None

    try:
        ticker = yf.Ticker(yfinance_symbol)
        fast_info_price = _read_fast_info_price(ticker.fast_info)

        if fast_info_price is not None:
            return fast_info_price

        history = ticker.history(period="1d", interval="1d")
        if history is None or history.empty or "Close" not in history:
            return None

        close_prices = history["Close"].dropna()
        if close_prices.empty:
            return None

        return _decimal_from_price(close_prices.iloc[-1])
    except Exception as exc:
        logger.warning(
            "Live quote fetch failed for %s: %s",
            yfinance_symbol,
            exc,
            exc_info=True,
        )
        return None


def _read_fast_info_price(fast_info):
    for price_key in ("lastPrice", "last_price", "regularMarketPrice"):
        price_value = None

        try:
            price_value = fast_info[price_key]
        except (KeyError, TypeError, AttributeError):
            price_value = getattr(fast_info, price_key, None)

        normalized_price = _decimal_from_price(price_value)
        if normalized_price is not None:
            return normalized_price

    return None


def _decimal_from_price(value):
    if value is None:
        return None

    try:
        decimal_value = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None

    if not decimal_value.is_finite() or decimal_value <= Decimal("0.0000"):
        return None

    return decimal_value.quantize(PRICE_QUANT)


def _update_cached_price(asset, price):
    if asset.last_known_price == price:
        return

    asset.last_known_price = price
    asset.save(update_fields=["last_known_price", "updated_at"])


def _calculate_position_size(budget, price, allow_fractional_shares):
    if budget <= Decimal("0.00") or price <= Decimal("0.0000"):
        return Decimal("0.000000"), Decimal("0.00")

    if allow_fractional_shares:
        shares = (budget / price).quantize(
            SHARE_QUANT,
            rounding=ROUND_DOWN,
        )
    else:
        shares = (budget / price).to_integral_value(rounding=ROUND_FLOOR)
        shares = shares.quantize(SHARE_QUANT)

    invested_amount = _quantize_money(shares * price)

    if invested_amount > budget:
        return Decimal("0.000000"), Decimal("0.00")

    return shares, invested_amount


def _deploy_remaining_cash_to_whole_shares(
    investment_amount,
    total_invested,
    normalized_risk,
    price_quotes_by_asset_id,
    allocation_positions,
):
    remaining_cash = _quantize_money(investment_amount - total_invested)
    cleanup_invested = Decimal("0.00")

    if remaining_cash <= Decimal("0.00"):
        return cleanup_invested

    prioritized_quotes = _get_prioritized_price_quotes(
        normalized_risk,
        price_quotes_by_asset_id.values(),
    )

    for price_quote in prioritized_quotes:
        shares, invested_amount = _calculate_position_size(
            remaining_cash,
            price_quote.price,
            allow_fractional_shares=False,
        )

        if shares <= Decimal("0.000000"):
            continue

        _merge_position(
            allocation_positions,
            price_quote,
            shares,
            invested_amount,
        )
        cleanup_invested += invested_amount
        remaining_cash = _quantize_money(remaining_cash - invested_amount)

        if remaining_cash <= Decimal("0.00"):
            break

    return cleanup_invested


def _get_prioritized_price_quotes(normalized_risk, price_quotes):
    priority_order = REINVESTMENT_PRIORITY[normalized_risk]
    priority_index = {
        risk_category: index
        for index, risk_category in enumerate(priority_order)
    }

    return sorted(
        price_quotes,
        key=lambda quote: (
            priority_index[quote.asset.risk_category],
            quote.price,
            quote.asset.ticker_symbol,
        ),
    )


def _merge_position(allocation_positions, price_quote, shares, invested_amount):
    existing_position = allocation_positions.get(price_quote.asset.pk)

    if existing_position is None:
        allocation_positions[price_quote.asset.pk] = {
            "stock_asset": price_quote.asset,
            "number_of_shares": shares,
            "cash_amount_invested": invested_amount,
            "price_at_allocation": price_quote.price,
            "price_source": price_quote.source,
        }
        return

    existing_position["number_of_shares"] += shares
    existing_position["cash_amount_invested"] = _quantize_money(
        existing_position["cash_amount_invested"] + invested_amount
    )

    if price_quote.source == PortfolioAllocationResult.PriceSource.LIVE:
        existing_position["price_source"] = price_quote.source
        existing_position["price_at_allocation"] = price_quote.price


def _quantize_money(value):
    return Decimal(value).quantize(CURRENCY_QUANT, rounding=ROUND_DOWN)
