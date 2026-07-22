
#!/usr/bin/env bash
# Single-command entrypoints for the whole system.
set -e

case "$1" in
  ""|pipeline)
    python3 main.py --data-dir data --out outputs
    ;;
  api)
    uvicorn src.api:app --host 0.0.0.0 --port 8000
    ;;
  test)
    pytest tests/ -v
    ;;
  *)
    echo "Usage: ./run.sh [pipeline|api|test]"
    exit 1
    ;;
esac
