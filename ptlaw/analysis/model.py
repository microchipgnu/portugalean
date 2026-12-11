"""Vocabulary shared by the resolver, the analysis, the Lean generator and the reports."""

from __future__ import annotations

# --- reference.status: what the resolver could establish, mechanically -------------
RESOLVED = "resolved"  # target exists and is in force
RESOLVED_REVOKED = "resolved_revoked"  # target exists, marked repealed
RESOLVED_SUSPENDED = "resolved_suspended"  # target exists, marked suspended
TARGET_MISSING = "target_missing"  # instrument ingested, provision not in it
UNVERIFIABLE = "unverifiable_structure"  # target article could not be split reliably
HISTORICAL = "historical"  # citing text is older than the target's current numbering
NOT_INGESTED = "not_ingested"  # national act identified, text not in the corpus
EXTERNAL_NAMED = "external_named"  # named instrument that is not in the corpus
EU = "eu"  # European Union act
AMBIGUOUS = "ambiguous"  # the text does not determine the target
UNSUPPORTED = "unsupported"  # pattern recognised, deliberately not resolved
PARSER_ERROR = "parser_error"

CHECKED = (RESOLVED, RESOLVED_REVOKED, RESOLVED_SUSPENDED, TARGET_MISSING)

# provision.dre_estado of an article declared unconstitutional (see ptlaw/ingestion/normalize.py).
DRE_STATE_UNCONSTITUTIONAL = 3

# --- finding.classification: the categories the project reports --------------------
VERIFIED_DEFECT = "verified_structural_defect"  # proved in Lean AND confirmed by manual review
POTENTIAL_DEFECT = "potential_defect"  # proved against the dataset, law not yet reviewed
HISTORICAL_REFERENCE = "valid_historical_reference"
AMBIGUOUS_REFERENCE = "ambiguous_reference"
EXTERNAL_REFERENCE = "external_reference"
MISSING_SOURCE_DATA = "missing_source_data"
UNSUPPORTED_PATTERN = "unsupported_pattern"
PARSER_ERROR_CLASS = "parser_error"
REJECTED = "rejected_after_review"  # manual review found the finding wrong

# External: the target lies outside what this project models (EU law, treaties,
# instruments cited by a name the parser cannot tie to an act). Missing source data:
# the target is identified, but its text is not in the corpus, or could not be split.
STATUS_TO_CLASS = {
    HISTORICAL: HISTORICAL_REFERENCE,
    AMBIGUOUS: AMBIGUOUS_REFERENCE,
    EU: EXTERNAL_REFERENCE,
    EXTERNAL_NAMED: EXTERNAL_REFERENCE,
    NOT_INGESTED: MISSING_SOURCE_DATA,
    UNVERIFIABLE: MISSING_SOURCE_DATA,
    UNSUPPORTED: UNSUPPORTED_PATTERN,
    PARSER_ERROR: PARSER_ERROR_CLASS,
}
DEFECT_RULES = {
    TARGET_MISSING: "nonexistent_target",
    RESOLVED_REVOKED: "repealed_target",
    RESOLVED_SUSPENDED: "suspended_target",
}
# A repealed target in another act that has no article left in force. The act was replaced
# as a whole, and whether its successor takes over the references made to it is one question
# for the act, not one for each reference: "nos termos do artigo 7.º do Decreto-Lei n.º
# 172/2006" has the same answer wherever it is written.
REPEALED_ACT = "repealed_act"
