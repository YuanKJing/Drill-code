# S1 program (template)

Entry `controller.py:main(ctx)` runs `runtime.py` on the parts in this folder: `ground.py` (`LOCATORS`: where each
object is, from your own observations), `spec.json` (objects, subgoals and the checks of `verify.py` `CHECKS` they
use, success), `primitives.py` (`PRIMITIVES`: one robot effect each), `strategy.json` (the ordered phases) and
`params.json` (every number as `{value, range, std}`); `obs.py` decodes `robodojo_observe` replies (RoboDojo, both arms of the ARX X5).

A phase is one step of `strategy.json`: `id`, `primitive`, `args` (`$param`, `@object`), `subgoal` (its outcome
check); optional `gate` (a check before its motion), `search` + `recover` (bounded retries, RETRY.md), `on_fail`
(`abort` or `goto:<id>`), `hard: true`, `rest_after` (the end of this phase is a rest boundary). The runtime prints
one `S1LOG` line per event and returns a summary (first failed subgoal, passed subgoals, retries). A program run in
parts carries its own state between segments (`memory/run_mem.pkl`, kept with each stored rest state).
