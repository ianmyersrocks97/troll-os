"""Install the pinned separate local CLI from a pre-fetched, verified release cache."""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scaffold.creative.sculta.admission import provision, lock


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cache", type=Path)
    ap.add_argument("--target", choices=tuple(lock()["platforms"]), required=True)
    args = ap.parse_args()
    print(provision(args.cache, args.target))


if __name__ == "__main__":
    main()
