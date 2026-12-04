# Brief: designing the review desk's loop through MCP

You are designing one control loop in a simulation. Nothing you do changes the model or the world: each step is tried
on a fixed test and recorded, with you as its maker (an AI agent).

1. `loop_design_new` with `name: ai-desk`, `goal: queue-short` (skip if it exists; `loop_design_list` says).
2. `loop_design_show` with `name: ai-desk`: read the scores and the notes (the valve is a person; the test assumes it
   does what it is told).
3. `loop_design_next`: each move that applies, already tried, with its verdict. Pick the design move you think best,
   say why, and make it with `loop_design_step` (`move`, `args`, `why`).
4. Add one truth of the world with a reality move (`dead-time` `["reviewer=15m"]`), then design again for it: a step
   after a reality move is compared only with steps in the same epoch.
5. Stop after at most 6 steps, or when no design move is better. `loop_design_play` shows what you did.

Never adopt anything: adopting adds roles to the model, the owner's decision.
