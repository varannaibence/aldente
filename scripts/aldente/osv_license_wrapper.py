#!/usr/bin/env python3
"""PATH shim that enforces aldente's license allowlist before delegating to osv-scanner."""
import os
import sys


def fail(message):
    print("ALDENTE_OSV_LICENSE_ERROR aldente security: " + message, file=sys.stderr)
    sys.exit(2)


def bool_flag(args, name):
    flag = "--" + name
    for arg in args:
        if arg == flag:
            return True
        if arg.startswith(flag + "="):
            return arg.split("=", 1)[1].lower() not in {"0", "f", "false", "no"}
    return False


def license_values(args):
    return [arg.split("=", 1)[1] if "=" in arg else "" for arg in args if arg == "--licenses" or arg.startswith("--licenses=")]


def insertion_index(args):
    if args[:1] == ["scan"] and len(args) > 1 and args[1] in {"source", "image"}:
        return 2
    if args[:1] == ["scan"]:
        return 1
    return 0


def main():
    real = os.environ.get("ALDENTE_OSV_REAL", "")
    allowed = os.environ.get("ALDENTE_OSV_LICENSES", "")
    args = sys.argv[1:]
    if not real or not allowed:
        fail("OSV license wrapper is missing its target or allowlist")
    if bool_flag(args, "offline") or bool_flag(args, "offline-vulnerabilities"):
        fail("OSV offline scans cannot enforce [security].licenses")
    existing = license_values(args)
    if existing and any(value != allowed for value in existing):
        fail("[security].licenses conflicts with --licenses in the osv override")
    args = [arg for arg in args if arg != "--licenses" and not arg.startswith("--licenses=")]
    place = insertion_index(args)
    args = args[:place] + ["--licenses=" + allowed] + args[place:]
    os.execv(real, [real] + args)


if __name__ == "__main__":
    main()
