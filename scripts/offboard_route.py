import argparse
import sys

from scripts.offboard_criteria import (
    USAGE_PATH, classify_vendor, find_vendor, format_route, load_usage, names_for,
)

EXAMPLE = "example: python3 -m scripts.offboard_route --vendor lumen-notes"


def show(vendor_key, usage, playback):
    as_of, vendors = load_usage(usage)
    vendor = find_vendor(vendors, vendor_key)
    result = classify_vendor(vendor, as_of)
    print(format_route(vendor, result, names_for(vendor, result)))
    if playback:
        print("nothing recorded")
    return 0


def main(argv):
    parser = argparse.ArgumentParser(description="Show the offboarding recommendation and route for one vendor.")
    parser.add_argument("--usage", default=str(USAGE_PATH), help="usage JSON with as_of and vendors")
    parser.add_argument("--vendor", help="vendor id, request id, or name")
    parser.add_argument("--play", action="store_true", help="play the packet back and record nothing")
    args = parser.parse_args(argv)
    if not args.vendor:
        print(f"--vendor is required\n{EXAMPLE}", file=sys.stderr)
        return 2
    try:
        return show(args.vendor, args.usage, args.play)
    except KeyError:
        print(f"no vendor {args.vendor}\n{EXAMPLE}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(f"cannot route: {error}\n{EXAMPLE}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
