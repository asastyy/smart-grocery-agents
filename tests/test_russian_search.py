"""Search acceptance tests on bundled data, not a local full catalogue."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.catalog.database import SEED, build_database, get_recipe, search_catalog
from smart_grocery.catalog.search import Search, terms, verified_names
from smart_grocery.retail.ui import offer_relevance


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    path = tmp_path_factory.mktemp("catalog") / "sample.sqlite"
    build_database(path, foodcom_path=SEED)
    return path


@pytest.mark.parametrize("query", ["борщ", "БОРЩ!", "борща", "Борщом"])
def test_borsch_spellings_and_pagination(sample, query):
    total, rows = search_catalog(query, path=sample)
    assert total == 9
    assert [r["title"] for r in rows[:3]] == ["Borsch", "Borscht", "Borscht"]
    assert len({r["recipe_id"] for r in rows}) == total
    assert all("борщ" in verified_names()[r["title"]].lower() for r in rows)
    assert get_recipe(rows[0]["recipe_id"], sample)["title"] == "Borsch"
    assert search_catalog(query, path=sample, page=2, page_size=3) == (total, rows[3:6])


@pytest.mark.parametrize("provider", [None, "Wikibooks", "Food.com"])
def test_filters_keep_title_priority(sample, provider):
    _, items = search_catalog("украинский борщ", provider, path=sample)
    assert items and verified_names()[items[0]["title"]] == "Украинский борщ"
    assert all(provider is None or item["provider"] == provider for item in items)
    _, filtered = search_catalog("борщ", provider, "metadata", path=sample)
    assert [r["tier"] for r in filtered] == sorted(r["tier"] for r in filtered)


@pytest.mark.parametrize("query,expected", [
    ("куриный суп", "Chicken Soup"), ("chicken soup", "Chicken Soup"),
    ("паста карбонара", "Carbonara Pasta"), ("салат цезарь", "Caesar Salad"),
    ("пицца", "Pizza"), ("борщ со свеклой", "Quick Beet Borscht"),
])
def test_specific_dish_first(sample, query, expected):
    _, rows = search_catalog(query, path=sample)
    assert rows[0]["title"] == expected


def test_ingredient_mentions_rank_below_names(sample):
    _, rows = search_catalog("куриный суп", path=sample, page_size=100)
    tiers = [r["tier"] for r in rows]
    assert tiers[0] == 0 and tiers[-1] == 4 and tiers == sorted(tiers)
    assert not Search("яйцо").matches(terms("Eggplant"))
    assert search_catalog('борщ" OR несуществующийтокен --', path=sample)[0] == 0
    assert search_catalog("неизвестноеблюдо", path=sample) == (0, [])


def test_russian_inflections_and_product_sorting():
    assert Search("курица с рисом").matches(terms("Курица с рисом и овощами"))
    assert Search("картошка").matches(terms("Картофельный суп"))
    assert not Search("чай").matches(terms("teaspoons"))
    names = ["Длиннозерный рис", "Рис жасмин", "Рис"]
    assert sorted(names, key=lambda name: offer_relevance("rice", name)) == names[::-1]


def test_catalog_switches_to_best_hit(sample, monkeypatch):
    from smart_grocery.catalog import ui
    monkeypatch.setattr(ui, "ensure_database", lambda: sample)
    monkeypatch.setattr(ui, "search_catalog", lambda *args, **kw: search_catalog(*args, **kw, path=sample))
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=50).run()
    app.radio(key="section").set_value("Каталог и примеры").run()
    app.text_input(key="catalog_query").set_value("борщ").run()
    assert not app.exception
    result = app.selectbox(key="catalog_result")
    assert result.options[0].startswith("Борщ (Borsch)")
    result.set_value(search_catalog("борщ", path=sample)[1][3]["recipe_id"]).run()
    assert app.selectbox(key="catalog_result").index == 3
    app.text_input(key="catalog_query").set_value("украинский борщ").run()
    assert not app.exception
    result = app.selectbox(key="catalog_result")
    assert result.index == 0 and result.options[0].startswith("Украинский борщ")


def test_every_bundled_title_has_russian_terms(sample):
    from smart_grocery.catalog.database import connect_readonly
    from smart_grocery.catalog.search import translated_index
    hints = dict(translated_index())
    with connect_readonly(sample) as db:
        assert all(hints.get(row[0]) for row in db.execute("SELECT DISTINCT title FROM recipes"))
