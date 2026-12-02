#!/bin/sh
set -e

check_data_writable() {
    data="${CURRICULOOM_DATA:-/data}"
    if [ -d "$data" ] && [ ! -w "$data" ]; then
        echo "curriculoom: $data is not writable by the container user (uid 1000). On the host run: chown 1000:1000 data   (or use a named volume instead of ./data)" >&2
        exit 1
    fi
}

case "$1" in
    validate|index|snapshot)
        check_data_writable
        exec python3 -m app.cli "$@"
        ;;
    list|verify|export|export-all|source)
        exec python3 -m app.cli "$@"
        ;;
    uvicorn)
        check_data_writable
        shift
        exec python3 -m app.serve "$@"
        ;;
    *)
        exec "$@"
        ;;
esac
