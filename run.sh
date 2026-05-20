#!/usr/bin/env bash
# servicenow-mcp control script. No docs needed: run `./run.sh help`.
set -euo pipefail

cd "$(dirname "$0")"

if ! command -v docker &>/dev/null; then
  echo "error: docker not installed or not on PATH" >&2
  exit 1
fi

# detect docker compose v2 ('docker compose') vs v1 ('docker-compose')
if docker compose version &>/dev/null; then
  DC=(docker compose)
elif command -v docker-compose &>/dev/null; then
  DC=(docker-compose)
else
  echo "error: docker compose plugin not found" >&2
  exit 1
fi

ensure_env() {
  if [[ ! -f .env ]]; then
    cp .env.example .env
    echo "Created .env from .env.example."
    echo "Edit .env with your ServiceNow credentials, then re-run: ./run.sh up" >&2
    exit 1
  fi
}

cmd="${1:-up}"

case "$cmd" in
  up|start)
    ensure_env
    "${DC[@]}" up -d --build
    sleep 2
    "${DC[@]}" ps
    echo
    echo "  Tail logs:        ./run.sh logs"
    echo "  Test auth+fetch:  ./run.sh test"
    echo "  Stop:             ./run.sh down"
    ;;
  down|stop)
    "${DC[@]}" down
    ;;
  restart)
    ensure_env
    "${DC[@]}" restart
    ;;
  rebuild)
    ensure_env
    "${DC[@]}" up -d --build --force-recreate
    ;;
  logs)
    "${DC[@]}" logs -f
    ;;
  status|ps)
    "${DC[@]}" ps
    ;;
  shell)
    "${DC[@]}" exec servicenow-mcp /bin/bash
    ;;
  test|test-conn)
    ensure_env
    "${DC[@]}" exec servicenow-mcp python -m servicenow_mcp.test_connection
    ;;
  config|env)
    ensure_env
    echo "Current .env (secrets masked):"
    sed -E 's/(SECRET|PASSWORD)=.+/\1=***/' .env
    ;;
  help|--help|-h)
    cat <<USAGE
servicenow-mcp control

  ./run.sh up         start the container (builds image if needed)
  ./run.sh down       stop and remove the container
  ./run.sh restart    restart the container
  ./run.sh rebuild    force rebuild and recreate the container
  ./run.sh logs       tail container logs
  ./run.sh status     show container status
  ./run.sh shell      open a bash shell inside the container
  ./run.sh test       run a connection test against ServiceNow
  ./run.sh config     show current .env values (secrets masked)
  ./run.sh help       this message

First run: ./run.sh up will create a .env from .env.example and exit;
fill in your ServiceNow credentials and run again.
USAGE
    ;;
  *)
    echo "unknown command: $cmd" >&2
    echo "run: ./run.sh help" >&2
    exit 1
    ;;
esac
