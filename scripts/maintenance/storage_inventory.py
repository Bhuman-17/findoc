"""Owner-bound storage inventory. Dry-run only; never deletes any object."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--owner', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / '.findoc').resolve()) or output.exists():
        raise ValueError('Choose a new private .findoc inventory path')
    from app.db.scope import database_scope
    from app.services import object_storage, storage_lifecycle
    with database_scope(args.owner):
        objects = []; cursor = None
        # Bounded audit: signal incomplete rather than silently truncating.
        for _ in range(100):
            page = object_storage.list_objects(args.owner, limit=1000, cursor=cursor)
            objects.extend(page['objects']); cursor = page['cursor']
            if not cursor:
                break
        rows = storage_lifecycle.inventory(args.owner, objects)
    report = {'mode': 'DRY_RUN_ONLY', 'listing_complete': not bool(cursor),
              'objects_deleted': 0, 'counts': dict(Counter(r['state'] for r in rows)), 'objects': rows}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('mode', 'listing_complete', 'objects_deleted', 'counts')}))


if __name__ == '__main__':
    main()
