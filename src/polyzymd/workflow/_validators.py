"""Shell-injection validators for SLURM script interpolation.

This module is the single source of truth for validating user-provided
values before they are interpolated into bash scripts submitted via
``sbatch``.  Historically, four overlapping validators lived next to
their callers (``slurm.py`` and ``analysis_slurm.py``) with drifted
allow-sets and two different strategies (regex allow-list vs token
deny-list).  They are consolidated here so every SLURM script
generator uses identical semantics.

Design
------
All validators follow a **whitelist** approach: characters not explicitly
permitted are rejected.  Deny-lists were proven error-prone in the prior
implementation (missed ``\\x00``, backslashes, newline-only attacks).

Four specialised patterns are exposed because SLURM fields genuinely
differ in what they must accept:

- ``script`` — generic scalars (partition, time_limit, memory, paths,
  email, qos, account, mail_type).  Permits ``._/,:\\-@%=+`` and space.
- ``constraint`` — adds ``|`` and ``&`` for boolean constraint
  expressions such as ``"A40|A100"``.
- ``nodelist`` — adds ``,[]`` for SLURM hostlist bracket syntax.
- ``gpu_type`` — strictest; alphanumerics, dots, underscores, hyphens.

An additional length cap (128 chars) and whitespace-inside-value check
apply to the ``script`` kind only, mirroring the prior
``_sanitize_slurm_value`` behaviour.
"""

from __future__ import annotations

import re
from typing import Literal

__all__ = [
    "safe_sbatch_value",
    "validate_script_value",
    "validate_constraint_value",
    "validate_nodelist_value",
    "validate_gpu_type_value",
]

ValidatorKind = Literal["script", "constraint", "nodelist", "gpu_type"]

# Character whitelists.  Comments document the shell metacharacters
# deliberately excluded from each:   ; | & $ ` ( ) { } < > ' " \ !
_SAFE_SCRIPT_VALUE = re.compile(r"^[A-Za-z0-9._/,:\-@%=+ ]+$")
_SAFE_CONSTRAINT_VALUE = re.compile(r"^[A-Za-z0-9._\-|&]+$")
_SAFE_NODELIST_VALUE = re.compile(r"^[A-Za-z0-9._,\-\[\]]+$")
_SAFE_GPU_TYPE_VALUE = re.compile(r"^[A-Za-z0-9._\-]+$")

_PATTERNS: dict[str, tuple[re.Pattern[str], str]] = {
    "script": (
        _SAFE_SCRIPT_VALUE,
        "Only alphanumerics and -_./:,@%=+ are allowed.",
    ),
    "constraint": (
        _SAFE_CONSTRAINT_VALUE,
        "Only alphanumerics, hyphens, dots, underscores, | (OR), and & (AND) are allowed.",
    ),
    "nodelist": (
        _SAFE_NODELIST_VALUE,
        "Only alphanumeric, '.', '_', '-', ',', '[', ']' are allowed.",
    ),
    "gpu_type": (
        _SAFE_GPU_TYPE_VALUE,
        "Only alphanumeric, '.', '_', '-' are allowed.",
    ),
}

_MAX_SCRIPT_VALUE_LENGTH = 128


def safe_sbatch_value(
    value: str,
    field_name: str,
    *,
    kind: ValidatorKind = "script",
) -> str:
    """Validate ``value`` for safe interpolation into a SLURM script.

    Parameters
    ----------
    value
        The user-provided value.  Empty strings are accepted as-is
        (callers should gate on truthiness before validating optional
        fields).
    field_name
        Human-readable name used in the ``ValueError`` message.
    kind
        Which field-type whitelist to apply.  Defaults to ``"script"``,
        which additionally enforces a 128-character limit and rejects
        internal whitespace.

    Returns
    -------
    str
        ``value`` unchanged.

    Raises
    ------
    ValueError
        If ``value`` contains characters not permitted for ``kind`` or
        (for ``kind="script"``) exceeds the length/whitespace limits.
    """
    if not value:
        return value

    if kind == "script":
        if len(value) > _MAX_SCRIPT_VALUE_LENGTH:
            raise ValueError(
                f"SLURM script field '{field_name}' exceeds "
                f"{_MAX_SCRIPT_VALUE_LENGTH} characters: {value!r}"
            )
        # Tab/newline/other whitespace is rejected by the regex below
        # (only space is permitted), so no extra check is needed here.

    pattern, rule_text = _PATTERNS[kind]
    if not pattern.match(value):
        label = "SLURM constraint field" if kind == "constraint" else field_name
        prefix = (
            f"SLURM script field '{field_name}'"
            if kind == "script"
            else f"{label} '{field_name}'"
            if kind == "constraint"
            else f"{field_name}"
        )
        raise ValueError(f"{prefix} contains unsafe characters: {value!r}. {rule_text}")

    return value


# Backwards-compatible named wrappers.  The historical callers in
# ``slurm.py`` and ``analysis_slurm.py`` used underscore-private names;
# these drop the leading underscore to signal the public contract.  Old
# names remain re-exported from their source modules for one release.


def validate_script_value(value: str, field_name: str) -> str:
    """Whitelist validator for generic SLURM scalar fields."""
    return safe_sbatch_value(value, field_name, kind="script")


def validate_constraint_value(value: str, field_name: str) -> str:
    """Whitelist validator for SLURM ``--constraint`` expressions."""
    return safe_sbatch_value(value, field_name, kind="constraint")


def validate_nodelist_value(value: str, field_name: str = "nodelist") -> str:
    """Whitelist validator for SLURM nodelists (supports bracket hostlists)."""
    return safe_sbatch_value(value, field_name, kind="nodelist")


def validate_gpu_type_value(value: str, field_name: str = "gpu_type") -> str:
    """Whitelist validator for SLURM GPU type strings (``--gres=gpu:<type>``)."""
    return safe_sbatch_value(value, field_name, kind="gpu_type")
