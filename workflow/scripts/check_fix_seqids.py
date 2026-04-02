"""
check_fix_seqids.py
───────────────────
Reconcile sequence IDs in a GFF3 file with the canonical INSDC accessions
reported by NCBI for the supplied assembly.

How it works
────────────
1.  Parse the NCBI sequence report JSON (produced by fetch_assembly_report.sh)
    and build a synonym → canonical mapping.

    Synonyms considered:
        • Sequence-Name    (JSON field: sequenceName / sequence_name)
        • Assigned-Molecule (JSON field: chrName / chr_name)
        • GenBank accession (JSON field: genbankAccession / genbank_accession)
        • RefSeq  accession (JSON field: refseqAccession  / refseq_accession)

    Canonical accession:
        • GCA_* assemblies → GenBank accession (e.g. CM000663.2)
        • GCF_* assemblies → RefSeq  accession (e.g. NC_000001.11)

2.  Read the prepared GFF3 line by line (preserving original order).
    For each ##sequence-region pragma and each feature line (9 columns):
        – If the seqid maps to a *different* canonical ID → replace it.
        – If the seqid already is the canonical ID       → pass through as-is.
        – If the seqid is not in the mapping:
              allow_unmatched=False  → log ERROR and exit 1 (halts pipeline)
              allow_unmatched=True   → remove the line, log REMOVED

3.  Write a detailed change log (snakemake.output.log) and the reconciled
    GFF3 (snakemake.output.fixed).

Snakemake interface
───────────────────
Called via the ``script:`` directive.  The following objects are provided
automatically by Snakemake at runtime:

    snakemake.input.gff3            prepared GFF3 from validate_gff3 rule
    snakemake.input.report          NCBI sequence report JSON
    snakemake.output.fixed          path to write the reconciled GFF3
    snakemake.output.log            path to write the change log
    snakemake.params.accession      assembly accession string (GCA_* or GCF_*)
    snakemake.params.allow_unmatched bool; remove vs halt on unmatched seqids
    snakemake.log[0]                Snakemake's stderr log for this rule
"""

import gzip
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

# ── Snakemake injects 'snakemake' into the global scope for script: rules ─────
# The noqa comments suppress linters that cannot see Snakemake's injection.
_gff3_in        = snakemake.input.gff3            # noqa: F821
_report_in      = snakemake.input.report          # noqa: F821
_gff3_out       = snakemake.output.fixed          # noqa: F821
_log_out        = snakemake.output.log            # noqa: F821
_accession      = snakemake.params.accession      # noqa: F821
_allow_unmatched = snakemake.params.allow_unmatched  # noqa: F821
_smk_log        = snakemake.log[0]                # noqa: F821

# Redirect stderr to Snakemake's rule log file so progress messages are
# captured alongside any Python tracebacks.
sys.stderr = open(_smk_log, "w", encoding="utf-8")  # noqa: WPS515


# ── Constants ─────────────────────────────────────────────────────────────────

# Values treated as "not available" in the NCBI JSON; excluded from the mapping.
_MISSING: frozenset[str] = frozenset({"na", "n/a", ".", "", "none"})


# ── Helpers ───────────────────────────────────────────────────────────────────

def _field(record: dict, *keys: str) -> str:
    """Return the first non-missing value found among *keys* in *record*."""
    for key in keys:
        val = record.get(key)
        if isinstance(val, str) and val.lower() not in _MISSING:
            return val
    return ""


