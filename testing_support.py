"""Shared test helpers (not a test module): a throw-away user store with one user per role,
a logged-in client, and a valid GRES submission. Never touches the project's real data/ folder."""
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()


def gres_submission(project_id='AUTH-TEST', revision='R1'):
    return {
        "id": project_id, "name": "Synthetic approval test", "revision": revision,
        "approval_id": "placeholder",
        "levels": [{"name": "FFL", "value_m": 0, "y_mm": 0, "verified": True, "source": "Synthetic fixture"}],
        "walls": [{
            "id": f"W{e}", "elevation": e, "width": 4200, "height": 3200, "material_code": "TRAV",
            "stone_thickness_mm": 25, "fixing_system": "U_CHANNEL", "substrate": "TEST ONLY",
            "preferred_panel_width_mm": 1050, "kerf_mm": 0, "edge_trim_mm": 0,
            "openings": [{"id": f"{e}O1", "kind": "WINDOW", "x": 1200, "y": 800, "width": 1800,
                          "height": 1400, "termination": {}}],
            "installation": {},
        } for e in "ABCD"],
    }


class AuthEnv:
    """Points auth's live user store -- and GRES's approval store and output folder -- at a
    temp dir, with an engineer, a reviewer and an admin. Also clears per-user caches."""

    engineer = ('eng@goldenrock.ae', 'engineer-password-1')
    reviewer = ('reviewer@goldenrock.ae', 'reviewer-password-1')
    admin = ('admin@goldenrock.ae', 'admin-password-123')

    def __enter__(self):
        import auth
        import gres_routes
        import main
        from gres_approval_store import ApprovalStore
        self.auth, self.main, self.gres = auth, main, gres_routes
        self._tmp = tempfile.TemporaryDirectory()
        self._saved = (auth.get_store(), gres_routes.OUTPUT_DIR, gres_routes._store)
        self.store = auth.UserStore(Path(self._tmp.name) / 'users.json')
        auth.set_store(self.store)
        gres_routes._store = ApprovalStore(Path(self._tmp.name) / 'approvals.json')
        gres_routes.OUTPUT_DIR = Path(self._tmp.name) / 'gres_output'
        import gres_picks
        self._saved_picks = (gres_picks.PICKS_DIR, gres_picks._store)
        gres_picks.PICKS_DIR = Path(self._tmp.name) / 'picks'
        gres_picks._store = gres_picks.PickStore(gres_picks.PICKS_DIR)
        auth.reset_lockouts()
        main.reset_user_caches()
        self.store.create_user(self.engineer[0], 'Eli Engineer', 'engineer', self.engineer[1])
        self.store.create_user(self.reviewer[0], 'Rana Reviewer', 'reviewer', self.reviewer[1])
        self.store.create_user(self.admin[0], 'Ada Admin', 'admin', self.admin[1])
        return self

    def __exit__(self, *exc):
        self.auth.set_store(self._saved[0])
        self.gres.OUTPUT_DIR, self.gres._store = self._saved[1], self._saved[2]
        import gres_picks
        gres_picks.PICKS_DIR, gres_picks._store = self._saved_picks
        self.auth.reset_lockouts()
        self.main.reset_user_caches()
        self._tmp.cleanup()


def logged_in_client(env: AuthEnv, role: str = 'engineer') -> TestClient:
    email, password = getattr(env, role)
    client = TestClient(env.main.app)
    r = client.post('/login', data={'email': email, 'password': password}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client
