"""Candidates drafted for a role (docs/proposals/role-decomposition.md §2, *Drafting a candidate at every rung*; the
owner, 2026-12-01: "It should draft a replacement for AI by itself, and it should shadow").

- ``rule.py``: a rule distilled from the role's kept runs with no AI (a lookup or a threshold on one or two input
  fields that reproduces at least 95% of them), kept as data (``drafted/ROLE.rule.json``) run by ergostat's own
  runner;
- ``program.py``: a short Python program written by modelling's AI tier from the role's prompt and its kept runs,
  replayed sandboxed on every kept input before it is offered, kept as ``drafted/ROLE.py`` and run sandboxed
  (``boxed.py``);
- ``replay.py``: a candidate run on the role's kept inputs, its effects compared with what the role made;
- ``offer.py``: a drafted candidate offered to the owner (an Inbox decision, kind ``ladder``), and written on their
  yes (or by policy under ``accept: all``) as a block of its own with ``moving: {to: CANDIDATE, phase: shadow}`` on the
  role;
- ``run.py``: the role drafter, the modelling template's ``role-drafter`` block (``ladder: draft``)."""
