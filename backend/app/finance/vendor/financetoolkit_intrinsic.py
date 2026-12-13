"""Reviewed FinanceToolkit kernels, MIT; SDK not installed.
Pinned e21c8da77ad75e31751547ab0b57d52cb851507a; see FINANCETOOLKIT_LICENSE.txt.
Only selected pure functions are vendored. No data acquisition or remote execution.
"""
from math import fsum
import pandas as pd


def get_intrinsic_value(
    cash_flow: float,
    growth_rate: float,
    perpetual_growth_rate: float,
    weighted_average_cost_of_capital: float,
    cash_and_cash_equivalents: float,
    total_debt: float,
    shares_outstanding: float,
    periods: int = 5,
) -> pd.DataFrame:
    """
    Intrinsic value is a fundamental concept in finance and investing that represents the true
    worth of an asset, independent of its current market price. This function estimates the
    intrinsic value of a company using a Discounted Cash Flow (DCF) model: it projects a base
    cash flow forward at a constant growth rate, discounts a terminal value off the final
    projection, and discounts every projected cash flow back to the present at the weighted
    average cost of capital.

    The formula is as follows:

        - Cash Flow Projection_t = Cash Flow_t-1 * (1 + Growth Rate)
        - Terminal Value = Last Cash Flow Projection * (1 + Perpetual Growth Rate) /
        (Weighted Average Cost of Capital — Perpetual Growth Rate)
        - Enterprise Value = Sum of Present Value of Cash Flow Projections + Terminal Value
        - Equity Value = Enterprise Value — Total Debt + Cash and Cash Equivalents
        - Intrinsic Value = Equity Value / Total Shares Outstanding

    Args:
        cash_flow (float): The base cash flow (e.g. the most recent period's Free Cash Flow)
        used as the starting point for the cash flow projections.
        growth_rate (float): The growth rate used to project the cash flow forward each period.
        perpetual_growth_rate (float): The perpetual (terminal) growth rate used to calculate
        the Terminal Value from the final cash flow projection.
        weighted_average_cost_of_capital (float): The discount rate used to discount the
        projected cash flows and the Terminal Value back to their present value.
        cash_and_cash_equivalents (float): The cash and cash equivalents of the company.
        total_debt (float): The total debt of the company.
        shares_outstanding (float): The total shares outstanding of the company.
        periods (int, optional): The number of periods to project the cash flow for. Defaults to 5.

    Returns:
        pd.DataFrame: A DataFrame containing the Terminal Value, Cash Flow Projection, Enterprise
        Value, Equity Value and Intrinsic Value.

    Notes:
    - The results are highly dependent on the input. Therefore, think carefully about each input
    parameter to ensure the results are accurate (given your beliefs).
    - The Weighted Average Cost of Capital must be greater than the Perpetual Growth Rate,
    otherwise the Terminal Value formula divides by a non-positive number.
    """
    components = {}

    # Project the cash flow forward. The given cash flow is the latest realized one and is therefore not itself discounted, the projection starts one period after it.  # noqa: E501
    cash_flow_projection = []
    projected_cash_flow = cash_flow

    for _ in range(periods):
        projected_cash_flow = projected_cash_flow * (1 + growth_rate)
        cash_flow_projection.append(projected_cash_flow)

    # Calculate the Terminal Value
    terminal_value = (
        cash_flow_projection[-1]
        * (1 + perpetual_growth_rate)
        / (weighted_average_cost_of_capital - perpetual_growth_rate)
    )

    # Calculate the Present Value based on the Discounted Cash Flow Formula
    cash_flow_present_value = [
        cash_flow_value / (1 + weighted_average_cost_of_capital) ** (index + 1)
        for index, cash_flow_value in enumerate(cash_flow_projection)
    ]

    # The Terminal Value sits at the end of the projection horizon and is therefore discounted over the number of periods, not one period further.  # noqa: E501
    cash_flow_present_value.append(
        terminal_value / (1 + weighted_average_cost_of_capital) ** periods
    )

    # Calculate the Enterprise Value, using fsum so the total is correctly rounded rather than accumulation-order dependent (builtin sum only compensates on 3.12+)  # noqa: E501
    enterprise_value = fsum(cash_flow_present_value)

    # Calculate the Equity Value
    equity_value = enterprise_value + cash_and_cash_equivalents - total_debt

    # Calculate the Intrinsic Value
    intrinsic_value = equity_value / shares_outstanding

    # Combine the components into a dictionary
    components = {
        "Terminal Value": terminal_value,
        "Cash Flow Projection": cash_flow_projection[-1],
        "Enterprise Value": enterprise_value,
        "Equity Value": equity_value,
        "Intrinsic Value": intrinsic_value,
    }

    return pd.DataFrame.from_dict(
        components, orient="index", columns=[f"Periods = {periods}"]
    )
