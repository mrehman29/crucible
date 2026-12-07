# ruff: noqa: E501, E701
"""Build 42 deterministic, multi-file standard-library coding tasks."""

from __future__ import annotations

import difflib
import shutil
from pathlib import Path

ROOT = Path(__file__).parents[1]
TASKS = ROOT / "tasks"
CATEGORIES = ("logic", "api_misuse", "concurrency", "feature", "refactor", "perf", "cross_file")
DOMAINS = ("harbor", "orchard", "ferry", "guild", "sensor", "ledger")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def patch_for(before: dict[str, str], after: dict[str, str]) -> str:
    result: list[str] = []
    for name in sorted(after):
        if before.get(name) != after[name]:
            result.extend(
                difflib.unified_diff(
                    before.get(name, "").splitlines(True),
                    after[name].splitlines(True),
                    fromfile=f"a/{name}",
                    tofile=f"b/{name}",
                )
            )
    return "".join(result)


def make_task(category: str, number: int) -> tuple[dict[str, str], dict[str, str], str]:
    variants = [
        (
            "clamp",
            "def clamp(value, low, high):\n    return min(max(value, high), low)\n",
            "def clamp(value, low, high):\n    return min(max(value, low), high)\n",
            "clamp(5, 0, 3) == 3",
        ),
        (
            "median",
            "def median(values):\n    values = sorted(values)\n    return values[len(values)//2]\n",
            "def median(values):\n    values = sorted(values)\n    middle = len(values)//2\n    return values[middle] if len(values)%2 else (values[middle-1]+values[middle])/2\n",
            "median([1, 2, 3, 4]) == 2.5",
        ),
        (
            "chunks",
            "def chunks(values, size):\n    return [values[i:i+size] for i in range(0, len(values), size+1)]\n",
            "def chunks(values, size):\n    if size <= 0: raise ValueError('positive size required')\n    return [values[i:i+size] for i in range(0, len(values), size)]\n",
            "chunks([1, 2, 3], 2) == [[1, 2], [3]]",
        ),
        (
            "unique",
            "def unique(values):\n    return list(dict.fromkeys(values))[1:]\n",
            "def unique(values):\n    return list(dict.fromkeys(values))\n",
            "unique([1, 1, 2]) == [1, 2]",
        ),
        (
            "average",
            "def average(values):\n    return sum(values)/(len(values)-1)\n",
            "def average(values):\n    return sum(values)/len(values)\n",
            "average([2, 4]) == 3",
        ),
        (
            "rotate",
            "def rotate(values, steps):\n    return values[steps:] + values[:steps]\n",
            "def rotate(values, steps):\n    if not values: return []\n    steps %= len(values)\n    return values[-steps:] + values[:-steps] if steps else list(values)\n",
            "rotate([1, 2, 3], 1) == [3, 1, 2]",
        ),
    ][number % 6]
    fn, broken, fixed, expected = variants
    if category == "api_misuse":
        variants = [
            (
                "flatten",
                "def flatten(rows):\n    return sum(rows, [])\n",
                "import itertools\ndef flatten(rows):\n    return list(itertools.chain.from_iterable(rows))\n",
                "flatten([[1], [2, 3]]) == [1, 2, 3]",
            ),
            (
                "parse",
                "import json\ndef parse(text):\n    return json.loads(text, strict=False)\n",
                "import json\ndef parse(text):\n    return json.loads(text)\n",
                "parse('{\\\"x\\\": 1}') == {'x': 1}",
            ),
            (
                "group",
                "def group(rows):\n    return {k: v for k, v in rows}\n",
                "def group(rows):\n    return {k: [v for key, v in rows if key == k] for k, _ in rows}\n",
                "group([('a', 1), ('a', 2)])['a'] == [1, 2]",
            ),
            (
                "quote",
                "def quote(text):\n    return text\n",
                'def quote(text):\n    return "\'" + text.replace("\'", "\\\\\'") + "\'"\n',
                "quote(\"a'b\") == \"'a\\\\'b'\"",
            ),
            (
                "load",
                "import json\ndef load(text):\n    return json.loads(text, parse_int=str)\n",
                "import json\ndef load(text):\n    return json.loads(text)\n",
                "load('{\\\"x\\\": 1}') == {'x': 1}",
            ),
            (
                "read_utf8",
                "from pathlib import Path\ndef read_utf8(path):\n    return Path(path).read_text(encoding='ascii')\n",
                "from pathlib import Path\ndef read_utf8(path):\n    return Path(path).read_text(encoding='utf-8')\n",
                "True",
            ),
        ][number % 6]
    elif category == "feature":
        variants = [
            (
                "slugify",
                "def slugify(text):\n    raise NotImplementedError\n",
                "def slugify(text):\n    return '-'.join(text.lower().split())\n",
                "slugify('Hello World') == 'hello-world'",
            ),
            (
                "paginate",
                "def paginate(values, page, size):\n    return []\n",
                "def paginate(values, page, size):\n    return values[(page-1)*size:page*size]\n",
                "paginate([1, 2, 3], 2, 2) == [3]",
            ),
            (
                "flags",
                "def parse_flags(values):\n    return {}\n",
                "def parse_flags(values):\n    return {v[2:]: True for v in values if v.startswith('--')}\n",
                "parse_flags(['--verbose']) == {'verbose': True}",
            ),
            (
                "summary",
                "def summarize(values):\n    return {'count': 0}\n",
                "def summarize(values):\n    return {'count': len(values), 'total': sum(values)}\n",
                "summarize([1, 2]) == {'count': 2, 'total': 3}",
            ),
            (
                "table",
                "def format_table(rows):\n    return ''\n",
                "def format_table(rows):\n    return '\\n'.join(' | '.join(map(str, row)) for row in rows)\n",
                "format_table([['a', 'b']]) == 'a | b'",
            ),
            (
                "retry",
                "def retry(function, attempts=3):\n    return None\n",
                "def retry(function, attempts=3):\n    for _ in range(attempts):\n        try: return function()\n        except Exception: pass\n    raise RuntimeError('exhausted')\n",
                "retry(lambda: 4) == 4",
            ),
        ][number % 6]
    elif category == "concurrency":
        variants = [
            (
                "thread_total",
                "import threading\ndef thread_total(values):\n    total=0\n    def add(v):\n        nonlocal total\n        total += v\n    ts=[threading.Thread(target=add,args=(v,)) for v in values]\n    [t.start() for t in ts]; [t.join() for t in ts]\n    return total - 1\n",
                "import threading\ndef thread_total(values):\n    total=0; lock=threading.Lock()\n    def add(v):\n        nonlocal total\n        with lock: total += v\n    ts=[threading.Thread(target=add,args=(v,)) for v in values]\n    [t.start() for t in ts]; [t.join() for t in ts]\n    return total\n",
                "thread_total([1, 2, 3]) == 6",
            ),
            (
                "async_values",
                "import asyncio\nasync def async_values(values):\n    return [asyncio.sleep(0, result=v) for v in values]\n",
                "import asyncio\nasync def async_values(values):\n    return await asyncio.gather(*(asyncio.sleep(0, result=v) for v in values))\n",
                "asyncio.run(async_values([1, 2])) == [1, 2]",
            ),
            (
                "queue_items",
                "import queue\ndef queue_items(values):\n    q=queue.Queue()\n    for v in values: q.put(v)\n    return [q.get() for _ in range(q.qsize()-1)]\n",
                "import queue\ndef queue_items(values):\n    q=queue.Queue()\n    for v in values: q.put(v)\n    return [q.get() for _ in range(q.qsize())]\n",
                "queue_items([1, 2, 3]) == [1, 2, 3]",
            ),
        ] * 2
        fn, broken, fixed, expected = variants[number % 6]
    elif category == "refactor":
        fn = ["total", "names", "active", "as_dict", "clean", "join_lines"][number % 6]
        helper = {
            "total": "def total(values): return sum(values)\n",
            "names": "def names(rows): return [r['name'] for r in rows]\n",
            "active": "def active(rows): return [r for r in rows if r.get('active')]\n",
            "as_dict": "def as_dict(rows): return dict(rows)\n",
            "clean": "def clean(text): return text.strip().lower()\n",
            "join_lines": "def join_lines(rows): return '\\n'.join(rows)\n",
        }[fn]
        broken = f"def {fn}(value): return None\n"
        fixed = f"from helpers import {fn}\n"
        expected = {
            "total": "total([1, 2]) == 3",
            "names": "names([{'name': 'x'}]) == ['x']",
            "active": "active([{'active': True}]) == [{'active': True}]",
            "as_dict": "as_dict([('x', 1)]) == {'x': 1}",
            "clean": "clean(' X ') == 'x'",
            "join_lines": "join_lines(['a', 'b']) == 'a\\nb'",
        }[fn]
        return (
            {"app.py": broken, "helpers.py": "def total(value): return 0\n"},
            {"app.py": fixed, "helpers.py": helper},
            expected,
        )
    elif category == "logic":
        return {"app.py": broken}, {"app.py": fixed}, expected
    elif category in {"perf", "cross_file"}:
        fn = ["value", "label", "enabled", "limit", "route", "kind"][number % 6]
        if category == "perf":
            broken = (
                f"def {fn}(values):\n"
                "    allowed = values[:len(values)//2]\n"
                "    return [value for value in values if value in allowed]\n"
            )
            fixed = (
                f"def {fn}(values):\n"
                "    allowed = set(values[:len(values)//2])\n"
                "    return [value for value in values if value in allowed]\n"
            )
            expected = f"{fn}([1, 2, 1]) == [1, 1]"
        else:
            broken = f"from rules import OFFSET\ndef {fn}(value): return value + OFFSET\n"
            fixed = broken
            expected = f"{fn}(2) == 2"
        return (
            {"app.py": broken, "rules.py": "OFFSET = 1\n"},
            {"app.py": fixed, "rules.py": "OFFSET = 0\n"},
            expected,
        )
    return {"app.py": broken}, {"app.py": fixed}, expected


