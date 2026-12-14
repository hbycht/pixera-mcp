"""The PIXERA API description that ships with every Pixera installation.

``<install>/data/api/pixera_api.json`` lists every namespace, class, method,
parameter type and documentation string of exactly that build. It is read at
runtime and never copied into this repository.
"""

from __future__ import annotations

import difflib
import glob
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SPEC_GLOBS = (
    r"C:\Program Files\Pixera\*\data\api\pixera_api.json",
    r"C:\Program Files\AV Stumpfl\Pixera\*\data\api\pixera_api.json",
)

# Class methods that are called without a handle: they look an object up.
STATIC_CLASS_METHODS = frozenset({"getInst", "getHandleFromInstancePath"})


@dataclass(frozen=True)
class Param:
    name: str
    type: str

    @property
    def optional(self) -> bool:
        return self.type.startswith("optional<")

    @property
    def base_type(self) -> str:
        return self.type[len("optional<") : -1] if self.optional else self.type


@dataclass(frozen=True)
class Method:
    name: str  # fully qualified, e.g. Pixera.Timelines.Timeline.play
    owner: str  # namespace or class it belongs to
    is_class_method: bool
    params: tuple[Param, ...]
    returns: str
    doc: str
    deliver: str | None  # class of the handle(s) it returns
    filter: str | None  # resource types it applies to

    @property
    def short(self) -> str:
        return self.name.rsplit(".", 1)[1]

    @property
    def needs_handle(self) -> bool:
        return self.is_class_method and self.short not in STATIC_CLASS_METHODS

    def signature(self) -> str:
        args = [f"{p.type} {p.name}" for p in self.params]
        if self.needs_handle:
            args.insert(0, "handle handle")
        returns = self.returns
        if self.deliver:
            returns += f" -> {self.deliver}"
        return f"{returns} {self.name}({', '.join(args)})"


@dataclass(frozen=True)
class SpecLocation:
    path: Path
    revision: int | None


def _revision_of(spec_path: Path) -> int | None:
    for doc in sorted((spec_path.parent / "docs").glob("pixera_api_plain_rev*.txt")):
        match = re.search(r"rev(\d+)", doc.name)
        if match:
            return int(match.group(1))
    return None


def locate_specs(override: str | None = None) -> list[SpecLocation]:
    """All pixera_api.json files found, newest first. ``override`` may be the file or an install folder."""
    if override:
        path = Path(override)
        if path.is_dir():
            candidates = [path / "pixera_api.json", path / "data" / "api" / "pixera_api.json"]
            path = next((c for c in candidates if c.is_file()), candidates[0])
        return [SpecLocation(path, _revision_of(path))] if path.is_file() else []
    found = {Path(p) for pattern in SPEC_GLOBS for p in glob.glob(pattern)}
    ordered = sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)
    return [SpecLocation(p, _revision_of(p)) for p in ordered]


def choose_spec(locations: list[SpecLocation], live_revision: int | None) -> SpecLocation | None:
    """Prefer the installation whose revision matches the running Pixera, else the newest."""
    for loc in locations:
        if live_revision is not None and loc.revision == live_revision:
            return loc
    return locations[0] if locations else None


def _clean_doc(text: str | None) -> str:
    if not text:
        return ""
    return text.replace("\r\n", "\n").replace("<br>", "").strip()


def _returns(entry: dict[str, Any]) -> str:
    types = [r.get("type", "?") for r in entry.get("returnValues", [])]
    return ", ".join(types) if types else "null"


