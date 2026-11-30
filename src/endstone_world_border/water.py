"""Рішення, яку воду вирівняти до одного суцільного рівня. Без Endstone, щоб перевіряти окремо."""

WATER = {"water", "flowing_water"}
AIR = {"air", "cave_air", "void_air"}
PASS = {"kelp", "seagrass", "kelp_plant", "sea_pickle", "bubble_column", "snow_layer", "vine"}


def short_name(block_type: str) -> str:
    return str(block_type).rsplit(":", 1)[-1]


def is_water(block_type: str) -> bool:
    return short_name(block_type) in WATER


def surface_water(start_y: int, kind_at, limit: int = 8) -> int | None:
    """Висота відкритої води. None, якщо спочатку трапилась суша, міст або дах."""
    y = start_y
    for _ in range(limit):
        kind = short_name(kind_at(y))
        if kind in WATER:
            return y
        if kind in AIR or kind in PASS:
            y -= 1
            continue
        return None
    return None


def sea_level(samples: list[int]) -> int | None:
    if not samples:
        return None
    counts: dict[int, int] = {}
    for y in samples:
        counts[y] = counts.get(y, 0) + 1
    return max(counts, key=lambda y: (counts[y], y))


def plan_column(top: int | None, sea: int, kind_at, slack: int = 6, depth: int = 48) -> list[tuple[int, str]]:
    """Правки одного стовпа. 'source' — повна вода, 'air' — прибрати воду вище рівня моря."""
    if top is None:
        return []
    if abs(top - sea) > slack:
        return _source_down(top, kind_at, depth)
    ops: list[tuple[int, str]] = []
    for y in range(sea + 1, top + 1):
        if short_name(kind_at(y)) in WATER:
            ops.append((y, "air"))
    if top < sea:
        for y in range(top + 1, sea + 1):
            kind = short_name(kind_at(y))
            if kind in WATER or kind in AIR:
                ops.append((y, "source"))
            elif kind in PASS:
                continue
            else:
                break
    ops.extend(_source_down(min(top, sea), kind_at, depth))
    return ops


def _source_down(start: int, kind_at, depth: int) -> list[tuple[int, str]]:
    ops: list[tuple[int, str]] = []
    y = start
    for _ in range(depth):
        kind = short_name(kind_at(y))
        if kind in WATER:
            ops.append((y, "source"))
        elif kind in AIR or kind in PASS:
            y -= 1
            continue
        else:
            break
        y -= 1
    return ops


def rim_columns(bounds: dict, outside: int = 16, inside: int = 4) -> list[tuple[int, int]]:
    """Смуга води біля стіни: зовні видно край океану, зсередини — те, де плавають."""
    min_x, max_x = bounds["min_x"], bounds["max_x"]
    min_z, max_z = bounds["min_z"], bounds["max_z"]
    columns: list[tuple[int, int]] = []
    z0, z1 = min_z - outside, max_z + outside
    for x in list(range(min_x - outside, min_x + inside + 1)) + list(range(max_x - inside, max_x + outside + 1)):
        columns.extend((x, z) for z in range(z0, z1 + 1))
    x0, x1 = min_x + inside + 1, max_x - inside - 1
    if x0 <= x1:
        for z in list(range(min_z - outside, min_z + inside + 1)) + list(range(max_z - inside, max_z + outside + 1)):
            columns.extend((x, z) for x in range(x0, x1 + 1))
    return columns


def inward(x: int, z: int, bounds: dict) -> tuple[int, int]:
    """Крок від стовпа стіни всередину карти. Кути належать західній і східній лініям."""
    if x == bounds["min_x"]:
        return 1, 0
    if x == bounds["max_x"]:
        return -1, 0
    if z == bounds["min_z"]:
        return 0, 1
    if z == bounds["max_z"]:
        return 0, -1
    return 0, 0
