"""Receive a single curl Authorization config line from the local provider."""

import argparse
import re
import socket
import sys


AUTH_CONFIG = re.compile(
    rb'header = "Authorization: token ([A-Za-z0-9_-]{1,256}):([A-Za-z0-9_-]{1,256})"\n'
)


def read_credentials(socket_path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(10)
        connection.connect(socket_path)
        with connection.makefile("rb") as stream:
            config = stream.read(550)
    match = AUTH_CONFIG.fullmatch(config)
    if not match:
        raise ValueError("Invalid response from HIS credential provider")
    return match[1].decode("ascii"), match[2].decode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket_path")
    args = parser.parse_args()
    try:
        key, secret = read_credentials(args.socket_path)
        print(f'header = "Authorization: token {key}:{secret}"')
    except (OSError, ValueError):
        print("HIS API credentials unavailable", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
