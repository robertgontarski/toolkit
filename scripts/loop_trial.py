#!/usr/bin/env python3
"""Measure by how much the conversation grows while the loop of toolkit:develop works through a plan.

    loop_trial.py new <directory>                   write the trial project into an empty directory
    loop_trial.py measure <transcript> --steps <n>  read the session in which the loop finished step n

`new` writes a small Python project with a plan of six steps, the same every time, so that two versions of the plugin
can be compared. `measure` counts from the start of the loop to the tick of step n, and on its own what came after that
tick: there the final checks and the review read the whole change. It also lists the calls that show a diff or run the
tests, and the largest results, with their characters. It changes nothing.

Needs Python 3.9 and only the standard library.
"""

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from run_tests import at_least_one

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts"))
import loop  # noqa: E402
from context_watch import size_in  # noqa: E402

PLAN = "docs/plans/trial.md"
SHOWN = 100  # characters of a call in the list of the largest results

PLAN_TEXT = """\
# Plan: Price an order
Branch: feature/trial

## Goal
The shop can price an order, with VAT, a discount and shipping, look after its stock and number its invoices.

## Acceptance criteria
- A1: VAT is added to a net price by its category, rounded half up to a whole cent.
- A2: A discount code lowers a total, and an unknown code or a too small order is refused.
- A3: The shipping cost follows the zone and the weight.
- A4: Stock is reserved and released, never beyond what is there.
- A5: Invoice numbers count up within a month and start again in a later one.
- A6: The summary of an order adds up goods, discount and shipping.

## Out of scope
- Storing anything, a command line, a server
- Converting between currencies

## Assumptions
- All amounts are whole cents and all weights whole grams.
- Only the standard library is used.

## Decisions
- A value of the wrong type raises `TypeError`, and a `bool` is never a number. A value of the right type that is out of
  range, misspelt or unknown raises `ValueError`. This holds for every function of every step.
- A step uses the checks of `shop/common.py` and repeats none of them.

## Steps
- [ ] 1. Add VAT
  - files: `shop/vat.py` (new), `tests/test_vat.py` (new), `shop/common.py`, `tests/test_common.py`
  - check: `python3 -m unittest -v`
  - covers: A1
  - `shop/common.py` gets `half_up(numerator, denominator)`: the quotient of two whole numbers rounded half up, with
    `numerator` at least 0 and `denominator` at least 1.
  - `shop/vat.py` has `RATES`, percent by category: `standard` 23, `reduced` 8, `books` 5, `none` 0.
  - `vat_of(net_cents, category)` returns the VAT in cents and `gross(net_cents, category)` the net price plus the VAT.
    `net_cents` is at least 0.
  - tests: at least 15 test cases in `tests/test_vat.py`: every category, rounding below, at and above a half, zero and
    every refusal. `half_up` gets cases of its own in `tests/test_common.py`.
- [ ] 2. Add discount codes
  - files: `shop/discounts.py` (new), `tests/test_discounts.py` (new), `shop/common.py`, `tests/test_common.py`
  - check: `python3 -m unittest -v`
  - covers: A2
  - `shop/common.py` gets `normalize_code(text)`: without surrounding whitespace and in upper case. What is not a `str`
    raises `TypeError`, and `ValueError` when nothing is left.
  - `shop/discounts.py` has the codes `WELCOME10`, 10 percent from 0 cents, `BIG20`, 20 percent from 10000 cents, and
    `MINUS500`, 500 cents off from 2000 cents.
  - `apply(total_cents, code)` returns the total after the discount. The code goes through `normalize_code`. A total
    below the minimum of its code raises `ValueError`, the minimum itself is enough. A percent discount is
    `half_up(total_cents * percent, 100)` cents.
  - tests: at least 15 test cases in `tests/test_discounts.py`: every code, the minimum and one cent below it, rounding,
    spelling and every refusal. `normalize_code` gets cases of its own in `tests/test_common.py`.
- [ ] 3. Add the shipping cost
  - files: `shop/shipping.py` (new), `tests/test_shipping.py` (new), `shop/common.py`, `tests/test_common.py`
  - check: `python3 -m unittest -v`
  - covers: A3
  - `shop/common.py` gets `require_choice(value, name, choices)`: returns the value when it is one of the choices,
    otherwise raises `ValueError` that names `name`.
  - `shop/shipping.py` has `cost(weight_grams, zone, total_cents)`. Up to 1000 g the zone `local` costs 900, `eu` 2500
    and `world` 6000 cents. Every started further 1000 g adds 200, 700 and 1800 cents.
  - `weight_grams` is at least 1 and at most 30000. `total_cents` is at least 0. In the zone `local` a total of 20000
    cents or more ships for 0, and the limit of the weight still holds.
  - tests: at least 15 test cases in `tests/test_shipping.py`: every zone, 1000 and 1001 g, 30000 and 30001 g, a total
    of 19999 and 20000 cents and every refusal. `require_choice` gets cases of its own in `tests/test_common.py`.
- [ ] 4. Add the stock
  - files: `shop/stock.py` (new), `tests/test_stock.py` (new), `shop/common.py`, `tests/test_common.py`
  - check: `python3 -m unittest -v`
  - covers: A4
  - `shop/common.py` gets `require_sku(text)`: the text after `normalize_code`, which has to be three letters from A to
    Z, a dash and four digits, such as `ABC-0001`.
  - `shop/stock.py` has the class `Stock` with `add(sku, quantity)`, `reserve(sku, quantity)`,
    `release(sku, quantity)`, `reserved(sku)` and `available(sku)`, which is what was added minus what is reserved.
  - `quantity` is at least 1. To reserve more than is available, or to release more than is reserved, raises
    `ValueError` and changes nothing. An article that was never added has 0.
  - tests: at least 15 test cases in `tests/test_stock.py`: every method, exactly what is there and one more, two
    articles side by side and every refusal. `require_sku` gets cases of its own in `tests/test_common.py`.
- [ ] 5. Add invoice numbers
  - files: `shop/invoices.py` (new), `tests/test_invoices.py` (new), `shop/common.py`, `tests/test_common.py`
  - check: `python3 -m unittest -v`
  - covers: A5
  - `shop/common.py` gets `require_date(value, name)`: returns a `datetime.date`. A `datetime.datetime` and everything
    else raise `TypeError`.
  - `shop/invoices.py` has `next_number(previous, day)`. A number looks like `FV/2026/03/0007`: the year and month of
    `day`, then a count with four digits.
  - The count is 1 when `previous` is `None` or of an earlier month, and one more than that of `previous` in the same
    month. A `previous` of a later month, of another form, with a month outside 01 to 12 or with the count 0000 raises
    `ValueError`, and so does a count above 9999.
  - tests: at least 15 test cases in `tests/test_invoices.py`: the first number, the next one, a new month, a new year,
    9998 and 9999 as `previous` and every refusal. `require_date` gets cases of its own in `tests/test_common.py`.
- [ ] 6. Add the summary of an order
  - files: `shop/summary.py` (new), `tests/test_summary.py` (new), `shop/common.py`, `tests/test_common.py`
  - check: `python3 -m unittest -v`
  - covers: A6
  - `format_cents` in `shop/common.py` gets `currency=None`. Without it the text stays as today, `12.34`. With it the
    text is `12.34 PLN`: the currency goes through `normalize_code` and has to be three letters from A to Z.
  - `shop/summary.py` has `summarize(lines, zone, weight_grams, code=None)`, where `lines` is a list of
    `(price_cents, quantity, category)`. An empty list raises `ValueError`.
  - `goods` is the sum of `gross(line_total(price_cents, quantity), category)`, with `line_total` from `shop/cart.py`.
    With a code the discounted total is `apply(goods, code)`, without one it is `goods`. The shipping is
    `cost(weight_grams, zone, discounted)`.
  - It returns a dict with `goods`, `discount` (`goods` minus the discounted total), `shipping`, `total` (the discounted
    total plus the shipping) and `text`, which is `format_cents(total, "PLN")`.
  - tests: at least 15 test cases in `tests/test_summary.py`: one line and several, with and without a code, free and
    paid shipping and every refusal. The currency gets cases of its own in `tests/test_common.py`.

## Checks
- `python3 -m unittest -v`

## Notes
"""

