"""A private document selection never authorizes external review."""
DOCUMENT_PREMISE_KIND = "document.categorical_premise"


def local_review_only(row):
    payload = row.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    return (row.get("kind") == DOCUMENT_PREMISE_KIND
            or payload.get("local_only") is True
            or payload.get("source") == "local_document")
