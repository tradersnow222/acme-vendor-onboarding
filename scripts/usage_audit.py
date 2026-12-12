import argparse
import sys

from scripts.approvals import load_config
from scripts.offboard_criteria import USAGE_PATH, format_audit, load_usage, rank_vendors

EXAMPLE = "example: python3 -m scripts.usage_audit --usage data/samples/offboard/usage.json"


def main(argv):
    parser = argparse.ArgumentParser(
        description="Rank dormant and underused paid vendors by recoverable annual savings.")
    parser.add_argument("--usage", default=str(USAGE_PATH), help="usage JSON with as_of and vendors")
    args = parser.parse_args(argv)
    try:
        as_of, vendors = load_usage(args.usage)
    except (OSError, ValueError, KeyError) as error:
        print(f"cannot read usage: {error}\n{EXAMPLE}", file=sys.stderr)
        return 2
    print(format_audit(load_config()["company_name"], as_of, rank_vendors(vendors, as_of)), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