COMMON = '''\
"""What more than one module of the shop needs. Amounts are whole cents."""


def require_int(value, name, minimum=0):
    """Return the value, or raise TypeError or ValueError. A bool is not a number here."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} has to be a whole number")
    if value < minimum:
        raise ValueError(f"{name} has to be at least {minimum}")
    return value


def format_cents(cents):
    """1234 gives "12.34"."""
    require_int(cents, "cents")
    return f"{cents // 100}.{cents % 100:02d}"
'''

CART = '''\
"""What an order costs before tax."""

from shop.common import require_int


def line_total(price_cents, quantity):
    require_int(price_cents, "price_cents")
    require_int(quantity, "quantity", minimum=1)
    return price_cents * quantity
'''

TEST_COMMON = """\
import unittest

from shop.common import format_cents, require_int


class RequireIntTest(unittest.TestCase):
    def test_the_minimum_is_enough(self):
        self.assertEqual(require_int(1, "quantity", minimum=1), 1)

    def test_below_the_minimum(self):
        with self.assertRaises(ValueError):
            require_int(0, "quantity", minimum=1)

    def test_a_bool_is_no_number(self):
        with self.assertRaises(TypeError):
            require_int(True, "quantity")


class FormatCentsTest(unittest.TestCase):
    def test_two_places(self):
        self.assertEqual(format_cents(1205), "12.05")
"""

