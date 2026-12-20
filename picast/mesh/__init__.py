"""Mesh: discovery, pairing, metadata and media sync, the shared mesh name.

Milestone M3. Planned modules:

* ``discovery``  mDNS browse/announce of ``_picast._tcp`` (python-zeroconf).
* ``sync``       push notify + pull anti-entropy using ``picast.core.db.changes_since``.
* ``blobs``      hash-addressed media transfer with HTTP range support.
* ``alias``      who currently carries ``picast.local`` (rules live in ``alias.py``).
"""
