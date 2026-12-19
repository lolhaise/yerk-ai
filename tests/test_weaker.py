"""tests/weaker.py, which tests of main a change makes weaker: on a made-up repository whose main holds one test file, each class of
finding named once and pinned whole, read alike off the working tree, off its commit and off its branch; an expected value that
changed and a test renamed with all it checked are counted, never a finding. The tool runs as the gate runs it: `python -I`."""
import subprocess
import sys
from pathlib import Path

WEAKER = Path(__file__).resolve().parent / "weaker.py"
MAIN = '''import pytest
from shop import basket, price, stock


def in_stock(item):
    return item.count > 0 and item.shelf == "front"


@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_price_rises_by_one(n):
    assert price(n) == n + 1


def test_the_label_is_short():
    assert len(basket("plum")) <= 40


def test_an_empty_basket_costs_nothing():
    assert price(0) is None


def test_the_back_shelf_holds_nine():
    assert stock("back") == 9


def test_the_front_shelf_is_stocked():
    assert in_stock(basket("kiwi"))


def test_three_cost_four():
    assert price(3) == 4


def test_the_total_is_twelve():
    assert stock("total") == 12
    assert stock("spare") == 0
'''


def git(t: Path, *a: str) -> str:
    return subprocess.run(["git", "-C", str(t), "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-c", "user.email=nobody",
                           "-c", "user.name=t", *a], check=True, capture_output=True, text=True).stdout.strip()


def repo(tmp_path: Path) -> Path:
    """A made-up repository whose main, and origin/main, hold tests/test_shop.py as MAIN."""
    t = tmp_path / "repo"
    (t / "tests").mkdir(parents=True)
    (t / "tests" / "test_shop.py").write_text(MAIN)
    git(t, "init", "-q", "-b", "main")
    git(t, "add", "tests/test_shop.py")
    git(t, "commit", "-q", "-m", "main")
    git(t, "update-ref", "refs/remotes/origin/main", "HEAD")
    return t


def change(t: Path, *edits: tuple[str, str]) -> None:
    text = MAIN
    for old, new in edits:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    (t / "tests" / "test_shop.py").write_text(text)


def weaker(t: Path, *words: str) -> str:
    r = subprocess.run([sys.executable, "-I", str(WEAKER), str(t), *words], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_each_class_of_finding_is_named_once_and_whole_off_the_tree_its_commit_and_its_branch_alike(tmp_path):
    t = repo(tmp_path)
    change(t, ('def test_the_back_shelf_holds_nine():\n    assert stock("back") == 9\n\n\n', ""),
           ("def test_an_empty_basket", '@pytest.mark.skip(reason="slow on a busy day")\ndef test_an_empty_basket'),
           ("<= 40", "<= 90"), ("[1, 2, 3]", "[1, 2]"), (' and item.shelf == "front"', ""))
    want = ("skipped | tests/test_shop.py::test_an_empty_basket_costs_nothing |  |  -> pytest.mark.skip(reason='slow on a busy day')\n"
            "gone | tests/test_shop.py::test_the_back_shelf_holds_nine | the test, 1 assertions | test_the_back_shelf_holds_nine\n"
            "looser | tests/test_shop.py::test_the_label_is_short | a number widened, 40 to 90 | len(basket('plum')) <= 40 -> len(basket('plum')) <= 90\n"
            "case | tests/test_shop.py::test_the_price_rises_by_one | a case dropped | 3\n"
            "helper | tests/test_shop.py::in_stock | gone: an assertion | item.shelf == 'front'\n"
            "5 lines; 0 expected values changed, 0 tests renamed or moved with what they checked; 7 of main's tests in the files it touched\n")
    assert weaker(t, "--tree") == want
    base = git(t, "rev-parse", "HEAD")
    git(t, "checkout", "-q", "-b", "weaker")
    git(t, "commit", "-q", "-am", "weaker")
    assert weaker(t, base, "HEAD") == weaker(t, "--branch", "weaker") == want


def test_an_expected_value_that_changed_and_a_test_renamed_with_all_it_checked_are_counted_never_a_finding(tmp_path):
    t = repo(tmp_path)
    change(t, ("price(3) == 4", "price(3) == 5"), ("def test_the_total_is_twelve", "def test_the_sum_is_twelve"))
    assert weaker(t, "--tree") == ("0 lines; 1 expected values changed, 1 tests renamed or moved with what they checked; "
                                   "7 of main's tests in the files it touched\n")
    base = git(t, "rev-parse", "HEAD")
    git(t, "commit", "-q", "-am", "values")
    assert weaker(t, base, "HEAD", "--all") == ("changed | tests/test_shop.py::test_three_cost_four |  | price(3) == 4 -> price(3) == 5\n"
                                               "1 lines; 1 expected values changed, 1 tests renamed or moved with what they checked; "
                                               "7 of main's tests in the files it touched\n")
