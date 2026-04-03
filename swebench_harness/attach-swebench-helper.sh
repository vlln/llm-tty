#!/usr/bin/env sh
set -eu

helper_name="$(basename "$0")"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"

if [ "$helper_name" = "escape" ]; then
  if [ "$#" -eq 0 ]; then
    echo "usage: escape <summary>" >&2
    exit 2
  fi
  message="__LLM_TTY_ESCAPE__"
else
  if [ "$#" -eq 0 ]; then
    echo "usage: tell <message>" >&2
    exit 2
  fi
  message="$*"
fi

if command -v python3 >/dev/null 2>&1; then
  exec python3 -c 'import sys, urllib.parse, urllib.request; url=sys.argv[1]; message=sys.argv[2]; body=urllib.parse.urlencode({"tell": message}).encode("utf-8"); response=urllib.request.urlopen(urllib.request.Request(url, data=body, method="POST")); sys.stdout.buffer.write(response.read())' "$tell_url" "$message"
fi

if command -v curl >/dev/null 2>&1; then
  exec curl --fail --silent --show-error -X POST "$tell_url" --data-urlencode "tell=$message"
fi

echo "tell helper requires curl or python3" >&2
exit 127
