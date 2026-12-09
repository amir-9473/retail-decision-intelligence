#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
env_file=${RETAIL_DEPLOY_ENV_FILE:?Set RETAIL_DEPLOY_ENV_FILE to the production environment file}
project=${RETAIL_COMPOSE_PROJECT:-retail-decision}
compose_files=(-f "$root/compose.yaml" -f "$root/compose.production.yaml")
dashboard_path=

if [[ ${1:-} == --public-demo ]]; then
    compose_files+=(-f "$root/deploy/compose.public-demo.yaml")
    dashboard_path=/retail-intelligence
    shift
fi

compose() {
    docker compose --project-name "$project" --project-directory "$root" \
        --env-file "$env_file" "${compose_files[@]}" "$@"
}

verify() {
    local api dashboard
    local -a http=(curl --fail --silent --show-error --retry 10 --retry-delay 1 --retry-all-errors --max-time 5)
    api=$(compose port api 8000)
    dashboard=$(compose port dashboard 8501)
    "${http[@]}" "http://$api/health/live"
    "${http[@]}" "http://$api/health"
    "${http[@]}" "http://$dashboard$dashboard_path/_stcore/health"
}

case "${1:-}" in
    check)
        compose config --quiet
        ;;
    up)
        compose up -d --wait --wait-timeout 180
        verify
        ;;
    verify)
        verify
        ;;
    backup)
        output=${2:?Provide a new backup file path}
        umask 077
        tmp=$(mktemp -- "${output}.XXXXXX")
        trap 'rm -f -- "$tmp"' EXIT
        compose exec -T db sh -c 'exec pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$tmp"
        compose exec -T db pg_restore --list < "$tmp" > /dev/null
        ln -T -- "$tmp" "$output"
        ;;
    *)
        printf 'Usage: %s [--public-demo] check|up|verify|backup <new-backup-file>\n' "$0" >&2
        exit 2
        ;;
esac
