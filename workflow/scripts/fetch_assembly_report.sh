#!/usr/bin/env bash
# fetch_assembly_report.sh
# ──────────────────────────────────────────────────────────────────────────────
# Retrieve per-sequence metadata for an NCBI assembly using the datasets CLI.
#
# Command executed
# ────────────────
#   datasets summary genome accession <ACCESSION> --report sequence
#
# This streams a single JSON document to stdout containing a "reports" array
# where each element represents one sequence in the assembly.  The fields used
# by downstream rules are:
#
#   sequenceName / sequence_name   – assembly-specific sequence name
#                                    ("Sequence-Name" column in NCBI TSV reports)
#   chrName / chr_name             – assigned molecule name
#                                    ("Assigned-Molecule" column)
#   genbankAccession               – GenBank accession (e.g. CM000663.2)
#   refseqAccession                – RefSeq  accession (e.g. NC_000001.11)
#
# Note: field names may be camelCase or snake_case depending on the datasets
# CLI version.  The Python script check_fix_seqids.py handles both variants.
#
# Arguments
# ─────────
#  $1  ACCESSION    NCBI assembly accession (GCA_* or GCF_*)
#  $2  OUTPUT_JSON  path to write the sequence report JSON
#  $3  LOG          path to write the step log
#
# Exit codes
# ──────────
#  0  report fetched successfully
#  1  network error or unexpected empty/invalid response
# ──────────────────────────────────────────────────────────────────────────────
set -euo pipefail

ACCESSION="${1}"
OUTPUT_JSON="${2}"
LOG="${3}"

mkdir -p "$(dirname "${OUTPUT_JSON}")"
mkdir -p "$(dirname "${LOG}")"

# ── Logging helper ────────────────────────────────────────────────────────────
log() {
    echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] $*" | tee -a "${LOG}"
}

# ── Write log header ──────────────────────────────────────────────────────────
{
    echo "# NCBI Assembly Sequence Report Fetch Log"
    echo "# Accession : ${ACCESSION}"
    echo "# Date      : $(date -u +"%Y-%m-%dT%H:%M:%SZ")"
    echo ""
} > "${LOG}"

log "INFO: Fetching sequence report for '${ACCESSION}' via datasets CLI."

# ── Fetch ─────────────────────────────────────────────────────────────────────
datasets summary genome accession "${ACCESSION}" \
    --report sequence \
    > "${OUTPUT_JSON}" \
    2>> "${LOG}"

# ── Sanity check: the response must contain at least one record ───────────────
# Avoid a Python/jq dependency by using a plain grep; the JSON will always
# contain the key "reports" when at least one sequence is returned.
if [[ ! -s "${OUTPUT_JSON}" ]]; then
    log "ERROR: datasets returned an empty response for '${ACCESSION}'."
    log "       Check that the accession is valid and that you have network access."
    exit 1
fi

if ! grep -q '"reports"' "${OUTPUT_JSON}"; then
    log "ERROR: Response JSON contains no 'reports' array for '${ACCESSION}'."
    log "       Raw response written to ${OUTPUT_JSON}."
    exit 1
fi

log "INFO: Sequence report written to '${OUTPUT_JSON}'."