class ApiSpec:
    def __init__(self, data: dict[str, Any], source: Path | None = None, revision: int | None = None) -> None:
        self.source = source
        self.revision = revision
        self.methods: dict[str, Method] = {}
        self.classes: dict[str, list[str]] = {}
        self.structs: dict[str, tuple[Param, ...]] = {}
        root = data.get("name", "Pixera")
        for ns in data.get("namespaces", []):
            self._add_namespace(ns, root)

    @classmethod
    def load(cls, location: SpecLocation) -> ApiSpec:
        data = json.loads(location.path.read_text(encoding="utf-8-sig"))
        return cls(data, location.path, location.revision)

    def _add_namespace(self, ns: dict[str, Any], prefix: str) -> None:
        name = f"{prefix}.{ns['name']}"
        for fn in ns.get("functions", []):
            self._add(fn, name, is_class_method=False)
        for klass in ns.get("classes", []):
            class_name = f"{name}.{klass['name']}"
            self.classes[class_name] = []
            for method in klass.get("methods", []):
                self._add(method, class_name, is_class_method=True)
                self.classes[class_name].append(f"{class_name}.{method['name']}")
        for struct in ns.get("structs", []):
            self.structs[struct["name"]] = tuple(Param(p["name"], p["type"]) for p in struct.get("params", []))
        for sub in ns.get("namespaces", []):
            self._add_namespace(sub, name)

    def _add(self, entry: dict[str, Any], owner: str, is_class_method: bool) -> None:
        full = f"{owner}.{entry['name']}"
        self.methods[full] = Method(
            name=full,
            owner=owner,
            is_class_method=is_class_method,
            params=tuple(Param(p["name"], p["type"]) for p in entry.get("params", [])),
            returns=_returns(entry),
            doc=_clean_doc(entry.get("documentation")),
            deliver=entry.get("deliver"),
            filter=entry.get("filter"),
        )

    # --- lookup -------------------------------------------------------------

    def search(self, query: str, limit: int = 15) -> list[Method]:
        """Methods matching every term of ``query`` in name or documentation, best first."""
        terms = [t.lower() for t in re.split(r"[\s,]+", query.strip()) if t]
        if not terms:
            return []
        scored: list[tuple[int, Method]] = []
        for method in self.methods.values():
            name, short, doc = method.name.lower(), method.short.lower(), method.doc.lower()
            score = 0
            for term in terms:
                if term == short:
                    score += 10
                elif term in short:
                    score += 6
                elif term in name:
                    score += 4
                elif term in doc:
                    score += 1
                else:
                    break
            else:
                scored.append((score, method))
        scored.sort(key=lambda item: (-item[0], len(item[1].name)))
        return [m for _, m in scored[:limit]]

    def delivered_by(self, class_name: str) -> list[Method]:
        """Methods that return handles of ``class_name``."""
        return [m for m in self.methods.values() if m.deliver == class_name]

    def suggest(self, name: str, n: int = 5) -> list[str]:
        short = name.rsplit(".", 1)[-1]
        same_short = [m.name for m in self.methods.values() if m.short == short]
        close = difflib.get_close_matches(name, self.methods.keys(), n=n, cutoff=0.6)
        return list(dict.fromkeys(same_short + close))[:n]

    # --- validation ---------------------------------------------------------

    def validate(self, method_name: str, params: dict[str, Any]) -> list[str]:
        """Problems that would make Pixera reject or misread the call; empty if it looks right."""
        method = self.methods.get(method_name)
        if method is None:
            hint = self.suggest(method_name)
            return [f"Unknown method {method_name}." + (f" Did you mean: {', '.join(hint)}?" if hint else "")]

        errors: list[str] = []
        expected = {p.name: p for p in method.params}
        if method.needs_handle:
            if "handle" not in params:
                sources = ", ".join(m.name for m in self.delivered_by(method.owner)[:5])
                errors.append(
                    f"{method.name} is a method of class {method.owner} and needs 'handle'."
                    + (f" Handles of that class come from: {sources}." if sources else "")
                )
            elif not _type_ok("handle", params["handle"]):
                errors.append(f"'handle' must be an integer, got {params['handle']!r}.")
        for key, value in params.items():
            if key == "handle" and method.needs_handle:
                continue
            param = expected.get(key)
            if param is None:
                names = ", ".join(expected) or "none"
                errors.append(f"Unknown parameter '{key}' for {method.name}. Parameters: {names}.")
            elif not _type_ok(param.base_type, value):
                errors.append(f"Parameter '{key}' must be {param.base_type}, got {value!r}.")
        for param in method.params:
            if not param.optional and param.name not in params:
                errors.append(f"Missing parameter '{param.name}' ({param.type}).")
        return errors


def _type_ok(type_name: str, value: Any) -> bool:
    if type_name.endswith("[]"):
        return isinstance(value, list) and all(_type_ok(type_name[:-2], v) for v in value)
    if isinstance(value, bool):
        return type_name in ("bool", "boolean")
    if type_name in ("int", "uint", "handle"):
        return isinstance(value, int) or (isinstance(value, float) and value.is_integer())
    if type_name in ("double", "float"):
        return isinstance(value, (int, float))
    if type_name == "string":
        return isinstance(value, str)
    if type_name in ("bool", "boolean"):
        return False
    return True  # structs and timelineParamValue: let Pixera judge
