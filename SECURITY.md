# Security model

- **Admin area:** every HR endpoint needs a session from `POST /auth/login`. The password is set with `ADMIN_PASSWORD` on the server. Without it, the admin area stays locked.
- **Candidates:** the random invite code is the key to one exam. It gives no access to scores, answers, other candidates or media.
- **Candidate code:** never runs inside the backend. It is graded on an isolated Piston server (`CODE_RUNNER_URL`), or marked by a reviewer.
- **Snapshots and audio:** private, and served through signed links that expire within two hours.

Known limits: face, gaze and tab checks run in the candidate's browser, so a skilled candidate can tamper with them. Treat the trust score as a signal for a human reviewer, not as proof.
