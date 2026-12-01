"""Review fictional classifier decisions using the four installed wheels."""

import json
from importlib.resources import files

from outlands_candidate_evaluation_gate_planner.gates import check as evaluate
from outlands_label_mapping_contract_checker.labels import check as map_labels
from outlands_prompt_contract_diff.prompts import check as compare_prompts
from outlands_score_abstention_policy_checker.scores import check as check_scores


def example(package, filename="input.json"):
    return files(package).joinpath("examples", filename).read_bytes()


def main():
    prompt_package = "outlands_prompt_contract_diff"
    mapping_package = "outlands_label_mapping_contract_checker"
    score_package = "outlands_score_abstention_policy_checker"
    gate_package = "outlands_candidate_evaluation_gate_planner"

    prompt = compare_prompts(example(prompt_package, "needs-review.json"))
    assert prompt["status"] == "REVIEW_REQUIRED", "The prompt revision changed"
    assert prompt["changes"]["messages_changed"] and prompt["changes"]["taxonomy_changed"]

    mapping = map_labels(example(mapping_package))
    assert mapping["status"] == "PASS"
    assert mapping["before_sha256"] == prompt["before_taxonomy_sha256"]
    assert mapping["after_sha256"] == prompt["after_taxonomy_sha256"]

    ambiguous = map_labels(example(mapping_package, "needs-review.json"))
    assert ambiguous["status"] == "REVIEW_REQUIRED"
    assert ambiguous["assessment"]["record_level_rule_required"] is True

    scores = check_scores(example(score_package))
    assert scores["status"] == "PASS"
    assert scores["summary"] == {"cases": 3, "abstentions": 1, "declaration_mismatches": 0}
    wrong_decision = check_scores(example(score_package, "needs-review.json"))
    assert wrong_decision["status"] == "REVIEW_REQUIRED"
    assert wrong_decision["summary"]["declaration_mismatches"] == 1

    gate_input = example(gate_package)
    inputs = json.loads(gate_input)
    candidate = inputs["candidate"]
    assert candidate["prompt_sha256"] == prompt["after_sha256"]
    assert candidate["decision_policy_sha256"] == scores["policy_sha256"]
    decisions = {row["id"]: row["computed_label"] for row in scores["decisions"]}
    assert decisions == {row["id"]: row["label"] for row in candidate["predictions"]}

    gate = evaluate(gate_input)
    assert gate["status"] == "PASS"
    assert gate["taxonomy_sha256"] == mapping["after_sha256"]
    assert gate["assessment"]["eligible_for_manual_review"] is True
    assert gate["deploy_authorized"] is False
    baseline = gate["metrics"]["baseline"]
    proposed = gate["metrics"]["candidate"]
    assert baseline["accuracy"]["exact_fraction"] == "1/3"
    assert proposed["accuracy"]["exact_fraction"] == "2/3"
    assert baseline["abstained"] == proposed["abstained"] == 1

    strict = evaluate(example(gate_package, "needs-review.json"))
    assert strict["status"] == "REVIEW_REQUIRED" and strict["metrics"] == gate["metrics"]
    assert strict["assessment"]["failed_criteria"] == ["MINIMUM_ACCURACY_NOT_MET"]
    assert strict["assessment"]["eligible_for_manual_review"] is False

    candidate["prompt_sha256"] = prompt["before_sha256"]
    stale = evaluate(json.dumps(inputs).encode("utf-8"))
    assert stale["status"] == "REVIEW_REQUIRED" and stale["metrics"] is None
    assert any(issue["code"] == "CANDIDATE_PROMPT_PIN_MISMATCH" for issue in stale["issues"])

    print(json.dumps({
        "status": "PASS",
        "prompt_change": prompt["status"],
        "taxonomy_mapping": mapping["status"],
        "ambiguous_mapping": ambiguous["status"],
        "score_policy": scores["status"],
        "wrong_saved_decision": wrong_decision["status"],
        "baseline_accuracy": baseline["accuracy"]["exact_fraction"],
        "candidate_accuracy": proposed["accuracy"]["exact_fraction"],
        "abstentions_per_run": proposed["abstained"],
        "eligible_for_manual_review": gate["assessment"]["eligible_for_manual_review"],
        "stricter_threshold": strict["status"],
        "stale_prompt_pin": "metrics withheld",
        "deploy_authorized": gate["deploy_authorized"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
