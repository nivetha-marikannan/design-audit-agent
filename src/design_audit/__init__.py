"""Design Audit Agent — autonomous UI/UX & accessibility reviewer for screenshots.

The agent treats the LLM as an unreliable witness: it *proposes* findings, but
every measurable claim (contrast, spacing, alignment) is verified against the
actual pixels before it reaches the user. The LLM describes; the math decides.
"""

__version__ = "1.0.0"
