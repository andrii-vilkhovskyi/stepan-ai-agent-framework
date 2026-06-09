"""Tests for the review-rule seeder dedupe/merge/compact logic."""

from pathlib import Path

from autopilot.review.corpus import Rule, RuleFile
from autopilot.review.seeder import (
    RawFinding,
    compact,
    compact_corpus,
    enrich_corpus,
    merge_findings,
    mine_operator_mrs,
    mine_vault_style,
    seed_corpus,
    to_rules,
)


def _mrs(*iids: int) -> list[dict]:
    return [{"iid": i} for i in iids]


def test_mine_operator_mrs_keeps_only_operator_review_notes() -> None:
    notes = {
        7: [
            {
                "body": "Use named arguments here.",
                "system": False,
                "author": {"username": "alice"},
            },
            {"body": "merged", "system": True, "author": {"username": "gitlab-bot"}},
            {"body": "fixed in abc123", "system": False, "author": {"username": "autopilot-bot"}},
        ],
        8: [
            {
                "body": "No raw hex; map to tokens.",
                "system": False,
                "author": {"username": "alice"},
            }
        ],
    }
    findings = mine_operator_mrs(
        project="acme/myapp-v2",
        count=2,
        operator="alice",
        list_mrs_fn=lambda project, n: _mrs(7, 8)[:n],
        mr_notes_fn=lambda project, iid: notes[iid],
    )
    assert [(f.summary, f.source) for f in findings] == [
        ("Use named arguments here.", "mr:!7"),
        ("No raw hex; map to tokens.", "mr:!8"),
    ]


def test_mine_operator_mrs_tolerates_empty_and_malformed_notes() -> None:
    findings = mine_operator_mrs(
        project="p",
        count=1,
        operator="alice",
        list_mrs_fn=lambda project, n: [{"iid": 1}],
        mr_notes_fn=lambda project, iid: [
            {"body": "   "},
            {"no_body": 1},
            {"body": "Real.", "author": {"username": "alice"}},
        ],
    )
    assert [f.summary for f in findings] == ["Real."]


def test_mine_vault_style_splits_bullets() -> None:
    text = "- Use named arguments.\n- Prefer nullsafe.\n\n  not a bullet line\n* Money via MoneyFormatter."
    out = mine_vault_style(text)
    assert [f.summary for f in out] == [
        "Use named arguments.",
        "Prefer nullsafe.",
        "Money via MoneyFormatter.",
    ]
    assert all(f.source == "vault:style-guide" for f in out)


def test_to_rules_dedupes_by_slug_keeping_first_source() -> None:
    raw = [
        RawFinding(summary="Use named arguments.", source="vault:style"),
        RawFinding(summary="use NAMED arguments", source="mr:!1"),
        RawFinding(summary="Prefer nullsafe operator.", source="mr:!2"),
    ]
    rules = to_rules(raw)
    assert [r.slug for r in rules] == ["use-named-arguments", "prefer-nullsafe-operator"]
    assert rules[0].source == "vault:style"


def test_merge_findings_appends_only_new_slugs() -> None:
    existing = RuleFile(
        category="style", rules=[Rule("use-named-arguments", "Use named args.", "", "vault:style")]
    )
    merged = merge_findings(
        existing, [RawFinding("Use named arguments!", "mr:!9"), RawFinding("No raw hex.", "mr:!9")]
    )
    assert [r.slug for r in merged.rules] == ["use-named-arguments", "no-raw-hex"]
    assert merged.rules[0].source == "vault:style"


def test_to_rules_skips_blank_summaries() -> None:
    assert to_rules([RawFinding("   ", "mr:!1"), RawFinding("Real rule.", "mr:!1")]) == [
        Rule("real-rule", "Real rule.", "", "mr:!1")
    ]


def test_compact_drops_duplicate_slugs_and_sorts_by_source_priority() -> None:
    rf = RuleFile(
        category="style",
        rules=[
            Rule("a", "A", "", "run:2026-06-01"),
            Rule("a", "A", "", "vault:style"),
            Rule("b", "B", "", "mr:!4"),
        ],
    )
    out = compact(rf)
    assert [r.slug for r in out.rules] == ["a", "b"]
    assert out.rules[0].source == "vault:style"
    assert out.category == "style"


def test_seed_then_enrich_then_compact_round_trips_on_disk(tmp_path: Path) -> None:
    seed_corpus(
        rules_dir=tmp_path,
        style_findings=[RawFinding("Use named arguments.", "vault:style-guide")],
        logic_findings=[RawFinding("Service wraps repo.", "vault:style-guide")],
    )
    assert [r.slug for r in RuleFile.load(tmp_path / "style.md").rules] == ["use-named-arguments"]
    assert [r.slug for r in RuleFile.load(tmp_path / "logic.md").rules] == ["service-wraps-repo"]

    enrich_corpus(
        tmp_path,
        "style",
        [RawFinding("Use named arguments!", "run:x"), RawFinding("No raw hex.", "run:x")],
    )
    assert [r.slug for r in RuleFile.load(tmp_path / "style.md").rules] == [
        "use-named-arguments",
        "no-raw-hex",
    ]

    # a manual duplicate slug from a higher-priority source survives compaction
    style_now = RuleFile.load(tmp_path / "style.md")
    RuleFile(
        category="style",
        rules=[
            *style_now.rules,
            Rule("use-named-arguments", "Use named arguments.", "", "vault:style-guide"),
        ],
    ).write(tmp_path / "style.md")
    compact_corpus(tmp_path, "style")
    loaded = RuleFile.load(tmp_path / "style.md")
    assert [r.slug for r in loaded.rules] == ["use-named-arguments", "no-raw-hex"]
    assert loaded.rules[0].source == "vault:style-guide"
