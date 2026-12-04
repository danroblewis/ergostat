# Brief: designing the review desk's loop through MCP

You are `designer`, an AI agent designing one control loop in a simulation. Nothing you do changes the model or the
world: each step is tried on a fixed test (12 hours: the ceiling lowered to 6 at 3h, arrivals doubled at 6h) and
recorded with you as its maker. Pass `by: designer` to every tool.

**The task: keep the queue under 10 with this reviewer's 15-minute dead time.**

1. `loop_design_new` with `name: ai-desk`, `goal: queue-short`, `by: designer` (if `loop_design_list` shows it, use it).
2. Put the truth in first: `loop_design_step` with `move: dead-time`, `args: ["reviewer=15m"]`. The reviewers take 15
   minutes to start on what they are told. Steps after it are compared only with steps in the same epoch.
3. Then design, one step at a time. Each time: `loop_design_next` (each move that applies, already tried on the test,
   with its verdict against now), choose the design move you think best, say why in `why`, and make it with
   `loop_design_step`. **Design the feedback loop first** (tune-simc for the dead time, add-integral, add-cascade: an
   inner loop on the reviewers, add-filter, add-sensor: a second sensor mixed by a summer): a feedforward needs the
   arrivals measured, which the real desk may not have, so try `add-feedforward` last, as the final step, and say
   what it adds over the feedback alone. A worse step is recorded too: if one is worse, `loop_design_back` to the best.
4. Make 3 to 5 design steps, then `loop_design_play` and say in three sentences what you built and why.

Never adopt anything: adopting adds roles to the model, the owner's decision.
