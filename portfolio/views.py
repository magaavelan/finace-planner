from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .engine import generate_portfolio_allocation
from .models import (
    MarketConfig,
    PortfolioAllocationResult,
    UserPortfolioQuery,
)


@login_required
def index(request):
    markets = MarketConfig.objects.filter(is_active=True).order_by(
        "display_order",
        "name",
    )
    portfolio_queries = (
        UserPortfolioQuery.objects.filter(user=request.user)
        .select_related("selected_market")
        .prefetch_related("allocations__stock_asset__market")
        .order_by("-created_at")
    )
    recent_queries = list(portfolio_queries[:10])
    latest_query = recent_queries[0] if recent_queries else None

    context = {
        "markets": markets,
        "risk_profiles": UserPortfolioQuery.RiskTolerance.choices,
        "recent_queries": recent_queries,
        "latest_query": latest_query,
    }
    return render(request, "portfolio/dashboard.html", context)


@login_required
@require_POST
def generate_advice_view(request):
    amount = _parse_investment_amount(
        request,
        request.POST.get("amount"),
    )
    market = _get_selected_market(
        request,
        request.POST.get("market"),
    )
    risk_tolerance = request.POST.get("risk_tolerance", "").strip()

    if amount is None or market is None:
        return redirect("portfolio:index")

    if risk_tolerance not in UserPortfolioQuery.RiskTolerance.values:
        messages.error(request, "Please choose a valid risk tolerance profile.")
        return redirect("portfolio:index")

    try:
        allocation_plan = generate_portfolio_allocation(
            amount=amount,
            risk_tolerance=risk_tolerance,
            market=market,
            allow_fractional_shares=False,
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("portfolio:index")

    with transaction.atomic():
        portfolio_query = UserPortfolioQuery.objects.create(
            user=request.user,
            investment_amount=amount,
            selected_market=market,
            risk_tolerance=risk_tolerance,
        )
        allocation_results = [
            PortfolioAllocationResult(
                portfolio_query=portfolio_query,
                stock_asset=position["stock_asset"],
                number_of_shares=position["number_of_shares"],
                cash_amount_invested=position["cash_amount_invested"],
                price_at_allocation=position["price_at_allocation"],
                price_source=position["price_source"],
            )
            for position in allocation_plan["positions"]
        ]
        PortfolioAllocationResult.objects.bulk_create(allocation_results)

    if allocation_results:
        messages.success(
            request,
            "Portfolio recommendation generated successfully.",
        )
    else:
        messages.warning(
            request,
            (
                "No affordable allocations were found for the selected "
                "budget and market."
            ),
        )

    return redirect("portfolio:index")


def _parse_investment_amount(request, raw_amount):
    try:
        amount = Decimal(str(raw_amount)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        messages.error(request, "Investment amount must be a valid number.")
        return None

    if amount <= Decimal("0.00"):
        messages.error(request, "Investment amount must be greater than zero.")
        return None

    return amount


def _get_selected_market(request, raw_market_id):
    try:
        return MarketConfig.objects.get(pk=raw_market_id, is_active=True)
    except (MarketConfig.DoesNotExist, TypeError, ValueError):
        messages.error(request, "Please choose a valid market.")
        return None
