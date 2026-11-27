#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Punto de entrada de YTMusic Web.

Uso:
    ./ytmusic_web.py
    ./ytmusic_web.py --port 8765
    ./ytmusic_web.py --no-browser --debug
"""

from __future__ import annotations

import os
import sys

# Permite ejecutar el archivo desde cualquier directorio o mediante un enlace.
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from core.server import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
