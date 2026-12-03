"""Receive a single curl Authorization config line from the local provider."""

import argparse
import re
import socket
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket_path")
    args = parser.parse_args()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(10)
            connection.connect(args.socket_path)
            with connection.makefile("rb") as stream:
                config = stream.read(550)
        if not re.fullmatch(rb'header = "Authorization: token [A-Za-z0-9_-]{1,256}:[A-Za-z0-9_-]{1,256}"\n', config):
            raise ValueError
        sys.stdout.buffer.write(config)
    except (OSError, ValueError):
        print("HIS API credentials unavailable", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
