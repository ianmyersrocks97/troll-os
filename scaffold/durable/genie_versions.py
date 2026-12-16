"""Reviewed Windows DBOS compatibility. The Linux application uses its own release ID."""

# The W28-REC patch checks identity before launch and adds a scope guard.
# Step names, order, arguments, persisted values, delivery and recipe bindings are unchanged.
# Only the exact LF-normalized controller, workflow and document adapter build below
# may share the previous DBOS identity. Future revisions default to their own digest.
REVIEWED_BUILD = "a900c1640a0fc7bca195083ee482644be46bc911f3aa74d0c9b3cfbdfadedace"
RECOVERY_VERSION = "b262ce80e879b3d187d669695bd8ebee7dd323b0fc70558deab04470294c1c17"


def application(build):
    return RECOVERY_VERSION if build == REVIEWED_BUILD else build
