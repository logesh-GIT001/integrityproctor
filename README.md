# Integrity Proctor

An AI-assisted proctor for remote exams and hiring tests. Face, gaze and phone checks run in the candidate's browser. Each incident lowers a trust score, and an LLM can write a summary for the reviewer.

**Stack:** Next.js, TypeScript, MediaPipe, FastAPI, SQLAlchemy (SQLite or PostgreSQL), Docker

## Run it

You need Python 3.10+ and Node.js 20.9+.

```bash
git clone https://github.com/logesh-GIT001/integrityproctor.git
cd integrityproctor
cp .env.example .env    # then set ADMIN_PASSWORD (12+ characters)
./start.sh
```

- Candidate portal: http://localhost:3000
- HR dashboard: http://localhost:3000/dashboard

With Docker, set `ADMIN_PASSWORD` and `SECRET_KEY` in `.env`, then run `docker compose up --build`.

## Use it

1. Sign in to the HR dashboard and invite a candidate.
2. Send them the invite link. It works for that one exam only.
3. Review their answers, incidents and snapshots in the dashboard.

Coding answers are never run on the server. Mark them by hand, or set `CODE_RUNNER_URL` to an isolated [Piston](https://github.com/engineer-man/piston) server.

To run without a camera while developing, start with `NEXT_PUBLIC_ALLOW_CAMERA_BYPASS=true`.

## Test it

```bash
backend/venv/bin/python -m pip install pytest
backend/venv/bin/python -m pytest backend/tests
```

See [SECURITY.md](SECURITY.md) for the security model and its limits, and [free_hosting_guide.md](free_hosting_guide.md) for hosting.
