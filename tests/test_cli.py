from __future__ import annotations

import json
import shutil
from pathlib import Path

import yaml

from hocrgen.config.loader import default_config_root
from hocrgen.core.errors import ConfigValidationError, StageExecutionError
from hocrgen.cli import main


def test_config_validate_command_succeeds(capsys) -> None:
    exit_code = main(["config", "validate"])
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["status"] == "ok"
    assert payload["profile_count"] == 2
    assert payload["benchmark"] == {"approved_item_count": 3, "benchmark_id": "benchmark_v1", "version": 1}
    assert payload["benchmark_references"]["item_count"] == 3
    assert payload["benchmark_references"]["transcription_reference_count"] == 2
    assert payload["benchmark_references"]["layout_reference_count"] == 1
    assert payload["annotation_pilot"] == {
        "approved_item_count": 2,
        "pilot_id": "e3a_annotation_pilot",
        "version": 1,
    }
    assert payload["privacy_rules_version"] == 1
    assert payload["quality_thresholds_version"] == 1
    assert payload["review_data_counts"] == {"allowlist": 0, "blocklist": 0, "manual_decisions": 0}
    assert payload["source_count"] == 15  # 11 + the four 2026-12-16 training-only sources


def test_config_validate_command_rejects_missing_hocrsyngen_batch_path(tmp_path: Path, capsys) -> None:
    config_root = tmp_path / "config"
    shutil.copytree(default_config_root(), config_root)
    sources_path = config_root / "sources.yaml"
    payload = yaml.safe_load(sources_path.read_text(encoding="utf-8"))
    for source in payload["sources"]:
        if source["id"] == "project_synthetic":
            source["settings"].pop("hocrsyngen_batch_path")
            break
    sources_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    exit_code = main(["config", "validate", "--config-root", str(config_root)])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert output["status"] == "error"
    assert output["error"] == "source project_synthetic settings.hocrsyngen_batch_path is required"


def test_build_release_command_creates_real_manifests(tmp_path: Path, capsys) -> None:
    exit_code = main(["build-release", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])

    assert exit_code == 0
    assert (run_dir / "discover" / "candidates.json").exists()
    assert (run_dir / "fetch_metadata" / "enriched_candidates.json").exists()
    assert (run_dir / "policy_filter" / "accepted_items.json").exists()
    assert (run_dir / "acquire" / "acquired_items.json").exists()
    assert (run_dir / "normalize" / "normalized_items.json").exists()
    assert (run_dir / "dedupe" / "retained_items.json").exists()
    assert (run_dir / "classify" / "classified_items.json").exists()
    assert (run_dir / "privacy_scan" / "privacy_scanned_items.json").exists()
    assert (run_dir / "review" / "queue.json").exists()
    assert (run_dir / "review_merge" / "decision_audit.json").exists()
    assert (run_dir / "split" / "split_manifest.json").exists()
    assert (run_dir / "build_release" / "benchmark_manifest.json").exists()
    assert (run_dir / "build_release" / "benchmark_selection_audit.json").exists()
    assert (run_dir / "build_release" / "benchmark_stability_policy.json").exists()
    assert (run_dir / "build_release" / "BENCHMARK_CARD.md").exists()
    assert (run_dir / "build_release" / "annotation_pilot_manifest.json").exists()
    assert (run_dir / "build_release" / "annotation_pilot_selection_audit.json").exists()
    assert (run_dir / "build_release" / "release_summary.json").exists()
    assert not (run_dir / "build_release" / "f1_target_scale_trial_report.json").exists()


