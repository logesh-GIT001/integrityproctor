#!/bin/bash
# Installs what is missing, then runs the backend and frontend for local use.
set -e
cd "$(dirname "$0")"

if [ -f .env ]; then
  set -a
  source .env
  set +a
fi

if [ "${#ADMIN_PASSWORD}" -lt 12 ]; then
  echo "Set ADMIN_PASSWORD (12+ characters) first: copy .env.example to .env and edit it."
  exit 1
fi

for port in 3000 8000; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    echo "Port $port is already in use. Stop that program and try again."
    exit 1
  fi
done

if [ ! -x backend/venv/bin/python ]; then
  echo "Creating the Python environment..."
  python3 -m venv backend/venv
fi
backend/venv/bin/python -m pip install -q -r backend/requirements.txt
[ -d frontend/node_modules ] || (cd frontend && npm ci)

trap 'kill $(jobs -p) 2>/dev/null' EXIT
(cd backend && exec venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000) &
(cd frontend && exec node node_modules/next/dist/bin/next dev --webpack -p 3000) &

echo
echo "Candidate portal: http://localhost:3000"
echo "HR dashboard:     http://localhost:3000/dashboard"
echo "Press Ctrl+C to stop."
wait
