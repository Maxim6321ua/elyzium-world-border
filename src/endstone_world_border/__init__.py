import json
from pathlib import Path

from endstone import Player
from endstone.command import Command, CommandSender
from endstone.event import PlayerTeleportEvent, event_handler
from endstone.level import Dimension, Location
from endstone.plugin import Plugin

from .water import inward, is_water, plan_column, rim_columns, sea_level, short_name, surface_water
from .i18n import T, tr  # noqa: F401

__all__ = ["WorldBorderPlugin"]

DEFAULT_BOUNDS = {
    "min_x": -624,
    "max_x": 1391,
    "min_z": -624,
    "max_z": 623,
    "min_y": -64,
    "max_y": 319,
}


def _int(config: dict, key: str, default: int) -> int:
    try:
        return int(config.get(key, default))
    except (TypeError, ValueError):
        return default


def load_bounds(config: dict) -> dict[str, int] | None:
    bounds = {key: _int(config, key, DEFAULT_BOUNDS[key]) for key in DEFAULT_BOUNDS}
    if bounds["min_x"] >= bounds["max_x"] or bounds["min_z"] >= bounds["max_z"] or bounds["min_y"] >= bounds["max_y"]:
        return None
    return bounds


def wall_columns(bounds: dict[str, int]) -> list[tuple[int, int]]:
    """Стовпи стіни. Кути входять лише в західну і східну лінії."""
    min_x, max_x = bounds["min_x"], bounds["max_x"]
    min_z, max_z = bounds["min_z"], bounds["max_z"]
    columns = [(min_x, z) for z in range(min_z, max_z + 1)]
    columns += [(max_x, z) for z in range(min_z, max_z + 1)]
    columns += [(x, min_z) for x in range(min_x + 1, max_x)]
    columns += [(x, max_z) for x in range(min_x + 1, max_x)]
    return columns


def same_block(current: str, name: str) -> bool:
    if current == name:
        return True
    return current.rsplit(":", 1)[-1] == name.rsplit(":", 1)[-1]


def outside(x: float, z: float, bounds: dict[str, int]) -> bool:
    return x < bounds["min_x"] + 1 or x >= bounds["max_x"] or z < bounds["min_z"] + 1 or z >= bounds["max_z"]


def clamp_inside(x: float, z: float, bounds: dict[str, int]) -> tuple[float, float] | None:
    if not outside(x, z, bounds):
        return None
    if x < bounds["min_x"] + 1:
        x = bounds["min_x"] + 1.5
    elif x >= bounds["max_x"]:
        x = bounds["max_x"] - 0.5
    if z < bounds["min_z"] + 1:
        z = bounds["min_z"] + 1.5
    elif z >= bounds["max_z"]:
        z = bounds["max_z"] - 0.5
    return x, z


