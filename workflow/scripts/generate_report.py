"""
generate_report.py
──────────────────
Aggregate the step logs into a single plain-text curator report and produce
the gzip-compressed final GFF3.

What it does
────────────
1.  Reads the validation log (produced by validate_repair_gff3.sh) and extracts
    the STATUS line (VALID | REPAIRED | REPAIR_FAILED).
2.  Reads the seqid change log (produced by check_fix_seqids.py) and parses
    the summary section for replaced and removed sequence IDs.
3.  Writes a gzip-compressed copy of the reconciled GFF3 to the final output
    path.
4.  Writes a human-readable curator report structured in three sections:
        1. GFF3 Format Validation
        2. Sequence-ID Reconciliation
        3. Action Items  (empty when the pipeline ran cleanly)

Snakemake interface
───────────────────
Called via the ``script:`` directive.  The following objects are provided
automatically by Snakemake at runtime:

    snakemake.input.validation_log  human-readable log from validate_gff3 rule
    snakemake.input.seqid_log       change log from check_fix_seqids rule
    snakemake.input.fixed_gff3      reconciled GFF3 from check_fix_seqids rule
    snakemake.output.final_gff3     path for the gzip-compressed final GFF3
    snakemake.output.report         path for the plain-text curator report
    snakemake.log[0]                Snakemake's stderr log for this rule
"""

import gzip
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

# ── Snakemake injects 'snakemake' into the global scope for script: rules ─────
_val_log    = snakemake.input.validation_log   # noqa: F821
_seqid_log  = snakemake.input.seqid_log        # noqa: F821
_fixed_gff3 = snakemake.input.fixed_gff3       # noqa: F821
_final_gff3 = snakemake.output.final_gff3      # noqa: F821
_report_out = snakemake.output.report          # noqa: F821
_smk_log    = snakemake.log[0]                 # noqa: F821

sys.stderr = open(_smk_log, "w", encoding="utf-8")  # noqa: WPS515


# ── Helpers ───────────────────────────────────────────────────────────────────