def build_id_mapping(report_json: str, accession: str) -> dict[str, str]:
    """
    Parse the NCBI sequence report JSON and return {synonym: canonical_id}.

    The JSON field names vary between datasets CLI versions (camelCase in older
    releases, snake_case in newer ones); both variants are handled via the
    _field() helper.
    """
    is_gcf = accession.upper().startswith("GCF_")

    with open(report_json, encoding="utf-8") as fh:
        data = json.load(fh)

    mapping: dict[str, str] = {}

    for rec in data.get("reports", []):
        genbank  = _field(rec, "genbankAccession",  "genbank_accession")
        refseq   = _field(rec, "refseqAccession",   "refseq_accession")
        seq_name = _field(rec, "sequenceName",       "sequence_name")
        chr_name = _field(rec, "chrName",            "chr_name")

        canonical = refseq if is_gcf else genbank
        if not canonical:
            # Sequence has no usable accession; skip (e.g. unplaced scaffolds
            # that lack both GenBank and RefSeq accessions in some assemblies).
            continue

        for synonym in (seq_name, chr_name, genbank, refseq):
            if synonym:
                mapping[synonym] = canonical

    print(
        f"Built ID mapping: {len(mapping)} synonym(s) for {accession} "
        f"({'RefSeq' if is_gcf else 'GenBank'} canonical).",
        file=sys.stderr,
    )
    return mapping


def open_gff3(path: str):
    """Open a GFF3 file transparently handling optional gzip compression."""
    return gzip.open(path, "rt", encoding="utf-8") if path.endswith(".gz") \
           else open(path, encoding="utf-8")


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    id_mapping = build_id_mapping(_report_in, _accession)

    Path(_gff3_out).parent.mkdir(parents=True, exist_ok=True)
    Path(_log_out).parent.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).isoformat()

    # Track changes
    any_change             = False
    removed_seqids: set[str]        = set()   # seqids marked for removal
    replaced_seqids: dict[str, str] = {}      # old → new (unique pairs only)
    logged_seqids: set[str]         = set()   # avoid repetitive per-line log entries

    with (
        open_gff3(_gff3_in)                      as fin,
        open(_gff3_out, "w", encoding="utf-8")   as fout,
        open(_log_out,  "w", encoding="utf-8")   as flog,
    ):
        # ── Log header ────────────────────────────────────────────────────────
        flog.write("# GFF3 Sequence-ID Reconciliation Log\n")
        flog.write(f"# Date      : {ts}\n")
        flog.write(f"# Accession : {_accession}\n")
        flog.write(f"# Input     : {_gff3_in}\n")
        flog.write(f"# Output    : {_gff3_out}\n\n")

        for line_no, raw_line in enumerate(fin, start=1):

            # ── ##sequence-region pragmas ─────────────────────────────────────
            if raw_line.startswith("##sequence-region"):
                # Expected format: ##sequence-region <seqid> <start> <end>
                parts = raw_line.rstrip("\n").split(None, 3)
                if len(parts) < 4:
                    # Malformed pragma – pass through unchanged.
                    fout.write(raw_line)
                    continue

                seqid = parts[1]

                if seqid in removed_seqids:
                    flog.write(
                        f"REMOVED_PRAGMA\tline={line_no}\tseqid={seqid}"
                        "\treason=seqid_previously_unmatched\n"
                    )
                    any_change = True
                    continue

                outcome = _resolve_seqid(
                    seqid, line_no, id_mapping, removed_seqids,
                    _allow_unmatched, flog,
                )
                if outcome is None:
                    # Halting: _resolve_seqid wrote the error and will exit.
                    pass  # unreachable; sys.exit called inside
                elif outcome == "REMOVED":
                    any_change = True
                    continue
                else:
                    new_seqid = outcome
                    if new_seqid != seqid:
                        new_line = (
                            f"##sequence-region {new_seqid} "
                            f"{parts[2]} {parts[3]}\n"
                        )
                        flog.write(
                            f"REPLACED_PRAGMA\tline={line_no}"
                            f"\told={seqid}\tnew={new_seqid}\n"
                        )
                        replaced_seqids[seqid] = new_seqid
                        fout.write(new_line)
                        any_change = True
                    else:
                        fout.write(raw_line)
                continue

            # ── Comment / other pragma / blank lines ──────────────────────────
            if raw_line.startswith("#") or not raw_line.strip():
                fout.write(raw_line)
                continue

            # ── Feature lines (9 tab-separated columns) ───────────────────────
            cols = raw_line.split("\t")
            if len(cols) < 9:
                # Not a valid feature line; pass through unchanged.
                fout.write(raw_line)
                continue

            seqid = cols[0]

            if seqid in removed_seqids:
                flog.write(f"REMOVED_FEATURE\tline={line_no}\tseqid={seqid}\n")
                any_change = True
                continue

            outcome = _resolve_seqid(
                seqid, line_no, id_mapping, removed_seqids,
                _allow_unmatched, flog,
            )
            if outcome == "REMOVED":
                any_change = True
                continue

            new_seqid = outcome  # type: ignore[assignment]
            if new_seqid != seqid:
                cols[0] = new_seqid
                fout.write("\t".join(cols))
                replaced_seqids[seqid] = new_seqid
                if seqid not in logged_seqids:
                    flog.write(
                        f"REPLACED_SEQID\tline={line_no}"
                        f"\told={seqid}\tnew={new_seqid}"
                        "\t(first occurrence; subsequent replacements omitted)\n"
                    )
                    logged_seqids.add(seqid)
                any_change = True
            else:
                fout.write(raw_line)

        # ── Summary ───────────────────────────────────────────────────────────
        flog.write("\n# ── Summary " + "─" * 58 + "\n")
        if not any_change:
            flog.write(
                "NO_CHANGES: All sequence IDs already match the canonical accessions.\n"
            )
        else:
            if replaced_seqids:
                flog.write(f"REPLACED_SEQIDS ({len(replaced_seqids)}):\n")
                for old, new in sorted(replaced_seqids.items()):
                    flog.write(f"    {old}  →  {new}\n")
            if removed_seqids:
                flog.write(f"REMOVED_SEQIDS ({len(removed_seqids)}):\n")
                for s in sorted(removed_seqids):
                    flog.write(f"    {s}\n")

    # If nothing changed, replace the output with a hard link to the input to
    # avoid duplicating a potentially large file.  Falls back to a plain copy
    # if the files reside on different filesystems.
    if not any_change:
        Path(_gff3_out).unlink()
        try:
            Path(_gff3_out).hardlink_to(_gff3_in)
        except OSError:
            shutil.copy2(_gff3_in, _gff3_out)
        print("No sequence-ID changes needed; output is identical to input.", file=sys.stderr)
    else:
        print(
            f"Sequence-ID reconciliation complete: "
            f"{len(replaced_seqids)} replaced, {len(removed_seqids)} removed.",
            file=sys.stderr,
        )