class WorldBorderPlugin(Plugin):
    prefix = "WorldBorder"
    api_version = "0.11"
    load = "POSTWORLD"

    commands = {
        "border": {
            "description": "ely.cmd.border",
            "usages": ["/border status", "/border apply", "/border clear", "/border water"],
            "permissions": ["world_border.admin"],
        }
    }

    permissions = {
        "world_border.admin": {
            "description": "Поставити або прибрати стіну на краю світу",
            "default": False,
        }
    }

    def on_enable(self) -> None:
        self.save_default_config()
        self._bounds = load_bounds(self.config or {})
        self._state_path = Path(self.data_folder) / "border.json"
        self._auto_done, self._built, self._water_done = self._read_state()
        self._columns: list[tuple[int, int]] | None = None
        self._col = 0
        self._y = 0
        self._target = ""
        self._only = ""
        self._dimension: Dimension | None = None
        self._mode = ""
        self._pending: dict[str, int] | None = None
        self._notify: CommandSender | None = None
        self._water: dict | None = None
        self.register_events(self)
        self.get_command("border").executor = self
        self.server.scheduler.run_task(self, self._guard, delay=10, period=10)
        if self._bounds is None:
            self.logger.error("Межі в конфігу неправильні, стіну не ставлю.")
            return
        if self._built is None and not self._auto_done:
            self.logger.info("Перший запуск: ставлю стіну на краю океану.")
            self.server.scheduler.run_task(self, self._auto_apply, delay=40)
        elif not self._water_done and self._bounds is not None:
            self.server.scheduler.run_task(self, self._begin_water, delay=80)

    def on_disable(self) -> None:
        self._columns = None
        self._water = None
        self.server.scheduler.cancel_tasks(self)

    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        action = args[0].lower() if args else "status"
        if action == "status":
            self._status(sender)
            return True
        if action == "apply":
            self._begin(sender, "apply")
            return True
        if action == "clear":
            self._begin(sender, "clear")
            return True
        if action == "water":
            self._water_done = False
            self._water = None
            self._write_state()
            self._begin_water()
            sender.send_message(tr(sender, 'ely.border.__init__.on_command.2'))
            return True
        sender.send_message(tr(sender, 'ely.border.__init__.on_command.1'))
        return True

    @event_handler
    def on_teleport(self, event: PlayerTeleportEvent) -> None:
        bounds = self._built
        if bounds is None:
            return
        destination = event.to_location
        if destination.dimension.type != Dimension.Type.OVERWORLD:
            return
        if outside(destination.x, destination.z, bounds):
            event.cancel()

    def _auto_apply(self) -> None:
        if self._built is None and not self._auto_done and self._columns is None:
            self._begin(None, "apply")

    def _overworld(self) -> Dimension | None:
        level = self.server.level
        for dimension in level.dimensions:
            if dimension.type == Dimension.Type.OVERWORLD:
                return dimension
        return None

    def _begin(self, sender: CommandSender | None, mode: str) -> None:
        if self._columns is not None:
            if sender is not None:
                sender.send_message(tr(sender, 'ely.border.__init__.begin.2'))
            return
        if mode == "apply":
            if self._bounds is None:
                if sender is not None:
                    sender.send_message(tr(sender, 'ely.border.__init__.status.2'))
                return
            if self._built is not None:
                if sender is not None:
                    sender.send_message(tr(sender, 'ely.border.__init__.begin.4'))
                return
            bounds = self._bounds
            target = "minecraft:barrier"
            only = ""
        else:
            if self._built is None:
                if sender is not None:
                    sender.send_message(tr(sender, 'ely.border.__init__.begin.5'))
                return
            bounds = self._built
            target = "minecraft:water"
            only = "minecraft:barrier"

        dimension = self._overworld()
        if dimension is None:
            self.logger.error("Немає виміру Верхнього світу.")
            if sender is not None:
                sender.send_message(tr(sender, 'ely.border.__init__.begin.3'))
            return
        self._dimension = dimension
        self._columns = wall_columns(bounds)
        self._col = 0
        self._y = bounds["min_y"]
        self._target = target
        self._only = only
        self._mode = mode
        self._pending = bounds
        self._notify = sender
        verb = tr(sender, 'ely.border.__init__.begin.6') if mode == "apply" else tr(sender, 'ely.border.__init__.begin.7')
        self.logger.info(f"{verb} стіну блоками: {len(self._columns)} стовпів.")
        if sender is not None:
            sender.send_message(tr(sender, 'ely.border.__init__.begin.1'))
        self.server.scheduler.run_task(self, self._pump, delay=1)

    def _pump(self) -> None:
        columns = self._columns
        bounds = self._pending
        if not columns or bounds is None:
            return
        dimension = self._dimension
        if dimension is None:
            self.logger.error("Немає виміру Верхнього світу.")
            self._columns = None
            self._finish(False)
            return
        min_y = bounds["min_y"]
        max_y = bounds["max_y"]
        total = len(columns)
        started = self._col
        try:
            for _ in range(1024):
                if self._col >= total:
                    break
                x, z = columns[self._col]
                block = dimension.get_block_at(x, self._y, z)
                if self._mode == "clear":
                    if same_block(block.type, "minecraft:barrier"):
                        self._restore_column_block(dimension, x, self._y, z)
                elif (not self._only or same_block(block.type, self._only)) and not same_block(block.type, self._target):
                    block.set_type(self._target, False)
                self._y += 1
                if self._y > max_y:
                    self._y = min_y
                    self._col += 1
        except Exception:
            self.logger.exception(f"Не вдалося змінити блок біля стовпа {self._col}/{total}")
            self._columns = None
            self._finish(False)
            return
        if self._col >= total:
            self._columns = None
            self._finish(True)
            return
        if self._col // 200 != started // 200:
            self.logger.info(f"Стіна: {self._col}/{total} стовпів")
        self.server.scheduler.run_task(self, self._pump, delay=1)

    def _finish(self, ok: bool) -> None:
        sender = self._notify
        mode = self._mode
        self._notify = None
        self._mode = ""
        if not ok:
            self._pending = None
            if sender is not None:
                sender.send_message(tr(sender, 'ely.border.__init__.finish.1'))
            return
        if mode == "apply" and self._pending is not None:
            self._built = self._pending
            self._auto_done = True
            self._water_done = False
            self._write_state()
            self.logger.info("Стіна стоїть.")
            if sender is not None:
                sender.send_message(tr(sender, 'ely.border.__init__.finish.2'))
            self._begin_water()
        elif mode == "clear":
            self._built = None
            self._auto_done = True
            self._water_done = False
            self._write_state()
            self.logger.info("Стіну прибрано.")
            if sender is not None:
                sender.send_message(tr(sender, 'ely.border.__init__.finish.3'))
            self._begin_water()
        self._pending = None

    def _status(self, sender: CommandSender) -> None:
        if self._bounds is None:
            sender.send_message(tr(sender, 'ely.border.__init__.status.2'))
            return
        bounds = self._bounds
        sender.send_message(
            tr(sender, 'ely.border.__init__.status.1', bounds['min_x'], bounds['max_x'], bounds['min_z'], bounds['max_z'])
        )
        if self._columns is not None:
            sender.send_message(tr(sender, 'ely.border.__init__.status.3', self._col, len(self._columns)))
        elif self._built is None:
            sender.send_message(tr(sender, 'ely.border.__init__.status.4'))
        else:
            built = self._built
            sender.send_message(
                tr(sender, 'ely.border.__init__.status.5', built['min_x'], built['max_x'], built['min_z'], built['max_z'])
            )

    def _guard(self) -> None:
        bounds = self._built
        if bounds is None:
            return
        for player in self.server.online_players:
            self._pull_inside(player, bounds)

    def _pull_inside(self, player: Player, bounds: dict[str, int]) -> None:
        dimension = player.dimension
        if dimension is None or dimension.type != Dimension.Type.OVERWORLD:
            return
        loc = player.location
        point = clamp_inside(loc.x, loc.z, bounds)
        if point is None:
            return
        player.teleport(Location(dimension, point[0], loc.y, point[1], loc.pitch, loc.yaw))

    def _restore_column_block(self, dimension: Dimension, x: int, y: int, z: int) -> None:
        """Бар'єр стає таким самим, як блок на крок всередину. Вода — завжди повна, не сходинка."""
        bounds = self._pending or self._bounds
        if bounds is None:
            return
        dx, dz = inward(x, z, bounds)
        neighbor = dimension.get_block_at(x + dx, y, z + dz)
        if is_water(neighbor.type):
            self._set_source(dimension.get_block_at(x, y, z))
            return
        kind = neighbor.type if isinstance(neighbor.type, str) else str(neighbor.type)
        dimension.get_block_at(x, y, z).set_type(kind, False)

    def _begin_water(self) -> None:
        if self._water is not None or self._columns is not None:
            if self._columns is not None:
                self.server.scheduler.run_task(self, self._begin_water, delay=40)
            return
        bounds = self._bounds
        if bounds is None:
            return
        columns = rim_columns(bounds)
        self._water = {
            "phase": "sample",
            "columns": columns,
            "index": 0,
            "samples": [],
            "wet": [],
            "sea": None,
            "errors": 0,
        }
        self.logger.info(f"Вирівнюю воду біля стіни: {len(columns)} стовпів.")
        self.server.scheduler.run_task(self, self._water_tick, delay=1)

    def _water_tick(self) -> None:
        job = self._water
        bounds = self._bounds
        if job is None or bounds is None:
            return
        if self._columns is not None:
            self.server.scheduler.run_task(self, self._water_tick, delay=20)
            return
        dimension = self._dimension or self._overworld()
        if dimension is None:
            self.server.scheduler.run_task(self, self._water_tick, delay=20)
            return
        self._dimension = dimension
        columns = job["columns"]
        total = len(columns)
        batch = 160 if job["phase"] == "sample" else 32
        end = min(job["index"] + batch, total)
        index = job["index"]
        try:
            while index < end:
                x, z = columns[index]
                if job["phase"] == "sample":
                    top = self._surface_water(dimension, x, z)
                    if top is not None:
                        job["samples"].append(top)
                        job["wet"].append((x, z))
                else:
                    self._flatten_column(dimension, x, z, job["sea"])
                index += 1
        except Exception:
            job["errors"] += 1
            self.logger.exception(f"Не вдалося вирівняти воду біля стовпа {index}/{total}")
            index += 1
            if job["errors"] >= 8:
                self._water = None
                self.logger.error("Вирівнювання води зупинено.")
                return
        job["index"] = index
        if index < total:
            if index // 8000 != (index - batch) // 8000:
                self.logger.info(f"Вода ({job['phase']}): {index}/{total}")
            self.server.scheduler.run_task(self, self._water_tick, delay=1)
            return
        if job["phase"] == "sample":
            sea = sea_level(job["samples"])
            if sea is None:
                self._water = None
                self._water_done = True
                self._write_state()
                self.logger.info("Біля стіни немає води, вирівнювати нічого.")
                return
            job["phase"] = "apply"
            job["columns"] = job["wet"]
            job["wet"] = []
            job["index"] = 0
            job["sea"] = sea
            self.logger.info(f"Рівень води біля стіни: Y {sea}. Стовпів з водою: {len(job['columns'])}.")
            self.server.scheduler.run_task(self, self._water_tick, delay=1)
            return
        self._water = None
        self._water_done = True
        self._write_state()
        self.logger.info(f"Вода біля стіни вирівняна до Y {job['sea']}.")

    def _surface_water(self, dimension: Dimension, x: int, z: int) -> int | None:
        start = dimension.get_highest_block_y_at(x, z)

        def kind_at(y: int) -> str:
            return short_name(dimension.get_block_at(x, y, z).type)

        return surface_water(start, kind_at)

    def _flatten_column(self, dimension: Dimension, x: int, z: int, sea: int) -> None:
        cache: dict[int, str] = {}

        def kind_at(y: int) -> str:
            if y not in cache:
                cache[y] = short_name(dimension.get_block_at(x, y, z).type)
            return cache[y]

        start = dimension.get_highest_block_y_at(x, z)
        top = surface_water(start, kind_at)
        for y, action in plan_column(top, sea, kind_at):
            block = dimension.get_block_at(x, y, z)
            if action == "air":
                if is_water(block.type):
                    block.set_type("minecraft:air", False)
            else:
                self._set_source(block)

    def _set_source(self, block) -> None:
        try:
            states = block.data.block_states
            if is_water(block.type) and short_name(block.type) == "water" and states.get("liquid_depth", 0) == 0:
                return
        except Exception:
            pass
        try:
            data = self.server.create_block_data("minecraft:water", {"liquid_depth": 0})
            block.set_data(data, False)
        except Exception:
            block.set_type("minecraft:water", False)

    def _read_state(self) -> tuple[bool, dict[str, int] | None, bool]:
        if not self._state_path.is_file():
            return False, None, False
        try:
            raw = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.logger.warning("Файл стану стіни пошкоджений, читаю як порожній.")
            return False, None, False
        water_done = bool(raw.get("water_done"))
        built = raw.get("built")
        if not isinstance(built, dict):
            return bool(raw.get("auto_done")), None, water_done
        parsed = load_bounds(built)
        if parsed is None:
            return bool(raw.get("auto_done")), None, water_done
        return bool(raw.get("auto_done")), parsed, water_done

    def _write_state(self) -> None:
        payload = {"auto_done": self._auto_done, "built": self._built, "water_done": self._water_done}
        self._state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
