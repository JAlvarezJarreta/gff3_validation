#!/usr/bin/env bash
# validate_repair_gff3.sh
# ──────────────────────────────────────────────────────────────────────────────
# Validate a GFF3 file with genometools; attempt repair if validation fails.
#
# Two-step process
# ────────────────
#  Step 1 – gt gff3validator
#    Strict format check.  Output is appended to VALIDATION_LOG.
#    If this passes, the original file is linked/copied to OUTPUT_GFF3 and the
#    script exits 0.
#
#  Step 2 – gt gff3 -tidy -retainids   (only when step 1 fails)
#    Repair attempt without coordinate reordering:
#      -tidy      : fixes structural issues (bad pragmas, duplicate IDs, …)
#      -retainids : preserves all ID / Parent attribute values as-is
#    The repaired file is re-validated (another gt gff3validator pass).
#    If re-validation passes → exits 0 with STATUS: REPAIRED in the log.
#    If re-validation fails  → exits 1 with STATUS: REPAIR_FAILED.
#
# Input / Output
# ──────────────
#  $1  INPUT_GFF3       path to the input GFF3 (plain or .gz)
#  $2  OUTPUT_GFF3      path to write the prepared GFF3 (always uncompressed)
#  $3  VALIDATION_LOG   path to write the human-readable validation log
#
# Exit codes
# ──────────
#  0  file is valid or was successfully repaired
#  1  file could not be repaired; pipeline should halt
# ──────────────────────────────────────────────────────────────────────────────
set -euo pipefail

INPUT_GFF3="${1}"
OUTPUT_GFF3="${2}"
VALIDATION_LOG="${3}"

mkdir -p "$(dirname "${OUTPUT_GFF3}")"
mkdir -p "$(dirname "${VALIDATION_LOG}")"

# ── Logging helper ────────────────────────────────────────────────────────────
log() {
    echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] $*" | tee -a "${VALIDATION_LOG}"
}

# ── Write log header ──────────────────────────────────────────────────────────
{
    echo "# GFF3 Validation Log"
    echo "# Pipeline : gff3_validation"
    echo "# Input    : ${INPUT_GFF3}"
    echo "# Output   : ${OUTPUT_GFF3}"
    echo "# Date     : $(date -u +"%Y-%m-%dT%H:%M:%SZ")"
    echo ""
} > "${VALIDATION_LOG}"

# ── Step 1: Validate ──────────────────────────────────────────────────────────
log "INFO: Running gt gff3validator on '${INPUT_GFF3}'"

TMPDIR_WORK=$(mktemp -d)
# shellcheck disable=SC2064
trap "rm -rf '${TMPDIR_WORK}'" EXIT

VALIDATE_TMP="${TMPDIR_WORK}/validate.out"

if gt gff3validator "${INPUT_GFF3}" > "${VALIDATE_TMP}" 2>&1; then
    cat "${VALIDATE_TMP}" >> "${VALIDATION_LOG}"
    log "INFO: Validation PASSED – no repairs needed."
    echo "STATUS: VALID" >> "${VALIDATION_LOG}"

    # Decompress if needed so downstream rules always receive plain GFF3.
    if [[ "${INPUT_GFF3}" == *.gz ]]; then
        log "INFO: Input is gzip-compressed; decompressing for downstream steps."
        gunzip -c "${INPUT_GFF3}" > "${OUTPUT_GFF3}"
    else
        cp "${INPUT_GFF3}" "${OUTPUT_GFF3}"
    fi
    exit 0
fi

# ── Validation failed ─────────────────────────────────────────────────────────
cat "${VALIDATE_TMP}" >> "${VALIDATION_LOG}"
log "WARNING: Validation FAILED. Attempting structural repair."
{
    echo ""
    echo "# ── Validation errors (above) | repair attempt (below) ──────────────"
    echo ""
} >> "${VALIDATION_LOG}"

# ── Step 2: Repair ────────────────────────────────────────────────────────────
REPAIR_TMP="${TMPDIR_WORK}/repair.gff3"
REPAIR_STDERR="${TMPDIR_WORK}/repair.err"

log "INFO: Running gt gff3 -tidy -retainids"

if ! gt gff3 -tidy -retainids "${INPUT_GFF3}" \
        > "${REPAIR_TMP}" \
        2> "${REPAIR_STDERR}"; then
    log "ERROR: gt gff3 -tidy failed. The file cannot be repaired automatically."
    {
        echo "# ── Repair stderr ────────────────────────────────────────────────"
        cat "${REPAIR_STDERR}"
        echo "STATUS: REPAIR_FAILED"
    } >> "${VALIDATION_LOG}"
    exit 1
fi

log "INFO: Repair command completed. Re-validating repaired file."

# ── Step 3: Re-validate repaired file ────────────────────────────────────────
REVALIDATE_TMP="${TMPDIR_WORK}/revalidate.out"

if gt gff3validator "${REPAIR_TMP}" > "${REVALIDATE_TMP}" 2>&1; then
    cat "${REVALIDATE_TMP}" >> "${VALIDATION_LOG}"
    log "INFO: Repaired GFF3 is valid."
    {
        echo ""
        echo "# ── gt gff3 -tidy stderr (informational) ────────────────────────"
        cat "${REPAIR_STDERR}"
        echo "STATUS: REPAIRED"
    } >> "${VALIDATION_LOG}"
    cp "${REPAIR_TMP}" "${OUTPUT_GFF3}"
    exit 0
else
    cat "${REVALIDATE_TMP}" >> "${VALIDATION_LOG}"
    log "ERROR: Repaired GFF3 still fails validation. Manual intervention required."
    {
        echo ""
        echo "# ── gt gff3 -tidy stderr ────────────────────────────────────────"
        cat "${REPAIR_STDERR}"
        echo "STATUS: REPAIR_FAILED"
    } >> "${VALIDATION_LOG}"
    exit 1
fi
