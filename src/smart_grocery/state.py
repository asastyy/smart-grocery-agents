"""SQLite persistence for a household and its latest computed plan."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
import secrets
import sqlite3
from uuid import uuid4

from pydantic import TypeAdapter

from smart_grocery.schemas.foodcom import Model, Recipe
from smart_grocery.schemas.integration import IntegrationResult, InventoryItem, UserProfile
from smart_grocery.schemas.personalization import InventoryEvent, InventoryShortage
from smart_grocery.tools.inventory import apply_consumption, plan_consumption


_EVENTS = TypeAdapter(list[InventoryEvent])
_ACCESS_KEY = re.compile(r"sg_[A-Za-z0-9_-]{43}")
_INVALID_MENU = {
    "duplicate_recipe", "meal_slots", "servings_mismatch", "unknown_recipe",
    "invalid_recipe", "diet_mismatch", "cook_time",
}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS households (
    user_id TEXT PRIMARY KEY,
    profile TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS inventory (
    user_id TEXT NOT NULL REFERENCES households(user_id),
    item_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (user_id, item_id)
);
CREATE TABLE IF NOT EXISTS latest_plans (
    user_id TEXT PRIMARY KEY REFERENCES households(user_id),
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cooking_events (
    user_id TEXT NOT NULL REFERENCES households(user_id),
    plan_id TEXT NOT NULL,
    day INTEGER NOT NULL,
    slot TEXT NOT NULL,
    confirmed_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (user_id, plan_id, day, slot)
);
"""


class StaleState(ValueError):
    pass


class InsufficientStock(ValueError):
    def __init__(self, shortages: list[InventoryShortage]):
        super().__init__("The recorded inventory cannot cover this meal")
        self.shortages = shortages


class SavedPlan(Model):
    plan_id: str
    revision: int
    profile: UserProfile
    result: IntegrationResult
    recipes: dict[str, Recipe]
    saved_at: datetime


@dataclass(frozen=True)
class Household:
    profile: UserProfile
    inventory: list[InventoryItem]
    revision: int
    latest_plan: SavedPlan | None
    cooked_meals: set[tuple[int, str]]


class HouseholdStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self, *, write: bool = False):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def create_household(self, defaults: UserProfile) -> str:
        key = f"sg_{secrets.token_urlsafe(32)}"
        user_id = sha256(key.encode()).hexdigest()
        profile = defaults.model_copy(update={"user_id": user_id})
        with self._connect(write=True) as db:
            db.execute(
                "INSERT INTO households (user_id, profile) VALUES (?, ?)",
                (user_id, profile.model_dump_json()),
            )
        return key

    def authenticate(self, key: str) -> str | None:
        if not _ACCESS_KEY.fullmatch(key):
            return None
        user_id = sha256(key.encode()).hexdigest()
        with self._connect() as db:
            exists = db.execute(
                "SELECT 1 FROM households WHERE user_id = ?", (user_id,)
            ).fetchone()
        return user_id if exists else None

    @staticmethod
    def _profile_row(db: sqlite3.Connection, user_id: str) -> tuple[str, int]:
        row = db.execute(
            "SELECT profile, revision FROM households WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is None:
            raise KeyError("Unknown household")
        return row

    @staticmethod
    def _inventory(db: sqlite3.Connection, user_id: str) -> list[InventoryItem]:
        rows = db.execute(
            "SELECT payload FROM inventory WHERE user_id = ? ORDER BY rowid", (user_id,)
        )
        return [InventoryItem.model_validate_json(payload) for (payload,) in rows]

    @staticmethod
    def _latest_plan(db: sqlite3.Connection, user_id: str) -> SavedPlan | None:
        row = db.execute(
            "SELECT payload FROM latest_plans WHERE user_id = ?", (user_id,)
        ).fetchone()
        return SavedPlan.model_validate_json(row[0]) if row else None

    def load(self, user_id: str) -> Household:
        with self._connect() as db:
            profile_json, revision = self._profile_row(db, user_id)
            inventory = self._inventory(db, user_id)
            latest = self._latest_plan(db, user_id)
            cooked = set()
            if latest is not None:
                cooked = set(db.execute(
                    "SELECT day, slot FROM cooking_events WHERE user_id = ? AND plan_id = ?",
                    (user_id, latest.plan_id),
                ))
        return Household(UserProfile.model_validate_json(profile_json), inventory, revision, latest, cooked)

    def save_profile(self, profile: UserProfile) -> None:
        with self._connect(write=True) as db:
            current, _ = self._profile_row(db, profile.user_id)
            payload = profile.model_dump_json()
            if payload != current:
                db.execute(
                    "UPDATE households SET profile = ?, revision = revision + 1 WHERE user_id = ?",
                    (payload, profile.user_id),
                )

    @staticmethod
    def _update_inventory(db: sqlite3.Connection, user_id: str, item: InventoryItem) -> None:
        updated = db.execute(
            "UPDATE inventory SET payload = ? WHERE user_id = ? AND item_id = ?",
            (item.model_dump_json(), user_id, item.inventory_item_id),
        )
        if updated.rowcount != 1:
            raise StaleState("The inventory batch no longer exists")

    @staticmethod
    def _bump_revision(db: sqlite3.Connection, user_id: str) -> None:
        db.execute("UPDATE households SET revision = revision + 1 WHERE user_id = ?", (user_id,))

    def add_inventory(self, user_id: str, item: InventoryItem) -> InventoryItem:
        item = item.model_copy(update={"inventory_item_id": uuid4().hex})
        with self._connect(write=True) as db:
            db.execute(
                "INSERT INTO inventory (user_id, item_id, payload) VALUES (?, ?, ?)",
                (user_id, item.inventory_item_id, item.model_dump_json()),
            )
            self._bump_revision(db, user_id)
        return item

    def update_inventory(
        self, user_id: str, original: InventoryItem, replacement: InventoryItem
    ) -> None:
        if original.inventory_item_id != replacement.inventory_item_id:
            raise ValueError("The batch ID must be preserved")
        with self._connect(write=True) as db:
            updated = db.execute(
                "UPDATE inventory SET payload = ? WHERE user_id = ? AND item_id = ? AND payload = ?",
                (replacement.model_dump_json(), user_id, original.inventory_item_id, original.model_dump_json()),
            )
            if updated.rowcount != 1:
                raise StaleState("The inventory batch has changed")
            if original != replacement:
                self._bump_revision(db, user_id)

    def save_plan(
        self, household: Household, result: IntegrationResult, recipes: list[Recipe]
    ) -> SavedPlan:
        if result.plan is None or any(issue.code in _INVALID_MENU for issue in result.violations):
            raise ValueError("Only a structurally valid computed menu can be saved")
        selected_ids = {meal.recipe_id for meal in result.plan.meals}
        selected = {recipe.recipe_id: recipe for recipe in recipes if recipe.recipe_id in selected_ids}
        if selected.keys() != selected_ids:
            raise ValueError("The menu refers to an unknown recipe")
        saved = SavedPlan(
            plan_id=uuid4().hex,
            revision=household.revision,
            profile=household.profile,
            result=result,
            recipes=selected,
            saved_at=datetime.now(timezone.utc),
        )
        user_id = household.profile.user_id
        with self._connect(write=True) as db:
            _, revision = self._profile_row(db, user_id)
            if revision != household.revision:
                raise StaleState("The profile or inventory changed during planning")
            db.execute(
                "INSERT INTO latest_plans (user_id, payload) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET payload = excluded.payload",
                (user_id, saved.model_dump_json()),
            )
        return saved

    def confirm_cooking(
        self, user_id: str, plan_id: str, day: int, slot: str, *, as_of: date | None = None
    ) -> list[InventoryEvent]:
        action = (user_id, plan_id, day, slot)
        with self._connect(write=True) as db:
            prior = db.execute(
                "SELECT payload FROM cooking_events WHERE user_id = ? AND plan_id = ? AND day = ? AND slot = ?",
                action,
            ).fetchone()
            if prior:
                return _EVENTS.validate_json(prior[0])
            saved = self._latest_plan(db, user_id)
            profile_json, _ = self._profile_row(db, user_id)
            if (
                saved is None or saved.plan_id != plan_id or saved.result.plan is None
                or saved.profile != UserProfile.model_validate_json(profile_json)
            ):
                raise StaleState("The meal is from an outdated plan")
            meals = [meal for meal in saved.result.plan.meals if (meal.day, meal.slot) == (day, slot)]
            if len(meals) != 1:
                raise StaleState("The day and meal must identify a single planned dish")
            meal = meals[0]
            recipe = saved.recipes[meal.recipe_id]
            requirements = [
                item.model_copy(update={"quantity": item.quantity * meal.servings / recipe.servings})
                for item in recipe.ingredients
            ]
            inventory = self._inventory(db, user_id)
            consumption = plan_consumption(inventory, requirements, as_of=as_of)
            if consumption.shortages:
                raise InsufficientStock(consumption.shortages)
            update = apply_consumption(inventory, consumption, confirmed=True)
            changed_ids = {event.inventory_item_id for event in update.events}
            for item in update.inventory:
                if item.inventory_item_id in changed_ids:
                    self._update_inventory(db, user_id, item)
            db.execute(
                "INSERT INTO cooking_events VALUES (?, ?, ?, ?, ?, ?)",
                (*action, datetime.now(timezone.utc).isoformat(), _EVENTS.dump_json(update.events)),
            )
            self._bump_revision(db, user_id)
            return update.events
