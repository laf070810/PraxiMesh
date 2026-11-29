"""Fixed startup checks for the optional numerical interpreter."""

from judge.numpy_wasi import NUMPY, PYTHON

PROBES = [
    (
        "versions",
        "import sys\nimport numpy as np\ndef solve(): return [sys.version.split()[0], np.__version__]",
        "ok",
        [PYTHON, NUMPY],
    ),
    (
        "array-return",
        "import numpy as np\ndef solve(): return np.array([[1.,2.],[3.,4.]]) @ np.array([[2.],[-1.]])",
        "ok",
        [[0.0], [2.0]],
    ),
    (
        "axis",
        "import numpy as np\ndef solve():\n x=np.array([[900.,901.],[-900.,-900.]])\n w=np.exp(x-x.max(axis=1,keepdims=True)); return (w/w.sum(axis=1,keepdims=True)).sum(axis=1).tolist()",
        "ok",
        [1.0, 1.0],
    ),
    ("syntax", "def solve(: pass", "syntax_error", None),
    ("exception", "def solve(): raise ValueError('invalid matrix')", "runtime_error", None),
    ("fuel", "def solve():\n while True: pass", "time_limit", None),
    (
        "allocation",
        "import numpy as np\ndef solve(): return np.ones((8192,8192),dtype=np.float64).shape",
        "memory_limit",
        None,
    ),
    ("output", "def solve():\n print('X'*65536)\n return 1", "output_limit", None),
    (
        "ambient-config",
        "import os\ndef solve(): return not any(k in os.environ for k in ('APP_SECRET_KEY','DATABASE_URL','COACHING_TOKEN'))",
        "ok",
        True,
    ),
    (
        "readonly-library",
        "def solve():\n try: f=open('/usr/local/lib/praximesh-probe','xb')\n except OSError: return True\n f.close(); return False",
        "ok",
        True,
    ),
    ("fresh-after-limits", "import numpy as np\ndef solve(): return np.float64(3.5)", "ok", 3.5),
]
