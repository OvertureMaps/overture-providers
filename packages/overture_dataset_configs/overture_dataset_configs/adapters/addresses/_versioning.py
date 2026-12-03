"""Version strings for sources that publish no explicit version.

Every address adapter labels versions ``YYYYMMDD``. overture-core orders
partition values by their digit runs as integers, so a ``YYYYMMDD`` version
sorts after any older ``YYYY-MM-DD`` one.
"""

import datetime


def date_version(d: datetime.date) -> str:
    """Format a date as a version string.

    >>> date_version(datetime.date(2026, 5, 15))
    '20260515'
    """
    return d.strftime("%Y%m%d")