def read_validation_status(log_path: str) -> str:
    """
    Extract the STATUS line written by validate_repair_gff3.sh.
    Returns one of: VALID | REPAIRED | REPAIR_FAILED | UNKNOWN
    """
    try:
        with open(log_path, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("STATUS:"):
                    return line.split(":", 1)[1].strip()
    except FileNotFoundError:
        pass
    return "UNKNOWN"


def parse_seqid_log(log_path: str) -> dict:
    """
    Parse the summary section of the seqid change log.

    Returns a dict:
        no_changes  bool              – True when no IDs were altered
        replaced    list[(old, new)]  – pairs of replaced IDs
        removed     list[str]         – IDs that were removed
    """
    result: dict = {"no_changes": False, "replaced": [], "removed": []}
    in_replaced = False
    in_removed  = False

    try:
        with open(log_path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.rstrip("\n")

                if line.startswith("NO_CHANGES:"):
                    result["no_changes"] = True
                    in_replaced = in_removed = False

                elif line.startswith("REPLACED_SEQIDS"):
                    in_replaced = True
                    in_removed  = False

                elif line.startswith("REMOVED_SEQIDS"):
                    in_removed  = True
                    in_replaced = False

                elif in_replaced and line.startswith("    "):
                    # Format: "    old_id  →  new_id"
                    parts = line.strip().split("  →  ", 1)
                    if len(parts) == 2:
                        result["replaced"].append((parts[0], parts[1]))

                elif in_removed and line.startswith("    "):
                    result["removed"].append(line.strip())

                elif line.startswith("#") or not line.strip():
                    # Section separator or blank – reset state flags only when
                    # we hit a new top-level comment block.
                    if line.startswith("# ──"):
                        in_replaced = in_removed = False

    except FileNotFoundError:
        pass

    return result


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    # ── 1. Produce the gzip-compressed final GFF3 ─────────────────────────────
    Path(_final_gff3).parent.mkdir(parents=True, exist_ok=True)
    with (
        open(_fixed_gff3, "rb")          as fin,
        gzip.open(_final_gff3, "wb", compresslevel=6) as fout,
    ):
        shutil.copyfileobj(fin, fout)
    print(f"Wrote compressed GFF3: {_final_gff3}", file=sys.stderr)

    # ── 2. Gather information ─────────────────────────────────────────────────
    val_status   = read_validation_status(_val_log)
    seqid_info   = parse_seqid_log(_seqid_log)
    ts           = datetime.now(timezone.utc).isoformat()

    # ── 3. Write curator report ───────────────────────────────────────────────
    Path(_report_out).parent.mkdir(parents=True, exist_ok=True)

    _SEP  = "=" * 72
    _DASH = "-" * 40

    with open(_report_out, "w", encoding="utf-8") as rep:

        # ── Header ────────────────────────────────────────────────────────────
        rep.write(f"{_SEP}\n")
        rep.write("GFF3 Validation Pipeline – Curator Report\n")
        rep.write(f"{_SEP}\n")
        rep.write(f"Generated   : {ts}\n")
        rep.write(f"Input GFF3  : {_fixed_gff3}\n")
        rep.write(f"Output GFF3 : {_final_gff3}\n")
        rep.write(f"{_SEP}\n\n")

        # ── Section 1: GFF3 Format Validation ────────────────────────────────
        rep.write("1. GFF3 FORMAT VALIDATION\n")
        rep.write(f"{_DASH}\n")

        _status_text = {
            "VALID": (
                "PASS – the input GFF3 is well-formed; no repairs were needed."
            ),
            "REPAIRED": (
                "WARN – the input GFF3 had format errors that were automatically\n"
                "       repaired by genometools (gt gff3 -tidy -retainids).\n"
                "       Review the validation log for the full list of changes\n"
                "       and verify that the repairs preserve biological meaning."
            ),
            "REPAIR_FAILED": (
                "FAIL – the input GFF3 has format errors that could NOT be\n"
                "       repaired automatically.  Manual curation is required\n"
                "       before re-running the pipeline."
            ),
        }
        rep.write(_status_text.get(val_status, f"UNKNOWN – status code: {val_status}"))
        rep.write("\n")
        rep.write(f"Full log    : {_val_log}\n\n")

        # ── Section 2: Sequence-ID Reconciliation ─────────────────────────────
        rep.write("2. SEQUENCE-ID RECONCILIATION\n")
        rep.write(f"{_DASH}\n")

        if seqid_info["no_changes"]:
            rep.write(
                "PASS – all sequence IDs in the GFF3 already match the canonical\n"
                "       INSDC accessions; no changes were needed.\n"
            )
        else:
            if seqid_info["replaced"]:
                n = len(seqid_info["replaced"])
                rep.write(
                    f"INFO – {n} sequence ID(s) were replaced with their canonical\n"
                    f"       INSDC accession:\n\n"
                )
                for old, new in seqid_info["replaced"]:
                    rep.write(f"    {old:<35s}  →  {new}\n")
                rep.write("\n")

            if seqid_info["removed"]:
                n = len(seqid_info["removed"])
                rep.write(
                    f"WARN – {n} sequence region(s) could not be matched to any\n"
                    "       known accession and were REMOVED from the output GFF3\n"
                    "       together with all their features.  These require manual\n"
                    "       verification before the file is used in production:\n\n"
                )
                for s in seqid_info["removed"]:
                    rep.write(f"    {s}\n")
                rep.write("\n")

        rep.write(f"Full log    : {_seqid_log}\n\n")

        # ── Section 3: Action Items ────────────────────────────────────────────
        rep.write("3. ACTION ITEMS FOR CURATOR\n")
        rep.write(f"{_DASH}\n")

        actions = []
        if val_status == "REPAIRED":
            actions.append(
                "Review the validation log and confirm that the automatic repairs\n"
                "    did not alter the biological meaning of the annotations."
            )
        if seqid_info["removed"]:
            actions.append(
                "Investigate the removed sequence regions listed in section 2\n"
                "    and decide whether those annotations should be rescued,\n"
                "    discarded, or re-mapped before the next pipeline step."
            )

        if actions:
            for i, item in enumerate(actions, start=1):
                rep.write(f"  [{i}] {item}\n")
        else:
            rep.write("  None – the pipeline completed without warnings.\n")

        rep.write(f"\n{_SEP}\n")
        rep.write("End of report\n")

    print(f"Curator report written: {_report_out}", file=sys.stderr)


main()
