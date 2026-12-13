"""D-Bus, through jeepney, imported only once something asks for the bus.

Not at the top of any file: the modules that use it are imported on every
platform and jeepney speaks a bus only Linux has, so Windows paid for the
import (5-6ms measured, more with its blocking I/O) at every start and never
called it.
"""

from __future__ import annotations


def jeepney():
    """The jeepney module, imported the first time D-Bus is actually used."""
    import jeepney

    return jeepney


def open_dbus_connection(bus: str = "SESSION", enable_fds: bool = False):
    """jeepney's blocking `open_dbus_connection`, imported on first use.

    Every caller goes through this one name -- which is the name the tests
    replace to keep a real session bus out of them. `enable_fds` only for a
    call that hands a file descriptor over, as KWin's screenshot does; a
    test's stand-in for one that does not can keep taking `bus` alone.
    """
    from jeepney.io.blocking import open_dbus_connection as open_connection

    if enable_fds:
        return open_connection(bus=bus, enable_fds=True)
    return open_connection(bus=bus)
