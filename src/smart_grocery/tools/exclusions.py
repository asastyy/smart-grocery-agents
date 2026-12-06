"""Conservative exclusion families; these do not imply quantity equivalence."""

# Explicit identifiers only. This table is intentionally separate from retail
# matching: excluding a food is broader than treating two products as identical.
FAMILIES = (
    frozenset({"rice", "dry_rice", "cooked_rice"}),
    frozenset({"mushroom", "mushrooms", "champignon", "champignons",
               "shiitake", "oyster_mushroom", "dried_mushrooms"}),
)


def expand_exclusions(values):
    expanded = set(values)
    for family in FAMILIES:
        if expanded.intersection(family):
            expanded.update(family)
    return expanded
