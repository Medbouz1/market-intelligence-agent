"""Quantitative engine (layer 2): the ``quant`` block of an edition, computed by code alone.

Pure and deterministic: no network, no AI, nothing after the cutoff of the edition. Definitions, formulas and
limits: docs/METHODE_QUANT.md; thresholds: ``[quant]`` of the configuration.
"""
from .block import SUB_BLOCKS, build, compute

__all__ = ["SUB_BLOCKS", "build", "compute"]
