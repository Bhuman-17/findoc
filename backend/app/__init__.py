"""FinDoc backend: shared defaults applied before numerical libraries import."""
import os

# API requests and Board tasks already run concurrently. Native BLAS/OpenMP
# pools otherwise multiply that concurrency and reserve hundreds of MB per
# process on larger hosts. Explicit operator settings always take precedence.
for _thread_variable in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_thread_variable, '1')
del _thread_variable
