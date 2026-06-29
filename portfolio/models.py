from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class MarketConfig(models.Model):
    """Market-specific settings used by the advisory engine."""

    class MarketCode(models.TextChoices):
        INDIA = "INDIA", "Indian Market (NSE)"
        GLOBAL = "GLOBAL", "Global Market (US)"

    code = models.CharField(
        max_length=20,
        unique=True,
        choices=MarketCode.choices,
        help_text="Stable application code, for example INDIA or GLOBAL.",
    )
    name = models.CharField(max_length=100, unique=True)
    currency_code = models.CharField(max_length=3)
    currency_symbol = models.CharField(max_length=4)
    yfinance_suffix = models.CharField(
        max_length=12,
        blank=True,
        default="",
        help_text="Suffix appended to exchange-local tickers, for example .NS.",
    )
    is_active = models.BooleanField(default=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]
        indexes = [
            models.Index(fields=["code"], name="market_code_idx"),
            models.Index(fields=["is_active", "display_order"]),
        ]

    def __str__(self):
        return self.name


class StockAsset(models.Model):
    """A tradable stock configured for a market and risk profile."""

    class RiskCategory(models.TextChoices):
        LOW = "Low", "Low"
        MEDIUM = "Medium", "Medium"
        HIGH = "High", "High"

    market = models.ForeignKey(
        MarketConfig,
        on_delete=models.PROTECT,
        related_name="stock_assets",
    )
    ticker_symbol = models.CharField(
        max_length=20,
        help_text="Exchange-local ticker, such as TCS or AAPL.",
    )
    company_name = models.CharField(max_length=160)
    risk_category = models.CharField(
        max_length=10,
        choices=RiskCategory.choices,
        db_index=True,
    )
    last_known_price = models.DecimalField(
        max_digits=18,
        decimal_places=4,
        default=Decimal("0.0000"),
        validators=[MinValueValidator(Decimal("0.0000"))],
        help_text="Latest usable cached quote in the market's local currency.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["market", "risk_category", "ticker_symbol"]
        constraints = [
            models.UniqueConstraint(
                fields=["market", "ticker_symbol"],
                name="unique_stock_per_market",
            ),
            models.CheckConstraint(
                condition=Q(last_known_price__gte=Decimal("0.0000")),
                name="stock_last_known_price_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["market", "risk_category"]),
            models.Index(fields=["ticker_symbol"]),
            models.Index(fields=["is_active", "market"]),
        ]

    def clean(self):
        self.ticker_symbol = self.ticker_symbol.strip().upper()
        if not self.ticker_symbol:
            raise ValidationError({"ticker_symbol": "Ticker symbol is required."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def yfinance_symbol(self):
        ticker_symbol = self.ticker_symbol.upper()
        suffix = self.market.yfinance_suffix.upper()

        if suffix and not ticker_symbol.endswith(suffix):
            return f"{ticker_symbol}{suffix}"

        return ticker_symbol

    def __str__(self):
        return f"{self.yfinance_symbol} - {self.company_name}"


class UserPortfolioQuery(models.Model):
    """A user's submitted portfolio advisory request."""

    class RiskTolerance(models.TextChoices):
        LOW = "Low", "Conservative / Low"
        MEDIUM = "Medium", "Moderate / Medium"
        HIGH = "High", "Aggressive / High"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="portfolio_queries",
    )
    investment_amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    selected_market = models.ForeignKey(
        MarketConfig,
        on_delete=models.PROTECT,
        related_name="portfolio_queries",
    )
    risk_tolerance = models.CharField(
        max_length=10,
        choices=RiskTolerance.choices,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(investment_amount__gt=Decimal("0.00")),
                name="query_investment_amount_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["selected_market", "risk_tolerance"]),
        ]

    @property
    def total_invested_amount(self):
        total_amount = Decimal("0.00")
        for allocation in self.allocations.all():
            total_amount += allocation.cash_amount_invested
        return total_amount

    @property
    def cash_buffer_amount(self):
        cash_buffer = self.investment_amount - self.total_invested_amount
        return max(cash_buffer, Decimal("0.00"))

    def __str__(self):
        return (
            f"{self.user} - {self.selected_market.name} - "
            f"{self.investment_amount}"
        )


class PortfolioAllocationResult(models.Model):
    """A single stock allocation row generated by the recommendation engine."""

    class PriceSource(models.TextChoices):
        LIVE = "LIVE", "Live"
        CACHE = "CACHE", "Cached"

    portfolio_query = models.ForeignKey(
        UserPortfolioQuery,
        on_delete=models.CASCADE,
        related_name="allocations",
    )
    stock_asset = models.ForeignKey(
        StockAsset,
        on_delete=models.PROTECT,
        related_name="allocation_results",
    )
    number_of_shares = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.000001"))],
    )
    cash_amount_invested = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    price_at_allocation = models.DecimalField(
        max_digits=18,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0.0001"))],
    )
    price_source = models.CharField(
        max_length=10,
        choices=PriceSource.choices,
        default=PriceSource.CACHE,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["stock_asset__ticker_symbol"]
        constraints = [
            models.UniqueConstraint(
                fields=["portfolio_query", "stock_asset"],
                name="unique_asset_allocation_per_query",
            ),
            models.CheckConstraint(
                condition=Q(number_of_shares__gt=Decimal("0.000000")),
                name="allocation_share_count_positive",
            ),
            models.CheckConstraint(
                condition=Q(cash_amount_invested__gte=Decimal("0.00")),
                name="allocation_cash_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(price_at_allocation__gt=Decimal("0.0000")),
                name="allocation_price_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["portfolio_query", "stock_asset"]),
            models.Index(fields=["price_source"]),
        ]

    def __str__(self):
        return (
            f"{self.portfolio_query_id} - "
            f"{self.stock_asset.yfinance_symbol}"
        )
class money(models.Model):
    name=models.CharField(max_length=100)
    amount=models.DecimalField(max_digits=18,decimal_places=2)