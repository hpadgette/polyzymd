"""Regression test suite for PolyzyMD refactors.

These tests capture numeric outputs of scientifically sensitive functions
to golden JSON files under ``tests/regression/golden/``. They are the
safety net for refactors that could silently change results, such as the
pymbar migration (B1) and the Template Method base-class ports (B3/B4).

Run mode
--------
By default, tests **compare** the current outputs to the stored golden
values and fail on any disagreement.

To refresh the golden values (e.g. after a deliberate algorithmic change
that has been reviewed and accepted), set the environment variable::

    POLYZYMD_UPDATE_GOLDEN=1 pixi run -e build pytest tests/regression/ -v

Every golden update MUST be committed with a message that explains the
numerical delta and its scientific justification.
"""
