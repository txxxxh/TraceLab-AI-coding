import argparse
import json
from pathlib import Path
from .engine import execute


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("query")
    parser.add_argument("tables")
    args = parser.parse_args()
    try:
        result = execute(Path(args.query).read_text(encoding="utf8"),
                         json.loads(Path(args.tables).read_text(encoding="utf8")))
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
