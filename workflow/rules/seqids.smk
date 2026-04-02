"""
seqids.smk
──────────
Rules: sequence-ID reconciliation and final output generation.

check_fix_seqids
    Compares every seqid in the prepared GFF3 against the NCBI sequence report.
    Synonyms found in the following fields are mapped to the canonical INSDC
    accession for the supplied assembly type:

        • Sequence-Name   (sequenceName / sequence_name)
        • Assigned-Molecule (chrName / chr_name)
        • GenBank accession – canonical for GCA_* accessions
        • RefSeq  accession – canonical for GCF_* accessions

    Both ##sequence-region pragma lines and seqid (column 1) in feature lines
    are updated.  Original line order is preserved throughout.

    When allow_unmatched_seqids is false (default), any seqid that cannot be
    matched halts the pipeline immediately.  When true, features on unmatched
    regions are removed and logged.

generate_report
    Gzip-compresses the reconciled GFF3, then aggregates the validation log and
    the seqid change log into a single plain-text curator report.
"""


rule check_fix_seqids:
    input:
        gff3=rules.validate_gff3.output.prepared,
        report=rules.fetch_assembly_report.output.report,
    output:
        fixed=OUTDIR / "fixed" / f"{GFF3_STEM}.seqids_fixed.gff3",
        log=OUTDIR / "logs" / "seqid_changes.log",
    params:
        accession=ACCESSION,
        allow_unmatched=ALLOW_UNMATCHED,
    log:
        OUTDIR / "logs" / "check_fix_seqids.smk.log",
    conda:
        "../envs/python.yaml"
    script:
        "../scripts/check_fix_seqids.py"


rule generate_report:
    input:
        validation_log=rules.validate_gff3.output.log,
        seqid_log=rules.check_fix_seqids.output.log,
        fixed_gff3=rules.check_fix_seqids.output.fixed,
    output:
        final_gff3=OUTDIR / "final" / f"{GFF3_STEM}.final.gff3.gz",
        report=OUTDIR / "curator_report.txt",
    log:
        OUTDIR / "logs" / "generate_report.smk.log",
    conda:
        "../envs/python.yaml"
    script:
        "../scripts/generate_report.py"
