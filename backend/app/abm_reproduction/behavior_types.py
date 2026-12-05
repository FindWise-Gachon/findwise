"""Shared behavior types for the 2022 ABM.

The six canonical behavior members follow the paper's
behavioral profile order: RW, RT, DT, SP, VE, BT.

Short names are aliases for backward compatibility.
"""

from enum import Enum


class Behavior(str, Enum):

    # Canonical behavior members
    RANDOM_WALKING = "RW"
    ROUTE_TRAVELING = "RT"
    DIRECTION_TRAVELING = "DT"
    STAYING_PUT = "SP"
    VIEW_ENHANCING = "VE"
    BACKTRACKING = "BT"

    # Backward-compatible aliases
    RW = RANDOM_WALKING
    RT = ROUTE_TRAVELING
    DT = DIRECTION_TRAVELING
    SP = STAYING_PUT
    VE = VIEW_ENHANCING
    BT = BACKTRACKING
