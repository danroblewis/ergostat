"""The work simulator's engine: one clock, one recording format, one canary scan, one scorer, one truth file.

The modules (``package``, ``pr``, ``calendar``) are worlds on this engine; README.md beside this folder says how to run
them. Standard library only. Nothing here reads the wall clock for the world's time, and nothing here writes a
document's text into a recording: references and hashes only, and the canary scan proves it on every run.
"""
