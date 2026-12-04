EVALUATION = {
    "status": "provisional_review_required",
    "model": "Logistic Regression + TF-IDF",
    "model_version": "0.1.0",
    "metrics": {
        "precision": {"value": 0.130, "source": "BUG-28 reported test evaluation"},
        "recall": {"value": 0.827, "source": "BUG-28 reported test evaluation"},
        "f1": {"value": 0.224, "source": "BUG-28 reported test evaluation"},
        "pr_auc": {"value": 0.145, "source": "BUG-28 reported test evaluation"},
        "roc_auc": {"value": 0.539, "source": "BUG-28 reported test evaluation"},
    },
    "known_confusion_counts": {"false_positives": 6921, "true_positives": 1031},
    "review_conflict": {
        "bug25": "HOLD_REVIEW_REQUIRED",
        "bug26": "human review reported approved; requires reconciliation with BUG-25",
        "reported_overlap_exact_contents": 98,
        "reported_overlap_repo_filepath_pairs": 5379,
    },
    "interpretation": (
        "These are reported experimental metrics, not independently revalidated in this application. "
        "The score is not a calibrated probability and is not a verdict that a current defect exists."
    ),
}