def _resolve_seqid(
    seqid: str,
    line_no: int,
    id_mapping: dict[str, str],
    removed_seqids: set[str],
    allow_unmatched: bool,
    flog,
) -> str:
    """
    Look up *seqid* in *id_mapping* and return the canonical ID string.

    Side effects:
        – If the seqid is unmatched and allow_unmatched is True, adds it to
          *removed_seqids*, writes a REMOVED entry to *flog*, and returns
          the sentinel string "REMOVED".
        – If the seqid is unmatched and allow_unmatched is False, writes an
          ERROR entry to *flog* and calls sys.exit(1).
    """
    if seqid in id_mapping:
        return id_mapping[seqid]

    # Unmatched seqid
    flog.write(
        f"ERROR\tline={line_no}\tseqid={seqid}"
        "\treason=seqid_not_found_in_assembly_report\n"
    )
    if allow_unmatched:
        removed_seqids.add(seqid)
        flog.write(
            f"REMOVED\tline={line_no}\tseqid={seqid}"
            "\treason=allow_unmatched_seqids=true\n"
        )
        return "REMOVED"

    print(
        f"ERROR: Unmatched seqid '{seqid}' at line {line_no}. "
        "The GFF3 contains a sequence region that is not present in the NCBI "
        "assembly report.  Investigate the source of this sequence region. "
        "Set 'allow_unmatched_seqids: true' in config.yaml to remove it "
        "automatically instead of halting.",
        file=sys.stderr,
    )
    sys.exit(1)


main()
