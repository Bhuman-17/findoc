"""Pure sequential dispatcher: select one dependency-ready task."""

def dispatch(s: dict) -> dict:
    ready = [name for name, t in s['tasks'].items() if t['status'] == 'pending' and all((s['tasks'][d]['status'] == 'validated' for d in t['dependencies']))]
    if ready:
        return {'current': ready[0]}
    if all((t['status'] == 'validated' for t in s['tasks'].values())):
        return {'current': 'manager_synthesis'}
    return {'current': 'human_review', 'issues': ['No executable task satisfies the dependency contract']}
