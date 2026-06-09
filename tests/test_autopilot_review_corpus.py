"""Tests for the review rule corpus model and file IO."""

from pathlib import Path

from autopilot.review.corpus import Rule, RuleFile, slugify


def test_slugify_is_stable_and_lowercased() -> None:
    assert (
        slugify("Use named arguments in multiline calls!")
        == "use-named-arguments-in-multiline-calls"
    )
    assert slugify("  Money  via  MoneyFormatter  ") == "money-via-moneyformatter"
    assert slugify("X" * 100).count("-") == 0
    assert len(slugify("a " * 60)) <= 80


def test_rule_round_trips_through_markdown(tmp_path: Path) -> None:
    rules = [
        Rule(
            slug="named-args",
            summary="Multiline calls MUST use named arguments.",
            body="Never positional in a multiline method/constructor call.",
            source="vault:style-guide",
        ),
        Rule(
            slug="money-cents",
            summary="Use MoneyFormatter::formatCents().",
            body="",
            source="mr:!3201",
        ),
    ]
    path = tmp_path / "style.md"
    RuleFile(category="style", rules=rules).write(path)
    loaded = RuleFile.load(path)
    assert loaded.category == "style"
    assert [r.slug for r in loaded.rules] == ["named-args", "money-cents"]
    assert loaded.rules[0].body == "Never positional in a multiline method/constructor call."
    assert loaded.rules[1].source == "mr:!3201"


def test_load_missing_file_is_empty(tmp_path: Path) -> None:
    rf = RuleFile.load(tmp_path / "logic.md")
    assert rf.rules == []
    assert rf.category == "logic"


def test_slugs_returns_set_for_dedupe() -> None:
    rf = RuleFile(category="style", rules=[Rule("a", "A", "", "x"), Rule("b", "B", "", "y")])
    assert rf.slugs() == {"a", "b"}