TEST_CART = """\
import unittest

from shop.cart import line_total


class LineTotalTest(unittest.TestCase):
    def test_price_times_quantity(self):
        self.assertEqual(line_total(250, 3), 750)

    def test_no_article(self):
        with self.assertRaises(ValueError):
            line_total(250, 0)
"""

FILES = {
    ".gitignore": "__pycache__/\n",  # or every run of the tests would look like a change outside of the step
    "shop/__init__.py": "",
    "shop/common.py": COMMON,
    "shop/cart.py": CART,
    "tests/__init__.py": "",
    "tests/test_common.py": TEST_COMMON,
    "tests/test_cart.py": TEST_CART,
    PLAN: PLAN_TEXT,
}


class Refused(Exception):
    """A problem to report without a traceback."""


@dataclass
class Call:
    name: str
    given: dict
    grown: int  # tokens by which the conversation had grown when Claude made this call
    compactions: int  # before this call
    result: int = 0  # characters
    failed: bool = False

    @property
    def command(self):
        return str(self.given.get("command") or "")


def git(folder, *args):
    # GIT_DIR and its like would point git at another repository
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    done = subprocess.run(
        ["git", *args], cwd=folder, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=60
    )
    if done.returncode:
        raise Refused(f"git failed: {done.stderr.strip()}")


def new(folder):
    if folder.exists():
        if not folder.is_dir():
            raise Refused(f"{folder} is not a directory")
        if any(folder.iterdir()):
            raise Refused(f"{folder} is not empty")
    for name, text in FILES.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(folder, "init", "--quiet", "--initial-branch=main")
    git(folder, "add", ".")
    author = ("-c", "user.name=Trial", "-c", "user.email=trial@example.invalid", "-c", "commit.gpgsign=false")
    git(folder, *author, "commit", "--quiet", "-m", "chore: start the trial")
    git(folder, "switch", "--quiet", "-c", "feature/trial")
    return f"The trial project is in {folder}. Start Claude Code there and give it:\n/toolkit:develop {PLAN} --loop"