def test_f1_beta_trial_command_creates_operator_report(tmp_path: Path, capsys) -> None:
    exit_code = main(["f1-beta-trial", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])
    report = json.loads((run_dir / "build_release" / "f1_target_scale_trial_report.json").read_text(encoding="utf-8"))
    candidates = json.loads((run_dir / "discover" / "candidates.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert payload["stage"] == "f1-beta-trial"
    assert payload["f1_target_scale_trial_report"].endswith("f1_target_scale_trial_report.json")
    # F8g: 85 F1-allocation candidates (30 NLI after the printed-book promotion) plus 16 promoted F8 fixture items.
    assert len(candidates["items"]) == 101
    assert report["artifact_scope"] == "operator_only"
    assert report["planning_notation"] == "F1c"
    assert report["status"] == "blocked"
    assert report["target_scale_execution_status"] == "blocked"
    assert report["gate_status"] == "ok"
    assert report["target_scale_exercised"]["candidate_count"] == 85
    assert report["target_scale_exercised"]["acquired_count"] == 85
    assert report["target_counts"] == {"real": 80, "synthetic": 80, "total": 160}
    assert report["source_allocation"] == {
        "biblia_open": 26,
        "nli_any_use_permitted": 27,
        "pinkas_open": 27,
        "project_synthetic": 80,
    }
    assert report["rights_outcomes"]["accepted_count"] == 101
    assert report["dedupe_outcomes"]["duplicate_removed_count"] == 0
    assert (
        report["dedupe_outcomes"]["near_duplicate_policy"]
        == "block release readiness until candidate clusters are manually reviewed; do not auto-remove"
    )
    assert report["dedupe_outcomes"]["source_group_count"] >= 1
    assert report["split_and_benchmark_eligibility"]["benchmark_holdout_leakage"]["status"] == "ok"
    assert report["split_and_benchmark_eligibility"]["benchmark_holdout_leakage"]["accepted_resolution_count"] == 1
    assert report["gate_outcomes"]["synthetic_cap"] == {
        "allowed_synthetic_count": 33,
        "real_release_ready_count": 33,
        "status": "ok",
        "synthetic_fraction_max": 0.5,
        "synthetic_release_ready_count": 2,
    }
    assert report["gate_blockers"] == []
    assert report["target_execution_blockers"] == [
        "project_synthetic discovered 2 / 80 target candidates",
        "project_synthetic acquired 2 / 80 target items",
    ]
    assert report["next_step"] == "Configure validated hocrsyngen synthetic target batch before public beta readiness"


def test_f1_beta_trial_reports_unknown_profile(capsys) -> None:
    exit_code = main(["f1-beta-trial", "--profile", "missing_profile", "--dry-run"])
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert payload == {"error": "unknown profile: missing_profile", "status": "error"}


def test_f1_beta_trial_reports_config_validation_errors(monkeypatch, capsys) -> None:
    monkeypatch.setattr("hocrgen.cli._load_bundle", lambda _config_root, *_args: (_ for _ in ()).throw(ConfigValidationError("bad config")))

    exit_code = main(["f1-beta-trial", "--profile", "profile_open_v1", "--dry-run"])
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert payload == {"error": "bad config", "status": "error"}


def test_f1_beta_trial_reports_stage_errors(monkeypatch, tmp_path: Path, capsys) -> None:
    def raise_stage_error(*_args, **_kwargs):
        raise StageExecutionError("trial failed")

    monkeypatch.setattr("hocrgen.cli.execute_pipeline", raise_stage_error)

    exit_code = main(["f1-beta-trial", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert payload == {"error": "trial failed", "status": "error"}


def test_normalize_command_creates_qa_artifacts(tmp_path: Path, capsys) -> None:
    exit_code = main(["normalize", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])

    assert exit_code == 0
    assert (run_dir / "normalize" / "normalized_items.json").exists()
    assert (run_dir / "normalize" / "failed_items.json").exists()
    assert (run_dir / "normalize" / "qa_report.json").exists()


def test_dedupe_command_creates_duplicate_artifacts(tmp_path: Path, capsys) -> None:
    exit_code = main(["dedupe", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])

    assert exit_code == 0
    assert (run_dir / "dedupe" / "retained_items.json").exists()
    assert (run_dir / "dedupe" / "duplicate_items.json").exists()
    assert (run_dir / "dedupe" / "duplicate_relations.json").exists()
    assert (run_dir / "dedupe" / "duplicate_clusters.json").exists()
    assert (run_dir / "dedupe" / "report.json").exists()


def test_split_command_creates_split_artifacts(tmp_path: Path, capsys) -> None:
    exit_code = main(["split", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])

    assert exit_code == 0
    assert (run_dir / "split" / "split_manifest.json").exists()
    assert (run_dir / "split" / "leakage_report.json").exists()


def test_classify_command_creates_classification_artifacts(tmp_path: Path, capsys) -> None:
    exit_code = main(["classify", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])

    assert exit_code == 0
    assert (run_dir / "classify" / "classified_items.json").exists()
    assert (run_dir / "classify" / "summary.json").exists()


def test_privacy_scan_command_creates_privacy_artifacts(tmp_path: Path, capsys) -> None:
    exit_code = main(["privacy-scan", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])

    assert exit_code == 0
    assert (run_dir / "privacy_scan" / "privacy_scanned_items.json").exists()
    assert (run_dir / "privacy_scan" / "summary.json").exists()


def test_review_export_command_creates_review_artifacts(tmp_path: Path, capsys) -> None:
    exit_code = main(["review-export", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])

    assert exit_code == 0
    assert (run_dir / "review" / "queue.json").exists()
    assert (run_dir / "review" / "release_ready_items.json").exists()
    assert (run_dir / "review" / "review_required_items.json").exists()
    assert (run_dir / "review" / "blocked_items.json").exists()


def test_review_merge_command_creates_review_merge_artifacts(tmp_path: Path, capsys) -> None:
    exit_code = main(["review-merge", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    run_dir = Path(payload["run_dir"])

    assert exit_code == 0
    assert (run_dir / "review_merge" / "release_ready_items.json").exists()
    assert (run_dir / "review_merge" / "unresolved_items.json").exists()
    assert (run_dir / "review_merge" / "rejected_items.json").exists()
    assert (run_dir / "review_merge" / "decision_audit.json").exists()


def test_unknown_profile_fails(capsys) -> None:
    exit_code = main(["build-release", "--profile", "missing_profile", "--dry-run"])
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert payload["status"] == "error"


def test_summarize_run_command_outputs_json(tmp_path: Path, capsys) -> None:
    exit_code = main(["build-release", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    release_summary = json.loads((Path(payload["run_dir"]) / "build_release" / "release_summary.json").read_text(encoding="utf-8"))

    assert exit_code == 0

    exit_code = main(["summarize-run", "--run-dir", payload["run_dir"], "--format", "json"])
    summary = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert summary["latest_stage"] == "build-release"
    assert summary["counts"]["release_ready_count"] == release_summary["release_ready_count"]
    assert summary["counts"]["review_required_count"] == release_summary["review_required_count"]


def test_summarize_run_command_outputs_markdown(tmp_path: Path, capsys) -> None:
    exit_code = main(["build-release", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path)])
    payload = json.loads(capsys.readouterr().out)
    release_summary = json.loads((Path(payload["run_dir"]) / "build_release" / "release_summary.json").read_text(encoding="utf-8"))

    assert exit_code == 0

    exit_code = main(["summarize-run", "--run-dir", payload["run_dir"], "--format", "markdown"])
    markdown = capsys.readouterr().out

    assert exit_code == 0
    assert "# hocrgen run summary" in markdown
    assert "Release-ready items" in markdown
    assert f"`{release_summary['release_ready_count']}`" in markdown


def test_build_release_can_resume_from_prior_run_dir(tmp_path: Path, capsys) -> None:
    initial_workdir = tmp_path / "initial"
    resumed_workdir = tmp_path / "resumed"
    exit_code = main(["policy-filter", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(initial_workdir)])
    initial_payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0

    exit_code = main(
        [
            "build-release",
            "--profile",
            "profile_open_v1",
            "--dry-run",
            "--workdir",
            str(resumed_workdir),
            "--resume-run-dir",
            initial_payload["run_dir"],
        ]
    )
    resumed_payload = json.loads(capsys.readouterr().out)
    resumed_run_dir = Path(resumed_payload["run_dir"])
    release_summary = json.loads((resumed_run_dir / "build_release" / "release_summary.json").read_text(encoding="utf-8"))
    original_release_summary = json.loads((Path(initial_payload["run_dir"]) / "policy_filter" / "summary.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert release_summary["accepted_count"] == original_release_summary["accepted_count"]
    assert release_summary["release_ready_count"] > 0


def test_resume_run_dir_rejects_profile_mismatch(tmp_path: Path, capsys) -> None:
    exit_code = main(["policy-filter", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path / "initial")])
    initial_payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0

    exit_code = main(
        [
            "build-release",
            "--profile",
            "profile_review_v1",
            "--dry-run",
            "--workdir",
            str(tmp_path / "resumed"),
            "--resume-run-dir",
            initial_payload["run_dir"],
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert "profile mismatch" in payload["error"]


def test_resume_run_dir_rejects_missing_required_manifests(tmp_path: Path, capsys) -> None:
    exit_code = main(["policy-filter", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path / "initial")])
    initial_payload = json.loads(capsys.readouterr().out)
    initial_run_dir = Path(initial_payload["run_dir"])
    (initial_run_dir / "policy_filter" / "accepted_items.json").unlink()

    assert exit_code == 0

    exit_code = main(
        [
            "build-release",
            "--profile",
            "profile_open_v1",
            "--dry-run",
            "--workdir",
            str(tmp_path / "resumed"),
            "--resume-run-dir",
            str(initial_run_dir),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert "missing required" in payload["error"]


def test_resume_run_dir_rejects_target_stage_already_completed(tmp_path: Path, capsys) -> None:
    exit_code = main(["build-release", "--profile", "profile_open_v1", "--dry-run", "--workdir", str(tmp_path / "initial")])
    initial_payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0

    exit_code = main(
        [
            "build-release",
            "--profile",
            "profile_open_v1",
            "--dry-run",
            "--workdir",
            str(tmp_path / "resumed"),
            "--resume-run-dir",
            initial_payload["run_dir"],
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert "already reached or passed target stage" in payload["error"]
