from pathlib import Path
import streamlit.components.v1 as components

_COMPONENT_DIR = Path(__file__).parent
_liveness_cam_fn = components.declare_component("liveness_cam", path=str(_COMPONENT_DIR))

def liveness_camera(challenge: str, nonce: str, key: str = "liveness_cam") -> dict | None:
    """Render live MediaPipe liveness check and return {'image_b64', 'challenge', 'nonce'}."""
    return _liveness_cam_fn(challenge=challenge, nonce=nonce, default=None, key=key)