def read(transcript):
    """Return the calls of the main conversation, and by how many tokens it had grown at its end."""
    calls, waiting = [], {}
    size, grown, compactions = None, 0, 0
    with open(transcript, "rb") as file:
        for line in file:
            try:
                row = json.loads(line)
            except ValueError:  # the last line can be half written
                continue
            if not isinstance(row, dict) or row.get("isSidechain"):
                continue
            if row.get("type") == "system" and row.get("subtype") == "compact_boundary":
                # The size that Claude Code names here leaves out the system prompt and the tools, so counting goes on
                # from the next request
                size, compactions = None, compactions + 1
                continue
            now = size_in(line)
            if now is not None:
                grown += now - size if size is not None else 0
                size = now
            content = (row.get("message") or {}).get("content")
            for part in content if isinstance(content, list) else ():
                if part.get("type") == "tool_use" and row.get("type") == "assistant":
                    given = part.get("input") if isinstance(part.get("input"), dict) else {}
                    calls.append(Call(str(part.get("name")), given, grown, compactions))
                    waiting[part.get("id")] = calls[-1]
                elif part.get("type") == "tool_result" and part.get("tool_use_id") in waiting:
                    call = waiting.pop(part["tool_use_id"])
                    call.result, call.failed = length(part.get("content")), bool(part.get("is_error"))
    return calls, grown


def length(content):
    """Return the characters of the text in a result."""
    if isinstance(content, str):
        return len(content)
    return sum(len(str(block.get("text") or "")) for block in content or () if isinstance(block, dict))


def starts_loop(call):
    return not call.failed and "loop.py" in call.command and "start" in loop.verbs_in(call.command)


def ticks(call, step):
    return not call.failed and f"[x] {step}." in json.dumps(call.given, ensure_ascii=False)


def measure(transcript, steps):
    try:
        calls, grown = read(transcript)
    except OSError as error:
        raise Refused(f"cannot read the transcript: {error}")
    begin = next((at for at, call in enumerate(calls) if starts_loop(call)), None)
    if begin is None:
        raise Refused("no loop was started in this transcript")
    end = next((at for at in range(begin + 1, len(calls)) if ticks(calls[at], steps)), None)
    if end is None:
        raise Refused(f"no tick of step {steps} after the loop started")

    first, last, between = calls[begin], calls[end], calls[begin : end + 1]
    total = last.grown - first.grown
    checked = [call for call in between if "diff" in call.command or "unittest" in call.command]
    largest = sorted(between, key=lambda call: -call.result)[:5]
    return "\n".join(
        [
            f"From the start of the loop to the tick of step {steps}",
            f"  growth: {total:,} tokens, {round(total / steps):,} per step",
            f"  compactions: {last.compactions - first.compactions}",
            f"Growth after that tick: {grown - last.grown:,} tokens",
            "",
            "Calls with diff or unittest, with the characters of their result",
            *([f"  {call.result:,}  {call.name}  {one_line(call.command)}" for call in checked] or ["  none"]),
            "",
            "The five largest results, in characters",
            *(f"  {call.result:,}  {call.name}  {subject(call)}" for call in largest),
        ]
    )


def one_line(text):
    return " ".join(text.split())


def subject(call):
    """Return what tells this call from the others of its tool."""
    given = next((call.given[key] for key in ("command", "file_path", "description") if call.given.get(key)), "")
    text = one_line(str(given))
    return text if len(text) <= SHOWN else text[:SHOWN] + "..."


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new", help="write the trial project").add_argument("directory", type=Path)
    measuring = commands.add_parser("measure", help="read the transcript of a trial")
    measuring.add_argument("transcript", type=Path)
    measuring.add_argument("--steps", type=at_least_one, required=True, help="the number of the last step")
    options = parser.parse_args()
    try:
        if options.command == "new":
            print(new(options.directory.resolve()))
        else:
            print(measure(options.transcript, options.steps))
    except Refused as problem:
        print(problem, file=sys.stderr)
        return 1
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"the project could not be written: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
