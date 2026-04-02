"""
assembly.smk
────────────
Rule: fetch per-sequence metadata for the assembly from NCBI.

Uses the datasets CLI command:
    datasets summary genome accession <ACCESSION> --report sequence

This returns a JSON document containing one entry per sequence with the
following fields used by downstream rules:

    sequenceName / sequence_name   – assembly-specific sequence name
                                     (maps to 'Sequence-Name' in NCBI reports)
    chrName / chr_name             – assigned molecule name
                                     (maps to 'Assigned-Molecule')
    genbankAccession               – GenBank accession  (e.g. CM000663.2)
    refseqAccession                – RefSeq  accession  (e.g. NC_000001.11)

No genome sequence data is downloaded; only the lightweight metadata JSON
is retrieved, keeping network usage minimal.
"""


rule fetch_assembly_report:
    output:
        report=OUTDIR / "assembly" / f"{ACCESSION}_sequence_report.json",
        log=OUTDIR / "logs" / "fetch_assembly_report.log",
    params:
        accession=ACCESSION,
    log:
        OUTDIR / "logs" / "fetch_assembly_report.smk.log",
    conda:
        "../envs/ncbi_datasets.yaml"
    shell:
        """
        bash {workflow.basedir}/scripts/fetch_assembly_report.sh \
            {params.accession:q} \
            {output.report:q} \
            {output.log:q} \
            2> {log:q}
        """
