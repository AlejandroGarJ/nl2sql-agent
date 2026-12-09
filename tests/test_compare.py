from nl2sql.db import QueryResult
from nl2sql.evaluation import results_match


def r(columns, rows):
    return QueryResult(columns=columns, rows=rows)


def test_same_data_different_names_and_column_order():
    gold = r(["name", "total"], [["Sports", 74], ["Drama", 62]])
    pred = r(["films", "category"], [[62, "drama"], [74, "SPORTS"]])
    assert results_match(gold, pred)


def test_extra_columns_are_allowed():
    gold = r(["title"], [["A"], ["B"]])
    pred = r(["film_id", "title"], [[1, "A"], [2, "B"]])
    assert results_match(gold, pred)


def test_missing_column_fails():
    gold = r(["name", "total"], [["Sports", 74]])
    pred = r(["name"], [["Sports"]])
    assert not results_match(gold, pred)


def test_different_row_count_fails():
    assert not results_match(r(["n"], [[1], [2]]), r(["n"], [[1]]))


def test_numbers_are_rounded():
    assert results_match(r(["avg"], [[2.98]]), r(["avg"], [[2.980070]]))
    assert results_match(r(["n"], [[1000]]), r(["n"], [["1000"]]))


def test_order_matters_checks_the_measure():
    gold = r(["name", "total"], [["A", 10], ["B", 5]])
    swapped = r(["name", "total"], [["B", 5], ["A", 10]])
    assert results_match(gold, swapped)
    assert not results_match(gold, swapped, order_matters=True)


def test_ties_may_come_in_any_order():
    gold = r(["name", "total"], [["A", 10], ["B", 10], ["C", 3]])
    pred = r(["name", "total"], [["B", 10], ["A", 10], ["C", 3]])
    assert results_match(gold, pred, order_matters=True)


def test_one_predicted_column_cannot_match_two_gold_columns():
    gold = r(["a", "b"], [[1, 1]])
    pred = r(["a"], [[1]])
    assert not results_match(gold, pred)
