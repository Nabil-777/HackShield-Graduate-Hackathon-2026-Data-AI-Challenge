"""Test configuration.

Test and benchmark images are synthetic drawings, not photographs, so the YOLO model
(trained on real VehiDE photos) is not meaningful on them. They run on the deterministic
heuristic backend. YOLO is exercised separately in tests/test_vision_yolo.py.
"""

import os

os.environ.setdefault("VERICLAIM_VISION", "heuristic")
