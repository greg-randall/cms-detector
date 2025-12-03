#!/usr/bin/env python3
import builtwith
import sys
import json
import os
from contextlib import redirect_stdout, redirect_stderr

def main():
    if len(sys.argv) < 2:
        print("{}")
        return

    url = sys.argv[1]
    result = {}

    # Suppress noise from builtwith (which prints errors to stdout/stderr)
    try:
        with open(os.devnull, 'w') as fnull:
            with redirect_stdout(fnull), redirect_stderr(fnull):
                try:
                    result = builtwith.parse(url)
                except Exception:
                    result = {}
    except Exception:
        # Fallback if redirection fails for some reason
        pass

    print(json.dumps(result))

if __name__ == "__main__":
    main()
