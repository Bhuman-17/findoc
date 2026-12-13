"""Native math pools must stay bounded without overriding operator choices."""
import json
import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize('configured,expected', [(None, 1), ('2', 2)])
def test_native_pool_bound_preserves_matrix_calculation(configured, expected):
    env = dict(os.environ)
    for name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
        env.pop(name, None)
        if configured is not None:
            env[name] = configured
    code = '''
import app
import ctypes
import json
import numpy as np
from pathlib import Path
a = np.array([[2., 1.], [1., 3.]])
pools = []
for path in (Path(np.__file__).resolve().parent.parent / 'numpy.libs').glob('*openblas*'):
    library = ctypes.CDLL(str(path))
    for name in ('openblas_get_num_threads', 'scipy_openblas_get_num_threads64_', 'openblas_get_num_threads64_'):
        if hasattr(library, name):
            pools.append(getattr(library, name)())
            break
print(json.dumps({'solution': np.linalg.solve(a, np.array([5., 7.])).tolist(),
                  'pools': pools}))
'''
    result = subprocess.run([sys.executable, '-c', code], env=env,
                            capture_output=True, text=True, check=True, timeout=60)
    data = json.loads(result.stdout)
    assert data['solution'] == pytest.approx([1.6, 1.8])
    if not data['pools']:
        pytest.skip('Native pool inspection requires an OpenBLAS NumPy wheel')
    assert all(n == expected for n in data['pools'])
