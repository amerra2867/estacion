"""Estacion ops and CLI tools.

Shipped in the wheel so an installed bar keeps its tooling. Office-bound
tools require their office configuration from the environment: ISOMUX_SOCKET,
ISOMUX_TURN, ESTACION_GTS_CREDENTIALS; ESTACION_BASE defaults to the package
port (http://127.0.0.1:8186) and ESTACION_DATA_DIR to cwd-relative data/.
"""
