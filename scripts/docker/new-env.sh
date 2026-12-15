#!/bin/sh
# Create .env from .env.example with a fresh random value for every CHANGE_ME (Linux, macOS,
# WSL or Git Bash). Does nothing if .env already exists. The values are never printed.
#   sh scripts/docker/new-env.sh
set -eu
cd "$(dirname "$0")/../.."
if [ -e .env ]; then
  echo ".env already exists; left unchanged."
  exit 0
fi
secret() {  # URL-safe random text from $1 random bytes
  head -c "$1" /dev/urandom | base64 | tr -d '\n=' | tr '+/' '-_'
}
fernet() {  # a Fernet key: 32 random bytes, URL-safe base64 with padding (44 characters)
  head -c 32 /dev/urandom | base64 | tr -d '\n' | tr '+/' '-_'
}
umask 077
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    APP_ENCRYPTION_KEY=CHANGE_ME*) printf 'APP_ENCRYPTION_KEY=%s\n' "$(fernet)" ;;
    *CHANGE_ME*) printf '%s\n' "$(printf '%s' "$line" | sed "s/CHANGE_ME/$(secret 24)/")" ;;
    *) printf '%s\n' "$line" ;;
  esac
done < .env.example > .env
echo "Created .env with new random secrets."
