import json
from backend.app.sessions.manager import global_session_manager

sess_id = "sess_ud02wcj2"
spec_sess = global_session_manager.get_active_specialist_session(sess_id)
print("Specialist Session:", spec_sess.session_id if spec_sess else "None")
if spec_sess:
    print("Agent:", spec_sess.agent_key)
    print("Task Objective:", spec_sess.task_objective)
    print("Latest Findings:", json.dumps(spec_sess.latest_findings, indent=2))
    print("Tool History Count:", len(spec_sess.tool_history))
    for t in spec_sess.tool_history:
        print(f"  Tool: {t.tool_name} | Timestamp: {t.timestamp}")
        print("  Result:", json.dumps(t.result, indent=2, default=str))

trajs = global_session_manager.trajectories.get(sess_id, [])
print("\nTrajectory Events Count:", len(trajs))
for ev in trajs:
    print(f"[{ev.timestamp}] agent: {ev.agent_key} | event: {ev.event_type} | input: {ev.user_input}")
    if ev.tool_outputs:
        print("  tool_outputs:", json.dumps(ev.tool_outputs, indent=2, default=str))
