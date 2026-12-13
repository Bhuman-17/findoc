"""Reviewed FinanceToolkit kernels, MIT; SDK not installed.
Pinned e21c8da77ad75e31751547ab0b57d52cb851507a; see FINANCETOOLKIT_LICENSE.txt.
Only selected pure functions are vendored. No data acquisition or remote execution.
"""
import pandas as pd


def get_gross_margin(
    revenue: pd.Series | pd.DataFrame, cost_of_goods_sold: pd.Series | pd.DataFrame
) -> pd.Series | pd.DataFrame:
    """
    Calculate the gross margin, a profitability ratio that measures the percentage of
    revenue that exceeds the cost of goods sold.

    Args:
        revenue (float or pd.Series): Total revenue of the company.
        cost_of_goods_sold (float or pd.Series): Total cost of goods sold of the company.

    Returns:
        float | pd.Series: The gross margin percentage value.
    """
    return (revenue - cost_of_goods_sold) / revenue


def get_operating_margin(
    operating_income: pd.Series | pd.DataFrame, revenue: pd.Series | pd.DataFrame
) -> pd.Series | pd.DataFrame:
    """
    Calculate the operating margin, a profitability ratio that measures the percentage of
    revenue that remains after deducting operating expenses.

    Args:
        operating_income (float or pd.Series): Operating income of the company.
        revenue (float or pd.Series): Total revenue of the company.

    Returns:
        float | pd.Series: The operating margin percentage value.
    """
    return operating_income / revenue


def get_net_profit_margin(
    net_income: pd.Series | pd.DataFrame, revenue: pd.Series | pd.DataFrame
) -> pd.Series | pd.DataFrame:
    """
    Calculate the net profit margin, a profitability ratio that measures the percentage
    of profit a company earns per dollar of revenue.

    Args:
        net_income (float or pd.Series): Net income of the company.
        revenue (float or pd.Series): Revenue of the company.

    Returns:
        float | pd.Series: The net profit margin value as a percentage.
    """
    return net_income / revenue


def get_return_on_assets(
    net_income: pd.Series | pd.DataFrame, average_total_assets: pd.Series | pd.DataFrame
) -> pd.Series | pd.DataFrame:
    """
    Calculate the return on assets (ROA), a profitability ratio that measures how
    efficiently a company uses its assets to generate profits.

    Args:
        net_income (float or pd.Series): Net income of the company.
        average_total_assets (float or pd.Series): Average total assets of the company.
            This is typically calculated as (beginning total assets + ending total assets) / 2.

    Returns:
        float | pd.Series: The ROA percentage value.
    """
    return net_income / average_total_assets


def get_return_on_equity(
    net_income: pd.Series | pd.DataFrame, average_total_equity: pd.Series | pd.DataFrame
) -> pd.Series | pd.DataFrame:
    """
    Calculate the return on equity (ROE), a profitability ratio that measures how
    efficiently a company generates profits using its shareholders' equity.

    Args:
        net_income (float or pd.Series): Net income of the company.
        average_total_equity (float or pd.Series): Average total equity of the company.
            This is typically calculated as (beginning total equity + ending total equity) / 2.

    Returns:
        float | pd.Series: The ROE percentage value.
    """
    return net_income / average_total_equity


def get_income_quality_ratio(
    cash_flow_from_operating_activities: pd.Series | pd.DataFrame,
    net_income: pd.Series | pd.DataFrame,
) -> pd.Series | pd.DataFrame:
    """
    Calculates the income quality ratio, which measures the cash flow from operating
    activities relative to the net income of the company.

    Args:
        cash_flow_from_operating_activities (float or pd.Series): Cash flow from operating activities
            of the company.
        net_income (float or pd.Series): Net income of the company.

    Returns:
        float | pd.Series: The income quality ratio.
    """
    return cash_flow_from_operating_activities / net_income
