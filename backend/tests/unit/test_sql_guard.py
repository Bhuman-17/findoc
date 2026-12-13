import pytest
from app.services.sql_service import validate_select_sql


def test_select_is_allowed():
    sql = validate_select_sql("SELECT fiscal_year FROM financial_statements WHERE company_name=:company")
    assert sql.startswith("SELECT")


@pytest.mark.parametrize("sql", [
    "DELETE FROM financial_statements",
    "DROP TABLE financial_statements",
    "UPDATE financial_statements SET fiscal_year=2020",
])
def test_write_sql_is_blocked(sql):
    with pytest.raises(ValueError):
        validate_select_sql(sql)


def test_non_allowlisted_table_is_blocked():
    with pytest.raises(ValueError):
        validate_select_sql("SELECT * FROM secret_users")
