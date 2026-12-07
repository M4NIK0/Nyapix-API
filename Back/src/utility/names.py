"""
Name matching for tags, characters and authors.

Names are normalized (lowercase, spaces as underscores) by some routes and stored as given by others, and older rows
may predate normalization: searches and lookups compare the normalized form of both the query and the stored name.
"""


def normalize_name(name: str) -> str:
    return name.strip().lower().replace(" ", "_")


def normalized_column(column: str) -> str:
    """SQL expression normalizing a name column like normalize_name does."""
    return f"REPLACE(LOWER({column}), ' ', '_')"


def contains_pattern(query: str) -> str:
    """LIKE pattern matching names containing query (normalized), to use with ESCAPE '\\'."""
    escaped = normalize_name(query).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
