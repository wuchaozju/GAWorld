"""Architecture contracts, enforced by the test suite.

The kernel/plugin design only holds if nothing quietly re-couples it. Before
this file existed, 19 package pairs depended on each other in a cycle, 23
imports pointed from domain code up into the HTTP layer, and 24 imports
reached into ``gaworld.sim._*`` private modules — all with the suite green.

Three contracts are hard gates with no exceptions:

1. **The kernel knows no domain.** ``gaworld/kernel`` may import itself and
   :mod:`gaworld.logging_setup`, nothing else in ``gaworld``.
2. **The HTTP layer is outermost.** A package outside ``gaworld/apps`` may not
   import ``gaworld/apps.*``.
3. **``gaworld/`` never imports the CLI.** ``generative_city_sim`` and
   ``environment`` are entry points; the library must not reach back up.
4. **``gaworld/sim/_*`` private modules stay inside ``gaworld/sim``.** Outside
   callers get a public API: the run calendar in :mod:`gaworld.core.sim_calendar`,
   time-of-day math in :mod:`gaworld.core.clock`, text shaping in
   :mod:`gaworld.core.text`, JSON repair in :mod:`gaworld.llm.parsing`, recall
   and the memory record write in :mod:`gaworld.memory`, workplace inference in
   :mod:`gaworld.world.location`.

Contracts 1–3 were always absolute. Contract 4 started as a baseline with 24
violations and reached zero, so its baseline section is gone and it is now a
gate like the others.

**The baseline may only shrink.** ``tests/architecture_baseline.json`` lists
today's known violations of the remaining two ratified-but-unfinished contracts.
A violation not in the baseline fails the run; an entry in the baseline that no
longer matches live code also fails, so cleanup cannot silently regress and the
file cannot rot into a permission slip. Same philosophy as
``tests/line_budget.json``.

When a contract fails, fix the direction of the dependency — move the shared
piece into a neutral module or publish a public API — rather than adding a
baseline entry. There is no legitimate reason to add one.
"""

from __future__ import annotations

import ast
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE_PATH = os.path.join(ROOT, "tests", "architecture_baseline.json")
PACKAGE = "gaworld"

#: Infrastructure the kernel may touch. Everything else under ``gaworld`` is
#: domain logic and must stay unreachable from the kernel.
KERNEL_ALLOWED_IMPORTS = frozenset({"gaworld.logging_setup"})

#: Root-level entry points. The library must never import these.
CLI_ENTRY_POINTS = frozenset({"generative_city_sim", "environment"})

_SCAN: dict[str, set[str]] | None = None


def _module_files():
    """(repo-relative path, absolute path) for every module in the package."""
    for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, PACKAGE)):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for name in sorted(filenames):
            if not name.endswith(".py"):
                continue
            absolute = os.path.join(dirpath, name)
            relative = os.path.relpath(absolute, ROOT).replace(os.sep, "/")
            yield relative, absolute


def _imported_modules(absolute_path):
    """Absolute module names imported by one file (relative imports skipped)."""
    with open(absolute_path, encoding="utf-8", errors="ignore") as handle:
        try:
            tree = ast.parse(handle.read())
        except SyntaxError:  # a broken file is another test's problem
            return set()
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                found.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
    return found


def _scan():
    """Import map for the whole package, computed once per session."""
    global _SCAN
    if _SCAN is None:
        _SCAN = {rel: _imported_modules(abs_) for rel, abs_ in _module_files()}
    return _SCAN


def _collect(importer_allowed, module_wanted):
    """``{file: [modules]}`` for imports that break a contract."""
    violations: dict[str, list[str]] = {}
    for relative, modules in _scan().items():
        if importer_allowed(relative):
            continue
        hits = sorted(m for m in modules if module_wanted(m))
        if hits:
            violations[relative] = hits
    return violations


def _kernel_violations():
    def is_domain(module):
        if not (module == PACKAGE or module.startswith(PACKAGE + ".")):
            return False
        return module not in KERNEL_ALLOWED_IMPORTS and not module.startswith("gaworld.kernel")

    return _collect(
        lambda rel: not rel.startswith("gaworld/kernel/"),
        is_domain,
    )


def _http_layer_violations():
    return _collect(
        lambda rel: rel.startswith("gaworld/apps/"),
        lambda module: module == "gaworld.apps" or module.startswith("gaworld.apps."),
    )


def _sim_private_violations():
    def is_private(module):
        # gaworld.sim._utils, gaworld.sim._fastforward, ... but not gaworld.sim
        return module.startswith("gaworld.sim._")

    return _collect(lambda rel: rel.startswith("gaworld/sim/"), is_private)


def _cli_violations():
    return _collect(lambda rel: False, lambda module: module in CLI_ENTRY_POINTS)


def _baseline(key):
    with open(BASELINE_PATH, encoding="utf-8") as handle:
        raw = json.load(handle)
    return {path: set(mods) for path, mods in raw.get(key, {}).items()}


