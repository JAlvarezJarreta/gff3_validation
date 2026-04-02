"""
common.smk
──────────
Shared setup: Snakemake version guard, config validation, and derived
variables used by all other rule files.
"""

from pathlib import Path
from snakemake.utils import validate, min_version

min_version("8.0")

# ── Validate configuration against JSON schema ────────────────────────────────
validate(config, schema="../schemas/config.schema.yaml")

# ── Derived variables ─────────────────────────────────────────────────────────

# Strip all known GFF3/gzip suffixes from the input filename to obtain a clean
# stem that is reused as a prefix for all output files.
#   examples:  my_annotation.gff3.gz → my_annotation
#              Homo_sapiens.GRCh38.gff3 → Homo_sapiens.GRCh38
_gff3_name = Path(config["gff3"]).name
GFF3_STEM = _gff3_name
for _sfx in (".gz", ".gff3", ".gff"):
    if GFF3_STEM.endswith(_sfx):
        GFF3_STEM = GFF3_STEM[: -len(_sfx)]

# Output root directory (Path object so / operator works for sub-paths).
OUTDIR = Path(config["outdir"])

# Assembly accession as supplied by the user.
ACCESSION = config["assembly_accession"]

# Whether to remove features on unmatched sequence regions (True) or halt (False).
ALLOW_UNMATCHED = config.get("allow_unmatched_seqids", False)