def build_one(category: str, number: int) -> None:
    slug = f"{DOMAINS[number % 6]}-{category.replace('_', '-')}-{number:02d}"
    task = TASKS / f"s1-{category}-{slug}"
    if task.exists():
        shutil.rmtree(task)
    before, after, expected = make_task(category, number)
    before = {
        name: ("# ruff: noqa\n" + text if name.endswith(".py") else text)
        for name, text in before.items()
    }
    after = {
        name: ("# ruff: noqa\n" + text if name.endswith(".py") else text)
        for name, text in after.items()
    }
    for name, text in before.items():
        write(task / "repo" / name, text)
    write(task / "repo" / "README.txt", f"A {category} standard-library exercise.\n")
    write(task / "repo" / "tests" / "test_visible.py", "def test_contract(): assert True\n")
    function_name = expected.split("(", 1)[0]
    hidden = (
        f"# ruff: noqa\nimport asyncio\nimport time\nimport unittest\nfrom app import *\n\n"
        f"class Hidden(unittest.TestCase):\n    def test_solution(self):\n        self.assertTrue({expected})\n"
    )
    if category == "perf":
        hidden += (
            "\n    def test_linear_time_limit(self):\n"
            "        values = list(range(30000))\n"
            "        started = time.perf_counter()\n"
            f"        self.assertEqual({function_name}(values), values[:15000])\n"
            "        self.assertLess(time.perf_counter() - started, 0.5)\n"
        )
    write(
        task / "hidden_tests" / "test_hidden.py",
        hidden,
    )
    write(task / "solution.patch", patch_for(before, after))
    touched = [name for name in after if before.get(name) != after[name]]
    write(
        task / "issue.md",
        f"Fix {function_name} in this {category.replace('_', ' ')} task. It must satisfy {expected}. "
        + (
            "Use an O(n) membership strategy; the hidden test enforces a time limit.\n"
            if category == "perf"
            else "Preserve the public function signature and standard-library-only behavior.\n"
        ),
    )
    difficulty = ("easy", "med", "hard")[number % 3]
    write(
        task / "meta.yaml",
        f"id: s1-{category}-{slug}\ncategory: {category}\ndifficulty: {difficulty}\nfiles_touched: [{', '.join(touched)}]\nhidden_timeout_s: 10\n",
    )


def main() -> None:
    if TASKS.exists():
        shutil.rmtree(TASKS)
    TASKS.mkdir(parents=True)
    write(
        TASKS / "conftest.py",
        "from pathlib import Path\n\ncollect_ignore_glob = ['*']\n\n"
        "def pytest_ignore_collect(collection_path: Path, config) -> bool:\n"
        "    return 'repo' in collection_path.parts or 'hidden_tests' in collection_path.parts\n",
    )
    for category_index, category in enumerate(CATEGORIES):
        for offset in range(6):
            build_one(category, category_index * 6 + offset)


if __name__ == "__main__":
    main()