def _describe_new(actual, baseline):
    """Violations that are live today but absent from the baseline."""
    return [
        f"{path} imports {module}"
        for path, modules in sorted(actual.items())
        for module in sorted(modules)
        if module not in baseline.get(path, set())
    ]


def _describe_stale(actual, baseline):
    """Baseline entries whose violation has already been fixed."""
    return [
        f"{path} no longer imports {module}"
        for path, modules in sorted(baseline.items())
        for module in sorted(modules)
        if module not in actual.get(path, set())
    ]


def _report(lines, contract, hint):
    header = f"{len(lines)} violation(s) of the '{contract}' contract.\n\n" + "\n".join(
        f"  - {line}" for line in lines
    )
    return f"{header}\n\n{hint}"


FIX_HINT = (
    "Fix the direction of the dependency: move the shared piece into a neutral "
    "module, or publish a public API. Do not add an entry to "
    "tests/architecture_baseline.json."
)


class KernelContractTest(unittest.TestCase):
    def test_kernel_imports_nothing_from_the_domain(self):
        """gaworld/kernel may import itself and logging_setup — nothing else."""
        violations = [
            f"{path} imports {module}"
            for path, modules in sorted(_kernel_violations().items())
            for module in modules
        ]
        self.assertEqual(
            violations,
            [],
            _report(
                violations,
                "the kernel knows no domain",
                "The kernel must stay reusable by anything. Allowed imports: "
                f"{sorted(KERNEL_ALLOWED_IMPORTS)} plus gaworld.kernel.*. " + FIX_HINT,
            ),
        )


class HttpLayerContractTest(unittest.TestCase):
    def test_domain_does_not_import_the_http_layer(self):
        """Nothing outside gaworld/apps may import gaworld.apps.*."""
        actual = _http_layer_violations()
        new = _describe_new(actual, _baseline("domain_importing_http_layer"))
        self.assertEqual(
            new,
            [],
            _report(new, "the HTTP layer is outermost", FIX_HINT),
        )

    def test_no_pardons_left_behind(self):
        """Baseline entries must still be real, so the list only shrinks."""
        stale = _describe_stale(_http_layer_violations(), _baseline("domain_importing_http_layer"))
        self.assertEqual(
            stale,
            [],
            _report(
                stale,
                "the HTTP layer is outermost (stale baseline)",
                "These imports are already gone — delete the entries from "
                "tests/architecture_baseline.json so the debt count stays honest.",
            ),
        )


class SimPrivateContractTest(unittest.TestCase):
    def test_sim_private_modules_stay_inside_sim(self):
        """gaworld.sim._* is internal: outside callers need a public API.

        No baseline any more. Each of the 24 original violations was fixed by
        publishing the shared piece where it belonged rather than by widening
        this list: the run calendar to ``core.sim_calendar``, time-of-day math
        to ``core.clock``, whitespace shaping to ``core.text``, JSON repair to
        ``llm.parsing``, recall and the memory-record write into ``memory``,
        workplace inference to ``world.location``, interest keywords to
        ``infosources.diet``.
        """
        violations = [
            f"{path} imports {module}"
            for path, modules in sorted(_sim_private_violations().items())
            for module in modules
        ]
        self.assertEqual(
            violations,
            [],
            _report(
                violations,
                "sim private modules stay inside sim",
                "Publish the shared piece instead: a public module in "
                "gaworld/core, gaworld/memory, gaworld/world or the owning "
                "package. " + FIX_HINT,
            ),
        )


class CliContractTest(unittest.TestCase):
    def test_library_does_not_import_the_cli(self):
        """generative_city_sim / environment are entry points, not libraries."""
        actual = _cli_violations()
        new = _describe_new(actual, _baseline("library_importing_cli"))
        self.assertEqual(
            new,
            [],
            _report(new, "gaworld never imports the CLI", FIX_HINT),
        )


class BaselineIntegrityTest(unittest.TestCase):
    def test_every_contract_in_the_baseline_is_known(self):
        """A typo in a contract name would silently disarm a check.

        Only contracts that still carry debt appear here. The sim-private
        contract reached zero and was removed outright, which is the point: a
        gate with no entries cannot be loosened by editing this file.
        """
        with open(BASELINE_PATH, encoding="utf-8") as handle:
            raw = json.load(handle)
        expected = {
            "domain_importing_http_layer",
            "library_importing_cli",
        }
        self.assertEqual({key for key in raw if not key.startswith("_")}, expected)

    def test_baseline_paths_exist(self):
        """Baseline rows pointing at deleted files are dead weight."""
        with open(BASELINE_PATH, encoding="utf-8") as handle:
            raw = json.load(handle)
        missing = [
            path
            for key, rows in raw.items()
            if not key.startswith("_")
            for path in rows
            if not os.path.exists(os.path.join(ROOT, path))
        ]
        self.assertEqual(
            missing,
            [],
            "These files are gone; drop their baseline entries:\n  " + "\n  ".join(sorted(missing)),
        )


if __name__ == "__main__":
    unittest.main()
