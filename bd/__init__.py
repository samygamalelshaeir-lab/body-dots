"""Body Dots: full-body pose tracking drawn as dots and bones.

The app opens the camera, finds every person in the picture with MediaPipe's
pose landmarker, and draws each one as a skeleton of dots joined by lines on a
dark background. Nothing from the camera picture itself is shown.
"""

from .config import DEFAULTS, load, merge
from .pose import PoseDetector, Person, POSE_CONNECTIONS
from .tracking import PresenceTracker, PresenceState
from .render import Renderer

__all__ = ["DEFAULTS", "load", "merge", "PoseDetector", "Person",
           "POSE_CONNECTIONS", "PresenceTracker", "PresenceState", "Renderer"]
__version__ = "3.1.5"
