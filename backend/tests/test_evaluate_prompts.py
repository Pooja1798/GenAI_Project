from backend.evaluate_prompts import EVALUATION_CASES, render_report, score_answer


def test_evaluation_scores_keywords_citations_and_abstention():
    answerable = score_answer(
        "Aster Analytics and Birch Systems signed it on 2025-03-01. [S1]",
        EVALUATION_CASES[0],
    )
    unanswerable = score_answer(
        "The document does not specify whether either party can terminate for convenience.",
        EVALUATION_CASES[2],
    )

    assert answerable["keyword_recall"] == 1
    assert answerable["citation_compliant"] is True
    assert unanswerable["abstention_correct"] is True
    assert unanswerable["citation_compliant"] is True


def test_evaluation_report_groups_prompt_and_temperature_results():
    report = render_report(
        [
            {
                "prompt": "grounded_concise",
                "temperature": 0.0,
                "case": "sample",
                "answer": "Answer [S1]",
                "latency_seconds": 0.5,
                "scores": {
                    "keyword_recall": 1.0,
                    "citation_compliant": True,
                    "abstention_correct": None,
                },
            }
        ]
    )

    assert "grounded_concise | 0.0 | 1.00 | 1.00" in report
    assert "Case outputs" in report
