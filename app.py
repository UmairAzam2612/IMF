"""
app.py
Flask application for IMF — Intelligent Medical Facilitator.

Routes:
GET  /                  → Landing page
GET  /workspace         → Workspace (patient registration + input form)
GET  /api/parameters    → JSON list of all searchable parameters (for search bar)
POST /api/analyse       → Run the pipeline, return JSON result
POST /api/report        → Generate and stream the PDF download

Architecture notes:
- Stateless: nothing is stored. Every request is self-contained.
- Validation happens here before anything touches the pipeline.
- PDF bytes are built in memory and sent; no file is written to disk.
"""

import json
import re
from io import BytesIO

from flask import (
    Flask, render_template, request,
    jsonify, send_file, abort,
)  # type: ignore
from dotenv import load_dotenv

from core.pipeline       import run_manual, run_pdf
from utils.report_generator import build as build_report

load_dotenv()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB hard limit at Flask level


# ── Parameter catalogue (built once at startup for the search bar) ────────────
def _build_parameter_catalogue() -> list[dict]:
    """
    Returns a flat list of every parameter across all panels,
    including its unit, for the frontend search bar.
    """
    import os, json as _json
    path = os.path.join(os.path.dirname(__file__), "config", "reference_ranges.json")
    with open(path, "r", encoding="utf-8") as f:
        ref = _json.load(f)

    catalogue = []
    for panel_data in ref.values():
        for canonical, param in panel_data["parameters"].items():
            catalogue.append({
                "name":  canonical,
                "unit":  param["unit"],
                "panel": panel_data["label"],
            })
    return catalogue


_PARAMETER_CATALOGUE = _build_parameter_catalogue()


# ── Input validators ──────────────────────────────────────────────────────────
_NAME_RE = re.compile(r"^[A-Za-z]{1,8}$")


def _validate_patient(data: dict) -> tuple[dict | None, str | None]:
    """
    Validate and sanitise patient demographics from a request payload.

    Returns (patient_dict, None) on success or (None, error_message) on failure.
    """
    first_name   = str(data.get("first_name", "")).strip()
    last_name    = str(data.get("last_name",  "")).strip()
    sex_category = str(data.get("sex_category", "")).strip()

    if not _NAME_RE.match(first_name):
        return None, "First name must be 1–8 letters only (no spaces or numbers)."
    if not _NAME_RE.match(last_name):
        return None, "Last name must be 1–8 letters only (no spaces or numbers)."
    if sex_category not in ("Children", "Male", "Female"):
        return None, "Sex category must be one of: Children, Male, Female."

    try:
        age = int(data.get("age"))
    except (TypeError, ValueError):
        return None, "Age must be a whole number."
    if not (0 <= age <= 120):
        return None, "Age must be between 0 and 120."

    return {
        "first_name":   first_name,
        "last_name":    last_name,
        "age":          age,
        "sex_category": sex_category,
    }, None


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/workspace")
def workspace():
    return render_template("workspace.html", parameters=_PARAMETER_CATALOGUE)


@app.route("/api/parameters")
def api_parameters():
    """Serve the parameter catalogue for the frontend search bar."""
    return jsonify(_PARAMETER_CATALOGUE)


@app.route("/api/analyse", methods=["POST"])
def api_analyse():
    """
    Accepts multipart/form-data OR application/json.

    Manual pathway  → JSON body with 'pathway': 'manual' and 'parameters' dict.
    PDF pathway     → multipart with 'pathway': 'pdf' and 'file' field.

    Both require patient demographic fields in the payload.

    Returns JSON:
    { success: true,  result: { patient, findings, synthesis, all_normal } }
    { success: false, error: "message" }
    """
    # ── Determine content type and extract fields ─────────────────────────────
    if request.content_type and "application/json" in request.content_type:
        data = request.get_json(silent=True) or {}
        pathway = data.get("pathway", "manual")
    else:
        data    = request.form.to_dict()
        pathway = data.get("pathway", "manual")

    # ── Validate patient ──────────────────────────────────────────────────────
    patient, err = _validate_patient(data)
    if err:
        return jsonify({"success": False, "error": err}), 400

    # ── Pathway A: Manual ─────────────────────────────────────────────────────
    if pathway == "manual":
        raw_params = data.get("parameters")
        if isinstance(raw_params, str):
            try:
                raw_params = json.loads(raw_params)
            except json.JSONDecodeError:
                return jsonify({"success": False,
                                "error": "parameters field is not valid JSON."}), 400

        if not isinstance(raw_params, dict) or not raw_params:
            return jsonify({"success": False,
                            "error": "No parameters provided for manual entry."}), 400

        try:
            result = run_manual(patient, raw_params)
        except Exception as exc:
            return jsonify({"success": False, "error": str(exc)}), 500

        return jsonify({"success": True, "result": result})

    # ── Pathway B: PDF ────────────────────────────────────────────────────────
    if pathway == "pdf":
        if "file" not in request.files:
            return jsonify({"success": False,
                            "error": "No PDF file attached."}), 400

        uploaded = request.files["file"]

        if not uploaded.filename.lower().endswith(".pdf"):
            return jsonify({"success": False,
                            "error": "Only PDF files are accepted."}), 400

        file_bytes = uploaded.read()

        try:
            result = run_pdf(patient, file_bytes)
        except ValueError as exc:
            # User-facing errors from input_processor (scanned, too large, blank)
            return jsonify({"success": False, "error": str(exc)}), 422
        except Exception as exc:
            return jsonify({"success": False, "error": str(exc)}), 500

        return jsonify({"success": True, "result": result})

    return jsonify({"success": False, "error": "Invalid pathway specified."}), 400


@app.route("/api/report", methods=["POST"])
def api_report():
    """
    Accepts the full result JSON from the frontend (which stored it from /api/analyse)
    and returns the built PDF as a download attachment.

    Expects JSON body: { "result": { ... } }
    """
    body = request.get_json(silent=True)
    if not body or "result" not in body:
        return jsonify({"success": False, "error": "No result data provided."}), 400

    try:
        pdf_buffer: BytesIO = build_report(body["result"])
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500

    patient    = body["result"].get("patient", {})
    fname      = patient.get("first_name", "patient").lower()
    lname      = patient.get("last_name",  "report").lower()
    filename   = f"IMF_Report_{fname}_{lname}.pdf"

    return send_file(
        pdf_buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


# ── Error handlers ────────────────────────────────────────────────────────────

@app.errorhandler(413)
def too_large(_):
    return jsonify({
        "success": False,
        "error":   "File exceeds the 2 MB size limit. Please upload a smaller PDF.",
    }), 413


@app.errorhandler(404)
def not_found(_):
    return jsonify({"success": False, "error": "Endpoint not found."}), 404


@app.errorhandler(500)
def server_error(_):
    return jsonify({"success": False, "error": "Internal server error."}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
