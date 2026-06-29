from decimal import Decimal

from django.core.management.base import BaseCommand

from portfolio.models import MarketConfig, StockAsset


class Command(BaseCommand):
    help = "Seed Indian and Global market stock data for portfolio advice."

    def handle(self, *args, **options):
        indian_market = self._upsert_market(
            code=MarketConfig.MarketCode.INDIA,
            name="Indian Market (NSE)",
            currency_code="INR",
            currency_symbol="₹",
            yfinance_suffix=".NS",
            display_order=1,
        )
        global_market = self._upsert_market(
            code=MarketConfig.MarketCode.GLOBAL,
            name="Global Market (US)",
            currency_code="USD",
            currency_symbol="$",
            yfinance_suffix="",
            display_order=2,
        )

        seeded_count = 0
        for market, stock_rows in (
            (indian_market, INDIAN_STOCKS),
            (global_market, GLOBAL_STOCKS),
        ):
            for stock_row in stock_rows:
                self._upsert_stock(market, stock_row)
                seeded_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {seeded_count} stocks across 2 markets."
            )
        )

    def _upsert_market(
        self,
        code,
        name,
        currency_code,
        currency_symbol,
        yfinance_suffix,
        display_order,
    ):
        market, _created = MarketConfig.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "currency_code": currency_code,
                "currency_symbol": currency_symbol,
                "yfinance_suffix": yfinance_suffix,
                "display_order": display_order,
                "is_active": True,
            },
        )
        return market

    def _upsert_stock(self, market, stock_row):
        ticker_symbol = stock_row["ticker_symbol"].strip().upper()
        stock_asset, _created = StockAsset.objects.update_or_create(
            market=market,
            ticker_symbol=ticker_symbol,
            defaults={
                "company_name": stock_row["company_name"],
                "risk_category": stock_row["risk_category"],
                "last_known_price": Decimal(stock_row["last_known_price"]),
                "is_active": True,
            },
        )
        stock_asset.full_clean()
        return stock_asset


INDIAN_STOCKS = [
    {
        "ticker_symbol": "TCS",
        "company_name": "Tata Consultancy Services Limited",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "3850.00",
    },
    {
        "ticker_symbol": "INFY",
        "company_name": "Infosys Limited",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "1500.00",
    },
    {
        "ticker_symbol": "HDFCBANK",
        "company_name": "HDFC Bank Limited",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "1650.00",
    },
    {
        "ticker_symbol": "HINDUNILVR",
        "company_name": "Hindustan Unilever Limited",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "2450.00",
    },
    {
        "ticker_symbol": "RELIANCE",
        "company_name": "Reliance Industries Limited",
        "risk_category": StockAsset.RiskCategory.MEDIUM,
        "last_known_price": "2900.00",
    },
    {
        "ticker_symbol": "ICICIBANK",
        "company_name": "ICICI Bank Limited",
        "risk_category": StockAsset.RiskCategory.MEDIUM,
        "last_known_price": "1100.00",
    },
    {
        "ticker_symbol": "LT",
        "company_name": "Larsen & Toubro Limited",
        "risk_category": StockAsset.RiskCategory.MEDIUM,
        "last_known_price": "3600.00",
    },
    {
        "ticker_symbol": "TATAMOTORS",
        "company_name": "Tata Motors Limited",
        "risk_category": StockAsset.RiskCategory.HIGH,
        "last_known_price": "950.00",
    },
    {
        "ticker_symbol": "ADANIENT",
        "company_name": "Adani Enterprises Limited",
        "risk_category": StockAsset.RiskCategory.HIGH,
        "last_known_price": "3100.00",
    },
    {
        "ticker_symbol": "ZOMATO",
        "company_name": "Zomato Limited",
        "risk_category": StockAsset.RiskCategory.HIGH,
        "last_known_price": "180.00",
    },
]


GLOBAL_STOCKS = [
    {
        "ticker_symbol": "AAPL",
        "company_name": "Apple Inc.",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "190.00",
    },
    {
        "ticker_symbol": "MSFT",
        "company_name": "Microsoft Corporation",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "420.00",
    },
    {
        "ticker_symbol": "GOOGL",
        "company_name": "Alphabet Inc.",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "170.00",
    },
    {
        "ticker_symbol": "JNJ",
        "company_name": "Johnson & Johnson",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "155.00",
    },
    {
        "ticker_symbol": "KO",
        "company_name": "The Coca-Cola Company",
        "risk_category": StockAsset.RiskCategory.LOW,
        "last_known_price": "62.00",
    },
    {
        "ticker_symbol": "AMZN",
        "company_name": "Amazon.com, Inc.",
        "risk_category": StockAsset.RiskCategory.MEDIUM,
        "last_known_price": "180.00",
    },
    {
        "ticker_symbol": "META",
        "company_name": "Meta Platforms, Inc.",
        "risk_category": StockAsset.RiskCategory.MEDIUM,
        "last_known_price": "500.00",
    },
    {
        "ticker_symbol": "JPM",
        "company_name": "JPMorgan Chase & Co.",
        "risk_category": StockAsset.RiskCategory.MEDIUM,
        "last_known_price": "200.00",
    },
    {
        "ticker_symbol": "NVDA",
        "company_name": "NVIDIA Corporation",
        "risk_category": StockAsset.RiskCategory.HIGH,
        "last_known_price": "900.00",
    },
    {
        "ticker_symbol": "TSLA",
        "company_name": "Tesla, Inc.",
        "risk_category": StockAsset.RiskCategory.HIGH,
        "last_known_price": "180.00",
    },
]
