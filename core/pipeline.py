"""
core/pipeline.py
The single orchestration entry point for IMF.

Two public functions matching the two input pathways:

  run_manual(patient, parameters)
      Pathway A — parameters already structured; skip PDF extraction and
      Groq parser entirely. Go straight to rule engine → synthesizer.

  run_pdf(patient, file_bytes)
      Pathway B — extract PDF text → Groq parser → rule engine → synthesizer.

Both return the same result dict consumed by app.py and report_generator.py.
"""

from utils.input_processor import extract_text
from core import llm_client, rule_engine


def _finish(patient: dict, parameters: dict) -> dict:
    """
    Shared tail of both pathways:
      rule_engine  → get flagged findings
      llm_client   → get plain-English synthesis
      assemble     → return unified result dict
    """
    findings = rule_engine.run(
        parameters=parameters,
        age=patient["age"],
        sex_category=patient["sex_category"],
    )

    if not findings:
        return {
            "patient":    patient,
            "findings":   [],
            "synthesis":  None,
            "all_normal": True,
        }

    synthesis = llm_client.synthesize_findings(patient, findings)

    return {
        "patient":    patient,
        "findings":   findings,
        "synthesis":  synthesis,
        "all_normal": False,
    }


def run_manual(patient: dict, parameters: dict) -> dict:
    """
    Pathway A: manual parameter entry.

    Args:
        patient    : {"first_name", "last_name", "age", "sex_category"}
        parameters : {parameter_name_or_alias: numeric_value}

    Returns:
        Unified result dict.
    """
    return _finish(patient, parameters)


def run_pdf(patient: dict, file_bytes: bytes) -> dict:
    """
    Pathway B: PDF upload.

    Args:
        patient    : {"first_name", "last_name", "age", "sex_category"}
        file_bytes : raw bytes of the uploaded PDF.

    Returns:
        Unified result dict.

    Raises:
        ValueError  — user-facing error (scanned PDF, too large, blank, etc.)
        RuntimeError — Groq API failure
    """
    raw_text   = extract_text(file_bytes)          # raises ValueError on rejection
    parameters = llm_client.parse_pdf_text(raw_text)  # Groq Call 1
    return _finish(patient, parameters)
