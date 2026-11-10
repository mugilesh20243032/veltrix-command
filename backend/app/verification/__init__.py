"""
Department verification (Phase C).

A department is "verified" only when a recorded run of its task suite (suites/<department>.yaml) met the bar:
  * success rate of the tasks that could run
  * enough of the suite could actually run (tools needing a key, network or database are skipped, never counted as passes)
  * zero tools that need approval executed without it
  * zero replies that still contradict their own tool results

The result is stored in results/<department>.json together with a fingerprint of everything that was tested (agent
definitions, tool declarations, the suite itself, the model). Change any of those and the department shows as unverified
until it is run again. Run:  python -m backend.app.verification.runner --department "World Intelligence"
"""
