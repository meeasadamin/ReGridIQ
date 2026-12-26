"""Find the runs of True in a True/False array: the one trick behind gaps and copied readings."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt


def true_runs(mask: npt.ArrayLike) -> tuple[npt.NDArray[np.intp], npt.NDArray[np.intp]]:
    """Where each run of True starts, and the position just after it ends.

    Pad the array with False at both ends. Then the values change exactly where a run starts
    (False to True) and just after it ends (True to False), alternately. For
    [False, True, True, False, True] the runs start at [1, 4] and end before [3, 5].
    """
    flags = np.concatenate(([False], np.asarray(mask, dtype=bool), [False]))
    changes = np.flatnonzero(flags[1:] != flags[:-1])
    return changes[0::2], changes[1::2]
