"""
validate.smk
────────────
Rule: validate and (if necessary) repair the input GFF3 with genometools.

Two sub-steps are executed by validate_repair_gff3.sh:

  1. gt gff3validator
     Strict format check.  Produces a human-readable log.  If this passes,
     the original file is used as-is for downstream steps.

  2. gt gff3 -tidy -retainids   (only when step 1 fails)
     Structural repair without coordinate reordering:
       -tidy      fixes missing/malformed pragmas, duplicate IDs, and other
                  common structural problems.
       -retainids preserves all existing ID and Parent attribute values.
     The repaired file is then re-validated (another gt gff3validator pass).

The rule fails and halts the pipeline if the file cannot be repaired.
The prepared GFF3 (original or repaired, always uncompressed) is passed
to every downstream rule via rules.validate_gff3.output.prepared.
"""


rule validate_gff3:
    input:
        gff3=config["gff3"],
    output:
        # The prepared GFF3 is always uncompressed so downstream rules can
        # read it line-by-line without decompression overhead.
        prepared=OUTDIR / "prepared" / f"{GFF3_STEM}.prepared.gff3",
        # Human-readable log written by the shell script (not Snakemake's log).
        log=OUTDIR / "logs" / "validation.log",
    log:
        # Snakemake captures the rule's own stdout/stderr here.
        OUTDIR / "logs" / "validate_gff3.smk.log",
    conda:
        "../envs/genometools.yaml"
    shell:
        """
        bash {workflow.basedir}/scripts/validate_repair_gff3.sh \
            {input.gff3:q} \
            {output.prepared:q} \
            {output.log:q} \
            2> {log:q}
        """
