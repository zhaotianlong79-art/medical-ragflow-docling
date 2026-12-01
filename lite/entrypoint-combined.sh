#!/bin/bash
set -eu

parser_pid=
ragflow_pid=
cleanup() {
    trap - EXIT
    if [[ -n "$ragflow_pid" ]]; then kill -TERM "$ragflow_pid" 2>/dev/null || true; fi
    if [[ -n "$parser_pid" ]]; then kill -TERM "$parser_pid" 2>/dev/null || true; fi
    wait || true
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

python3.12 -m uvicorn app:app --app-dir /opt/docling-lite --host 127.0.0.1 --port 5001 &
parser_pid=$!
for attempt in {1..30}; do
    if curl --fail --silent http://127.0.0.1:5001/ready >/dev/null; then
        break
    fi
    kill -0 "$parser_pid"
    sleep 1
done
curl --fail --silent http://127.0.0.1:5001/ready >/dev/null

./entrypoint.sh "$@" &
ragflow_pid=$!
wait -n "$parser_pid" "$ragflow_pid"
