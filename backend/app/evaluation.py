from __future__ import annotations

# Values transcribed from the supplied BUG-28 report in Drive. They are reported
# metrics, not independently recomputed by this application. Keep the HOLD and
# overlap warnings visible until BUG-25/BUG-26 are reconciled by the team.
EVALUATION = {
    "status": "provisional_review_required",
    "dataset": {"name": "Defectors v2", "doi": "10.5281/zenodo.7708984"},
    "model": {"name": "logistic_regression", "version": "0.1.0"},
    "threshold": {
        "value": 0.4165138982027574,
        "selected_on": "validation",
        "test_used_for_selection": False,
    },
    "metrics": {
        "precision": 0.1296529175050302,
        "recall": 0.8274478330658106,
        "f1": 0.2241791693846488,
        "pr_auc_average_precision": 0.14480605091567358,
        "roc_auc": 0.5390064279172111,
    },
    "confusion_matrix": {
        "labels": [0, 1],
        "values": [[1789, 6921], [215, 1031]],
    },
    "test_distribution": {
        "raw_rows": 10000,
        "usable_rows": 9956,
        "dropped_null_content": 44,
        "negative": 8710,
        "positive": 1246,
        "positive_rate": 0.12515066291683408,
    },
    "review_conflict": {
        "bug25": "HOLD_REVIEW_REQUIRED",
        "bug26": "approval reported; reconcile with BUG-25",
        "reported_overlap_exact_contents": 98,
        "reported_overlap_repo_filepath_pairs": 5379,
    },
    "interpretation": (
        "These are reported experimental metrics and have not been independently revalidated in this API. "
        "Scores express historical file-level defect association, not a calibrated probability, a current bug, "
        "or a guarantee of future defects. Generalization to unseen repositories is unverified."
    ),
}
