"""Install RoboDojo rest states (`robodojo_rest`) into a per-run copy of RAX's RoboDojo branch (jmy 2026-12-08).
Copies rest.py and rest_tool.py into services/robodojo/ and patches four files in place (each anchor must occur
exactly once), with arm V2's hooks (rest_tool.py: episode starts kept, the inner loop in status, the motion gate, the
operator's count in exploration evaluations), inert unless services/robodojo/drill.json sets their flags.
From prepare_rd.py (arm V2): `install_rest.install(rax)`; by hand: python3 install_rest.py <rax>.
"""
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PATCHES = [
    # simulator side: the rest_* operations; per-branch observation paths; the summary says how many restores
    ("services/robodojo/session.py",
     '        raise ValueError("Unsupported no-rollback operation: " + op)\n',
     '        if op.startswith("rest_"):  # jmy 12-08: rest states (services/robodojo/rest.py)\n'
     '            from services.robodojo.rest import dispatch as rest_dispatch\n'
     '            return rest_dispatch(self, op, data)\n'
     '        raise ValueError("Unsupported no-rollback operation: " + op)\n'),
    ("services/robodojo/session.py",
     'f"{self.episode_id}/observations/{self.step_id:06d}.npz"',
     'f"{self.episode_dir.relative_to(self.output)}/observations/{self.step_id:06d}.npz"'),
    ("services/robodojo/session.py",
     '                "no_rollback": True,\n            },\n        )\n',
     '                "no_rollback": getattr(self, "rests", None) is None or not self.rests.restores,\n'
     '                "rest": self.rests.summary() if getattr(self, "rests", None) else None,\n'
     '            },\n        )\n'),
    # MCP side: the tool, its handler and its steps in the performance cost
    ("services/robodojo/mcp_server.py",
     "from services.robodojo.action_validation import validate_motion_request\n",
     "from services.robodojo.action_validation import validate_motion_request\n"
     "from services.robodojo.rest_tool import keep_start, rest_cost, rest_status, rest_steps  # jmy 12-08\n"),
    ("services/robodojo/mcp_server.py",
     "    @staticmethod\n    def tool_definitions() -> list[dict[str, Any]]:\n",
     "    @staticmethod\n    def tool_definitions() -> list[dict[str, Any]]:\n"
     "        from services.robodojo.rest_tool import DEFINITION  # jmy 12-08\n"
     "        return RoboDojoMCP._native_tool_definitions() + [DEFINITION]\n\n"
     "    @staticmethod\n    def _native_tool_definitions() -> list[dict[str, Any]]:\n"),
    ("services/robodojo/mcp_server.py",
     '        raise ValueError(f"Unknown MCP tool: {name}")\n',
     '        if name == "robodojo_rest":  # jmy 12-08\n'
     '            from services.robodojo.rest_tool import call as rest_call\n'
     '            return rest_call(self, sim, arguments)\n'
     '        raise ValueError(f"Unknown MCP tool: {name}")\n'),
    ("services/robodojo/mcp_server.py",
     "            + current_steps,\n",
     "            + current_steps + rest_steps(self),\n            **rest_cost(self),\n"),
    # V2: each exploration episode's start is kept; status carries the inner loop
    ("services/robodojo/mcp_server.py",
     '            self._environment_spec = self._agent_environment_spec(setup)\n',
     '            self._environment_spec = self._agent_environment_spec(setup)\n'
     '            if not starting_formal:  # jmy 12-08 V2\n'
     '                keep_start(self, setup["seed"])\n'),
    ("services/robodojo/mcp_server.py",
     '                "artifact_storage": "service_managed_not_agent_accessible",\n            }, []\n'
     '        if name == "robodojo_pose_math":\n',
     '                "artifact_storage": "service_managed_not_agent_accessible",\n'
     '                **rest_status(self),  # jmy 12-08 V2\n            }, []\n'
     '        if name == "robodojo_pose_math":\n'),
    # harness: the tool is a robot tool that changes the scene; a restore voids the cached evaluation
    ("services/benchmarks.py",
     "'robodojo_execute_motion_plan', 'robodojo_fk_preview',\n",
     "'robodojo_execute_motion_plan', 'robodojo_fk_preview', 'robodojo_rest',\n"),
    ("services/benchmarks.py",
     "                            'robodojo_execute_motion_plan'}),\n",
     "                            'robodojo_execute_motion_plan', 'robodojo_rest'}),\n"),
    ("services/controller/backend.py",
     "        if name not in MUTATING or planning_only:\n",
     "        if name == 'robodojo_rest':  # jmy 12-08: a restore shows another scene at a step id seen before\n"
     "            self._evaluation = None\n"
     "        elif name in MUTATING and not planning_only:  # jmy 12-08 V2: the agent's motion waits for a due loop\n"
     "            from services.robodojo.rest_tool import motion_gate\n"
     "            motion_gate(name)\n"
     "        if name not in MUTATING or planning_only:\n"),
    ("services/controller/backend.py",
     '        evaluation = value["human_evaluation_request"]\n',
     '        from services.robodojo.rest_tool import with_progress  # jmy 12-08 V2: the operator\'s count\n'
     '        evaluation = with_progress(self.robot, value["human_evaluation_request"])\n'),
]


def install(rax):
    rax = Path(rax)
    for name in ("rest.py", "rest_tool.py"):
        shutil.copyfile(HERE / name, rax / "services/robodojo" / name)
    for relative, old, new in PATCHES:
        path = rax / relative
        text = path.read_text()
        assert text.count(old) == 1, (relative, old[:70])
        path.write_text(text.replace(old, new))


if __name__ == "__main__":
    install(sys.argv[1])
